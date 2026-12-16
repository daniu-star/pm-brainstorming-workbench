"use client";

/**
 * 审计页的视图区：问答区 / 报告区 / 评分卡等。
 *
 * 从 `app/session/[id]/audit/page.tsx` 抽出；页面只保留编排（状态、副作用、命令），
 * 这里只接收数据与回调，渲染结果与拆分前逐字一致。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSessionStore } from "@/store/sessionStore";
import { EvidenceForm } from "@/components/evidence/EvidenceForm";
import { useSpotlight } from "@/lib/interaction";
import { toast } from "@/components/Toast";
import {
  ASSESSMENT_CLASSES,
  AUDIT_LOAD_ERROR_TEXT,
  AUDIT_LOADING_TEXT,
  AUDIT_QUESTION_HARD_LIMIT,
  AUDIT_STATUS_CLASSES,
  CONTINUATION_NOTICE_TEXT,
  MAX_ANSWER_CHARS,
  NOT_GENERATED,
  NOT_INCLUDED_TEXT,
  assessmentLabel,
  auditStatusLabel,
  canRetryContinuation,
  dimensionLabel,
  endReasonLabel,
  pickCurrentQuestion,
  resolveAnswerText,
  validateAnswerInput,
} from "@/lib/auditView";
const ASSESSMENT_DOT: Record<string, string> = {
  supported: "bg-[var(--v-sage)]",
  gap: "bg-[var(--v-danger)]",
  needs_clarification: "bg-[var(--v-amber-2)]",
  awaiting_answer: "bg-[var(--v-amber-2)]",
  not_applicable: "bg-[var(--v-line-strong)]",
  not_discussed: "bg-[var(--v-line-strong)]",
};

import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { VoiceButton } from "@/components/common/VoiceButton";
import { downloadAuditReport } from "@/lib/reportExport";
import type {
  AuditEntryState,
  AuditFailureRecoveryState,
  AuditStepFailureState,
  ClosingRecoveryState,
  NormalizedAudit,
  NormalizedQuestion,
} from "@/lib/auditView";
import { BrainIcon } from "@/components/icons";
import {
  BTN_AMBER,
  BTN_DANGER,
  BTN_PRIMARY,
  BTN_SECONDARY,
  CARD_AMBER,
  CARD_ERROR,
  Chip,
  LINK_BTN,
  LINK_BTN_LG,
  Section,
  Spinner,
  StringList,
} from "./AuditUiKit";


/**
 * 失败原因展示（评审 P1-08）：SQL/堆栈这类技术细节折进「技术详情」，
 * 默认只给用户能行动的文案，避免把 sqlite3.OperationalError 直接糊到脸上。
 */
const TECH_ERROR_HINTS = [
  "OperationalError",
  "sqlite3",
  "psycopg",
  "no such column",
  "Traceback",
  "SELECT ",
  "INSERT ",
  "KeyError",
  "TypeError",
];

function splitFailureText(text: string | null | undefined): { friendly: string; tech: string | null } {
  const raw = (text ?? "").trim();
  if (!raw) return { friendly: "", tech: null };
  if (TECH_ERROR_HINTS.some((hint) => raw.includes(hint))) {
    return {
      friendly:
        "服务端执行失败，进度已暂停。已提交的回答不会丢失，可先重试；若反复失败，返回工作台调整方案后重新开始审计。",
      tech: raw.slice(0, 800),
    };
  }
  return { friendly: raw, tech: null };
}

function FailureText({ text }: { text: string | null | undefined }) {
  const { friendly, tech } = splitFailureText(text);
  if (!friendly && !tech) return null;
  return (
    <>
      <p className="leading-relaxed">{`失败原因：${friendly}`}</p>
      {tech ? (
        <details className="text-[13px] leading-relaxed text-[color:var(--v-t3)]">
          <summary className="cursor-pointer select-none">技术详情（给开发看）</summary>
          <pre className="mt-1 max-h-[120px] overflow-auto whitespace-pre-wrap break-words rounded bg-[rgba(0,0,0,0.25)] p-2 text-[color:var(--v-t2)]">
            {tech}
          </pre>
        </details>
      ) : null}
    </>
  );
}

