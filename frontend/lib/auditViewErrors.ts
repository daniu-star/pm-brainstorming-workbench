/**
 * 答案校验、错误码文案、控制回执提示与审计页入口状态机。
 *
 * 从 `lib/auditView.ts` 抽出；页面只依据这里的结果渲染，不匹配中文文案。
 */
import { errorMessage } from "./api";
import type { SessionPhase } from "./contracts.generated";
import { MAX_ANSWER_CHARS } from "./auditViewLabels";
import type { NormalizedAudit } from "./auditViewNormalize";
import { canStartAuditPhase } from "./phaseRouter";

// --------------------------------------------------------------------------- //
// 答案校验
// --------------------------------------------------------------------------- //

export interface AnswerValidation {
  ok: boolean;
  /** 实际要提交的内容（超长时已截断） */
  value: string;
  error: string | null;
  /** 截断提示（非空时应展示给用户） */
  warning: string | null;
}

/** 回答校验：1..8000 字；超长按前端截断并明确提示（不静默改写） */
export function validateAnswerInput(text: string): AnswerValidation {
  const raw = text ?? "";
  if (raw.length > MAX_ANSWER_CHARS) {
    const value = raw.slice(0, MAX_ANSWER_CHARS).trim();
    return {
      ok: value.length > 0,
      value,
      error: value.length > 0 ? null : "请输入回答",
      warning: `回答超出 ${MAX_ANSWER_CHARS} 字上限（原 ${raw.length} 字），已截断`,
    };
  }
  const value = raw.trim();
  return {
    ok: value.length > 0,
    value,
    error: value.length > 0 ? null : "请输入回答",
    warning: null,
  };
}

/**
 * 从已加载的消息里找回答正文。
 * 后端只给 question 的 `answer_message_id`，不重复存回答文本；
 * 找不到时返回 null（页面显示「已回答」，不编造）。
 */
export function resolveAnswerText(
  messages: readonly { id: string; content: string }[],
  answerMessageId: string | null,
): string | null {
  if (!answerMessageId) return null;
  const hit = messages.find((message) => message.id === answerMessageId);
  if (!hit) return null;
  const text = hit.content.trim();
  return text.length > 0 ? text : null;
}

// --------------------------------------------------------------------------- //
// 错误码 / 控制回执文案
// --------------------------------------------------------------------------- //

const AUDIT_ERROR_TEXT: Record<string, string> = {
  UNAUTHENTICATED: "请先登录后再操作",
  FORBIDDEN: "没有权限访问该审计",
  NOT_FOUND: "审计不存在或已被删除",
  INVALID_REQUEST: "请求参数不合法，请检查后重试",
  UNKNOWN_ACTION: "后端不支持该操作",
  INPUT_TOO_LONG: `回答过长（最多 ${MAX_ANSWER_CHARS} 字）`,
  IDEMPOTENCY_KEY_MISMATCH: "重复提交的请求标识不一致，请刷新后重试",
  IDEMPOTENCY_KEY_REUSED: "该请求已提交过，请勿重复提交",
  VERSION_CONFLICT: "内容已在别处更新，请刷新后重试",
  SESSION_BUSY: "已有任务正在执行，请稍候再试",
  RATE_LIMITED: "操作过于频繁，请稍后再试",
  AUDIT_CLOSED: "审计已结束，无法继续操作",
  AUDIT_ACTIVE: "已有进行中的审计，请继续当前审计",
  QUESTION_ALREADY_ANSWERED: "该问题已经回答过了",
  QUESTION_NOT_ACTIVE: "该问题不是当前待回答的问题",
  CONTROL_SUPERSEDED: "该请求已被更新的请求取代",
  FEATURE_NOT_READY: "该功能尚未开放",
  AUDIT_NOT_READY: "请先完成澄清或跳过引导，再发起审计",
  INTERNAL: "服务暂时不可用，请稍后重试",
  NETWORK_ERROR: "网络连接失败，请检查网络后重试",
  TIMEOUT: "请求超时，请稍后重试",
};

/**
 * 错误码 → 中文。未知错误码时回退到后端 message，再回退到通用文案，
 * 保证页面上永远不会出现空白或英文裸码（PRD 要求「不得静默」）。
 */
export function auditErrorText(
  code: string | null | undefined,
  fallback?: string | null,
): string {
  if (code && AUDIT_ERROR_TEXT[code]) return AUDIT_ERROR_TEXT[code];
  const trimmed = (fallback ?? "").trim();
  if (trimmed) return trimmed;
  if (code) return `操作失败（${code}）`;
  return "操作失败，请稍后重试";
}

/**
 * ControlReceipt.status 的提示：
 * - scheduled：审计正在收尾 / 有生成任务在跑，意图要等当前生成结束后才执行；
 * - applied：已立即生效；
 * - accepted/failed：直译。
 */
export function controlStatusHint(status: string | null | undefined): string {
  switch (status) {
    case "scheduled":
      return "当前生成结束后处理";
    case "applied":
      return "已立即生效";
    case "accepted":
      return "已受理，稍后处理";
    case "failed":
      return "处理失败";
    default:
      return "请求已提交";
  }
}

/** 控制动作的终态文案：scheduled 时要明确告诉用户「还没结束」 */
export function describeControlOutcome(
  action: "end_audit" | "cancel_audit",
  status: string | null | undefined,
): string {
  const base = action === "end_audit" ? "结束审计请求" : "取消审计请求";
  const suffix = controlStatusHint(status);
  return `${base}${suffix === "请求已提交" ? "已提交" : suffix}`;
}

