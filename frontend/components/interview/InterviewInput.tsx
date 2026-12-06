"use client";

import { useCallback, useState } from "react";
import { MicIcon, SendIcon } from "@/components/icons";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { useSessionStore } from "@/store/sessionStore";

export function InterviewInput({
  // B045/67/68：TTS 播放期间禁用麦克风，避免回声/自激
  isPlayingAudio = false,
}: {
  isPlayingAudio?: boolean;
}) {
  const [input, setInput] = useState("");
  const { answerInterview, interviewMode, isStreaming } = useSessionStore();
  const {
    isRecording,
    transcript,
    interim,
    remainingSeconds,
    start,
    stop,
    reset,
    isSupported,
    status,
    error,
    engine,
  } = useSpeechRecognition();

  const handleTextSend = () => {
    if (!input.trim() || isStreaming) return;
    // 提交失败（无待回答的问题 / 网络错误）时保留输入
    void answerInterview(input.trim()).then((submitted) => {
      if (submitted) setInput("");
    });
  };

  const handleVoiceSend = useCallback(() => {
    const text = `${transcript}${interim}`.trim();
    if (!text || isStreaming) return;
    void answerInterview(text).then((submitted) => {
      if (submitted) reset();
    });
  }, [transcript, interim, isStreaming, answerInterview, reset]);

  return (
    <div className="shrink-0 border-t border-white/10 bg-[#070b10] px-4 py-3">
      {interviewMode === "text" ? (
        <div className="flex items-end gap-2">
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="回答审计官的问题…"
            rows={3}
            aria-label="回答审计官问题"
            className="min-h-[74px] flex-1 resize-none rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-3.5 py-2.5 text-xs leading-5 text-[color:var(--v-t2)] outline-none transition-colors duration-150 placeholder:text-[color:var(--v-dim)] focus:border-[rgba(84,217,234,0.34)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]"
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                handleTextSend();
              }
            }}
          />
          <button
            type="button"
            onClick={handleTextSend}
            disabled={!input.trim() || isStreaming}
            aria-label="发送回答"
            className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-[var(--v-teal)] text-[#031014] transition-colors duration-150 hover:bg-[rgba(143,201,219,1)] disabled:cursor-not-allowed disabled:bg-[rgba(255,255,255,0.06)] disabled:text-[color:var(--v-dim)]"
          >
            <SendIcon size={17} />
          </button>
        </div>
      ) : (
        <div>
          <div className="mb-3 min-h-14 rounded-lg border border-white/10 bg-[rgba(0,0,0,0.2)] px-3 py-2.5">
            {engine && (
              <span className="mb-1 block text-[14px] uppercase text-[color:var(--v-teal-lit)]">
                {engine === "server" ? "AI 高精度转写" : "浏览器实时识别"}
              </span>
            )}
            {transcript || interim ? (
              <p className="text-xs leading-5 text-[color:var(--v-t2)]">
                {transcript}
                <span className="text-[color:var(--v-t3)]">{interim}</span>
              </p>
            ) : (
              <p className="text-xs leading-5 text-[color:var(--v-dim)]">
                {status === "requesting"
                  ? "正在请求麦克风权限…"
                  : isPlayingAudio
                    ? "AI 正在发言，请稍候…"
                    : isRecording
                      ? "正在聆听，请清晰表达你的判断…"
                      : "点击麦克风开始回答"}
              </p>
            )}
          </div>

          {error && (
            <p role="alert" className="mb-3 rounded-lg border border-[rgba(196,87,74,0.20)] bg-[rgba(196,87,74,0.5)] px-3 py-2 text-[14px] leading-4 text-[#e0a49c]">
              {error}
            </p>
          )}

          {!isSupported && !error && (
            <p className="mb-3 text-[14px] leading-4 text-[color:var(--v-amber)]">
              当前浏览器不支持语音识别，请切换到最新版 Chrome 或 Edge，或使用文字模式。
            </p>
          )}

          {/* B083：接近录音上限时倒计时提示 */}
          {isRecording && remainingSeconds !== null && remainingSeconds <= 10 && (
            <p aria-live="polite" className="mb-3 text-center text-[14px] leading-4 text-[color:var(--v-amber)]">
              还剩 {remainingSeconds}s 自动结束
            </p>
          )}

          <div className="flex items-center justify-center gap-3">
            <button
              type="button"
              onClick={isRecording ? stop : start}
              disabled={!isSupported || status === "requesting" || isPlayingAudio}
              aria-label={isRecording ? "停止语音识别" : "开始语音识别"}
              title={isPlayingAudio ? "AI 正在发言，暂时无法录音" : undefined}
              className={`flex size-12 items-center justify-center rounded-full border transition-colors duration-150 ${
                isRecording
                  ? "border-[rgba(196,87,74,0.40)] bg-[rgba(196,87,74,0.15)] text-[#e0a49c]"
                  : "border-[rgba(84,217,234,0.30)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)] hover:bg-[rgba(78,143,168,0.15)]"
              } disabled:cursor-not-allowed disabled:opacity-60`}
            >
              <MicIcon size={20} />
            </button>

            {(transcript || interim) && !isRecording && (
              <button
                type="button"
                onClick={handleVoiceSend}
                disabled={isStreaming || status === "processing"}
                aria-label="发送语音转写结果"
                className="flex size-11 items-center justify-center rounded-full bg-[var(--v-teal)] text-[#031014] hover:bg-[rgba(143,201,219,1)] disabled:cursor-not-allowed disabled:bg-[rgba(255,255,255,0.06)] disabled:text-[color:var(--v-dim)]"
              >
                <SendIcon size={17} />
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
