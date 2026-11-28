"use client";

/**
 * 审计页的视图区：问答区 / 报告区 / 评分卡等。
 *
 * 从 `app/session/[id]/audit/page.tsx` 抽出；页面只保留编排（状态、副作用、命令），
 * 这里只接收数据与回调，渲染结果与拆分前逐字一致。
 */
import { useEffect, useState } from "react";
import Link from "next/link";
import { useSessionStore } from "@/store/sessionStore";
import { EvidenceForm } from "@/components/evidence/EvidenceForm";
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
  assessmentLabel,
  auditStatusLabel,
  canRetryContinuation,
  dimensionLabel,
  endReasonLabel,
  pickCurrentQuestion,
  resolveAnswerText,
  validateAnswerInput,
} from "@/lib/auditView";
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

export function ReportView({
  audit,
  onRestart,
  restarting = false,
}: {
  audit: NormalizedAudit;
  onRestart?: () => void;
  restarting?: boolean;
}) {
  const report = audit.report;
  const cancelled = audit.status === "cancelled";
  const addEvidence = useSessionStore((state) => state.addEvidence);
  const hydrateAuditById = useSessionStore((state) => state.hydrateAuditById);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [evidenceBusy, setEvidenceBusy] = useState(false);

  return (
    <div className="space-y-3">
      {cancelled ? (
        <div className="rounded-xl border border-zinc-600/50 bg-zinc-700/20 p-3 text-sm text-zinc-300">
          已取消，未生成结论
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
          <Chip
            text={`审计${auditStatusLabel(audit.status)}`}
            className={AUDIT_STATUS_CLASSES[audit.status]}
          />
          {report ? (
            <>
              <span>{`结束原因：${report.endReasonLabel}`}</span>
              <span>·</span>
              <span>{`问题数：${report.questionCount} / ${AUDIT_QUESTION_HARD_LIMIT}`}</span>
              <span>·</span>
              <span>{report.generatedBy === "fallback" ? "规则兜底生成" : "模型生成"}</span>
              {report.humanRevised ? <Chip text="人工修订" className="text-sky-300 border-sky-500/40" /> : null}
            </>
          ) : null}
        </div>
      )}

      {onRestart ? (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onRestart}
            disabled={restarting}
            className="min-h-[36px] rounded-lg border border-brand-500/40 bg-brand-600/20 px-3 text-xs font-medium text-brand-300 transition-colors hover:bg-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {restarting ? "启动中…" : "重新审计"}
          </button>
          <span className="text-[11px] text-zinc-500">基于当前产品版本重新发起一轮审计</span>
        </div>
      ) : null}

      {!report ? (
        <Section title="审计报告">
          <div className="text-sm text-zinc-500">报告{NOT_GENERATED}</div>
        </Section>
      ) : (
        <>
          <Section title="报告摘要">
            {report.summary.trim().length > 0 ? (
              <div className="text-sm leading-relaxed text-zinc-300">{report.summary}</div>
            ) : (
              <div className="text-sm text-zinc-500">{NOT_GENERATED}</div>
            )}
          </Section>
          {report.unverifiedNumbers.length > 0 ? (
            <div
              className="flex flex-wrap items-center gap-2 rounded-lg border border-orange-500/40 bg-orange-500/10 px-2.5 py-1.5 text-[11px] text-orange-300"
              title={
                report.verificationSuggestion ??
                "报告里的这些数字在来源消息/证据中找不到，请补充出处与统计日期"
              }
            >
              <span className="font-medium">数字未验证</span>
              <span>{report.unverifiedNumbers.join("、")}</span>
              <button
                type="button"
                className="ml-1 rounded border border-orange-500/50 px-2 py-0.5 text-[11px] text-orange-200 underline-offset-2 hover:underline"
                onClick={() => setEvidenceOpen((open) => !open)}
              >
                {evidenceOpen ? "收起" : "补充来源"}
              </button>
            </div>
          ) : null}
          {evidenceOpen ? (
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
                toast.success(
                  refreshed && audit.report && audit.report.unverifiedNumbers.length === 0
                    ? "证据已保存，报告里的数字现在都有来源了"
                    : "证据已保存，报告标注已按最新证据重算"
                );
                setEvidenceOpen(false);
              }}
            />
          ) : null}
          <Section title="维度评估">
            {report.dimensionStates.length === 0 ? (
              <div className="text-sm text-zinc-500">{NOT_GENERATED}</div>
            ) : (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {report.dimensionStates.map((dimension) => (
                  <div
                    key={dimension.key}
                    className="rounded-lg border border-zinc-700/40 bg-dark-900/40 p-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-zinc-300">{dimension.label}</span>
                      <Chip
                        text={dimension.assessmentLabel}
                        className={ASSESSMENT_CLASSES[dimension.assessment]}
                      />
                    </div>
                    {dimension.rationale ? (
                      <div className="mt-1 text-[11px] leading-relaxed text-zinc-500">
                        {dimension.rationale}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Section>

          <Section title="支持论据">
            <StringList items={report.supportedPoints} />
          </Section>
          <Section title="未解决缺口">
            <StringList items={report.unresolvedGaps} />
          </Section>
          <Section title="建议实验">
            <StringList items={report.recommendedExperiments} />
          </Section>
          <Section title="局限性说明">
            {report.limitations.trim().length > 0 ? (
              <div className="text-sm leading-relaxed text-zinc-300">{report.limitations}</div>
            ) : (
              <div className="text-sm text-zinc-500">{NOT_GENERATED}</div>
            )}
          </Section>
          {report.missingFields.length > 0 ? (
            <div className="text-[11px] text-amber-300/80">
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
    return <div className="text-sm text-zinc-500">暂无问题</div>;
  }
  return (
    <div className="space-y-2">
      {audit.questions.map((question) => {
        const answer = resolveAnswerText(messages, question.answerMessageId);
        return (
          <div
            key={question.id}
            className="rounded-lg border border-zinc-700/40 bg-dark-900/40 p-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-zinc-500">{question.ordinalText}</span>
              <Chip text={question.dimensionLabel} className="text-zinc-300 border-zinc-600/50" />
              <Chip
                text={question.assessmentLabel}
                className={ASSESSMENT_CLASSES[question.assessment]}
              />
            </div>
            <div className="mt-1.5 text-sm leading-relaxed text-zinc-200">
              {question.hasText ? question.questionText : "（问题文本未生成）"}
            </div>
            {answer ? (
              <div className="mt-1.5 border-l-2 border-brand-500/40 pl-2 text-[12px] leading-relaxed text-zinc-400">
                {answer}
              </div>
            ) : question.answerMessageId ? (
              <div className="mt-1.5 text-[11px] text-zinc-500">已回答（回答正文未加载）</div>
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
      <div className="text-sm leading-relaxed text-amber-300">
        {CONTINUATION_NOTICE_TEXT}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onRetry}
          disabled={busy}
          className="min-h-[40px] rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-50"
        >
          重试继续
        </button>
        <button
          type="button"
          onClick={onEnd}
          disabled={busy}
          className="min-h-[40px] rounded-lg border border-zinc-600/60 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-700/30 disabled:cursor-not-allowed disabled:opacity-50"
        >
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
}: {
  audit: NormalizedAudit;
  submitting: boolean;
  onSubmit: (value: string) => Promise<void>;
  onRetry: () => void;
  onEnd: () => void;
}) {
  const question: NormalizedQuestion | null = pickCurrentQuestion(audit);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  useEffect(() => {
    setText("");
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
        <div className="text-sm text-zinc-500">
          {audit.status === "active" ? "本轮问题已回答完，等待审计收尾" : "当前没有待回答的问题"}
        </div>
      </Section>
    );
  }

  return (
    <Section title="当前问题">
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-medium text-brand-300">{question.ordinalText}</span>
        <Chip text={question.dimensionLabel} className="text-zinc-300 border-zinc-600/50" />
        <Chip
          text={question.assessmentLabel}
          className={ASSESSMENT_CLASSES[question.assessment]}
        />
      </div>
      <div className="text-sm leading-relaxed text-zinc-100">
        {question.hasText ? question.questionText : "（问题文本未生成）"}
      </div>

      <div className="mt-3">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={4}
          maxLength={MAX_ANSWER_CHARS}
          disabled={submitting}
          placeholder="用你自己的话回答这个问题（1–8000 字）"
          className="w-full resize-y rounded-lg border border-zinc-700/60 bg-dark-900/60 px-3 py-2 text-sm leading-relaxed text-zinc-100 placeholder:text-zinc-600 focus:border-brand-500/60 focus:outline-none disabled:opacity-60"
        />
        <div className="mt-1 flex items-center justify-between gap-2">
          <span className="text-[11px] text-zinc-500">
            {`${text.length} / ${MAX_ANSWER_CHARS}`}
          </span>
          <button
            onClick={() => {
              void handleSubmit();
            }}
            disabled={submitting}
            className="min-h-[40px] rounded-lg border border-brand-500/40 bg-brand-600/20 px-4 text-xs font-medium text-brand-300 transition-colors hover:bg-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? "提交中…" : "提交回答"}
          </button>
        </div>
        {warning ? (
          <div className="mt-1.5 text-[11px] text-amber-300">{warning}</div>
        ) : null}
        {error ? (
          <div className="mt-1.5 rounded-lg border border-red-800/40 bg-red-900/20 px-2.5 py-1.5 text-[11px] text-red-400">
            {error}
          </div>
        ) : null}
      </div>
    </Section>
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
          <p className="text-sm text-red-400">
            {AUDIT_LOAD_ERROR_TEXT}
            {entryState.loadErrorText ? `：${entryState.loadErrorText}` : ""}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button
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
          <BrainIcon className="mt-0.5 h-8 w-8 shrink-0 text-brand-300/70" />
          <div className="min-w-0 flex-1 space-y-2">
            <p className="text-sm leading-relaxed text-zinc-300">{entryState.notReadyText}</p>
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
          <BrainIcon className="mt-0.5 h-8 w-8 shrink-0 text-brand-300/70" />
          <div className="min-w-0 flex-1 space-y-2">
            <p className="text-sm leading-relaxed text-zinc-300">
              审计会围绕六个维度连续提问（最多 {AUDIT_QUESTION_HARD_LIMIT} 问），
              并在结束后生成带论据与缺口的评估报告。审计基于当前产品状态（v
              {expectedProductVersion}）进行。
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={onStart} disabled={!entryState.canStart} className={BTN_PRIMARY}>
                {starting ? "启动中…" : "开始审计"}
              </button>
              {sessionLoading ? (
                <span className="text-[11px] text-zinc-500">正在读取会话…</span>
              ) : null}
            </div>
            {!hasSessionView ? (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-amber-300/80">
                <span>会话状态尚未加载，暂时无法启动审计。</span>
                <button
                  type="button"
                  onClick={onReloadSession}
                  className="min-h-[32px] rounded-md border border-amber-500/40 px-2 text-[11px] font-medium text-amber-200 hover:bg-amber-500/10"
                >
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
      <div className="flex items-center gap-2 text-xs text-zinc-400">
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
      <p className="leading-relaxed">{`失败原因：${auditFailure.reasonText}`}</p>
      <p className="leading-relaxed text-red-300/80">{auditFailure.hintText}</p>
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
      <p className="leading-relaxed">{`失败原因：${stepFailure.reasonText}`}</p>
      <p className="leading-relaxed text-red-300/80">{stepFailure.hintText}</p>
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
        <p className="break-words rounded-lg border border-red-700/40 bg-red-900/20 px-2.5 py-1.5 leading-relaxed text-red-300">
          {`失败原因：${failureText}`}
        </p>
      ) : null}
      {closingRecovery.showRecovery ? (
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <button onClick={onRetry} disabled={disabled} className={BTN_AMBER}>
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
