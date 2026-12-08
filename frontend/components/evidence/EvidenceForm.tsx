"use client";

import { useEffect, useRef, useState } from "react";
import { VoiceButton } from "@/components/common/VoiceButton";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";

/** 表单提交值；空串由页面层转成 null，避免后端把空链接当来源。 */
export interface EvidenceFormValues {
  title: string;
  excerpt: string;
  source_date: string;
  source_uri: string;
}

export interface EvidenceFormProps {
  /** 报告里被标未验证的数字（用于提示用户该写什么来源） */
  numbers: string[];
  /** 服务端给的补充建议（含统计口径要求），直接展示 */
  suggestion?: string | null;
  busy?: boolean;
  onCancel: () => void;
  onSubmit: (values: EvidenceFormValues) => void | Promise<void>;
}

const MIN_EXCERPT_CHARS = 8;

/**
 * 「补充来源」表单（第 29 批）。
 *
 * 「数字未验证」徽标原来只能看、不能处理：用户想补来源得自己找入口。这里把
 * 徽标变成可操作入口——表单只收原文摘录（后端 add_evidence 落库后，报告的
 * 数字标注会在读取时按最新证据重算）。
 */
export function EvidenceForm({ numbers, suggestion, busy = false, onCancel, onSubmit }: EvidenceFormProps) {
  const [title, setTitle] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [sourceDate, setSourceDate] = useState("");
  const [sourceUri, setSourceUri] = useState("");
  const [error, setError] = useState<string | null>(null);
  const {
    isRecording,
    transcript,
    start: startSpeech,
    stop: stopSpeech,
    status: speechStatus,
    error: speechError,
    isSupported: speechSupported,
  } = useSpeechRecognition();
  const appliedTranscriptRef = useRef("");

  // 语音只往摘录里追加；用户可以先写日期口径，再口述实测值
  useEffect(() => {
    if (!transcript) {
      appliedTranscriptRef.current = "";
      return;
    }
    const addition = transcript.startsWith(appliedTranscriptRef.current)
      ? transcript.slice(appliedTranscriptRef.current.length)
      : transcript;
    if (addition) setExcerpt((current) => current + addition);
    appliedTranscriptRef.current = transcript;
  }, [transcript]);

  const numbersText = numbers.length > 0 ? numbers.join("、") : "";

  const submit = () => {
    const trimmed = excerpt.trim();
    if (trimmed.length < MIN_EXCERPT_CHARS) {
      setError(`请至少写 ${MIN_EXCERPT_CHARS} 个字，说明这条证据里这几个数字的实测值与统计口径。`);
      return;
    }
    setError(null);
    void onSubmit({
      title: title.trim(),
      excerpt: trimmed,
      source_date: sourceDate.trim(),
      source_uri: sourceUri.trim(),
    });
  };

  return (
    <div className="rounded-[4px] border-l-2 border-[rgba(224,135,37,0.55)] bg-[rgba(224,135,37,0.05)] p-3 pl-3">
      <div className="text-[13px] font-medium text-[color:var(--v-amber)]">
        补充来源{numbersText ? `：${numbersText}` : ""}
      </div>
      {suggestion ? (
        <div className="mt-1 text-[15px] leading-relaxed text-[color:var(--v-t2)]">{suggestion}</div>
      ) : null}
      <div className="mt-2 space-y-2">
        <label className="block text-[15px] text-[color:var(--v-t3)]">
          证据标题（可选）
          <input
            aria-label="证据标题"
            className="mt-1 w-full rounded border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-2 py-1.5 text-xs text-[color:var(--v-t2)] outline-none focus:border-[color:var(--v-amber)]"
            placeholder="例如：3 家客户 2 周试用的实测工时"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        <div className="block text-[15px] text-[color:var(--v-t3)]">
          <div className="flex items-center justify-between gap-2">
            <span>摘录原文（必填）</span>
            <VoiceButton
              size="sm"
              isRecording={isRecording}
              status={speechStatus}
              supported={speechSupported}
              disabled={busy}
              idleLabel="语音"
              recordingLabel="停止"
              processingLabel="转写中"
              ariaLabel="语音录入证据"
              stopAriaLabel="停止语音录入证据"
              onStart={() => {
                void startSpeech();
              }}
              onStop={stopSpeech}
            />
          </div>
          <textarea
            aria-label="证据摘录"
            className="mt-1 min-h-[72px] w-full rounded border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-2 py-1.5 text-xs leading-relaxed text-[color:var(--v-t2)] outline-none focus:border-[color:var(--v-amber)]"
            placeholder="把这几个数字对应的原文写进来：谁实测的、多少、统计区间（例如「2026-11 试点 3 家客户，对账从 6 小时降到 2 小时」）"
            value={excerpt}
            onChange={(event) => setExcerpt(event.target.value)}
          />
          {speechError ? (
            <span className="mt-1 block text-[15px] text-[color:var(--v-danger)]">{speechError}</span>
          ) : null}
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <label className="block text-[15px] text-[color:var(--v-t3)]">
            统计日期（可选）
            <input
              aria-label="统计日期"
              type="date"
              className="mt-1 w-full rounded border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-2 py-1.5 text-xs text-[color:var(--v-t2)] outline-none focus:border-[color:var(--v-amber)]"
              value={sourceDate}
              onChange={(event) => setSourceDate(event.target.value)}
            />
          </label>
          <label className="block text-[15px] text-[color:var(--v-t3)]">
            来源链接（可选）
            <input
              aria-label="来源链接"
              className="mt-1 w-full rounded border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-2 py-1.5 text-xs text-[color:var(--v-t2)] outline-none focus:border-[color:var(--v-amber)]"
              placeholder="https://…"
              value={sourceUri}
              onChange={(event) => setSourceUri(event.target.value)}
            />
          </label>
        </div>
      </div>
      {error ? (
        <div className="mt-2 text-[15px] text-[color:var(--v-danger)]" role="alert">
          {error}
        </div>
      ) : null}
      <div className="mt-2 flex items-center gap-2">
        <button type="button" className="min-h-[44px] rounded-[4px] bg-[rgba(224,135,37,0.22)] px-3 text-[13px] font-medium text-[color:var(--v-t1)] disabled:opacity-70" disabled={busy} onClick={submit}>
          {busy ? "保存中…" : "保存证据"}
        </button>
        <button type="button" className="min-h-[44px] rounded border border-[color:var(--v-line)] px-3 text-xs text-[color:var(--v-t2)]" onClick={onCancel}>
          取消
        </button>
      </div>
    </div>
  );
}
