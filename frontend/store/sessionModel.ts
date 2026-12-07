/**
 * 会话 Store 的常量、纯函数与类型（从 store/sessionStore.ts 抽出，降低单文件行数）。
 *
 * 这里只放不依赖 React/zustand 运行时状态的东西：视图映射、错误分类、类型守卫、
 * 会话状态类型。Store 本身再导出这些名字，历史导入路径不变。
 */

import type { FeatureTree, Message, Role, SessionPhase as LegacyPhase, SessionSummary } from "@/lib/types";
import type {
  Action,
  AuditSnapshot,
  CanvasProjection,
  CommandReceipt,
  ControlReceipt,
  EvidenceKind,
  ProductState,
  LoopDecisionKind,
  LoopSnapshot,
  MessageStage,
  MessageView,
  RoleCode,
  RunEvent,
  RunReceipt,
  RunSnapshot,
  RunView,
  SessionPhase as V2Phase,
  SessionView,
  StartAuditRecovery,
  StartLoopPayload,
  TargetRole,
} from "@/lib/contracts.generated";
import type { SessionGuard } from "@/lib/stateGuards";

export const MAX_WARNINGS = 5;

export const VALID_PHASES: LegacyPhase[] = ["define", "coach", "brainstorm", "interview"];
export const INTERRUPT_MARK = "[生成中断]";
export const RETRYABLE_ERROR_RE = /网络|服务暂不可用|timeout|timed ?out|failed to fetch|networkerror|connection|连接/i;
export const LOCAL_MESSAGE_PREFIX = "local-";

/** 审计快照读取失败记录：notFound 用于区分「确认 404」与「网络/服务端错误」 */
export interface AuditLoadError {
  message: string;
  notFound: boolean;
}

/**
 * 消息分页游标（PRD:307）。
 * `beforeSeq` 来自服务端 `next_before_seq`，为 null 表示没有更早的消息；
 * `earliestSeq` 是本地已加载消息里的最小 seq，`earliestSeq - 1` 即「还有 N 条」。
 */
export interface MessagePageState {
  hasEarlier: boolean;
  beforeSeq: number | null;
  earliestSeq: number | null;
}

export type CanvasStatus = "generating" | "latest" | "stale" | "error";

export interface CanvasState {
  projection: CanvasProjection | null;
  productVersion: number | null;
  status: CanvasStatus;
  error: string | null;
}

export interface RunState {
  runId: string;
  sessionId: string;
  status: RunView["status"];
  action: Action | null;
  lastEventSeq: number;
  errorCode: string | null;
  errorMessage: string | null;
  /** 任务创建时间（列表恢复的失败任务用它判断「最近一条」） */
  createdAt?: string;
}

export function emptyCanvas(): CanvasState {
  return { projection: null, productVersion: null, status: "latest", error: null };
}

export interface FailedSend {
  content: string;
  targetRole: Role | "all";
  /**
   * 首次发送时的幂等 request_id：ChatPanel 点「重试」必须复用同一个值，
   * 否则响应丢失后重试会让后端再执行一次命令（FE-03）。
   */
  requestId?: string;
}

export interface LegacySessionPayload {
  id: string;
  phase: string;
  messages: Message[];
  canvas_tree: FeatureTree | null;
  interview_dimensions_covered?: string[];
}

export interface SendCommandOptions {
  expectedSessionVersion?: number | null;
  expectedProductVersion?: number | null;
  /** 幂等 request_id（重试时复用首次的值） */
  requestId?: string;
  /** 本次命令对应的本地乐观消息 id：成功后绑定 Run，失败时精确回滚 */
  localId?: string;
}

/** 闭环快照读取失败记录：notFound 用于区分「确认 404」与「网络/服务端错误」 */
export interface LoopLoadError {
  message: string;
  notFound: boolean;
}

/** `startLoop` 的入参（页面表单 → store，store 负责补 expected_product_version） */
/** `addEvidence` 的入参：至少要有摘录正文（服务端会做长度/归属校验） */
export interface AddEvidenceInput {
  excerpt: string;
  title?: string;
  source_uri?: string | null;
  source_date?: string | null;
  kind?: EvidenceKind;
}

export interface StartLoopInput {
  scope?: "mvp" | "optimize";
  maxRounds?: number;
  targetScore?: number;
  focus?: string;
}

