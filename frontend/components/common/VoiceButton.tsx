"use client";

/**
 * 语音入口的统一按钮。
 *
 * 背景：聊天框、审计作答、证据补录三处各写了一遍「麦克风按钮 + 录音态 + 转写态」，
 * 热区、颜色、aria-label 都在漂移。语音状态本身仍由 `useSpeechRecognition` 持有，
 * 这里只负责把「怎么显示」收敛成一份：三个尺寸 × 两种语义态。
 *
 * 不负责：录音、上传、节流。调用方把 hook 的 isRecording/status/error 传进来。
 */

import { MicIcon } from "@/components/icons";
import type { SpeechStatus } from "@/hooks/useSpeechRecognition";

export type VoiceButtonSize = "sm" | "md" | "icon";

const SIZE_CLASSES: Record<VoiceButtonSize, string> = {
  // 证据补录：小尺寸，和 12px 标签行同高
  sm: "min-h-[32px] rounded border px-2 py-1 gap-1 text-[14px]",
  // 审计作答：与提交按钮同高
  md: "min-h-[40px] rounded-lg border px-3 gap-1.5 text-[14px]",
  // 聊天框：48px 方形图标按钮，满足 44px 热区
  icon: "h-12 w-12 min-h-[48px] min-w-[48px] rounded-[12px] justify-center",
};

const IDLE_CLASSES: Record<VoiceButtonSize, string> = {
  sm: "border-[color:var(--v-line)] bg-[rgba(255,255,255,0.04)] text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.07)]",
  md: "border-[color:var(--v-line)] bg-[rgba(255,255,255,0.04)] text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.07)]",
  icon: "bg-[rgba(255,255,255,0.06)] text-[color:var(--v-t3)] hover:bg-[rgba(255,255,255,0.08)] hover:text-[color:var(--v-t2)]",
};

const RECORDING_CLASSES: Record<VoiceButtonSize, string> = {
  sm: "border-[rgba(196,87,74,0.55)] bg-[rgba(196,87,74,0.14)] text-[color:var(--v-danger)]",
  md: "border-[rgba(196,87,74,0.55)] bg-[rgba(196,87,74,0.14)] text-[color:var(--v-danger)]",
  icon: "bg-[rgba(176,73,62,1)] text-[color:var(--v-t1)] hover:bg-[rgba(196,87,74,1)]",
};

const ICON_SIZE: Record<VoiceButtonSize, number> = { sm: 12, md: 14, icon: 18 };

export interface VoiceButtonProps {
  size?: VoiceButtonSize;
  isRecording: boolean;
  status: SpeechStatus;
  supported: boolean;
  disabled?: boolean;
  /** 非录音态的文案（sm/md 显示，icon 只显示图标） */
  idleLabel?: string;
  recordingLabel?: string;
  processingLabel?: string;
  /** 无障碍名称：录音态会自动换成 stopAriaLabel */
  ariaLabel: string;
  stopAriaLabel: string;
  onStart: () => void;
  onStop: () => void;
  className?: string;
}

export function VoiceButton({
  size = "md",
  isRecording,
  status,
  supported,
  disabled = false,
  idleLabel = "语音输入",
  recordingLabel = "停止录音",
  processingLabel = "转写中…",
  ariaLabel,
  stopAriaLabel,
  onStart,
  onStop,
  className = "",
}: VoiceButtonProps) {
  const blocked = disabled || !supported || status === "requesting";
  const label = isRecording ? recordingLabel : status === "processing" ? processingLabel : idleLabel;
  const base =
    size === "icon"
      ? "flex shrink-0 items-center justify-center transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-[rgba(78,143,168,0.50)] focus:ring-offset-2 focus:ring-offset-[var(--v-bg)] disabled:cursor-not-allowed"
      : "flex shrink-0 items-center transition-colors focus:outline-none focus:ring-2 focus:ring-[rgba(78,143,168,0.50)] focus:ring-offset-2 focus:ring-offset-[var(--v-bg)] disabled:cursor-not-allowed disabled:opacity-45";

  return (
    <button
      type="button"
      onClick={() => {
        if (isRecording) onStop();
        else onStart();
      }}
      disabled={blocked}
      aria-label={isRecording ? stopAriaLabel : ariaLabel}
      aria-pressed={isRecording}
      className={`${base} ${SIZE_CLASSES[size]} ${isRecording ? RECORDING_CLASSES[size] : IDLE_CLASSES[size]} ${className}`}
    >
      <MicIcon size={ICON_SIZE[size]} />
      {size !== "icon" ? <span className="truncate">{label}</span> : null}
    </button>
  );
}
