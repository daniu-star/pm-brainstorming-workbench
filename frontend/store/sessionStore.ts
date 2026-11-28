/**
 * 会话 Store（M1：会话隔离 + 事件去重 + 确定性画布）
 *
 * 兼容策略：旧组件（ChatPanel / InputBox / RoleSelector / InterviewView / Header /
 * HistoryDrawer / CanvasToolbar / NavButtons）按旧的扁平字段消费（`messages` / `phase` /
 * `canvasTree` / `isStreaming` ...），这些字段全部保留。v2 数据放在以 id 为键的缓存里：
 * - `currentSessionId` + `generation`：异步写回守卫（切换会话 / 登出 +1）；
 * - `messagesBySession[sessionId]`：v2 MessageView，按 `message_id` 去重；
 * - `runs[runId]` / `lastEventSeq[runId]`：事件按 `run_id + event_seq` 去重；
 * - `productState` / `productVersion`：版本单调，旧版本丢弃并记 warning；
 * - `canvas`：只由 `product_state.updated` 触发 GET /canvas，带 latest/stale/generating 状态。
 *
 * 降级：v2 端点不存在时（404/501/网络错误）自动回退旧 `/api/session/{id}`，
 * 并置 `legacyMode=true`，此时旧的 incremental 画布轮询路径才会启用。
 */

