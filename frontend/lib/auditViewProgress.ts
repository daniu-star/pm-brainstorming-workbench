/**
 * 审计进度与交互规则：当前问题、已回答数、页头进度、closing 退避轮询与恢复入口。
 *
 * 从 `lib/auditView.ts` 抽出；全部是不依赖 React / fetch 的纯函数。
 */
import { AUDIT_DIMENSIONS } from "./contracts.generated";
import type { AuditStatus } from "./contracts.generated";
import { AUDIT_QUESTION_HARD_LIMIT } from "./auditViewLabels";
import type {
  NormalizedAudit,
  NormalizedDimensionState,
  NormalizedQuestion,
} from "./auditViewNormalize";

// --------------------------------------------------------------------------- //
// 进度与交互规则
// --------------------------------------------------------------------------- //

/**
 * 当前应当作答的问题：
 * 1) 后端给的 active_question_id；
 * 2) 否则按序取第一个还没有回答的问题；
 * 3) 都已回答 → null（页面显示「本轮问题已回答完」）。
 */
export function pickCurrentQuestion(audit: NormalizedAudit | null): NormalizedQuestion | null {
  if (!audit) return null;
  if (audit.activeQuestionId) {
    const active = audit.questions.find((item) => item.id === audit.activeQuestionId);
    if (active) return active;
  }
  return audit.questions.find((item) => item.answerMessageId === null) ?? null;
}

/**
 * 已回答数量（用于 `已回答 3 / 18`）。
 *
 * 逐题回执（answer_message_id）在报告生成后可能已从快照里清掉，
 * 这时用报告里的逐维回答计数兜底，避免右栏写「0 问已回答」而左侧列出 4 道已答。
 */
export function answeredCount(audit: NormalizedAudit | null): number {
  if (!audit) return 0;
  const fromQuestions = audit.questions.filter((item) => item.answerMessageId !== null).length;
  if (fromQuestions > 0) return fromQuestions;
  const report = audit.report;
  if (report) {
    const fromDimensions = report.dimensionStates.reduce(
      (total, state) => total + state.answeredCount,
      0
    );
    if (fromDimensions > 0) return Math.min(fromDimensions, report.questionCount || fromDimensions);
    if (report.questionCount > 0) return report.questionCount;
  }
  return 0;
}

/**
 * 页头进度文案（PROD-07）。
 *
 * 18 只是硬上限：六维都有结论（或达到 12 问目标）就会提前收尾
 * （backend/domain/constants.py AUDIT_QUESTION_TARGET / AUDIT_QUESTION_HARD_LIMIT，
 * backend/workflows/audit.py should_close）。只写「N / 18」会让用户以为必须走满 18 问。
 */
export function auditProgressLabel(
  answered: number,
  dimensionStates: readonly NormalizedDimensionState[] | null | undefined
): string {
  const answeredSafe = Number.isFinite(answered) && answered > 0 ? Math.floor(answered) : 0;
  const covered = (dimensionStates ?? []).filter(
    (state) => state.assessment === "supported" || state.assessment === "gap" || state.assessment === "not_applicable"
  ).length;
  return `已回答 ${answeredSafe} 问 · 六维覆盖 ${covered}/${AUDIT_DIMENSIONS.length} · 上限 ${AUDIT_QUESTION_HARD_LIMIT} 问（维度都有结论即收尾）`;
}

/** 只有 active 且有当前问题时才允许提交回答 */
export function canSubmitAnswer(audit: NormalizedAudit | null): boolean {
  if (!audit) return false;
  if (audit.status !== "active") return false;
  return pickCurrentQuestion(audit) !== null;
}

/** 审计是否已终结（可在页面上展示报告而不是回答框） */
export function isAuditFinished(audit: NormalizedAudit | null): boolean {
  if (!audit) return false;
  return audit.status === "completed" || audit.status === "cancelled" || audit.status === "failed";
}

/** pending_continuation 时审计页的提示文案（上一问处理失败） */
export const CONTINUATION_NOTICE_TEXT = "上一问处理失败，可重试继续或结束审计";

/** 审计进入 closing 且没有可等待的 Run 时的提示文案 */
export const CLOSING_NOTICE_TEXT = "正在生成报告，可稍候或点刷新";

/**
 * 上一问处理失败（pending_continuation）且当前没有可回答的问题：
 * 页面应显示「重试继续 / 结束审计」，而不是空等。
 */
export function canRetryContinuation(
  audit: NormalizedAudit | null,
  hasCurrentQuestion: boolean
): boolean {
  if (!audit || hasCurrentQuestion) return false;
  return audit.status === "active" && audit.pendingContinuation;
}

/**
 * 审计收尾（closing）时的退避轮询间隔：1s/2s/4s/8s/16s/29s，累计 60s 封顶。
 * 没有 related_run_id 可订阅时，页面按这些间隔拉取审计快照。
 */
export const CLOSING_POLL_DELAYS_MS: readonly number[] = [1000, 2000, 4000, 8000, 16000, 29000];

/** closing 轮询耗尽（60s 封顶）后的提示：报告仍未生成出来 */
export const CLOSING_TIMEOUT_TEXT = "报告生成超时，可重试";
/** closing 关联 Run 失败后的提示 */
export const CLOSING_FAILED_TEXT = "报告生成失败，可重试";

export interface ClosingRecoveryInput {
  status: AuditStatus | null | undefined;
  /** 退避轮询是否已耗尽 */
  pollExhausted: boolean;
  /** 是否有失败、可重试的 Run */
  hasFailedRun: boolean;
}

export interface ClosingRecoveryState {
  /** 是否展示「重试生成报告 / 返回工作台」恢复入口 */
  showRecovery: boolean;
  noticeText: string;
}

/**
 * closing 分支的提示与恢复入口：
 * 轮询耗尽或关联 Run 失败后不能静默停在加载条上，必须给出可点的重试入口。
 */
export function resolveClosingRecoveryState(
  input: ClosingRecoveryInput,
): ClosingRecoveryState {
  const showRecovery =
    input.status === "closing" && (input.pollExhausted || input.hasFailedRun);
  return {
    showRecovery,
    noticeText: showRecovery
      ? input.hasFailedRun
        ? CLOSING_FAILED_TEXT
        : CLOSING_TIMEOUT_TEXT
      : CLOSING_NOTICE_TEXT,
  };
}

/** 点「重试生成报告」的目标：有 failed run 就重试该 run，否则重新拉取快照 */
export function resolveClosingRetryTarget(
  lastFailedRunId: string | null | undefined,
): "retry_failed_run" | "refresh_snapshot" {
  return lastFailedRunId ? "retry_failed_run" : "refresh_snapshot";
}