/** `decideLoop` 的入参；expectedLoopVersion 必须来自当前快照，防并发覆盖 */
export interface DecideLoopInput {
  loopId: string;
  expectedLoopVersion: number;
  decision: LoopDecisionKind;
  note?: string;
}

export interface SessionState {
  // ---- 旧字段（组件契约，勿改） ----
  sessionId: string | null;
  phase: LegacyPhase;
  messages: Message[];
  canvasTree: FeatureTree | null;
  isStreaming: boolean;
  streamingRole: string | null;
  streamingContent: string;
  error: string | null;
  historySessions: SessionSummary[];
  historyLoading: boolean;
  historyError: string | null;
  isHistoryOpen: boolean;
  interviewMode: "voice" | "text";
  isPlayingAudio: boolean;
  targetRole: Role | "all";
  coveredDimensions: string[];
  lastFailedSend: FailedSend | null;
  coachTriggeredFor: string | null;
  isGeneratingCanvas: boolean;

  // ---- v2 状态 ----
  currentSessionId: string | null;
  /** 每次 loadSession / reset +1，用来丢弃过期异步结果 */
  generation: number;
  sessionLoading: boolean;
  sessionView: SessionView | null;
  /** v2 阶段原值：旧 phase 会把 auditing 与 audit_completed 混成 interview */
  v2Phase: V2Phase | null;
  /** true = v2 端点不可用，已回退旧路由 */
  legacyMode: boolean;
  messagesBySession: Record<string, MessageView[]>;
  /** 首屏消息分页游标：长会话刷新后仍可「加载更早」 */
  messagePages: Record<string, MessagePageState>;
  earlierLoading: Record<string, boolean>;
  runs: Record<string, RunState>;
  runSnapshots: Record<string, RunSnapshot>;
  audits: Record<string, AuditSnapshot>;
  productStates: Record<string, ProductState>;
  productState: ProductState | null;
  productVersion: number;
  canvas: CanvasState | null;
  canvasLoading: boolean;
  canvases: Record<string, CanvasState>;
  errors: Record<string, string | null>;
  /** 审计快照读取失败（按 auditId 记录；404 与其它错误分开，避免把读取失败渲染成「开始审计」） */
  auditErrors: Record<string, AuditLoadError | null>;
  stateWarnings: string[];
  lastEventSeq: Record<string, number>;
  subscribingRunId: string | null;
  activeRunId: string | null;
  lastFailedRunId: string | null;
  streamingMessageId: string | null;
  /** 闭环快照缓存（按 loop_id 键，切回旧闭环可复用） */
  loops: Record<string, LoopSnapshot>;
  /** 当前正在看的闭环；来自 sessionView.current_loop_id 或 start_loop 回执 */
  loopId: string | null;
  loopLoading: boolean;
  loopErrors: Record<string, LoopLoadError | null>;

  // ---- 旧 action ----
  loadSession: (id: string) => Promise<void>;
  sendMessage: (
    content: string,
    targetRole: Role | "all",
    options?: { requestId?: string }
  ) => void;
  sendToCoach: (content: string) => void;
  skipCoach: () => void;
  startInterview: () => void;
  /** 提交审计回答；返回 false 表示未提交（调用方应保留输入） */
  answerInterview: (answer: string) => Promise<boolean>;
  generateCanvas: () => Promise<void>;
  setPhase: (phase: LegacyPhase) => void;
  clearError: () => void;
  clearLastFailedSend: () => void;
  abortStream: () => void;
  fetchHistory: () => Promise<void>;
  toggleHistory: () => void;
  setInterviewMode: (mode: "voice" | "text") => void;
  setPlayingAudio: (playing: boolean) => void;
  setTargetRole: (role: Role | "all") => void;
  setCoachTriggered: (sessionId: string | null) => void;

