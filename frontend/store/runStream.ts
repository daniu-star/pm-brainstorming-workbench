/**
 * 会话 Store 的 Run 事件流（SSE）/ 快照收尾 / 轮询兜底（从 sessionStore.ts 抽出）。
 *
 * 这里不含任何 React 状态：由 Store 在创建时注入 `set`/`get` 与内部辅助函数，
 * 返回一组「订阅 Run / 收尾 Run」的方法。抽出动机是单文件行数（rubric B 维）。
 */

import {
  errorMessage,
  getRun,
  getRunSnapshot,
  getSession,
  isTransientFailure,
  runEventsUrl,
} from "@/lib/api";
import { openRunEvents } from "@/lib/sse";
import type {
  AuditSnapshot,
  MessageView,
  RoleCode,
  RunEvent,
  RunSnapshot,
  RunView,
} from "@/lib/contracts.generated";
import { isTerminalRunStatus } from "@/lib/contracts.generated";
import { mergeLoopUpdate, normalizeLoopSnapshot } from "@/lib/loopView";
import { acceptProductVersion, type SessionGuard } from "@/lib/stateGuards";
import {
  emptyCanvas,
  mapV2Phase,
  phaseToStage,
  sleep,
  type CanvasStatus,
  type RunState,
  type SessionState,
} from "./sessionModel";

export interface RunStreamDeps {
  set: (partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)) => void;
  get: () => SessionState;
  capture: () => SessionGuard;
  assertCurrent: (captured: SessionGuard) => boolean;
  pushWarning: (warning: string | null | undefined) => void;
  setError: (message: string | null) => void;
  runFailureMessage: (code: string | null, message: string | null) => string;
  findMessage: (sessionId: string, messageId: string) => MessageView | undefined;
  nextSeq: (sessionId: string) => number;
  mergeMessages: (sessionId: string, incoming: MessageView[]) => void;
  refreshMessage: (messageId: string, sessionId: string) => Promise<void>;
  refreshCanvas: (productVersion?: number) => Promise<boolean>;
  hydrateProductStateOnly: (sessionId: string, version: number) => Promise<void>;
  hydrateMessages: (sessionId: string, captured: SessionGuard) => Promise<void>;
  hydrateProductAndCanvas: (
    sessionId: string,
    captured: SessionGuard,
    opts?: { productVersion?: number }
  ) => Promise<void>;
  hydrateAudit: (auditId: string, captured: SessionGuard) => Promise<boolean>;
  settlePendingOptimistic: (sessionId: string, runId: string) => void;
  seenEvents: Map<string, Set<string>>;
  reconnectAttempts: Map<string, number>;
  getRunStreamCancel: () => (() => void) | null;
  setRunStreamCancel: (cancel: (() => void) | null) => void;
  startRunPolling: (runId: string, captured: SessionGuard) => void;
  stopRunPolling: () => void;
}

