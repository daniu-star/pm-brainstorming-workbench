/**
 * 旧（legacyMode）流式通道：SSE 事件处理、增量画布、旧会话加载与降级回退。
 * 自 store/sessionStore.ts 抽出；本模块独占 abortController / roleBuffers /
 * canvasUpdatePending 等流式临时状态，Store 只通过工厂返回值操纵它们。
 */

import {
  api,
  errorMessage,
  getSession,
  isEndpointUnavailable,
  listSessionRuns,
} from "@/lib/api";
import type { SSEEvent } from "@/lib/sse";
import { createSSEConnection } from "@/lib/sse";
import type { FeatureTree, Message } from "@/lib/types";
import { INTERRUPT_MARK, isRetryableError, mapV2Phase, normalizePhase } from "./sessionModel";
import type { FailedSend, LegacySessionPayload, RunState, SessionState } from "./sessionModel";
import type { SessionGuard } from "@/lib/stateGuards";

export interface SessionLegacyDeps {
  set: (
    partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)
  ) => void;
  get: () => SessionState;
  assertCurrent: (captured: SessionGuard) => boolean;
  setError: (message: string | null) => void;
  getLastSent: () => FailedSend | null;
  pendingOptimistic: { clear: () => void };
  hydrateMessages: (sessionId: string, captured: SessionGuard) => Promise<void>;
  hydrateProductAndCanvas: (
    sessionId: string,
    captured: SessionGuard,
    hints?: { productVersion?: number; canvasVersion?: number }
  ) => Promise<void>;
  hydrateAudit: (auditId: string, captured: SessionGuard) => Promise<boolean>;
  syncLegacyMessages: (sessionId?: string | null) => void;
}

export interface SessionLegacy {
  loadSession: (id: string) => Promise<void>;
  abortStream: () => void;
  resetStreams: () => void;
  startLegacyStream: (
    endpoint: string,
    body: Record<string, unknown>,
    optimisticMessage?: string
  ) => void;
}

export function createSessionLegacy(deps: SessionLegacyDeps): SessionLegacy {
  const { set, get, assertCurrent, setError, getLastSent, pendingOptimistic } = deps;
  const { hydrateMessages, hydrateProductAndCanvas, hydrateAudit, syncLegacyMessages } = deps;

  let abortController: AbortController | null = null;
  let canvasUpdatePending = false;
  let roleBuffers: Record<string, string> = {};

  function joinedStreamingContent(): string {
    const roles = Object.keys(roleBuffers);
    if (roles.length <= 1) return roleBuffers[roles[0]] ?? "";
    return roles.map((role) => roleBuffers[role]).join("\n\n");
  }

  function resetStreamingBuffers(): void {
    roleBuffers = {};
  }

  function markFailedIfRetryable(message: string | undefined): void {
    const last = getLastSent();
    if (last && message && isRetryableError(message)) {
      set({ lastFailedSend: last });
    }
  }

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
    const last = getLastSent();
    if (last) set({ lastFailedSend: last });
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

  async function loadSession(id: string): Promise<void> {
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
  }

  function resetStreams(): void {
    if (abortController) {
      abortController.abort();
      abortController = null;
    }
    resetStreamingBuffers();
  }

  function abortStream(): void {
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
  }

  return { loadSession, abortStream, resetStreams, startLegacyStream };
}
