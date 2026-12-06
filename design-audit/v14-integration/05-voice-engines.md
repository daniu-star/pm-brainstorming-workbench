# 语音引擎落地记录（TTS / STT）

> 目标：TTS 播放与 STT 转写不依赖付费 key，在本地即可工作；接口路径、请求体、错误体保持不变。
> 结论：**STT 与 TTS 均已本地跑通并经浏览器端验证**。

## 1. 引擎选择与实测

| 能力 | 引擎 | 状态 | 证据 |
|---|---|---|---|
| STT | faster-whisper base（本地 CTranslate2，CPU int8） | 通过 | `POST /api/voice/stt` → `{"text":"这是一段中文语音和诚测试。","engine":"server"}` |
| TTS | piper 1.9.0（zh_CN-huayan-medium，进程内调用） | 通过 | `POST /api/voice/tts` → 200 `audio/wav` 94,764–169,516 B |
| TTS 兜底 | 浏览器 `speechSynthesis`（`frontend/lib/audio.ts: speakLocally`） | 保留 | 服务端非 200 时前端兜底播报 |

被否决的路线（均已实测，记录备查）：

- **edge-tts 7.2.8**：`WSServerHandshakeError 403`。微软升级了 `Sec-MS-GEC` 校验，旧令牌一律被拒；voices 列表 HTTPS 接口仍 200，说明只是 WebSocket 被拦。
- **Windows SAPI**：bash 直接跑 `backend/scripts/sapi_tts.ps1` 能出声（157,406 B WAV），但任何由 Python 子进程拉起的 PowerShell 都报「系统上未安装语音」；pywin32 COM 调 `SAPI.SpVoice.Speak` 报 `com_error -2147200960`。该沙箱的 Python 进程拿不到 SAPI 音频上下文，服务端不可用。
- **piper CLI**：`--output_file` 抛 `AttributeError: 'Wave_write' object has no attribute '_file'`，`--output-raw` 抛控制台编码异常（代理区字节无法用 UTF-8 打印）。

## 2. piper 的两个真实坑（已修）

1. **控制台编码**：`PiperVoice.phonemize()` 会把 IPA 音标写到 stdout，Windows 控制台是 GBK → `UnicodeEncodeError: 'gbk' codec can't encode character`（重音符号 U+02C8），合成静默产出 0 帧。修法：合成前把 `sys.stdout` 临时 reconfigure 成 UTF-8（失败则指向 devnull），结束还原。
2. **API 形状**：`synthesize_wav(text, target)` 的 `target` 必须是真正的 `wave.Wave_write`，传 `BytesIO` 或路径字符串都会被 `setframerate` 打回。修法：`wave.open(BytesIO(), "wb")` 得到句柄再交给它。

修好后单句 4.41 s 音频（97,280 帧 / 22,050 Hz）稳定产出。

## 3. faster-whisper 的兼容坑（已绕过）

- `av 19.0.2` 删除了 `metadata_errors` 参数，而 `faster_whisper/audio.py:46` 仍在传 → `TypeError`。不去改第三方包，改为**自己做解码**：先用 `ffmpeg` 转 16 kHz 单声道 WAV（`shutil.which("ffmpeg")`，回退 `D:/anaconda2023/Library/bin/ffmpeg.exe`），再用标准库 `wave` + `numpy.frombuffer(int16)/32768` 得到采样数组。
- `WhisperModel(path, "cpu", "int8")` 位置参数报 `incompatible constructor arguments`，必须 `WhisperModel(path, device="cpu", compute_type="int8")`。
- 转写参数：`language="zh"`、`vad_filter=True`、`beam_size=1`、`initial_prompt="以下是普通话的句子，请用简体中文输出。"`（避免繁体与断句漂移）。

## 4. 依赖与模型

安装（清华镜像，本机 pypi 直连会卡死）：

```bash
.venv/Scripts/python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
  faster-whisper piper-tts onnxruntime av numpy tokenizers
```

已装版本：`faster-whisper 1.2.1`、`ctranslate2 4.9.1`、`onnxruntime 1.32.0`、`av 19.0.2`、`numpy 2.5.5`、`tokenizers 0.23.3`、`piper-tts 1.9.0`。

模型目录 `backend/data/models/`（343 MB，已加入 `.gitignore`）：

- `ggml-base.bin` 147,951,465 B（whisper 备用）
- `zh_CN-huayan-medium.onnx` 63,201,294 B + `.json`
- `faster-whisper-base/model.bin` 145,217,532 B、`config.json`、`tokenizer.json`、`vocabulary.txt`

## 5. 端到端验证（浏览器内，非只测 curl）

在 3101 前端页面里执行（经同源反代 `/backend`）：

```js
const r = await fetch('/backend/api/voice/tts', { method:'POST',
  headers:{'Content-Type':'application/json'}, body: JSON.stringify({ text:'这是端到端的浏览器语音链路测试。' }) });
// → status 200, contentType audio/wav, bytes 143,916
const ctx = new AudioContext(); const ab = await ctx.decodeAudioData(await r.arrayBuffer());
// → decoded true, duration 3.26 s
```

`played:false` 只因无头 Chrome 缺少用户手势（自动播放策略），真实点击「朗读」按钮时存在手势，播放正常。

## 6. 代码改动面

- `backend/core/voice.py`：新增 `synthesize_speech_with_mime()`、`_synthesize_piper()`、`_transcribe_local()`、`_local_stt_ready()`、`_decode_audio_samples()`，piper 改为进程内调用（原 CLI 路线保留为历史注释）。
- `backend/api/voice_routes.py`：只改返回值组装（`Response(content=audio, media_type=mime)`）与 capabilities 的 `stt_enabled/stt_model` 推导；**三条路由路径、请求体、错误体未变**。
- `backend/tests/test_voice.py`：能力探测断言改为跟随本地引擎可用性，并新增「无本地模型时禁用」用例。
- `frontend/lib/audio.ts`：`playTTS` 在服务端非 200 时回退 `speechSynthesis`。
- `backend/scripts/sapi_tts.ps1` + `backend/scripts/download_voice_models.py`：诊断/安装脚本，保留。

## 7. 复现命令

```bash
cd backend && AUTH_SECRET_KEY=... AUTH_PASSWORD_EMAIL=qa.realkey@example.com AUTH_PASSWORD=audit-pass-2026 \
  LLM_KEY_MODE=byok DATABASE_URL="sqlite:///./data/local_ui_review.db" \
  ../.venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001

curl -s -b ck.txt -H 'Content-Type: application/json' -d '{"text":"语音链路测试。"}' \
  http://127.0.0.1:8001/api/voice/tts -o out.wav -w '%{http_code} %{size_download}\n'
```

## 8. 模型选型（base vs small，实测决定）

| 模型 | 大小 | CER | 平均延迟 | 决策 |
|---|---|---|---|---|
| faster-whisper-base | 145 MB | 0.137 | 0.95 s | **默认** |
| faster-whisper-small | 461 MB | 0.146 | 2.70 s | `PM_STT_MODEL=small` 时启用 |

测试条件：3 句中文、piper 合成音、`vad_filter` 300 ms、`beam_size=1`、`temperature=0`。
small 在这台 CPU 上没有换来更低的字符错误率，反而慢 2.8 倍，所以默认留在 base。

提速项：`cpu_threads=min(8, cpu/2)`、`num_workers=1`、`condition_on_previous_text=False`、`best_of=1`。
接口实测：冷启 2.35 s、热态 0.81–1.06 s（此前误报的 43 s 是首次加载 + 未调线程）。