import { create } from "zustand";
import type { FeatureTree, Message, Role, SessionPhase as LegacyPhase, SessionSummary } from "@/lib/types";
import { createSSEConnection, openRunEvents, type SSEEvent } from "@/lib/sse";
import { messageActionForPhase } from "@/lib/phaseRouter";
import {
  api,
  cancelRun as apiCancelRun,
  errorMessage,
  getAudit,
  getCanvas,
  getLoop,
  ApiError,
  getMessage as apiGetMessage,
  getProductState,
  getRun,
  getRunSnapshot,
  getSession,
  isApiError,
  isEndpointUnavailable,
  listMessages,
  isTransientFailure,
  listSessionRuns,
  newRequestId,
  retryFailed as apiRetryFailed,
  runEventsUrl,
  sendCommand as apiSendCommand,
} from "@/lib/api";
import type {
  Action,
  AuditSnapshot,
  CanvasProjection,
  CommandReceipt,
  ControlReceipt,
  EvidenceKind,
  LoopDecisionKind,
  LoopDecisionPayload,
  LoopSnapshot,
  MessageStage,
  MessageView,
  ProductState,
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
import { isTerminalRunStatus } from "@/lib/contracts.generated";
import {
  mergeLoopUpdate,
  normalizeDecisionNote,
  normalizeLoopSnapshot,
  validateStartForm,
} from "@/lib/loopView";
import {
  acceptLoopVersion,
  acceptProductVersion,
  isGuardCurrent,
  mergeMessagesById,
  shouldRefetchCanvas,
  type SessionGuard,
} from "@/lib/stateGuards";
import { toast } from "@/components/Toast";
import { createRunStream } from "./runStream";
import { createSessionHydration } from "./sessionHydration";
import { createSessionMessages } from "./sessionMessages";

// --------------------------------------------------------------------------- //
// 常量 / 类型
// --------------------------------------------------------------------------- //


// ---- 常量/纯函数/类型集中到 store/sessionModel.ts（再导出保持历史导入路径） ---- //
import {
  INTERRUPT_MARK,
  LOCAL_MESSAGE_PREFIX,
  MAX_WARNINGS,
  RETRYABLE_ERROR_RE,
  VALID_PHASES,
  emptyCanvas,
  isControlReceipt,
  isRetryableError,
  isRunReceipt,
  isStartAuditRecovery,
  mapTargetRole,
  mapV2Phase,
  normalizePhase,
  phaseToStage,
  sleep,
  toLegacyMessage,
} from "./sessionModel";
import type {
  AddEvidenceInput,
  AuditLoadError,
  CanvasState,
  CanvasStatus,
  DecideLoopInput,
  FailedSend,
  LegacySessionPayload,
  LoopLoadError,
  MessagePageState,
  RunState,
  SendCommandOptions,
  SessionState,
  StartLoopInput,
} from "./sessionModel";

export type {
  AddEvidenceInput,
  AuditLoadError,
  CanvasState,
  CanvasStatus,
  DecideLoopInput,
  FailedSend,
  LoopLoadError,
  MessagePageState,
  RunState,
  SendCommandOptions,
  SessionState,
  StartLoopInput,
} from "./sessionModel";
export {
  INTERRUPT_MARK,
  LOCAL_MESSAGE_PREFIX,
  MAX_WARNINGS,
  RETRYABLE_ERROR_RE,
  VALID_PHASES,
  emptyCanvas,
  isControlReceipt,
  isRetryableError,
  isRunReceipt,
  isStartAuditRecovery,
  mapTargetRole,
  mapV2Phase,
  normalizePhase,
  phaseToStage,
  sleep,
  toLegacyMessage,
} from "./sessionModel";

export const useSessionStore = create<SessionState>((set, get) => {
  let abortController: AbortController | null = null;
  let canvasUpdatePending = false;
  let lastSent: FailedSend | null = null;
  let roleBuffers: Record<string, string> = {};
  let runStreamCancel: (() => void) | null = null;

  // ---- 轮询兜底（第 42 批） ---------------------------------------------- //
  /**
   * SSE 连续重连失败时，改用轮询把任务进度与结果同步回来。
   *
   * 线上实测：Vercel → HF Space 链路偶发 21 秒断开（约 5% 请求），事件流会以
   * `eof` 收尾。旧实现重连 2 次后直接提示「事件流已断开，请刷新页面继续」，
   * 用户以为任务失败了，实际上后端还在跑。轮询 2.5 秒一次只读 GET 很便宜，
   * 终态再走 finalizeRun，和 SSE 共用同一条收口逻辑。
   */
  const RUN_POLL_INTERVAL_MS = 2_500;
  const RUN_POLL_MAX_TICKS = 240; // 2.5s × 240 = 10 分钟

  let runPollTimer: ReturnType<typeof setTimeout> | null = null;
  let runPollRunId: string | null = null;
  let runPollTicks = 0;

  function stopRunPolling(): void {
    if (runPollTimer) {
      clearTimeout(runPollTimer);
      runPollTimer = null;
    }
    runPollRunId = null;
    runPollTicks = 0;
  }

  function startRunPolling(runId: string, captured: SessionGuard): void {
    stopRunPolling();
    runPollRunId = runId;
    runPollTicks = 0;
    // 不再有实时 token 流入，收起「正在生成」指示；任务本身仍在后台执行。
    set({ isStreaming: false, subscribingRunId: null });
    pushWarning("实时连接中断，已切换为轮询同步进度（任务仍在后台执行）");

    const tick = async (): Promise<void> => {
      if (!assertCurrent(captured) || runPollRunId !== runId) return;
      runPollTicks += 1;
      if (runPollTicks > RUN_POLL_MAX_TICKS) {
        stopRunPolling();
        set({ isStreaming: false, subscribingRunId: null });
        setError("任务仍在后台执行，请稍后刷新页面查看结果");
        return;
      }
      try {
        const run = await getRun(runId);
        if (!assertCurrent(captured) || runPollRunId !== runId) return;
        if (isTerminalRunStatus(run.status)) {
          stopRunPolling();
          await finalizeRun(runId, captured);
          return;
        }
      } catch {
        // 轮询本身就是抖动下的兜底：单次失败不打扰用户，下一轮继续。
      }
      if (!assertCurrent(captured) || runPollRunId !== runId) return;
      runPollTimer = setTimeout(() => {
        void tick();
      }, RUN_POLL_INTERVAL_MS);
    };

    void tick();
  }
  /** 每个 run 的事件去重集合（跨重连复用） */
  const seenEvents = new Map<string, Set<string>>();
  /** 每个 run 已重连次数：EOF 重连时递传，终态 / 放弃 / 显式退订时清理 */
  const reconnectAttempts = new Map<string, number>();

  function capture(): SessionGuard {
    const state = get();
    return { sessionId: state.currentSessionId, generation: state.generation };
  }

  function assertCurrent(captured: SessionGuard): boolean {
    return isGuardCurrent(capture(), captured);
  }

  function pushWarning(warning: string | null | undefined): void {
    if (!warning) return;
    set((state) => ({
      stateWarnings: [...state.stateWarnings, warning].slice(-MAX_WARNINGS),
    }));
  }

  /**
   * 只清掉某一类已恢复的告警（FE-05）：stateWarnings 只会 push，没有生命周期，
   * 画布重试成功后仍会挂旧错误，用户以为还没恢复。
   */
  function clearWarningsMatching(match: (warning: string) => boolean): void {
    set((state) => {
      const next = state.stateWarnings.filter((warning) => !match(warning));
      if (next.length === state.stateWarnings.length) return {};
      return { stateWarnings: next };
    });
  }

  /**
   * Run 失败文案：后端可能把供应商原始报错塞进 error_message（英文 401/超时），
   * 直接显示会变成英文；这里优先用错误码映射，纯英文细节回落到中文兜底。
   */
  function runFailureMessage(code: string | null, message: string | null): string {
    const detail = (message ?? "").trim();
    const latinOnly = detail.length > 0 && !/[\u4e00-\u9fff]/.test(detail);
    if (detail && !latinOnly) return detail;
    const mapped = code ? errorMessage(new ApiError(code, "", 0)) : "";
    if (mapped) return mapped;
    return detail || "任务执行失败";
  }

  function setError(message: string | null): void {
    const sessionId = get().currentSessionId;
    set((state) => ({
      error: message,
      errors: sessionId ? { ...state.errors, [sessionId]: message } : state.errors,
    }));
  }

  function joinedStreamingContent(): string {
    const roles = Object.keys(roleBuffers);
    if (roles.length <= 1) return roleBuffers[roles[0]] ?? "";
    return roles.map((role) => roleBuffers[role]).join("\n\n");
  }

  function resetStreamingBuffers(): void {
    roleBuffers = {};
  }

  function markFailedIfRetryable(message: string | undefined): void {
    if (lastSent && message && isRetryableError(message)) {
      set({ lastFailedSend: lastSent });
    }
  }

  const messageStore = createSessionMessages({ set, get, dispatchCommand, setError });
  const {
    pendingOptimistic,
    syncLegacyMessages,
    mergeMessages,
    dropConfirmedLocalMessages,
    settlePendingOptimistic,
    rollbackOptimisticMessage,
    bindOptimisticRun,
    nextSeq,
    minMessageSeq,
    findMessage,
    appendOptimisticUserMessage,
  } = messageStore;

  const hydration = createSessionHydration({
    set,
    get,
    capture,
    assertCurrent,
    pushWarning,
    clearWarningsMatching,
    mergeMessages,
    minMessageSeq,
  });
  const {
    refreshCanvas,
    hydrateProductAndCanvas,
    hydrateProductStateOnly,
    hydrateMessages,
    hydrateAudit,
    fetchLoop,
    refreshMessage,
  } = hydration;

  const runStream = createRunStream({
    set,
    get,
    capture,
    assertCurrent,
    pushWarning,
    setError,
    runFailureMessage,
    findMessage,
    nextSeq,
    mergeMessages,
    refreshMessage,
    refreshCanvas,
    hydrateProductStateOnly,
    hydrateMessages,
    hydrateProductAndCanvas,
    hydrateAudit,
    settlePendingOptimistic,
    seenEvents,
    reconnectAttempts,
    getRunStreamCancel: () => runStreamCancel,
    setRunStreamCancel: (cancel) => {
      runStreamCancel = cancel;
    },
    startRunPolling,
    stopRunPolling,
  });
  const { updateRunState, handleRunEvent, finalizeRun, reconnectRun, openRunStream } = runStream;
  void runStream.statusForEvent;
  void runStream.parseSnapshotMessages;

  function applyReceipt(receipt: CommandReceipt): void {
    if (isStartAuditRecovery(receipt)) {
      const runId = receipt.current_run_id ?? receipt.latest_run_id;
      set((current) => ({
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
              current_audit_id: receipt.audit_id,
            }
          : current.sessionView,
        isStreaming: Boolean(runId),
      }));
      if (runId) get().subscribeRun(runId);
      else void hydrateAudit(receipt.audit_id, capture());
      pushWarning("已有进行中的审计，已继续该审计");
      return;
    }
    if (isControlReceipt(receipt)) {
      set((current) => ({
        // 控制回执没有可等待的 Run 时清零 streaming，否则输入框会一直处于禁用态
        isStreaming: Boolean(receipt.related_run_id),
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
            }
          : current.sessionView,
      }));
      // 结束/取消审计后后端会派生一个收尾 Run（生成报告）：订阅它，
      // 完成后 finalizeRun 会重新拉会话与审计快照（无 related_run_id 时页面轮询兜底）
      if (receipt.related_run_id) get().subscribeRun(receipt.related_run_id);
      pushWarning("结束/取消审计请求已提交");
      return;
    }
    if (isRunReceipt(receipt)) {
      const runState: RunState = {
        runId: receipt.run_id,
        sessionId: receipt.session_id,
        status: receipt.status,
        action: receipt.action,
        lastEventSeq: get().lastEventSeq[receipt.run_id] ?? 0,
        errorCode: null,
        errorMessage: null,
      };
      set((current) => ({
        runs: { ...current.runs, [receipt.run_id]: runState },
        activeRunId: receipt.run_id,
        isStreaming: true,
        error: null,
        lastFailedRunId: null,
        // 回执到位 = 这条命令已被后端接受，旧的「发送失败」重试条必须失效，
        // 否则用户再点一次重试会重复发送（FE-01）
        lastFailedSend: null,
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
              current_audit_id: receipt.audit_id ?? current.sessionView.current_audit_id,
              active_run_id: receipt.run_id,
            }
          : current.sessionView,
      }));
      get().subscribeRun(receipt.run_id);
      return;
    }
    // 未知回执形态：兜底刷新会话
    void get().reloadSession();
  }

  async function dispatchCommand(
    action: Action,
    payload: object,
    captured: SessionGuard,
    options: SendCommandOptions = {}
  ): Promise<CommandReceipt> {
    const sessionId = captured.sessionId;
    if (!sessionId) throw new Error("会话尚未加载");
    const expected =
      options.expectedSessionVersion ?? get().sessionView?.session_version ?? null;
    try {
      const receipt = await apiSendCommand(sessionId, action, payload as never, {
        expectedSessionVersion: expected,
        requestId: options.requestId,
      });
      if (!assertCurrent(captured)) return receipt;
      applyReceipt(receipt);
      // 回执到了：把乐观消息绑定到本次 Run；收尾时只有「已绑定但未确认」才算发送失败
      if (options.localId && isRunReceipt(receipt)) {
        bindOptimisticRun(options.localId, receipt.run_id);
      }
      return receipt;
    } catch (error) {
      if (assertCurrent(captured)) {
        // 发送失败必须立刻精确回滚这条草稿，否则重试成功后会残留一条同内容占位，
        // 被 Run 收尾的按内容对账误判成「消息发送未确认」（FE-01）。
        if (options.localId) rollbackOptimisticMessage(sessionId, options.localId);
        setError(errorMessage(error));
        set({ isStreaming: false });
        // 只有聊天发送失败才挂出「重试」条：普通命令失败不能复用上一条聊天内容重发
        if (options.localId && lastSent) set({ lastFailedSend: lastSent });
      }
      throw error;
    }
  }

  // ---- 旧 SSE 处理（仅 legacyMode 使用） --------------------------------- //

  async function autoUpdateCanvas(sessionId: string): Promise<void> {
    if (canvasUpdatePending) return;
    canvasUpdatePending = true;
    try {
      const tree = await api<FeatureTree>("/api/canvas/incremental", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId }),
      });
      set({ canvasTree: tree });
    } catch {
      // 旧画布增量更新是 best-effort，不打断聊天
    } finally {
      canvasUpdatePending = false;
    }
  }

  function handleSSEEvent(event: SSEEvent): void {
    switch (event.type) {
      case "phase_change":
        if (
          event.phase === "coach" ||
          event.phase === "interview" ||
          event.phase === "brainstorm"
        ) {
          set({ phase: event.phase });
        }
        break;
      case "role_start":
        set({ streamingRole: event.role || null });
        break;
      case "token":
        if (event.token) {
          const role = event.role || "assistant";
          roleBuffers[role] = (roleBuffers[role] || "") + event.token;
          set({ streamingContent: joinedStreamingContent() });
        }
        break;
      case "role_done": {
        const role = event.role || "assistant";
        const content =
          typeof event.content === "string"
            ? event.content
            : roleBuffers[role] ?? get().streamingContent;
        delete roleBuffers[role];
        const state = get();
        if (content) {
          set({
            messages: [
              ...state.messages,
              {
                role: "assistant",
                content,
                role_name: event.role_name || event.role,
                timestamp: new Date().toISOString(),
              },
            ],
            streamingContent: joinedStreamingContent(),
            streamingRole: Object.keys(roleBuffers)[0] ?? null,
          });
        } else {
          set({
            streamingContent: joinedStreamingContent(),
            streamingRole: Object.keys(roleBuffers)[0] ?? null,
          });
        }
        if (state.sessionId) void autoUpdateCanvas(state.sessionId);
        break;
      }
      case "role_error": {
        const role = event.role || "assistant";
        const partial = roleBuffers[role];
        delete roleBuffers[role];
        const state = get();
        if (partial) {
          set({
            messages: [
              ...state.messages,
              {
                role: "assistant",
                content: partial + INTERRUPT_MARK,
                role_name: event.role_name || event.role,
                timestamp: new Date().toISOString(),
              },
            ],
            streamingContent: joinedStreamingContent(),
            streamingRole: Object.keys(roleBuffers)[0] ?? null,
            error: event.message || "生成中断",
          });
        } else {
          set({ error: event.message || "生成中断" });
        }
        break;
      }
      case "dimensions_update":
        if (Array.isArray(event.covered)) {
          set({ coveredDimensions: event.covered.map((item) => String(item)) });
        }
        break;
      case "error": {
        const errRole = event.role || "assistant";
        const partial =
          roleBuffers[errRole] ||
          (Object.keys(roleBuffers).length === 1 ? Object.values(roleBuffers)[0] : "");
        resetStreamingBuffers();
        const state = get();
        if (partial) {
          set({
            messages: [
              ...state.messages,
              {
                role: "assistant",
                content: partial + INTERRUPT_MARK,
                role_name: errRole,
                timestamp: new Date().toISOString(),
              },
            ],
            streamingContent: "",
            streamingRole: null,
            error: event.message || "未知错误",
            isStreaming: false,
          });
        } else {
          set({ error: event.message || "未知错误", isStreaming: false });
        }
        markFailedIfRetryable(event.message);
        break;
      }
      default:
        break;
    }
  }

  function handleDone(): void {
    const state = get();
    const pending = Object.entries(roleBuffers).filter(([, content]) => content);
    if (pending.length > 0) {
      const extra: Message[] = pending.map(([role, content]) => ({
        role: "assistant" as const,
        content: content + INTERRUPT_MARK,
        role_name: role,
        timestamp: new Date().toISOString(),
      }));
      set({
        messages: [...state.messages, ...extra],
        streamingContent: "",
        streamingRole: null,
        isStreaming: false,
      });
    } else {
      set({ isStreaming: false, streamingContent: "", streamingRole: null });
    }
    resetStreamingBuffers();
    if (state.sessionId) void autoUpdateCanvas(state.sessionId);
  }

  function handleError(err: string): void {
    setError(err);
    set({ isStreaming: false });
    resetStreamingBuffers();
    if (lastSent) set({ lastFailedSend: lastSent });
  }

  function startLegacyStream(
    endpoint: string,
    body: Record<string, unknown>,
    optimisticMessage?: string
  ): void {
    const state = get();
    if (!state.sessionId) return;
    if (abortController) abortController.abort();
    resetStreamingBuffers();
    set({
      messages: optimisticMessage
        ? [
            ...state.messages,
            { role: "user", content: optimisticMessage, timestamp: new Date().toISOString() },
          ]
        : state.messages,
      isStreaming: true,
      streamingContent: "",
      error: null,
    });
    abortController = createSSEConnection(endpoint, body, handleSSEEvent, handleDone, handleError);
  }

  // ---- 会话加载 ---------------------------------------------------------- //

  /**
   * 恢复「上一次任务失败」：store 的 lastFailedRunId 只活在内存里，
   * 刷新 / 重进页面后就丢，用户会看到「消息发出去却没有回复」而没有任何解释。
   * 这里从后端最近任务里挑出失败的 Run，写回 runs[runId] + lastFailedRunId，
   * ChatPanel 的错误条据此渲染失败原因与「重试上一步」。
   */
  async function hydrateFailedRun(sessionId: string, captured: SessionGuard): Promise<void> {
    try {
      const page = await listSessionRuns(sessionId, {
        status: "failed,partial_succeeded",
        limit: 5,
      });
      if (!assertCurrent(captured)) return;
      const items = page.items ?? [];
      if (items.length === 0) return;
      const newest = items.reduce((acc, item) =>
        item.created_at > acc.created_at ? item : acc
      );
      const restored: Record<string, RunState> = {};
      for (const item of items) {
        restored[item.id] = {
          runId: item.id,
          sessionId: item.session_id,
          status: item.status,
          action: item.action,
          lastEventSeq: get().lastEventSeq[item.id] ?? 0,
          errorCode: item.error_code ?? null,
          errorMessage: item.error_message ?? null,
          createdAt: item.created_at,
        };
      }
      set((state) => ({
        runs: { ...state.runs, ...restored },
        lastFailedRunId: newest.id,
      }));
    } catch {
      // 仅用于恢复入口：读取失败不阻塞主流程（阶段判断仍以 sessionView 为准）
    }
  }

  async function hydrateV2(sessionId: string, captured: SessionGuard): Promise<void> {
    const view = await getSession(sessionId);
    if (!assertCurrent(captured)) return;
    set({
      sessionView: view,
      phase: mapV2Phase(view.phase),
      v2Phase: view.phase,
      legacyMode: false,
      sessionLoading: false,
      errors: { ...get().errors, [sessionId]: null },
    });
    await hydrateMessages(sessionId, captured);
    if (!assertCurrent(captured)) return;
    await hydrateProductAndCanvas(sessionId, captured, {
      productVersion: view.current_product_version,
      canvasVersion: view.current_product_version,
    });
    if (!assertCurrent(captured)) return;
    await hydrateFailedRun(sessionId, captured);
    if (!assertCurrent(captured)) return;
    if (view.current_audit_id) void hydrateAudit(view.current_audit_id, captured);
    if (view.current_loop_id) void get().hydrateLoopById(view.current_loop_id);
    if (view.active_run_id) get().subscribeRun(view.active_run_id);
  }

  async function hydrateLegacy(sessionId: string, captured: SessionGuard): Promise<void> {
    const session = await api<LegacySessionPayload>(
      `/api/session/${encodeURIComponent(sessionId)}`
    );
    if (!assertCurrent(captured)) return;
    set({
      legacyMode: true,
      sessionView: null,
      v2Phase: null,
      productState: null,
      productVersion: 0,
      canvas: null,
      canvasLoading: false,
      sessionLoading: false,
      sessionId: session.id,
      phase: normalizePhase(session.phase),
      messages: session.messages ?? [],
      canvasTree: session.canvas_tree ?? null,
      coveredDimensions: Array.isArray(session.interview_dimensions_covered)
        ? session.interview_dimensions_covered.map((item) => String(item))
        : [],
    });
  }

  return {
    // ---- 初始状态 ----
    sessionId: null,
    phase: "define",
    messages: [],
    canvasTree: null,
    isStreaming: false,
    streamingRole: null,
    streamingContent: "",
    error: null,
    historySessions: [],
    historyLoading: false,
    historyError: null,
    isHistoryOpen: false,
    interviewMode: "text",
    isPlayingAudio: false,
    targetRole: "all",
    coveredDimensions: [],
    lastFailedSend: null,
    coachTriggeredFor: null,
    isGeneratingCanvas: false,

    currentSessionId: null,
    generation: 0,
    sessionLoading: false,
    sessionView: null,
    v2Phase: null,
    legacyMode: false,
    messagesBySession: {},
    messagePages: {},
    earlierLoading: {},
    runs: {},
    runSnapshots: {},
    audits: {},
    productStates: {},
    productState: null,
    productVersion: 0,
    canvas: null,
    canvasLoading: false,
    canvases: {},
    errors: {},
    auditErrors: {},
    stateWarnings: [],
    lastEventSeq: {},
    subscribingRunId: null,
    activeRunId: null,
    lastFailedRunId: null,
    streamingMessageId: null,
    loops: {},
    loopId: null,
    loopLoading: false,
    loopErrors: {},

    // ---- 旧 action ----
    loadSession: async (id: string) => {
      get().unsubscribe();
      get().abortStream();
      resetStreamingBuffers();
      pendingOptimistic.clear();
      const generation = get().generation + 1;
      const captured: SessionGuard = { sessionId: id, generation };
      set({
        currentSessionId: id,
        sessionId: id,
        generation,
        sessionLoading: true,
        error: null,
        lastFailedSend: null,
        lastFailedRunId: null,
        targetRole: "all",
        streamingMessageId: null,
        isStreaming: false,
        streamingContent: "",
        streamingRole: null,
        subscribingRunId: null,
        activeRunId: null,
        legacyMode: false,
        v2Phase: null,
        // 会话级重置：sessionView / 画布 / 产品状态属于上一个会话，必须清空
        // （canvases / productStates 是按 sessionId 键的缓存，保留以便切回时复用）
        sessionView: null,
        // messages 是「当前会话」的旧组件投影（syncLegacyMessages 写入）：必须一起清空，
        // 否则切会话时会先渲染上一个会话的消息（UX-D4）
        messages: [],
        stateWarnings: [],
        canvas: null,
        canvasLoading: false,
        isGeneratingCanvas: false,
        productVersion: 0,
        productState: null,
        // 闭环是会话级视图：切会话时清空指针、加载态与快照缓存。
        // 闭环快照内嵌 MVP 规格/评分卡/产物，跨会话复用只会把别人的闭环显示成
        // 本会话历史（FE-DX-02）。
        loopId: null,
        loopLoading: false,
        loopErrors: {},
        loops: {},
      });

      try {
        await hydrateV2(id, captured);
      } catch (error) {
        if (!assertCurrent(captured)) return;
        if (isEndpointUnavailable(error)) {
          try {
            await hydrateLegacy(id, captured);
          } catch (legacyError) {
            if (assertCurrent(captured)) {
              setError(errorMessage(legacyError));
              set({ sessionLoading: false });
            }
          }
        } else {
          setError(errorMessage(error));
          set({ sessionLoading: false });
        }
      }
    },

    sendMessage: (content: string, targetRole: Role | "all", options?: { requestId?: string }) => {
      const state = get();
      if (!state.sessionId) return;
      // 重试复用首次的 request_id：响应丢失后重试不会让后端重复执行命令（FE-03）
      const retryRequestId =
        state.lastFailedSend &&
        state.lastFailedSend.content === content &&
        state.lastFailedSend.targetRole === targetRole
          ? state.lastFailedSend.requestId
          : undefined;
      const requestId = options?.requestId ?? retryRequestId ?? newRequestId();
      lastSent = { content, targetRole, requestId };

      if (state.legacyMode) {
        startLegacyStream(
          "/api/brainstorm/message",
          { session_id: state.sessionId, content, target_role: targetRole },
          content
        );
        return;
      }

      const sessionId = state.currentSessionId;
      if (!sessionId) return;
      const optimistic = appendOptimisticUserMessage(sessionId, content, targetRole, requestId);
      set({
        isStreaming: true,
        error: null,
        streamingContent: "",
        streamingRole: null,
        streamingMessageId: null,
      });
      const captured = capture();
      // 审计结束后旧 phase 仍是 interview，必须按 v2 阶段原值路由：
      // 只有 auditing 才发 answer_audit，其余（含 audit_completed）发 brainstorm
      const action: Action = state.v2Phase
        ? messageActionForPhase(state.v2Phase)
        : state.phase === "coach" || state.phase === "define"
          ? "clarify"
          : "brainstorm";
      const payload: Record<string, unknown> =
        action === "clarify"
          ? { content }
          : { content, target: mapTargetRole(targetRole) };
      void dispatchCommand(action, payload, captured, {
        requestId: optimistic.requestId,
        localId: optimistic.localId,
      }).catch(() => undefined);
    },

    sendToCoach: (content: string) => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        startLegacyStream(
          "/api/brainstorm/coach",
          { session_id: state.sessionId, content },
          content
        );
        return;
      }
      const sessionId = state.currentSessionId;
      if (!sessionId) return;
      // 兼容旧链接（?problem=）：会话创建时后端已写入同内容的 clarify 消息并启动首个 Run
      // （backend/api/v2/common.py:397-429），这里再发一次会撞 SESSION_BUSY。
      const duplicated = (state.messagesBySession[sessionId] ?? []).some(
        (view) =>
          view.sender_kind === "human" &&
          view.stage === "clarify" &&
          !view.id.startsWith(LOCAL_MESSAGE_PREFIX) &&
          view.content === content
      );
      if (duplicated) return;
      const optimistic = appendOptimisticUserMessage(sessionId, content);
      set({ isStreaming: true, error: null, streamingContent: "", streamingRole: null });
      void dispatchCommand("clarify", { content }, capture(), {
        requestId: optimistic.requestId,
        localId: optimistic.localId,
      }).catch(() => undefined);
    },

    skipCoach: () => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        get().sendMessage("（跳过引导，直接开始脑暴）", "all");
        return;
      }
      set({ isStreaming: true, error: null });
      void dispatchCommand("skip_clarification", {}, capture()).catch(() => undefined);
    },

    startInterview: () => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        startLegacyStream("/api/interview/start", { session_id: state.sessionId });
        return;
      }
      const productVersion =
        state.productVersion || state.sessionView?.current_product_version || 1;
      set({ isStreaming: true, error: null });
      // 后端 StartAuditPayload 是 StrictModel(extra=forbid)：字段名必须是
      // expected_product_version（早期写 product_version 会被 422 拒绝）
      void dispatchCommand(
        "start_audit",
        { expected_product_version: productVersion },
        capture()
      ).catch(() => undefined);
    },

    answerInterview: async (answer: string): Promise<boolean> => {
      const state = get();
      if (!state.sessionId) return false;
      if (state.legacyMode) {
        startLegacyStream(
          "/api/interview/respond",
          { session_id: state.sessionId, answer },
          answer
        );
        return true;
      }
      const captured = capture();
      const sessionId = captured.sessionId;
      if (!sessionId) return false;
      const auditId = get().sessionView?.current_audit_id ?? null;
      let audit: AuditSnapshot | null = auditId ? get().audits[auditId] ?? null : null;
      try {
        if (!audit && auditId) audit = await getAudit(auditId);
      } catch (error) {
        if (assertCurrent(captured)) setError(errorMessage(error));
        return false;
      }
      if (!assertCurrent(captured)) return false;
      const activeQuestionId = audit?.active_question_id ?? null;
      if (!audit || !activeQuestionId) {
        setError("当前没有待回答的审计问题");
        return false;
      }
      set({ isStreaming: true, error: null });
      const optimistic = appendOptimisticUserMessage(sessionId, answer);
      try {
        await dispatchCommand(
          "answer_audit",
          { audit_id: audit.id, question_id: activeQuestionId, answer },
          captured,
          { requestId: optimistic.requestId, localId: optimistic.localId }
        );
        return true;
      } catch (error) {
        if (assertCurrent(captured)) setError(errorMessage(error));
        return false;
      }
    },

    generateCanvas: async () => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        if (state.isGeneratingCanvas) return;
        set({ isGeneratingCanvas: true });
        try {
          const tree = await api<FeatureTree>("/api/canvas/generate", {
            method: "POST",
            body: JSON.stringify({ session_id: state.sessionId }),
          });
          set({ canvasTree: tree });
          toast.success("画布已更新");
        } catch (error) {
          toast.error(errorMessage(error) || "生成画布失败，请稍后重试");
        } finally {
          set({ isGeneratingCanvas: false });
        }
        return;
      }
      // v2：画布由 ProductState 确定性派生，这里只重取投影（不触发模型调用）
      const refreshed = await get().refreshCanvas();
      // 失败时 refreshCanvas 已 pushWarning（画布加载失败：…），不能再弹成功 toast
      if (refreshed) toast.success("画布已刷新");
    },

    setPhase: (phase) => set({ phase }),
    clearError: () => setError(null),
    clearLastFailedSend: () => set({ lastFailedSend: null }),

    abortStream: () => {
      if (abortController) {
        abortController.abort();
        abortController = null;
      }
      resetStreamingBuffers();
      set({
        isStreaming: false,
        streamingContent: "",
        streamingRole: null,
        streamingMessageId: null,
      });
    },

    fetchHistory: async () => {
      set({ historyLoading: true, historyError: null });
      try {
        const sessions = await api<SessionSummary[]>("/api/session");
        set({ historySessions: sessions, historyLoading: false });
      } catch (error) {
        set({
          historyError: errorMessage(error) || "加载历史会话失败",
          historyLoading: false,
        });
      }
    },

    toggleHistory: () => set((state) => ({ isHistoryOpen: !state.isHistoryOpen })),

    setInterviewMode: (mode) => set({ interviewMode: mode }),
    setPlayingAudio: (playing) => set({ isPlayingAudio: playing }),
    setTargetRole: (role) => set({ targetRole: role }),
    setCoachTriggered: (sessionId) => set({ coachTriggeredFor: sessionId }),

    // ---- v2 action ----
    reloadSession: async () => {
      const sessionId = get().currentSessionId;
      if (!sessionId) return;
      await get().loadSession(sessionId);
    },

    sendCommand: async (action, payload, options = {}) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand(action, payload ?? {}, captured, options);
      return receipt;
    },

    loadEarlierMessages: async () => {
      const state = get();
      const sessionId = state.currentSessionId;
      if (!sessionId) return;
      const page = state.messagePages[sessionId];
      if (!page?.hasEarlier || page.beforeSeq === null) return;
      if (state.earlierLoading[sessionId]) return;
      const captured = capture();
      set((current) => ({
        earlierLoading: { ...current.earlierLoading, [sessionId]: true },
      }));
      try {
        const result = await listMessages(sessionId, {
          beforeSeq: page.beforeSeq,
          limit: 100,
        });
        if (!assertCurrent(captured)) return;
        mergeMessages(sessionId, result.items ?? []);
        if (!assertCurrent(captured)) return;
        set((current) => {
          const earliest = minMessageSeq(current.messagesBySession[sessionId] ?? []);
          return {
            messagePages: {
              ...current.messagePages,
              [sessionId]: {
                hasEarlier: result.next_before_seq != null && earliest !== null && earliest > 1,
                beforeSeq: result.next_before_seq ?? null,
                earliestSeq: earliest,
              },
            },
          };
        });
      } catch (error) {
        if (assertCurrent(captured)) setError(errorMessage(error));
      } finally {
        if (get().currentSessionId === sessionId) {
          set((current) => ({
            earlierLoading: { ...current.earlierLoading, [sessionId]: false },
          }));
        }
      }
    },

    subscribeRun: (runId: string) => {
      if (!runId) return;
      const state = get();
      if (state.subscribingRunId === runId) return;
      // 切换订阅：静默取消旧订阅，不调用 cancel run API（服务器任务继续跑）
      if (runStreamCancel) {
        runStreamCancel();
        runStreamCancel = null;
      }
      openRunStream(runId);
    },

    unsubscribe: () => {
      stopRunPolling();
      if (runStreamCancel) {
        runStreamCancel();
        runStreamCancel = null;
      }
      // 显式退订/切换会话后重新订阅应从第 1 次重连开始计数
      reconnectAttempts.clear();
      set({ subscribingRunId: null });
    },

    resumeRunSubscription: () => {
      const state = get();
      const runId = state.sessionView?.active_run_id ?? state.activeRunId ?? null;
      if (!runId) return;
      if (state.subscribingRunId === runId) return;
      // subscribeRun 内部会取消旧订阅并打开新流；不调用 cancel run API（服务端任务继续跑）
      get().subscribeRun(runId);
    },

    cancelRun: async (runId?: string) => {
      const state = get();
      const targetId = runId ?? state.activeRunId ?? state.sessionView?.active_run_id ?? null;
      if (!targetId) return false;
      try {
        const run = await apiCancelRun(targetId);
        if (get().currentSessionId !== run.session_id) return false;
        updateRunState(run.id, {
          status: run.status,
          action: run.action,
          errorCode: run.error_code,
          errorMessage: run.error_message,
        });
        return true;
      } catch (error) {
        // 调用方（loop/audit 页）必须能区分「已提交」与「失败」：
        // 只 toast 不返回结果会让页面把 409/500 当成功提示（FE-DX-01）。
        setError(errorMessage(error));
        toast.error(errorMessage(error));
        return false;
      }
    },

    retryFailedRun: async (runId?: string) => {
      const state = get();
      const targetId = runId ?? state.lastFailedRunId ?? state.activeRunId ?? null;
      if (!targetId) return false;
      try {
        const receipt = await apiRetryFailed(targetId, {
          expectedSessionVersion: state.sessionView?.session_version ?? null,
        });
        if (get().currentSessionId !== receipt.session_id) return false;
        applyReceipt(receipt);
        return true;
      } catch (error) {
        setError(errorMessage(error));
        toast.error(errorMessage(error));
        return false;
      }
    },

    addEvidence: async (input: AddEvidenceInput) => {
      const captured = capture();
      if (!captured.sessionId) return false;
      const excerpt = input.excerpt.trim();
      if (excerpt.length === 0) {
        setError("证据内容不能为空");
        return false;
      }
      try {
        await dispatchCommand(
          "add_evidence",
          {
            kind: input.kind ?? "user_statement",
            title: input.title?.trim() || undefined,
            excerpt,
            source_uri: input.source_uri?.trim() || null,
            source_date: input.source_date?.trim() || null,
          },
          captured
        );
        return true;
      } catch (error) {
        // dispatchCommand 已写入 error；这里补一条 toast，让用户知道这次录入没保存
        toast.error(errorMessage(error));
        return false;
      }
    },

    refreshCanvas: async (productVersion?: number) => {
      return refreshCanvas(productVersion);
    },

    hydrateAuditById: async (auditId: string) => {
      return hydrateAudit(auditId, capture());
    },

    hydrateLoop: (snapshot: LoopSnapshot) => {
      if (!snapshot || !snapshot.loop_id) return;
      set((state) => {
        const sessionId = state.currentSessionId;
        const belongsToCurrent = !sessionId || !snapshot.session_id || snapshot.session_id === sessionId;
        const previous = state.loops[snapshot.loop_id];
        // loop_version 单调（FE-AUDIT-01）：一轮闭环内有多条 loop.updated、finalizeRun、
        // 决策后刷新并发写回，旧响应后到会把 awaiting_decision 改回 running 并锁死决策键。
        const acceptance = acceptLoopVersion(previous?.loop_version ?? 0, snapshot.loop_version);
        if (!acceptance.accepted) {
          return {
            loopLoading: false,
            stateWarnings: acceptance.warning
              ? [...state.stateWarnings, acceptance.warning].slice(-MAX_WARNINGS)
              : state.stateWarnings,
          };
        }
        return {
          loops: { ...state.loops, [snapshot.loop_id]: snapshot },
          loopId: belongsToCurrent ? snapshot.loop_id : state.loopId,
          loopLoading: false,
          loopErrors: { ...state.loopErrors, [snapshot.loop_id]: null },
        };
      });
    },

    hydrateLoopById: async (loopId: string) => {
      if (!loopId) return false;
      const existing = get().loops[loopId];
      set({ loopLoading: !existing });
      return fetchLoop(loopId, capture());
    },

    startLoop: async (input: StartLoopInput = {}) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      const state = get();
      const form = validateStartForm({
        scope: input.scope,
        maxRounds: input.maxRounds,
        targetScore: input.targetScore,
        focus: input.focus,
      });
      // 契约 §4：expected_product_version 必须是当前产品版本，不能用 0/undefined，
      // 否则后端会按「乐观锁基线 0」直接 VERSION_CONFLICT。
      const productVersion =
        state.productVersion || state.sessionView?.current_product_version || 1;
      const payload: StartLoopPayload = {
        scope: form.scope,
        max_rounds: form.max_rounds,
        target_score: form.target_score,
        focus: form.focus,
        expected_product_version: productVersion,
      };
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand("start_loop", payload, captured);
      if (isRunReceipt(receipt) && receipt.loop_id) {
        // 立刻把 current_loop_id 指到新闭环：否则页面在首轮 Run 结束前会按
        // sessionView.current_loop_id 判定「当前闭环」失败，退化成「历史闭环 · 只读」，
        // 决策/中止入口全部消失（loop-state-sync）。
        set((prev) =>
          prev.sessionView ? { sessionView: { ...prev.sessionView, current_loop_id: receipt.loop_id! } } : {},
        );
        await get().hydrateLoopById(receipt.loop_id);
      }
      return receipt;
    },

    decideLoop: async (input: DecideLoopInput) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      const payload: LoopDecisionPayload = {
        loop_id: input.loopId,
        expected_loop_version: Math.max(1, Math.round(input.expectedLoopVersion)),
        decision: input.decision,
        note: normalizeDecisionNote(input.note),
      };
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand("loop_decision", payload, captured);
      // ship/stop 的 Run 可能同步结束、iterate 会立刻推进轮次：回执后先刷新一次快照，
      // 之后 Run 收尾时 finalizeRun 还会再刷一次（幂等）。
      await get().hydrateLoopById(input.loopId);
      return receipt;
    },

    clearStateWarnings: () => set({ stateWarnings: [] }),

    reset: () => {
      get().unsubscribe();
      get().abortStream();
      resetStreamingBuffers();
      seenEvents.clear();
      reconnectAttempts.clear();
      pendingOptimistic.clear();
      lastSent = null;
      abortController = null;
      set((state) => ({
        generation: state.generation + 1,
        sessionId: null,
        currentSessionId: null,
        phase: "define",
        messages: [],
        messagesBySession: {},
        messagePages: {},
        earlierLoading: {},
        canvasTree: null,
        canvas: null,
        canvasLoading: false,
        canvases: {},
        productState: null,
        productVersion: 0,
        productStates: {},
        isStreaming: false,
        streamingRole: null,
        streamingContent: "",
        streamingMessageId: null,
        error: null,
        errors: {},
        auditErrors: {},
        lastFailedSend: null,
        coachTriggeredFor: null,
        isGeneratingCanvas: false,
        sessionView: null,
        sessionLoading: false,
        legacyMode: false,
        v2Phase: null,
        runs: {},
        runSnapshots: {},
        audits: {},
        loops: {},
        loopId: null,
        loopLoading: false,
        loopErrors: {},
        lastEventSeq: {},
        subscribingRunId: null,
        activeRunId: null,
        lastFailedRunId: null,
        stateWarnings: [],
        coveredDimensions: [],
        targetRole: "all",
        interviewMode: "text",
        isPlayingAudio: false,
        isHistoryOpen: false,
        historySessions: [],
        historyLoading: false,
        historyError: null,
      }));
    },
  };
});