  // ---- v2 action ----
  reloadSession: () => Promise<void>;
  sendCommand: (
    action: Action,
    payload?: Record<string, unknown>,
    options?: SendCommandOptions
  ) => Promise<CommandReceipt>;
  /** 按 before_seq 加载上一页消息；无更早消息或正在加载时直接返回 */
  loadEarlierMessages: () => Promise<void>;
  subscribeRun: (runId: string) => void;
  unsubscribe: () => void;
  /**
   * 恢复当前会话运行中 Run 的事件订阅（UX-D1）。
   * 工作台卸载会 abortStream + unsubscribe，客户端路由跳转到审计页时
   * 不会重新挂载工作台，需要由目标页显式调用本方法续订。
   */
  resumeRunSubscription: () => void;
  cancelRun: (runId?: string) => Promise<boolean>;
  retryFailedRun: (runId?: string) => Promise<boolean>;
  /** 录入一条证据（add_evidence）；成功返回 true，失败时错误写入 `error` */
  addEvidence: (input: AddEvidenceInput) => Promise<boolean>;
  /**
   * 重取画布投影。返回 true 表示确实应用了新投影；失败/丢弃旧版本返回 false，
   * 便于调用方只在成功时提示「已刷新」（PROD-06）。
   */
  refreshCanvas: (productVersion?: number) => Promise<boolean>;
  /** 拉取审计快照并写入 `audits`；返回 false 表示读取失败（错误同时记入 `auditErrors`） */
  hydrateAuditById: (auditId: string) => Promise<boolean>;
  /** 写入一份已归一化的闭环快照（例如 run snapshot 里自带的 loop） */
  hydrateLoop: (snapshot: LoopSnapshot) => void;
  /** 拉取闭环快照并写入 `loops`；返回 false 表示读取失败（错误记入 `loopErrors`） */
  hydrateLoopById: (loopId: string) => Promise<boolean>;
  /** 启动闭环（start_loop）；expected_product_version 取当前产品版本 */
  startLoop: (input?: StartLoopInput) => Promise<CommandReceipt>;
  /** 提交闭环决策（loop_decision）；返回的 RunReceipt 会被正常订阅 */
  decideLoop: (input: DecideLoopInput) => Promise<CommandReceipt>;
  clearStateWarnings: () => void;
  reset: () => void;
}

// --------------------------------------------------------------------------- //
// 回执类型守卫
// --------------------------------------------------------------------------- //


export function isRetryableError(message: string): boolean {
  return RETRYABLE_ERROR_RE.test(message);
}

export function normalizePhase(raw: string): LegacyPhase {
  return (VALID_PHASES as string[]).includes(raw) ? (raw as LegacyPhase) : "brainstorm";
}

/** v2 phase → 旧 UI phase（旧组件只认 define/coach/brainstorm/interview）。 */
export function mapV2Phase(phase: V2Phase): LegacyPhase {
  switch (phase) {
    case "clarifying":
      return "coach";
    case "brainstorming":
      return "brainstorm";
    case "auditing":
    case "audit_completed":
      return "interview";
    default:
      return "brainstorm";
  }
}

export function phaseToStage(phase: LegacyPhase): MessageStage {
  if (phase === "coach" || phase === "define") return "clarify";
  if (phase === "interview") return "audit";
  return "brainstorm";
}

export const ROLE_CODE_LABELS: Record<RoleCode, string> = {
  coach: "产品教练",
  cto: "服务端开发",
  designer: "前端设计师",
  ops: "产品经理",
  art: "美术组",
  client_dev: "客户端开发",
  algo: "算法组",
  qa: "测试组",
  target_user: "用户",
  moderator: "主持",
  interviewer: "AI 面试官",
};

export function mapTargetRole(target: Role | "all"): TargetRole {
  switch (target) {
    case "all":
      return "all";
    case "cto":
      return "cto";
    case "designer":
      return "designer";
    case "ops":
      return "ops";
    case "art":
      return "art";
    case "client_dev":
      return "client_dev";
    case "algo":
      return "algo";
    case "qa":
      return "qa";
    case "user":
      return "target_user";
    default:
      return "auto";
  }
}

export function toLegacyMessage(view: MessageView): Message {
  return {
    role: view.sender_kind === "human" ? "user" : "assistant",
    content: view.content,
    role_name: view.role_code ? ROLE_CODE_LABELS[view.role_code] : undefined,
    timestamp: view.created_at,
  };
}

export function isRunReceipt(receipt: CommandReceipt): receipt is RunReceipt {
  return typeof (receipt as RunReceipt).run_id === "string";
}

export function isControlReceipt(receipt: CommandReceipt): receipt is ControlReceipt {
  return typeof (receipt as ControlReceipt).control_id === "string";
}

export function isStartAuditRecovery(receipt: CommandReceipt): receipt is StartAuditRecovery {
  return (
    !("run_id" in receipt) &&
    !("control_id" in receipt) &&
    typeof (receipt as StartAuditRecovery).audit_id === "string"
  );
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    if (typeof setTimeout === "function") setTimeout(resolve, ms);
    else resolve();
  });
}

// --------------------------------------------------------------------------- //
// Store
// --------------------------------------------------------------------------- //