export function ReportView({
  audit,
  onRestart,
  restarting = false,
  readOnly = false,
}: {
  audit: NormalizedAudit;
  onRestart?: () => void;
  restarting?: boolean;
  /** 公开分享页（/r/<token>）用：隐藏「补充来源」「重新审计」等需要登录态的动作。 */
  readOnly?: boolean;
}) {
  const report = audit.report;
  const cancelled = audit.status === "cancelled";
  const addEvidence = useSessionStore((state) => state.addEvidence);
  const hydrateAuditById = useSessionStore((state) => state.hydrateAuditById);
  const [exporting, setExporting] = useState<"md" | "json" | null>(null);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [evidenceBusy, setEvidenceBusy] = useState(false);
  const reportRootRef = useRef<HTMLDivElement>(null);
  const [numberHint, setNumberHint] = useState<string | null>(null);
  // 报告自带六维快照；老数据没有时退回审计对象上的六维，避免统计恒为 0
  const dimensionStates = report?.dimensionStates?.length
    ? report.dimensionStates
    : audit.dimensionStates;
  const countAssessment = (values: readonly string[]) =>
    dimensionStates.filter((state) => values.includes(state.assessment)).length;
  const supportedCount = countAssessment(["supported"]);
  const gapCount = countAssessment(["gap"]);
  const pendingCount = countAssessment(["awaiting_answer", "needs_clarification"]);
  const notApplicableCount = countAssessment(["not_applicable"]);
  // 「未讨论」只算真正没进过题目的维度：not_applicable 是已判定「不适用」，不能混进来。
  const notDiscussedCount =
    dimensionStates.length - supportedCount - gapCount - pendingCount - notApplicableCount;

  /** 点「数字未验证」里的数字 → 跳到报告正文里出现它的那句话并高亮。
   *  只做前端定位，不改报告内容；找不到时明确说「只在来源消息里」。 */
  const focusNumber = useCallback((num: string) => {
    const root = reportRootRef.current;
    if (!root) return;
    const escaped = num.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    let pattern: RegExp;
    try {
      pattern = new RegExp(`(^|\\D)${escaped}(\\D|$)`);
    } catch {
      pattern = new RegExp(escaped);
    }
    const hit = Array.from(root.querySelectorAll<HTMLElement>("p, li, h3, dd, span, summary"))
      .filter((el) => !el.closest("[data-unverified-bar]"))
      .filter((el) => pattern.test(el.textContent ?? ""))
      .sort((a, b) => (a.textContent?.length ?? 0) - (b.textContent?.length ?? 0))[0];
    if (!hit) {
      setNumberHint(`「${num}」只出现在来源消息里，报告正文没有引用`);
      window.setTimeout(() => setNumberHint(null), 3200);
      return;
    }
    root.querySelectorAll(".report-hit").forEach((el) => el.classList.remove("report-hit"));
    hit.classList.add("report-hit");
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    hit.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
    setNumberHint(null);
    window.setTimeout(() => hit.classList.remove("report-hit"), 2400);
  }, []);

  return (
    <div ref={reportRootRef} data-report-body className="space-y-3">
      {!cancelled && report ? (
        <section
          className="py-1"
          aria-label="审计结论"
        >
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="min-w-0">
              <span className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">六维审计结论</span>
              <p className="serif mt-3 text-[34px] leading-[1.24] text-[color:var(--v-t1)]">
                {gapCount > 0
                  ? `六维里 ${supportedCount} 维有证据支撑，${gapCount} 维存在缺口`
                  : pendingCount + notDiscussedCount > 0
                    ? `${supportedCount} 维有证据支撑，${pendingCount + notDiscussedCount} 维还没有结论`
                    : "六维都有结论，没有未解决缺口"}
              </p>
              <p className="mt-1 text-[13px] text-[color:var(--v-t3)]">
                {`共 ${report.questionCount} 个问题 · ${report.endReasonLabel} · ${report.generatedBy === "fallback" ? "规则兜底生成" : "模型生成"}`}
              </p>
            </div>
            <dl className="flex shrink-0 gap-7 tabular-nums">
              <div>
                <dt className="mono text-[13px] tracking-[0.10em] text-[var(--v-t4)]">已支撑</dt>
                <dd className="num mt-2 text-[24px] leading-none text-[color:var(--v-t1)]">{supportedCount}</dd>
              </div>
              <div>
                <dt className="mono text-[13px] tracking-[0.10em] text-[var(--v-t4)]">缺口</dt>
                <dd
                  className={`num mt-2 text-[24px] leading-none ${
                    gapCount > 0 ? "text-[color:var(--v-danger)]" : "text-[color:var(--v-t3)]"
                  }`}
                >
                  {gapCount}
                </dd>
              </div>
              <div>
                <dt className="mono text-[13px] tracking-[0.10em] text-[var(--v-t4)]">待补</dt>
                <dd
                  className={`num mt-2 text-[24px] leading-none ${
                    pendingCount > 0 ? "text-[color:var(--v-amber-lit)]" : "text-[color:var(--v-t3)]"
                  }`}
                >
                  {pendingCount}
                </dd>
              </div>
              <div>
                <dt className="mono text-[13px] tracking-[0.10em] text-[var(--v-t4)]">未讨论</dt>
                <dd className="num mt-2 text-[24px] leading-none text-[color:var(--v-t3)]">{notDiscussedCount}</dd>
              </div>
              {notApplicableCount > 0 ? (
                <div>
                  <dt className="mono text-[13px] tracking-[0.10em] text-[var(--v-t4)]">不适用</dt>
                  <dd className="num mt-2 text-[24px] leading-none text-[color:var(--v-t3)]">{notApplicableCount}</dd>
                </div>
              ) : null}
            </dl>
          </div>
        </section>
      ) : null}
      {cancelled ? (
        <div className="border-t border-[rgba(255,255,255,0.12)] pt-4 text-[15px] text-[color:var(--v-t2)]">
          已取消，未生成结论
        </div>
      ) : !report ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-[color:var(--v-t3)]">
          <Chip
            text={`审计${auditStatusLabel(audit.status)}`}
            className={AUDIT_STATUS_CLASSES[audit.status]}
          />
        </div>
      ) : null}

      {report && !cancelled ? (
        <div className="flex flex-wrap items-center gap-2">
          {(["md", "json"] as const).map((format) => (
            <button type="button" key={format} disabled={exporting !== null} onClick={() => { setExporting(format); try { const name = downloadAuditReport(report, audit, format); toast.success(`已导出 ${name}`); } catch (err) { toast.error(err instanceof Error ? err.message : "导出失败"); } finally { setExporting(null); } }} className="v-btn v-btn-line min-h-11 px-4 text-[13px] disabled:cursor-not-allowed disabled:opacity-60">
              {exporting === format
                ? "导出中…"
                : format === "md"
                  ? "导出 Markdown"
                  : "导出 JSON"}
            </button>
          ))}
          <span className="text-[15px] text-[color:var(--v-t3)]">
            导出内容与下方报告同源，未做二次改写
          </span>
        </div>
      ) : null}

      {onRestart && !readOnly ? (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button type="button" onClick={onRestart} disabled={restarting} className="v-btn v-btn-line min-h-11 px-5 text-[15px] disabled:cursor-not-allowed disabled:opacity-70">
            {restarting ? "启动中…" : "重新审计"}
          </button>
          <span className="text-[13px] leading-[1.6] text-[color:var(--v-t4)]">基于当前产品版本重新发起一轮审计</span>
        </div>
      ) : null}

      {!report ? (
        <Section title="审计报告">
          <div className="text-sm text-[color:var(--v-t3)]">报告还没有生成，完成审计后出现</div>
        </Section>
      ) : (
        <>
          <Section title="报告摘要" collapsible>
            {report.summary.trim().length > 0 ? (
              <div className="text-sm leading-relaxed text-[color:var(--v-t2)]">{report.summary}</div>
            ) : (
              <div className="text-sm text-[color:var(--v-t3)]">{NOT_INCLUDED_TEXT}</div>
            )}
          </Section>
          {report.unverifiedNumbers.length > 0 ? (
            <div
              data-unverified-bar
              className="inline-flex w-fit flex-wrap items-center gap-x-4 gap-y-2 rounded-[4px] border border-[rgba(224,135,37,0.30)] bg-[rgba(224,135,37,0.07)] px-3.5 py-2.5 text-[13px] text-[color:var(--v-amber-lit)]"
              title={
                report.verificationSuggestion ??
                "报告里的这些数字在来源消息/证据中找不到，补充出处与统计日期"
              }
            >
              <span className="text-[13px] text-[color:var(--v-t3)]">数字未验证</span>
              {report.unverifiedNumbers.map((num) => (
                <button
                  key={num}
                  type="button"
                  onClick={() => focusNumber(num)}
                  className="inline-flex min-h-11 items-center justify-center px-1 text-[13px] tabular-nums text-[color:var(--v-amber-lit)] underline decoration-[rgba(224,135,37,0.45)] underline-offset-[5px] transition-colors hover:text-[#ffd9ae] hover:decoration-[rgba(224,135,37,0.9)]"
                  aria-label={`定位数字 ${num} 在报告里的出处`}
                  title="跳到报告里出现这个数字的那句话"
                >
                  {num}
                </button>
              ))}
              {numberHint ? (
                <span className="text-[13px] text-[color:var(--v-t3)]">{numberHint}</span>
              ) : null}
              {readOnly ? null : (
                <button type="button" className="ml-1 inline-flex min-h-11 items-center rounded border border-[rgba(224,135,37,0.5)] px-3 text-[13px] underline-offset-2 hover:underline" onClick={() => setEvidenceOpen((open) => !open)}>
                  {evidenceOpen ? "收起" : "补充来源"}
                </button>
              )}
            </div>
          ) : null}
          {!readOnly && evidenceOpen ? (
            <EvidenceForm
              numbers={report.unverifiedNumbers}
              suggestion={report.verificationSuggestion}
              busy={evidenceBusy}
              onCancel={() => setEvidenceOpen(false)}
              onSubmit={async (values) => {
                setEvidenceBusy(true);
                const saved = await addEvidence({
                  title: values.title,
                  excerpt: values.excerpt,
                  source_uri: values.source_uri || null,
                  source_date: values.source_date || null,
                  kind: "user_statement",
                });
                setEvidenceBusy(false);
                if (!saved) return;
                const refreshed = await hydrateAuditById(audit.id);
                // 只陈述「保存成功 + 已按最新证据重新标注」，不替报告打包票说「数字都有来源了」：
                // 是否还有未验证数字由刷新后的报告自行展示（数字来源逻辑不在文案层判断）。
                toast.success(
                  refreshed
                    ? "证据已保存，报告已按最新证据重新核对标注"
                    : "证据已保存，但报告刷新失败；刷新审计状态后查看最新标注"
                );
                setEvidenceOpen(false);
              }}
            />
          ) : null}
          <Section title="维度评估" hint={`${supportedCount} 支撑 · ${gapCount} 缺口${pendingCount > 0 ? ` · ${pendingCount} 待补` : ""}`}>
            {report.dimensionStates.length === 0 ? (
              <div className="text-sm text-[color:var(--v-t3)]">{NOT_INCLUDED_TEXT}</div>
            ) : (
              <div className="grid grid-cols-1" data-hover-group>
                {report.dimensionStates.map((dimension) => (
                  <div
                    key={dimension.key}
                    data-hover-item
                    className="border-t border-[rgba(255,255,255,0.10)] py-3 transition-opacity duration-100"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[15px] text-[color:var(--v-t1)]">{dimension.label}</span>
                      <span className="inline-flex shrink-0 items-center gap-1.5 text-[13px] text-[color:var(--v-t3)]">
                        <i aria-hidden className={`h-1.5 w-1.5 rounded-full ${ASSESSMENT_DOT[dimension.assessment] ?? ASSESSMENT_DOT.not_discussed}`} />
                        {dimension.assessmentLabel}
                      </span>
                    </div>
                    {dimension.rationale ? (
                      <details className="mt-1">
                        <summary className="line-clamp-2 cursor-pointer list-none text-[13px] leading-relaxed text-[color:var(--v-t3)] [&::-webkit-details-marker]:hidden">
                          {dimension.rationale}
                        </summary>
                        <p className="mt-1 text-[13px] leading-relaxed text-[color:var(--v-t2)]">{dimension.rationale}</p>
                      </details>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Section>

          <Section title="支持论据" collapsible hint={`${report.supportedPoints.length} 条`}>
            <StringList items={report.supportedPoints} />
          </Section>
          <Section title="未解决缺口" collapsible hint={`${report.unresolvedGaps.length} 条`}>
            <StringList items={report.unresolvedGaps} />
          </Section>
          <Section title="建议实验" collapsible hint={`${report.recommendedExperiments.length} 条`}>
            <StringList items={report.recommendedExperiments} />
          </Section>
          <Section title="局限性说明" collapsible>
            {report.limitations.trim().length > 0 ? (
              <div className="text-sm leading-relaxed text-[color:var(--v-t2)]">{report.limitations}</div>
            ) : (
              <div className="text-sm text-[color:var(--v-t3)]">{NOT_INCLUDED_TEXT}</div>
            )}
          </Section>
          {report.missingFields.length > 0 ? (
            <div className="text-[15px] text-[color:var(--v-amber-lit)]">
              {`报告缺字段（显示为「${NOT_GENERATED}」）：${report.missingFields.join("、")}`}
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

export function QuestionHistory({
  audit,
  messages,
}: {
  audit: NormalizedAudit;
  messages: readonly { id: string; content: string }[];
}) {
  if (audit.questions.length === 0) {
    return <div className="text-sm text-[color:var(--v-t3)]">暂无问题</div>;
  }
  return (
    <div className="space-y-2">
      {audit.questions.map((question) => {
        const answer = resolveAnswerText(messages, question.answerMessageId);
        return (
          <div
            key={question.id}
            className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] p-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[15px] text-[color:var(--v-t3)]">{question.ordinalText}</span>
              <Chip text={question.dimensionLabel} className="text-[color:var(--v-t2)] border-[rgba(110,125,139,0.50)]" />
              <Chip
                text={question.assessmentLabel}
                className={ASSESSMENT_CLASSES[question.assessment]}
              />
            </div>
            <div className="mt-1.5 text-sm leading-relaxed text-[color:var(--v-t2)]">
              {question.hasText ? question.questionText : "（问题文本未生成）"}
            </div>
            {answer ? (
              <div className="mt-1.5 text-[15px] leading-relaxed text-[color:var(--v-t3)] opacity-90">
                {answer}
              </div>
            ) : question.answerMessageId ? (
              <div className="mt-1.5 text-[15px] text-[color:var(--v-t3)]">已回答（回答正文未加载）</div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

/** pending_continuation：上一问处理失败，提供「重试继续 / 结束审计」而不是空等 */
export function ContinuationNotice({
  busy,
  onRetry,
  onEnd,
}: {
  busy: boolean;
  onRetry: () => void;
  onEnd: () => void;
}) {
  return (
    <Section title="当前问题">
      <div className="text-sm leading-relaxed text-[color:var(--v-amber)]">
        {CONTINUATION_NOTICE_TEXT}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" onClick={onRetry} disabled={busy} className="min-h-[44px] rounded-lg border border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.15)] px-3 text-xs font-medium text-[color:var(--v-amber)] hover:bg-[rgba(224,135,37,0.25)] disabled:cursor-not-allowed disabled:opacity-70">
          重试继续
        </button>
        <button type="button" onClick={onEnd} disabled={busy} className="min-h-[44px] rounded-lg border border-[color:var(--v-line-strong)] px-3 text-xs font-medium text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.04)] disabled:cursor-not-allowed disabled:opacity-70">
          结束审计
        </button>
      </div>
    </Section>
  );
}

export function CurrentQuestionCard({
  audit,
  submitting,
  onSubmit,
  onRetry,
  onEnd,
  canEndNow = false,
  minAnswers = 3,
  onRequestEnd,
}: {
  audit: NormalizedAudit;
  submitting: boolean;
  onSubmit: (value: string) => Promise<void>;
  onRetry: () => void;
  onEnd: () => void;
  /** 已答题数达到生成报告的门槛（默认 3 题）。 */
  canEndNow?: boolean;
  minAnswers?: number;
  /** 达到门槛后点「结束审计并生成报告」时的入口（由页面负责二次确认）。 */
  onRequestEnd?: () => void;
}) {
  const questionRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.14, questionRef);

  const question: NormalizedQuestion | null = pickCurrentQuestion(audit);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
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

  // 语音转写只做“追加”，用户手动改过的内容不会被覆盖
  useEffect(() => {
    if (!transcript) {
      appliedTranscriptRef.current = "";
      return;
    }
    const addition = transcript.startsWith(appliedTranscriptRef.current)
      ? transcript.slice(appliedTranscriptRef.current.length)
      : transcript;
    if (addition) {
      setText((current) => (current + addition).slice(0, MAX_ANSWER_CHARS));
    }
    appliedTranscriptRef.current = transcript;
  }, [transcript]);

  // 换到另一题才清空；同一题「重新生成这一题」会换 question.id，但用户已经写下的
  // 回答必须留着——否则一次误操作就把几百字草稿吞掉。
  const draftSlotRef = useRef<string>("");
  useEffect(() => {
    const slot = question ? `${question.ordinal}` : "";
    setText((current) => (slot && slot === draftSlotRef.current ? current : ""));
    draftSlotRef.current = slot;
    setError(null);
    setWarning(null);
  }, [audit.id, question?.id]);

  const handleSubmit = async () => {
    const validation = validateAnswerInput(text);
    if (!validation.ok) {
      setError(validation.error);
      return;
    }
    setError(null);
    setWarning(validation.warning);
    if (validation.warning) {
      setText(validation.value);
    }
    await onSubmit(validation.value);
  };

  if (!question) {
    if (canRetryContinuation(audit, false)) {
      return <ContinuationNotice busy={submitting} onRetry={onRetry} onEnd={onEnd} />;
    }
    return (
      <Section title="当前问题">
        <div className="text-sm text-[color:var(--v-t3)]">
          {audit.status === "active" ? "本轮问题已回答完，等待审计收尾" : "当前没有待回答的问题"}
        </div>
      </Section>
    );
  }

  return (
    <section ref={questionRef} aria-label="当前问题" className="spot-card min-w-0 max-w-[880px]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">
          {question.ordinalText}
        </span>
        <span className="flex items-center gap-2 text-[13px] text-[var(--v-t4)]">
          写入
          <span className="text-[var(--v-t2)]">{question.dimensionLabel}</span>
          {question.assessmentLabel ? (
            <span className="text-[var(--v-amber)]">· {question.assessmentLabel}</span>
          ) : null}
        </span>
      </div>

      <h2 className="serif mt-6 max-w-[24em] text-[26px] leading-[1.34] text-[var(--v-t1)] sm:text-[34px]">
        {question.hasText ? question.questionText : "（问题文本未生成）"}
      </h2>
      <p className="mt-3 text-[13px] leading-[1.7] text-[var(--v-t4)]">
        写进「{question.dimensionLabel}」这一维。
      </p>

      <div className="mt-8">
        <label
          htmlFor="audit-answer"
          className="mono block text-[13px] tracking-[0.12em] text-[var(--v-t4)]"
        >
          你的回答 · 必填
        </label>
        <textarea
          id="audit-answer"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "audit-answer-error" : "audit-answer-help"}
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={4}
          maxLength={MAX_ANSWER_CHARS}
          disabled={submitting}
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
              event.preventDefault();
              void handleSubmit();
            }
          }}
          placeholder="例如：现有 12 张表里有 3 张还在用字符串拼接 SQL"
          className="mt-3 min-h-[120px] w-full resize-none border-0 border-b border-b-[rgba(255,255,255,0.16)] bg-transparent px-0 py-3 text-[17px] leading-[1.7] text-[var(--v-t1)] placeholder:text-[rgba(246,242,234,0.36)] focus:border-b-[var(--v-amber)] focus:outline-none"
        />

        <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-4">
            <VoiceButton
              size="md"
              isRecording={isRecording}
              status={speechStatus}
              supported={speechSupported}
              disabled={submitting}
              idleLabel="语音输入"
              ariaLabel="语音输入回答"
              stopAriaLabel="停止语音输入"
              onStart={() => {
                void startSpeech();
              }}
              onStop={stopSpeech}
            />
            <span className="truncate mono text-[13px] text-[var(--v-t4)]">
              {speechError ? speechError : `${text.length} / ${MAX_ANSWER_CHARS}`}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={onRetry}
              disabled={submitting}
              className="min-h-[44px] px-2 text-[13px] text-[var(--v-t4)] transition-colors duration-150 hover:text-[var(--v-t2)] disabled:opacity-60"
            >
              重新生成这一题
            </button>
            <button
              type="button"
              onClick={() => {
                void handleSubmit();
              }}
              disabled={submitting}
              className="v-btn v-btn-solid min-w-[148px]"
            >
              {submitting ? "提交中…" : "提交回答"}
              <span aria-hidden="true" className="mono text-[13px] opacity-70">⌘↵</span>
            </button>
          </div>
        </div>

        <p id="audit-answer-help" className="mt-4 text-[13px] leading-[1.7] text-[rgba(246,242,234,0.42)]">
          回答会作为审计证据写进报告，按下 Ctrl / ⌘ + Enter 也可以提交。
        </p>
        {canEndNow && onRequestEnd ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-[4px] border border-[rgba(224,135,37,0.28)] bg-[rgba(224,135,37,0.08)] px-4 py-3">
            <p className="min-w-0 text-[13px] leading-[1.7] text-[color:var(--v-t2)]">
              已答满 {minAnswers} 题，已经够生成报告了。想补充就继续答；不补充可以直接
            </p>
            <button
              type="button"
              onClick={onRequestEnd}
              disabled={submitting}
              className="v-btn v-btn-sm v-btn-paper shrink-0"
            >
              结束审计并生成报告
            </button>
          </div>
        ) : null}
        {warning ? (
          <div className="mt-2 text-[13px] text-[var(--v-amber)]">{warning}</div>
        ) : null}
        {error ? (
          <div id="audit-answer-error" role="alert" className="mt-2 text-[13px] text-[var(--v-danger)]">
            {error}
          </div>
        ) : null}
      </div>
    </section>
  );
}

// --------------------------------------------------------------------------- //
// 审计入口 / 失败 / 收尾恢复卡片（从页面编排里抽出，保持渲染结果不变）
// --------------------------------------------------------------------------- //

/** 无 audit 快照时的入口态：读取失败 / 阶段不满足 / 可开始 / 加载中。 */
export function AuditEntrySection({
  entryState,
  auditId,
  sessionId,
  hasSessionView,
  sessionLoading,
  expectedProductVersion,
  auditLoading,
  starting,
  onReloadAudit,
  onReload,
  onStart,
  onReloadSession,
}: {
  entryState: AuditEntryState;
  auditId: string | null;
  sessionId: string | undefined;
  hasSessionView: boolean;
  sessionLoading: boolean;
  expectedProductVersion: number;
  auditLoading: boolean;
  starting: boolean;
  onReloadAudit: (auditId: string) => void;
  onReload: () => void;
  onStart: () => void;
  onReloadSession: () => void;
}) {
  if (entryState.showLoadError) {
    return (
      <Section title="审计信息">
        <div className="space-y-2">
          <p className="text-sm text-[color:var(--v-danger)]">
            {AUDIT_LOAD_ERROR_TEXT}
            {entryState.loadErrorText ? `：${entryState.loadErrorText}` : ""}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button"
              onClick={() => onReloadAudit(auditId ?? "")}
              disabled={auditLoading}
              className={BTN_SECONDARY}
            >
              {auditLoading ? "重试中…" : "重试"}
            </button>
          </div>
        </div>
      </Section>
    );
  }
  if (entryState.showNotReady) {
    return (
      <Section title="审计信息">
        <div className="flex items-start gap-3">
          <BrainIcon className="mt-0.5 h-8 w-8 shrink-0 text-[color:var(--v-teal-lit)]" />
          <div className="min-w-0 flex-1 space-y-2">
            <p className="text-sm leading-relaxed text-[color:var(--v-t2)]">{entryState.notReadyText}</p>
            <div className="flex flex-wrap items-center gap-2">
              <Link href={`/session/${sessionId ?? ""}`} className={LINK_BTN_LG}>
                回到工作台
              </Link>
              <button type="button" onClick={onReload} className={LINK_BTN_LG}>
                重新读取
              </button>
            </div>
          </div>
        </div>
      </Section>
    );
  }
  if (entryState.showStartPanel) {
    return (
      <Section title="开始审计">
        <div className="flex items-start gap-3">
          <BrainIcon className="mt-0.5 h-8 w-8 shrink-0 text-[color:var(--v-teal-lit)]" />
          <div className="min-w-0 flex-1 space-y-2">
            <p className="text-sm leading-relaxed text-[color:var(--v-t2)]">
              审计会围绕六个维度连续提问（最多 {AUDIT_QUESTION_HARD_LIMIT} 问），
              并在结束后生成带论据与缺口的评估报告。审计基于当前产品状态（v
              {expectedProductVersion}）进行。
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" onClick={onStart} disabled={!entryState.canStart} className={BTN_PRIMARY}>
                {starting ? "启动中…" : "开始审计"}
              </button>
              {sessionLoading ? (
                <span className="text-[15px] text-[color:var(--v-t3)]">正在读取会话…</span>
              ) : null}
            </div>
            {!hasSessionView ? (
              <div className="flex flex-wrap items-center gap-2 text-[15px] text-[color:var(--v-amber-lit)]">
                <span>会话状态尚未加载，暂时无法启动审计。</span>
                <button type="button" onClick={onReloadSession} className="min-h-[44px] rounded-md border border-[rgba(224,135,37,0.34)] px-2 text-[15px] font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(224,135,37,0.1)]">
                  重新加载会话
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </Section>
    );
  }
  return (
    <Section title="审计信息">
      <div className="flex items-center gap-2 text-xs text-[color:var(--v-t3)]">
        <Spinner />
        {AUDIT_LOADING_TEXT}
      </div>
    </Section>
  );
}

/** failed 审计：失败原因 + 重试生成报告 / 返回工作台（DX-R3-01）。 */
export function AuditFailureCard({
  auditFailure,
  sessionId,
  onRetry,
  disabled,
}: {
  auditFailure: AuditFailureRecoveryState;
  sessionId: string | undefined;
  onRetry: () => void;
  disabled: boolean;
}) {
  if (!auditFailure.isFailed) return null;
  return (
    <div className={CARD_ERROR}>
      <p className="font-medium">审计执行失败，报告未生成</p>
      <FailureText text={auditFailure.reasonText} />
      <p className="leading-relaxed text-[color:var(--v-danger)]">{auditFailure.hintText}</p>
      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        <button type="button" onClick={() => void onRetry()} disabled={disabled} className={BTN_DANGER}>
          重试生成报告
        </button>
        <Link href={`/session/${sessionId ?? ""}`} className={LINK_BTN}>
          返回工作台调整方案
        </Link>
      </div>
    </div>
  );
}

/** 开场/回答阶段失败：Run 已 failed，但审计快照仍停在 opening/active（R4 P1-1）。 */
export function AuditStepFailureCard({
  stepFailure,
  sessionId,
  onRetry,
  disabled,
}: {
  stepFailure: AuditStepFailureState;
  sessionId: string | undefined;
  onRetry: () => void;
  disabled: boolean;
}) {
  if (!stepFailure.show) return null;
  return (
    <div role="alert" className={CARD_ERROR}>
      <p className="font-medium">审计步骤执行失败，进度已暂停</p>
      <FailureText text={stepFailure.reasonText} />
      <p className="leading-relaxed text-[color:var(--v-danger)]">{stepFailure.hintText}</p>
      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        <button type="button" onClick={() => void onRetry()} disabled={disabled} className={BTN_DANGER}>
          重试该步骤
        </button>
        <Link href={`/session/${sessionId ?? ""}`} className={LINK_BTN}>
          返回工作台
        </Link>
      </div>
    </div>
  );
}

/** closing：轮询耗尽 / 关联 Run 失败后的提示与重试入口。 */
export function ClosingRecoveryCard({
  visible,
  closingRecovery,
  failureText,
  sessionId,
  onRetry,
  disabled,
}: {
  visible: boolean;
  closingRecovery: ClosingRecoveryState;
  failureText: string | null;
  sessionId: string | undefined;
  onRetry: () => void;
  disabled: boolean;
}) {
  if (!visible) return null;
  return (
    <div className={CARD_AMBER}>
      <p>{closingRecovery.noticeText}</p>
      {closingRecovery.showRecovery && failureText ? (
        <div className="break-words rounded-lg border border-[rgba(140,58,49,0.40)] bg-[rgba(196,87,74,0.1)] px-2.5 py-1.5 leading-relaxed text-[#e0a49c]">
          <FailureText text={failureText} />
        </div>
      ) : null}
      {closingRecovery.showRecovery ? (
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <button type="button" onClick={onRetry} disabled={disabled} className={BTN_AMBER}>
            重试生成报告
          </button>
          <Link href={`/session/${sessionId ?? ""}`} className={LINK_BTN}>
            返回工作台
          </Link>
        </div>
      ) : null}
    </div>
  );
}
