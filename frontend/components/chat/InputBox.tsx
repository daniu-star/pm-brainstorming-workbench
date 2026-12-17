"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { useSessionStore } from "@/store/sessionStore";
import { isAuditAnswerPhase } from "@/lib/phaseRouter";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { ROLES } from "@/lib/types";
import { BrainIcon, VideoIcon, SendIcon, ArrowRightIcon } from "@/components/icons";
import { VoiceButton } from "@/components/common/VoiceButton";

export function InputBox() {
  const router = useRouter();
  const [input, setInput] = useState("");
  const appliedTranscriptRef = useRef("");
  const {
    sendMessage,
    sendToCoach,
    answerInterview,
    skipCoach,
    phase,
    v2Phase,
    isStreaming,
    generateCanvas,
    sessionId,
    targetRole,
    setTargetRole,
  } = useSessionStore();

  // v2 阶段以原值为准：旧 phase 会把 auditing 与 audit_completed 混成 interview，
  // 只有 auditing 才允许回答审计问题（audit_completed 下发送走 brainstorm）
  const auditing = v2Phase ? isAuditAnswerPhase(v2Phase) : phase === "interview";

  const handleSend = () => {
    if (!input.trim() || isStreaming) return;
    void (async () => {
      if (auditing) {
        // 提交失败（无待回答的问题 / 网络错误）时保留输入，便于直接重发
        const submitted = await answerInterview(input.trim());
        if (submitted) setInput("");
        return;
      }
      if (!v2Phase && phase === "coach") {
        sendToCoach(input.trim());
      } else {
        sendMessage(input.trim(), useSessionStore.getState().targetRole);
      }
      setInput("");
    })();
  };

  const { isRecording, transcript, start, stop, status, error: speechError, isSupported } = useSpeechRecognition();

  // Append voice transcript to input
  useEffect(() => {
    if (!transcript) {
      appliedTranscriptRef.current = "";
      return;
    }

    const addition = transcript.startsWith(appliedTranscriptRef.current)
      ? transcript.slice(appliedTranscriptRef.current.length)
      : transcript;
    if (addition) setInput((current) => current + addition);
    appliedTranscriptRef.current = transcript;
  }, [transcript]);

  const targetRoleInfo = ROLES.find((r) => r.id === targetRole);

  return (
    <div className="px-4 py-3 border-t border-[color:var(--v-line-soft)] bg-[rgba(12,17,22,0.50)]">
      {/* Action bar */}
      <div className="flex items-center gap-3 mb-2">
        {phase === "coach" && (
          <>
            <span className="text-xs text-[color:var(--v-amber-lit)] flex items-center gap-1">
              <span className="w-1.5 h-1.5 bg-[var(--v-amber)] rounded-full animate-pulse" />
              产品教练正在帮你理清思路
            </span>
            <button type="button"
              onClick={skipCoach}
              disabled={isStreaming}
              className="text-xs text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)] transition-colors duration-200 disabled:opacity-60 ml-auto flex items-center gap-1 min-h-[44px] min-w-[44px] justify-center"
            >
              跳过引导，直接脑暴 <ArrowRightIcon size={14} />
            </button>
          </>
        )}
        {(v2Phase ? v2Phase === "brainstorming" : phase === "brainstorm") && (
          <>
            <button type="button"
              onClick={() => {
                void generateCanvas();
                // Round157：画布是讨论产物的实时投影，按钮语义改为「查看」而不是「生成」。
                if (typeof window !== "undefined") {
                  window.dispatchEvent(new CustomEvent("pm:open-canvas"));
                }
              }}
              disabled={isStreaming}
              className="text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-sage)] transition-colors duration-200 disabled:opacity-60 flex items-center gap-1.5 min-h-[44px] min-w-[44px] justify-center"
            >
              <BrainIcon size={14} /> 查看画布
            </button>
            <span className="text-[color:var(--v-t3)]">|</span>
            <button type="button"
              onClick={() => sessionId && router.push(`/session/${sessionId}/audit`)}
              disabled={isStreaming || !sessionId}
              className="text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-teal-lit)] transition-colors duration-150 disabled:opacity-60 flex items-center gap-1.5 min-h-[44px] min-w-[44px] justify-center"
            >
              <VideoIcon size={14} /> 进入 AI 审计
            </button>
          </>
        )}
        {auditing && (
          <span className="text-xs text-[color:var(--v-danger)] flex items-center gap-1">
            <span className="w-1.5 h-1.5 bg-[rgba(196,87,74,1)] rounded-full animate-pulse" />
            审计进行中 — 回答每个问题以继续
          </span>
        )}
        {v2Phase === "audit_completed" && (
          <span className="flex items-center gap-2 text-xs text-[color:var(--v-sage)]">
            <span className="flex items-center gap-1">
              <span className="h-1.5 w-1.5 rounded-full bg-[rgba(127,169,140,1)]" />
              审计已完成 — 下一步进入闭环工作台
            </span>
            {sessionId ? (
              <button
                type="button"
                onClick={() => router.push(`/session/${sessionId}/loop`)}
                className="inline-flex min-h-[44px] items-center gap-1 text-[color:var(--v-amber)] transition-colors duration-150 hover:text-[color:var(--v-amber-lit)]"
              >
                进入闭环 <ArrowRightIcon size={14} />
              </button>
            ) : null}
          </span>
        )}
      </div>

      {/* Current @ target chip — click to clear back to "all" */}
      {phase === "brainstorm" && targetRole !== "all" && targetRoleInfo && (
        <div className="mb-2 flex items-center gap-2">
          <button type="button" onClick={() => setTargetRole("all")} className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-[rgba(84,217,234,0.34)] bg-[rgba(78,143,168,0.10)] px-3 py-1 text-xs font-medium text-[color:var(--v-teal-lit)] hover:bg-[rgba(78,143,168,0.20)] transition-colors" aria-label={`当前定向 ${targetRoleInfo.name}，点击恢复全员讨论`}>
            @ {targetRoleInfo.name}
            <span aria-hidden="true" className="text-[color:var(--v-t3)]">
              ✕
            </span>
          </button>
          <span className="text-[15px] text-[color:var(--v-t3)]">已定向该角色，点击取消恢复群发</span>
        </div>
      )}

      {speechError && (
        <p role="alert" className="mb-2 rounded-lg border border-[rgba(196,87,74,0.20)] bg-[rgba(196,87,74,0.5)] px-3 py-2 text-[15px] text-[#e0a49c]">
          {speechError}
        </p>
      )}

      {/* Input row */}
      <div className="flex gap-2 items-end">
        <div className="flex-1 relative">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              auditing
                ? "回答审计官的问题..."
                : v2Phase === "audit_completed"
                  ? "继续讨论、追问或提出新的想法..."
                  : phase === "coach"
                    ? "回答产品教练的问题，帮助理清你的想法..."
                    : targetRole !== "all" && targetRoleInfo
                      ? `向 ${targetRoleInfo.name} 提问...`
                      : "插话、追问或提出你的想法..."
            }
            rows={2}
            aria-label={
              auditing
                ? "回答审计官问题"
                : phase === "coach"
                  ? "回答产品教练的问题"
                  : "输入你的想法或追问"
            }
            className="w-full bg-[rgba(255,236,214,0.04)] border border-[color:rgba(255,232,206,0.14)] rounded-[8px] px-4 py-2.5 text-sm text-[color:var(--v-t2)] placeholder-[rgba(154,166,178,1)] resize-none focus:outline-none focus:border-[rgba(240,177,115,0.55)] focus:ring-2 focus:ring-[rgba(240,177,115,0.22)] transition-all"
            onKeyDown={(e) => {
              // 中文输入法选词时也会触发 Enter（keyCode 229）：不能当成发送，
              // 否则「回」字还没选完就把半句话发出去了。
              if (e.nativeEvent.isComposing || e.keyCode === 229) return;
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
          />
        </div>
        <VoiceButton
          size="icon"
          isRecording={isRecording}
          status={status}
          supported={isSupported}
          disabled={isStreaming}
          ariaLabel="语音输入"
          stopAriaLabel="停止录音"
          onStart={() => {
            void start();
          }}
          onStop={stop}
        />
        <button type="button"
          onClick={handleSend}
          disabled={!input.trim() || isStreaming}
          aria-label="发送消息"
          className="shrink-0 w-12 h-12 min-w-[48px] min-h-[48px] bg-[var(--v-teal)] hover:bg-[var(--v-teal-deep)] disabled:bg-[rgba(255,255,255,0.08)] disabled:text-[color:var(--v-t3)] text-[color:var(--v-t1)] rounded-[4px] transition-all duration-200 flex items-center justify-center focus:outline-none focus:ring-2 focus:ring-[rgba(78,143,168,0.50)] focus:ring-offset-2 focus:ring-offset-dark-900"
        >
          <SendIcon size={18} />
        </button>
      </div>
    </div>
  );
}
