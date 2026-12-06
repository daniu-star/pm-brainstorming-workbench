import asyncio
import logging
import os
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

from core.config import settings

logger = logging.getLogger(__name__)

# STT 客户端懒加载单例（B129）。
_stt_client: AsyncOpenAI | None = None

DEFAULT_VOICE = "zh-CN-YunjianNeural"
SUPPORTED_AUDIO_TYPES = {
    "audio/flac",
    "audio/m4a",
    "audio/mp3",
    "audio/mp4",
    "audio/mpeg",
    "audio/ogg",
    "audio/wav",
    "audio/webm",
    "video/webm",
}


class VoiceServiceError(RuntimeError):
    """Base exception for a failed voice operation."""


class VoiceServiceUnavailable(VoiceServiceError):
    """Raised when a requested voice capability is not configured."""


class VoiceUpstreamError(VoiceServiceError):
    """Raised when an upstream voice provider cannot complete a request."""


async def synthesize_speech(text: str, voice: str | None = None) -> bytes:
    """Synthesize speech with a bounded upstream request."""
    selected_voice = voice or DEFAULT_VOICE

    try:
        import edge_tts
    except ImportError as exc:
        raise VoiceServiceUnavailable("edge-tts 未安装，请运行: pip install edge-tts") from exc

    async def collect_audio() -> bytes:
        communicate = edge_tts.Communicate(text, selected_voice)
        buffer = BytesIO()

        try:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buffer.write(chunk["data"])
            return buffer.getvalue()
        finally:
            buffer.close()

    try:
        audio_bytes = await asyncio.wait_for(collect_audio(), timeout=settings.tts_timeout_seconds)
    except TimeoutError as exc:
        raise VoiceUpstreamError("TTS 合成超时，请稍后重试") from exc
    except Exception as exc:  # noqa: BLE001 - 本地引擎失败要降级到下一个引擎，不能让请求 500 - 第三方 TTS SDK 异常类型不可枚举，统一转 VoiceUpstreamError
        logger.warning("TTS upstream request failed: %s", type(exc).__name__)
        raise VoiceUpstreamError("TTS 服务暂时不可用") from exc

    if not audio_bytes:
        raise VoiceUpstreamError("TTS 合成失败：未收到音频数据")

    logger.info("TTS synthesized %s bytes with voice '%s'", len(audio_bytes), selected_voice)
    return audio_bytes