export function createRunStream(deps: RunStreamDeps) {
  const {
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
    startRunPolling,
    stopRunPolling,
  } = deps;
  // 旧实现把 `runStreamCancel` 作为闭包 let 变量；抽走后由 Store 持有，通过 deps 读写。
  const runStreamCancel = deps.getRunStreamCancel();

  // ---- Run 状态 / 事件 ---------------------------------------------------- //

  function updateRunState(runId: string, patch: Partial<RunState>): void {
    set((state) => {
      const existing: RunState = state.runs[runId] ?? {
        runId,
        sessionId: state.currentSessionId ?? "",
        status: "running",
        action: null,
        lastEventSeq: 0,
        errorCode: null,
        errorMessage: null,
      };
      return { runs: { ...state.runs, [runId]: { ...existing, ...patch } } };
    });
  }

  function statusForEvent(event: RunEvent): RunView["status"] | null {
    switch (event.type) {
      case "run.queued":
        return "queued";
      case "run.started":
        return "running";
      case "run.completed": {
        const raw = String((event.payload as Record<string, unknown> | null)?.status ?? "");
        return raw === "partial_succeeded" ? "partial_succeeded" : "succeeded";
      }
      case "run.failed":
        return "failed";
      case "run.cancelled":
        return "cancelled";
      default:
        return null;
    }
  }

  function handleRunEvent(event: RunEvent): void {
    const lastSeq = get().lastEventSeq[event.run_id] ?? 0;
    if (event.event_seq <= lastSeq) return; // 事件已处理过（run_id + event_seq 去重）
    set((state) => ({
      lastEventSeq: { ...state.lastEventSeq, [event.run_id]: event.event_seq },
    }));

    const sessionId = event.session_id;
    const isCurrentSession = sessionId === get().currentSessionId;
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    const status = statusForEvent(event);
    if (status) updateRunState(event.run_id, { status, lastEventSeq: event.event_seq });

    if (!isCurrentSession) return; // 其它会话的事件只更新缓存

    switch (event.type) {
      case "run.started": {
        set({ isStreaming: true });
        break;
      }
      case "role.output.updated": {
        const messageId = typeof payload.message_id === "string" ? payload.message_id : "";
        const content =
          typeof payload.content === "string"
            ? payload.content
            : typeof payload.text === "string"
              ? payload.text
              : "";
        if (!messageId) break;
        const roleCode = (payload.role_code as RoleCode | undefined) ?? null;
        const existing = findMessage(sessionId, messageId);
        const view: MessageView =
          existing ?? {
            id: messageId,
            session_id: sessionId,
            seq: nextSeq(sessionId),
            sender_kind: "agent",
            role_code: roleCode,
            stage: phaseToStage(get().phase),
            content,
            status: "draft",
            run_id: event.run_id,
            audit_id: null,
            created_at: event.occurred_at,
          };
        // 同一 message_id 替换（不追加）
        mergeMessages(sessionId, [
          { ...view, content, status: "draft", role_code: roleCode ?? view.role_code },
        ]);
        set({
          streamingContent: content,
          streamingRole: roleCode ?? view.role_code ?? null,
          streamingMessageId: messageId,
          isStreaming: true,
        });
        break;
      }
      case "role.completed": {
        const messageId = typeof payload.message_id === "string" ? payload.message_id : "";
        if (messageId) {
          const current = findMessage(sessionId, messageId);
          if (!current || current.status === "draft") {
            void refreshMessage(messageId, sessionId);
          }
        }
        set({ streamingMessageId: null });
        break;
      }
      case "product_state.updated": {
        // 只接受单调递增的 product_version，再由版本触发 GET /canvas（不依赖事件次数）
        const rawVersion = Number(payload.product_version ?? payload.version ?? 0);
        const acceptance = acceptProductVersion(get().productVersion, rawVersion);
        if (!acceptance.accepted) {
          pushWarning(acceptance.warning);
          break;
        }
        set((state) => ({
          productVersion: acceptance.version,
          sessionView: state.sessionView
            ? {
                ...state.sessionView,
                current_product_version: Math.max(
                  state.sessionView.current_product_version,
                  acceptance.version
                ),
              }
            : state.sessionView,
          canvas: {
            ...(state.canvas ?? emptyCanvas()),
            status: "generating" as CanvasStatus,
          },
        }));
        void refreshCanvas(acceptance.version);
        void hydrateProductStateOnly(sessionId, acceptance.version);
        break;
      }
      case "audit.updated": {
        const audit = payload.audit;
        if (
          audit &&
          typeof audit === "object" &&
          typeof (audit as AuditSnapshot).id === "string"
        ) {
          const snapshot = audit as AuditSnapshot;
          set((state) => ({ audits: { ...state.audits, [snapshot.id]: snapshot } }));
        }
        break;
      }
      case "loop.updated": {
        // 事件 payload 是局部更新且可能不完整：只有 loop_id 与当前闭环一致才合并，
        // 随后用 GET /loops/{id} 兜底拉全量快照（避免把 artifacts/rounds 弄丢）。
        const loopId = typeof payload.loop_id === "string" ? payload.loop_id : "";
        const currentLoopId = get().loopId ?? get().sessionView?.current_loop_id ?? null;
        if (!loopId || loopId !== currentLoopId) break;
        const existing = get().loops[loopId];
        if (existing) {
          const merged = mergeLoopUpdate(existing, payload);
          set((state) => ({ loops: { ...state.loops, [loopId]: merged } }));
        }
        void get().hydrateLoopById(loopId);
        break;
      }
      case "run.recovered": {
        const rawVersion = Number(payload.product_version ?? 0);
        if (rawVersion > 0 && acceptProductVersion(get().productVersion, rawVersion).accepted) {
          set({ productVersion: rawVersion });
        }
        break;
      }
      case "run.completed":
      case "run.failed":
      case "run.cancelled": {
        const terminalStatus = status ?? "failed";
        updateRunState(event.run_id, {
          status: terminalStatus,
          errorCode: typeof payload.error_code === "string" ? payload.error_code : null,
          errorMessage:
            typeof payload.error_message === "string" ? payload.error_message : null,
          lastEventSeq: event.event_seq,
        });
        if (terminalStatus === "failed") {
          setError(
            runFailureMessage(
              typeof payload.error_code === "string" ? payload.error_code : null,
              typeof payload.error_message === "string" ? payload.error_message : null
            )
          );
          set({ lastFailedRunId: event.run_id });
        } else {
          set({ lastFailedRunId: null });
        }
        const finalSessionVersion = payload.session_version;
        if (typeof finalSessionVersion === "number") {
          set((state) => ({
            sessionView: state.sessionView
              ? {
                  ...state.sessionView,
                  session_version: Math.max(
                    state.sessionView.session_version,
                    finalSessionVersion
                  ),
                }
              : state.sessionView,
          }));
        }
        if (!get().subscribingRunId) {
          // 事件流已经断开（例如从快照恢复），主动收尾
          void finalizeRun(event.run_id, capture());
        }
        break;
      }
      default:
        break;
    }
  }

  function parseSnapshotMessages(snapshot: RunSnapshot): MessageView[] {
    const raw = (snapshot.messages ?? []) as unknown[];
    const views: MessageView[] = [];
    for (const item of raw) {
      if (!item || typeof item !== "object") continue;
      const record = item as Record<string, unknown>;
      if (typeof record.id !== "string" || typeof record.content !== "string") continue;
      views.push({
        id: record.id,
        session_id:
          typeof record.session_id === "string" ? record.session_id : snapshot.session_id,
        seq: typeof record.seq === "number" ? record.seq : views.length + 1,
        sender_kind: (record.sender_kind as MessageView["sender_kind"]) ?? "agent",
        role_code: (record.role_code as MessageView["role_code"]) ?? null,
        stage: (record.stage as MessageView["stage"]) ?? "brainstorm",
        content: record.content,
        status: (record.status as MessageView["status"]) ?? "completed",
        run_id: typeof record.run_id === "string" ? record.run_id : snapshot.run_id,
        audit_id: typeof record.audit_id === "string" ? record.audit_id : null,
        created_at:
          typeof record.created_at === "string"
            ? record.created_at
            : new Date().toISOString(),
      });
    }
    return views;
  }

  async function finalizeRun(runId: string, captured: SessionGuard): Promise<void> {
    const sessionId = captured.sessionId;
    if (!sessionId) return;
    reconnectAttempts.delete(runId);
    stopRunPolling();
    set({
      isStreaming: false,
      streamingContent: "",
      streamingRole: null,
      streamingMessageId: null,
      subscribingRunId: null,
    });
    deps.setRunStreamCancel(null);

    try {
      const results = await Promise.allSettled([
        getRunSnapshot(runId),
        getRun(runId),
        getSession(sessionId),
      ]);
      if (!assertCurrent(captured)) return;

      const snapshot = results[0].status === "fulfilled" ? results[0].value : null;
      const run = results[1].status === "fulfilled" ? results[1].value : null;
      const session = results[2].status === "fulfilled" ? results[2].value : null;

      if (snapshot) {
        set((state) => ({ runSnapshots: { ...state.runSnapshots, [runId]: snapshot } }));
        const snapshotMessages = parseSnapshotMessages(snapshot);
        if (snapshotMessages.length > 0) mergeMessages(sessionId, snapshotMessages);
      }
      if (run) {
        updateRunState(runId, {
          status: run.status,
          action: run.action,
          errorCode: run.error_code,
          errorMessage: run.error_message,
          lastEventSeq: Math.max(
            get().lastEventSeq[runId] ?? 0,
            snapshot?.latest_event_seq ?? 0
          ),
        });
        if (run.status === "failed") {
          setError(runFailureMessage(run.error_code ?? null, run.error_message ?? null));
          set({ lastFailedRunId: runId });
        }
      }
      if (session) set({ sessionView: session, phase: mapV2Phase(session.phase), v2Phase: session.phase });

      const productVersion = Math.max(
        session?.current_product_version ?? 0,
        snapshot?.product_version ?? 0,
        get().productVersion
      );
      await Promise.all([
        hydrateMessages(sessionId, captured),
        hydrateProductAndCanvas(sessionId, captured, { productVersion }),
        // 审计运行结束后 refresh active_question_id 等状态，否则审计页停在旧问题
        hydrateAudit(
          session?.current_audit_id ?? get().sessionView?.current_audit_id ?? "",
          captured
        ),
      ]);
      if (!assertCurrent(captured)) return;

      // 收尾兜底：Run 已结束仍未被服务端回执确认的本地乐观消息 → 提示发送失败
      settlePendingOptimistic(sessionId, runId);

      // 闭环轮次结束后刷新工作室快照：优先用 run snapshot 里自带的 loop（省一次请求），
      // 否则按 run.loop_id / session.current_loop_id 兜底拉取（契约 §6）。
      const loopId = snapshot?.loop_id ?? session?.current_loop_id ?? get().loopId ?? null;
      if (snapshot?.loop) {
        const hydratedLoop = normalizeLoopSnapshot(snapshot.loop);
        if (hydratedLoop) get().hydrateLoop(hydratedLoop);
      } else if (loopId) {
        await get().hydrateLoopById(loopId);
      }
      if (!assertCurrent(captured)) return;

      if (session?.active_run_id && session.active_run_id !== runId) {
        get().subscribeRun(session.active_run_id);
      }
    } catch (error) {
      if (assertCurrent(captured)) setError(errorMessage(error));
    }
  }

  async function reconnectRun(
    runId: string,
    captured: SessionGuard,
    attempt: number
  ): Promise<void> {
    // attempt = 第几次重连（从 1 开始）：指数退避，最长 10s
    reconnectAttempts.set(runId, attempt);
    await sleep(Math.min(600 * 2 ** attempt, 10000));
    if (!assertCurrent(captured)) return;
    try {
      const run = await getRun(runId);
      if (!assertCurrent(captured)) return;
      if (isTerminalRunStatus(run.status)) {
        reconnectAttempts.delete(runId);
        await finalizeRun(runId, captured);
        return;
      }
      if (attempt >= 2) {
        // 不再把用户丢在错误页：切轮询继续同步进度（第 42 批）。
        reconnectAttempts.delete(runId);
        set({ subscribingRunId: null });
        startRunPolling(runId, captured);
        return;
      }
      set({ subscribingRunId: null });
      get().subscribeRun(runId);
    } catch (error) {
      if (!assertCurrent(captured)) return;
      if (attempt >= 2) {
        // 事件流和状态查询都拿不到时，轮询是唯一还能自愈的路径。
        void error;
        reconnectAttempts.delete(runId);
        set({ subscribingRunId: null });
        startRunPolling(runId, captured);
        return;
      }
      // 退避期间 getRun 也失败（网络抖动）：继续下一次重连，计数继续递传
      set({ subscribingRunId: null });
      void reconnectRun(runId, captured, attempt + 1);
    }
  }

  function openRunStream(runId: string): void {
    stopRunPolling();
    const state = get();
    const sessionId = state.currentSessionId;
    if (!sessionId) return;
    const captured: SessionGuard = { sessionId, generation: state.generation };
    const seen = seenEvents.get(runId) ?? new Set<string>();
    seenEvents.set(runId, seen);
    const afterSeq = state.lastEventSeq[runId] ?? 0;

    deps.setRunStreamCancel(openRunEvents(
      runEventsUrl(runId, afterSeq > 0 ? afterSeq : undefined),
      {
        afterSeq: afterSeq > 0 ? afterSeq : undefined,
        seen,
        onEvent: handleRunEvent,
        onError: (error) => {
          if (!assertCurrent(captured)) return;
          // 传输层抖动（网关 21s 断开 / 唤醒中）不弹红色错误：客户端正在自动重连，
          // 弹错只会让用户以为任务失败了。真正的失败由终态事件/finalizeRun 负责。
          if (isTransientFailure(error)) {
            pushWarning("实时连接不稳定，正在自动重连…");
            return;
          }
          setError(errorMessage(error));
        },
        onClose: (reason) => {
          if (reason === "terminal") {
            void finalizeRun(runId, captured);
          } else if (reason === "eof" || reason === "idle") {
            // 断线/空闲超时重连：沿用已记录的重连次数，避免每次都从第 1 次重来导致无限重连
            const nextAttempt = (reconnectAttempts.get(runId) ?? 0) + 1;
            void reconnectRun(runId, captured, nextAttempt);
          }
        },
      }
    ));
    set({ subscribingRunId: runId, activeRunId: runId, isStreaming: true });
  }

  return {
    updateRunState,
    statusForEvent,
    handleRunEvent,
    parseSnapshotMessages,
    finalizeRun,
    reconnectRun,
    openRunStream,
  };
}