/**
 * 审计是否仍可被控制（终结后按钮禁用）。
 * created/opening 允许 cancel_audit（domain/state_machine.py AUDIT_TRANSITIONS: created/opening → cancelled），
 * 但结束审计只能从 active 发起，因此「结束」按钮单独用 canEndAudit 收紧（PRD-08）。
 */
export function canControlAudit(audit: NormalizedAudit | null): boolean {
  if (!audit) return false;
  return audit.status === "active" || audit.status === "opening" || audit.status === "created";
}

/**
 * 是否可以「结束审计并生成报告」。
 * 后端 validate_audit_transition 只允许 active → closing；created/opening 点击会得到
 * 「非法审计状态迁移」，所以前端提前隐藏并提示「准备中」（PRD-08）。
 */
export function canEndAudit(audit: NormalizedAudit | null): boolean {
  if (!audit) return false;
  return audit.status === "active";
}

/** 审计快照读取失败的统一文案（读取失败不得渲染成「开始审计」，避免误判为还没建审计） */
export const AUDIT_LOAD_ERROR_TEXT = "审计信息读取失败，请重试";
/** 有 auditId 但快照还没回来时的占位文案 */
export const AUDIT_LOADING_TEXT = "正在读取审计信息…";
/** 会话还处于 clarifying（或其它不允许阶段）时的入口替代文案 */
export const AUDIT_NOT_READY_TEXT = "请先完成澄清或跳过引导，再发起审计";
/**
 * 审计/闭环等「已过澄清」阶段却没有审计快照时的文案（DX-06）：
 * 此时再让用户「先完成澄清」是误导，真实原因是记录不存在或已翻篇。
 */
export const AUDIT_NOT_READY_STALE_TEXT = "该审计记录已不存在，请回工作台重新进入审计";

/**
 * 动作失败后是否需要重新同步会话/审计（DX-07）。
 * 用 error.code 判定，不再匹配中文文案；文案只用于展示。
 */
export function shouldResyncAuditAfterError(code: string | null | undefined): boolean {
  return code === "VERSION_CONFLICT" || code === "AUDIT_VERSION_CONFLICT";
}

export interface AuditEntryStateInput {
  /** 当前页面要展示的 auditId（URL 参数或会话快照里的 current_audit_id） */
  auditId: string | null;
  /** 已有可渲染的审计快照 */
  hasAudit: boolean;
  /** store 里记录的读取失败（404 视为「确实没有审计」） */
  auditError: { message: string; notFound: boolean } | null;
  /** 页面是否正在读取审计快照 */
  auditLoading: boolean;
  sessionLoading: boolean;
  legacyMode: boolean;
  starting: boolean;
  /** v2 会话阶段；缺省（旧调用/旧路由）时不拦截 */
  v2Phase?: SessionPhase | null;
  /**
   * 会话快照是否已加载（UX-D3）。审计入口依赖 sessionView.current_audit_id 等字段，
   * 未加载时不能放行「开始审计」；缺省视为 true，保持旧调用语义。
   */
  sessionLoaded?: boolean;
}

export interface AuditEntryState {
  /** 展示「审计信息读取失败，请重试」+ 重试按钮 */
  showLoadError: boolean;
  /** 展示「正在读取审计信息…」占位 */
  showLoading: boolean;
  /** 展示「开始审计」面板 */
  showStartPanel: boolean;
  /** 展示「请先完成澄清或跳过引导」替代态（不渲染「开始审计」） */
  showNotReady: boolean;
  /** 「开始审计」按钮是否可点：仅在没有 auditId、或已确认 404 时才为真 */
  canStart: boolean;
  /** 失败时附带的细节文案 */
  loadErrorText: string | null;
  /** 阶段不满足时的说明文案 */
  notReadyText: string | null;
}

/**
 * 审计页入口状态机：
 * - 有 auditId 且快照未命中、读取又失败（非 404）→ 错误态，禁止展示「开始审计」；
 * - 有 auditId 且还没读完 → 加载态；
 * - 没有 auditId，或已确认 404 → 才允许展示 / 点击「开始审计」；
 * - 会话仍在 clarifying 等不允许阶段 → 替代态，引导先完成澄清。
 */
export function resolveAuditEntryState(input: AuditEntryStateInput): AuditEntryState {
  const hasAuditId = Boolean(input.auditId);
  const error = input.auditError;
  const notFound = Boolean(error && error.notFound);
  const showLoadError = hasAuditId && !input.hasAudit && Boolean(error) && !notFound;
  const wouldStart = !input.hasAudit && !showLoadError && (!hasAuditId || notFound);
  const phaseBlocked = Boolean(input.v2Phase) && !canStartAuditPhase(input.v2Phase);
  const showNotReady = wouldStart && phaseBlocked;
  const showStartPanel = wouldStart && !phaseBlocked;
  const showLoading = !input.hasAudit && !showLoadError && !wouldStart;
  const canStart =
    showStartPanel &&
    !input.starting &&
    !input.sessionLoading &&
    !input.legacyMode &&
    input.sessionLoaded !== false;
  return {
    showLoadError,
    showLoading,
    showStartPanel,
    showNotReady,
    canStart,
    loadErrorText: showLoadError && error ? errorMessage(error) || AUDIT_LOAD_ERROR_TEXT : null,
    notReadyText: showNotReady
      ? input.v2Phase === "clarifying" || !input.v2Phase
        ? AUDIT_NOT_READY_TEXT
        : AUDIT_NOT_READY_STALE_TEXT
      : null,
  };
}