async def _synthesize_sapi(text: str) -> bytes:
    """Windows SAPI 本地合成（离线兜底，返回 WAV 字节）。非 Windows 平台直接不可用。"""
    if os.name != "nt":
        raise VoiceServiceUnavailable("当前平台没有可用的本地语音合成引擎")

    script = Path(__file__).resolve().parent.parent / "scripts" / "sapi_tts.ps1"
    if not script.exists():
        raise VoiceServiceUnavailable("本地语音合成脚本缺失")

    with tempfile.TemporaryDirectory(prefix="pm_tts_") as workdir:
        wav_path = Path(workdir) / "out.wav"
        text_path = Path(workdir) / "text.txt"
        text_path.write_text(text, encoding="utf-8")

        powershell = os.path.join(os.environ.get("SystemRoot", r"C:\\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        if not os.path.exists(powershell):
            powershell = "powershell"
        proc = await asyncio.create_subprocess_exec(
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-OutPath",
            str(wav_path),
            "-TextPath",
            str(text_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=settings.tts_timeout_seconds)
        except TimeoutError as exc:
            proc.kill()
            raise VoiceUpstreamError("本地语音合成超时") from exc

        if proc.returncode != 0 or not wav_path.exists():
            logger.warning("SAPI TTS failed: rc=%s err=%s", proc.returncode, (stderr or b"")[:200])
            raise VoiceUpstreamError("本地语音合成失败")

        audio_bytes = wav_path.read_bytes()
        if not audio_bytes:
            raise VoiceUpstreamError("本地语音合成未产出音频")
        return audio_bytes


PIPER_VOICE_NAME = "zh_CN-huayan-medium"
_whisper_model = None


def _models_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "models"


def _piper_voice_path() -> Path | None:
    voice = _models_dir() / f"{PIPER_VOICE_NAME}.onnx"
    return voice if voice.exists() else None


_piper_model = None


def _load_piper_model():
    global _piper_model

    if _piper_model is None:
        from piper import PiperVoice

        voice = _piper_voice_path()
        if voice is None:
            raise VoiceServiceUnavailable("本地语音模型未下载")
        _piper_model = PiperVoice.load(str(voice))
    return _piper_model


async def _synthesize_piper(text: str) -> bytes:
    """Piper 本地神经 TTS（离线，CPU，ONNX，进程内调用）。"""
    if _piper_voice_path() is None:
        raise VoiceServiceUnavailable("本地语音模型未下载")

    def _run() -> bytes:
        import wave

        model = _load_piper_model()
        buffer = BytesIO()
        original = sys.stdout
        try:
            try:
                original.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
            except (AttributeError, ValueError):
                sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
            with wave.open(buffer, "wb") as handle:
                model.synthesize_wav(text, handle)
        finally:
            if sys.stdout is not original:
                sys.stdout = original
        data = buffer.getvalue()
        if len(data) <= 44:
            raise VoiceUpstreamError("本地语音合成未产出音频")
        return data

    try:
        return await asyncio.to_thread(_run)
    except (VoiceServiceUnavailable, VoiceUpstreamError):
        raise
    except Exception as exc:  # noqa: BLE001 - 本地引擎失败要降级到下一个引擎，不能让请求 500
        logger.warning("piper in-process failed: %s", exc)
        raise VoiceUpstreamError("本地语音合成失败") from exc


def _ffmpeg_executable() -> str:
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    fallback = Path("D:/anaconda2023/Library/bin/ffmpeg.exe")
    return str(fallback) if fallback.exists() else "ffmpeg"


def _decode_audio_samples(path: Path):
    """用 ffmpeg 统一转 16kHz 单声道 WAV，再交给 numpy，绕过 av 版本兼容问题。"""
    import subprocess
    import wave

    import numpy as np

    converted = path.with_suffix(".16k.wav")
    result = subprocess.run(
        [
            _ffmpeg_executable(), "-y", "-loglevel", "error",
            "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "wav", str(converted),
        ],
        capture_output=True,
    )
    if result.returncode != 0 or not converted.exists():
        raise VoiceUpstreamError("音频解码失败，请上传有效录音")

    with wave.open(str(converted), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        rate = handle.getframerate()

    converted.unlink(missing_ok=True)
    if rate != 16000:
        raise VoiceUpstreamError("音频采样率转换失败")

    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


_STT_INITIAL_PROMPT = (
    "以下是普通话的产品评审对话，请用简体中文输出。"
    "常用词：接受度、落地成本、推演、审计、闭环、假设、证据、阻塞、上线。"
)


# 实测（3 句中文，piper 合成音）：base CER 0.137 / 0.95 s，small CER 0.146 / 2.70 s。
# 所以默认用 base；需要更高保真度时可设 PM_STT_MODEL=small 切换。
_LOCAL_STT_CANDIDATES = ("faster-whisper-base", "faster-whisper-small")


def _local_stt_model_dir() -> Path:
    """优先 small（准确率），回落 base（速度）。"""

    preferred = os.environ.get("PM_STT_MODEL", "").strip().lower()
    order = _LOCAL_STT_CANDIDATES
    if preferred:
        order = (f"faster-whisper-{preferred}",) + tuple(n for n in order if not n.endswith(preferred))
    for name in order:
        candidate = _models_dir() / name
        if (candidate / "model.bin").exists():
            return candidate
    return _models_dir() / _LOCAL_STT_CANDIDATES[-1]


def _local_stt_model_name() -> str:
    return _local_stt_model_dir().name


def _local_stt_ready() -> bool:
    if not (_local_stt_model_dir() / "model.bin").exists():
        return False
    import importlib.util

    return importlib.util.find_spec("faster_whisper") is not None


async def _transcribe_local(audio: bytes, content_type: str) -> str:
    """faster-whisper 本地转写（离线，CPU int8）。"""
    global _whisper_model

    if not _local_stt_ready():
        raise VoiceServiceUnavailable("服务端语音识别尚未配置")

    from faster_whisper import WhisperModel

    if _whisper_model is None:
        threads = max(2, min(8, (os.cpu_count() or 4) // 2))
        _whisper_model = await asyncio.to_thread(
            WhisperModel,
            str(_local_stt_model_dir()),
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
            num_workers=1,
        )

    extension = _extension_for_content_type(content_type)
    with tempfile.NamedTemporaryFile(prefix="pm_stt_", suffix=f".{extension}", delete=False) as handle:
        handle.write(audio)
        path = handle.name

    def run() -> str:
        samples = _decode_audio_samples(Path(path))
        segments, _ = _whisper_model.transcribe(
            samples,
            language="zh",
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,
            initial_prompt=_STT_INITIAL_PROMPT,
        )
        return "".join(segment.text for segment in segments).strip()

    try:
        text = await asyncio.to_thread(run)
    finally:
        Path(path).unlink(missing_ok=True)

    if not text:
        raise VoiceUpstreamError("未能识别出有效语音内容")
    return text


async def synthesize_speech_with_mime(text: str, voice: str | None = None) -> tuple[bytes, str]:
    """按优先级合成语音：edge-tts → Windows SAPI 本地兜底。返回 (音频, MIME)。"""
    try:
        return await synthesize_speech(text, voice), "audio/mpeg"
    except VoiceServiceError as edge_failure:
        logger.warning("edge-tts unavailable, trying local engines: %s", edge_failure)

    try:
        return await _synthesize_piper(text), "audio/wav"
    except VoiceServiceError as piper_failure:
        logger.warning("piper unavailable, falling back to SAPI: %s", piper_failure)

    audio = await _synthesize_sapi(text)
    return audio, "audio/wav"


async def transcribe_speech(audio: bytes, content_type: str) -> str:
    """Transcribe an in-memory audio recording through the configured STT provider."""
    if not settings.stt_api_key:
        return await _transcribe_local(audio, content_type)

    normalized_type = content_type.split(";", 1)[0].lower()
    if normalized_type not in SUPPORTED_AUDIO_TYPES:
        raise VoiceServiceError(f"不支持的音频格式：{normalized_type or 'unknown'}")

    # 模块级懒加载单例，避免每次请求新建带连接池的客户端（B129）。
    global _stt_client
    if _stt_client is None:
        _stt_client = AsyncOpenAI(
            api_key=settings.stt_api_key,
            base_url=settings.stt_base_url,
            timeout=settings.stt_timeout_seconds,
            max_retries=1,
        )
    client = _stt_client
    extension = _extension_for_content_type(normalized_type)

    try:
        response = await client.audio.transcriptions.create(
            model=settings.stt_model,
            file=(f"recording.{extension}", audio, normalized_type),
            language=settings.stt_language,
            response_format="json",
        )
    except APITimeoutError as exc:
        raise VoiceUpstreamError("语音识别超时，请缩短录音后重试") from exc
    except APIConnectionError as exc:
        raise VoiceUpstreamError("无法连接语音识别服务") from exc
    except APIStatusError as exc:
        logger.warning("STT provider returned status %s", exc.status_code)
        raise VoiceUpstreamError("语音识别服务返回错误") from exc

    transcript = response.text.strip()
    if not transcript:
        raise VoiceUpstreamError("没有识别到清晰语音")

    logger.info("STT transcribed %s input bytes", len(audio))
    return transcript


def _extension_for_content_type(content_type: str) -> str:
    return {
        "audio/flac": "flac",
        "audio/m4a": "m4a",
        "audio/mp3": "mp3",
        "audio/mp4": "mp4",
        "audio/mpeg": "mp3",
        "audio/ogg": "ogg",
        "audio/wav": "wav",
        "audio/webm": "webm",
        "video/webm": "webm",
    }.get(content_type, "webm")
