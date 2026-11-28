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
import { ApiError, api, errorMessage, getRun, listMessages } from "@/lib/api";
import { isTerminalRunStatus } from "@/lib/contracts.generated";
import type { Action } from "@/lib/contracts.generated";
import { isGuardCurrent } from "@/lib/stateGuards";
import type { SessionGuard } from "@/lib/stateGuards";
import type { FeatureTree, SessionSummary } from "@/lib/types";
import { toast } from "@/components/Toast";

import { createRunStream } from "./runStream";
import { createSessionCommands } from "./sessionCommands";
import { createSessionHydration } from "./sessionHydration";
import { createSessionLegacy } from "./sessionLegacy";
import { createSessionLoop } from "./sessionLoop";
import { createSessionMessages } from "./sessionMessages";
import { MAX_WARNINGS } from "./sessionModel";
import type { FailedSend, SendCommandOptions, SessionState } from "./sessionModel";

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
  let lastSent: FailedSend | null = null;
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

  // ---- 消息簇（乐观消息 / 序列 / 合并） ---- //
  // 命令簇依赖消息簇与加载簇，而消息簇又需要 dispatchCommand，故用惰性代理：
  // 该回调只在运行时被调用，此时 commands 已初始化，不存在 TDZ 问题。

  const messageStore = createSessionMessages({
    set,
    get,
    setError,
    dispatchCommand: (...args: never[]) =>
      commands.dispatchCommand(
        ...(args as unknown as [Action, object, SessionGuard, SendCommandOptions?])
      ),
  });
  const {
    pendingOptimistic,
    mergeMessages,
    settlePendingOptimistic,
    rollbackOptimisticMessage,
    bindOptimisticRun,
    nextSeq,
    minMessageSeq,
    findMessage,
    appendOptimisticUserMessage,
    syncLegacyMessages,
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

  // ---- 旧 SSE 通道（legacyMode） ---- //
  const legacy = createSessionLegacy({
    set,
    get,
    assertCurrent,
    setError,
    getLastSent: () => lastSent,
    pendingOptimistic,
    hydrateMessages,
    hydrateProductAndCanvas,
    hydrateAudit,
    syncLegacyMessages,
  });

  // ---- 命令动作簇 ---- //
  const commands = createSessionCommands({
    set,
    get,
    capture,
    assertCurrent,
    pushWarning,
    setError,
    hydrateAudit,
    updateRunState,
    bindOptimisticRun,
    rollbackOptimisticMessage,
    appendOptimisticUserMessage,
    startLegacyStream: legacy.startLegacyStream,
    getLastSent: () => lastSent,
    setLastSent: (value) => {
      lastSent = value;
    },
  });

  // ---- 闭环动作簇 ---- //
  const loop = createSessionLoop({
    set,
    get,
    capture,
    assertCurrent,
    dispatchCommand: commands.dispatchCommand,
    fetchLoop,
  });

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
    loadSession: (id: string) => legacy.loadSession(id),
    sendMessage: commands.sendMessage,
    sendToCoach: commands.sendToCoach,
    skipCoach: commands.skipCoach,
    startInterview: commands.startInterview,
    answerInterview: commands.answerInterview,
    sendCommand: commands.sendCommand,
    cancelRun: commands.cancelRun,
    retryFailedRun: commands.retryFailedRun,
    addEvidence: commands.addEvidence,
    abortStream: () => legacy.abortStream(),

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

    reloadSession: async () => {
      const sessionId = get().currentSessionId;
      if (!sessionId) return;
      await get().loadSession(sessionId);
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

    refreshCanvas: async (productVersion?: number) => {
      return refreshCanvas(productVersion);
    },

    hydrateAuditById: async (auditId: string) => {
      return hydrateAudit(auditId, capture());
    },

    // ---- 闭环 action ----
    hydrateLoop: loop.hydrateLoop,
    hydrateLoopById: loop.hydrateLoopById,
    startLoop: loop.startLoop,
    decideLoop: loop.decideLoop,

    clearStateWarnings: () => set({ stateWarnings: [] }),

    reset: () => {
      get().unsubscribe();
      get().abortStream();
      legacy.resetStreams();
      seenEvents.clear();
      reconnectAttempts.clear();
      pendingOptimistic.clear();
      lastSent = null;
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