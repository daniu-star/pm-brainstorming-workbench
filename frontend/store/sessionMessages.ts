/**
 * 会话 Store 的消息缓存：分页合并、乐观消息与失败回滚（从 sessionStore.ts 抽出）。
 *
 * 依赖注入 `set`/`get` 与 `dispatchCommand`/`setError`；不持有 React 状态。
 */

import { newRequestId } from "@/lib/api";
import type { MessageView } from "@/lib/contracts.generated";
import type { Role } from "@/lib/types";
import { mergeMessagesById } from "@/lib/stateGuards";
import {
  LOCAL_MESSAGE_PREFIX,
  phaseToStage,
  toLegacyMessage,
  type FailedSend,
  type SessionState,
} from "./sessionModel";

export interface SessionMessageDeps {
  set: (partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)) => void;
  get: () => SessionState;
  // Store 里的 dispatchCommand 带 guard/options 参数，这里只要求「能发命令」。
  dispatchCommand: (...args: never[]) => Promise<unknown>;
  setError: (message: string | null) => void;
}

export function createSessionMessages(deps: SessionMessageDeps) {
  const { set, get, setError } = deps;
  const dispatchCommand = deps.dispatchCommand as (...args: unknown[]) => Promise<unknown>;
  /** 本地乐观用户消息（`local-` 前缀）→ 所属会话与内容（从 store 迁入）。 */
  const pendingOptimistic = new Map<
    string,
    {
      sessionId: string;
      content: string;
      targetRole: Role | "all";
      requestId: string;
      runId: string | null;
    }
  >();

  // ---- 消息缓存 ---------------------------------------------------------- //

  /** 把 v2 MessageView 投影成旧组件消费的 Message[]（只用于当前会话）。 */
  function syncLegacyMessages(sessionId: string): void {
    const views = get().messagesBySession[sessionId] ?? [];
    set({ messages: views.filter((view) => view.sender_kind !== "system").map(toLegacyMessage) });
  }

  function mergeMessages(sessionId: string, incoming: MessageView[]): void {
    const state = get();
    const existing = state.messagesBySession[sessionId] ?? [];
    // 只清理「已被服务端回执确认」的本地乐观消息：内容与服务端 human 消息一致，
    // 且同一内容按条数一一对应；其余 local- 消息（发送未确认 / 流式事件先到）保留。
    const cleaned = dropConfirmedLocalMessages(existing, incoming);
    const merged = mergeMessagesById(cleaned, incoming);
    set((current) => ({
      messagesBySession: { ...current.messagesBySession, [sessionId]: merged.items },
    }));
    if (get().currentSessionId === sessionId) syncLegacyMessages(sessionId);
  }

  /** 服务端回执里出现同内容 human 消息时，删除对应的本地乐观消息（按内容计数一一匹配） */
  function dropConfirmedLocalMessages(
    existing: readonly MessageView[],
    incoming: readonly MessageView[]
  ): MessageView[] {
    const hasLocal = existing.some((item) => item.id.startsWith(LOCAL_MESSAGE_PREFIX));
    if (!hasLocal) return existing.slice();

    const confirmed = new Map<string, number>();
    for (const view of incoming) {
      if (view.sender_kind !== "human" || view.id.startsWith(LOCAL_MESSAGE_PREFIX)) continue;
      confirmed.set(view.content, (confirmed.get(view.content) ?? 0) + 1);
    }

    const kept: MessageView[] = [];
    for (const view of existing) {
      if (!view.id.startsWith(LOCAL_MESSAGE_PREFIX)) {
        kept.push(view);
        continue;
      }
      const count = confirmed.get(view.content) ?? 0;
      if (count <= 0) {
        kept.push(view);
        continue;
      }
      confirmed.set(view.content, count - 1);
      pendingOptimistic.delete(view.id);
    }
    return kept;
  }

  /**
   * Run 收尾兜底：绑定到该 Run、直到 Run 结束仍未收到服务端回执的本地乐观消息
   * 视为「发送未确认」。删除占位（避免刷新后重复出现）并写入 lastFailedSend。
   *
   * 只处理已绑定到本 Run 的条目：发送失败的条目在 dispatchCommand 的 catch 里
   * 已经精确回滚，未绑定 Run 的条目说明请求仍在途，不能被其它 Run 的收尾误删。
   */
  function settlePendingOptimistic(sessionId: string, runId: string): void {
    const stale = [...pendingOptimistic.entries()].filter(
      ([, item]) => item.sessionId === sessionId && item.runId === runId
    );
    if (stale.length === 0) return;
    const staleIds = new Set(stale.map(([id]) => id));
    for (const [id] of stale) pendingOptimistic.delete(id);
    set((state) => {
      const views = state.messagesBySession[sessionId] ?? [];
      return {
        messagesBySession: {
          ...state.messagesBySession,
          [sessionId]: views.filter((view) => !staleIds.has(view.id)),
        },
      };
    });
    if (get().currentSessionId === sessionId) syncLegacyMessages(sessionId);
    const last = stale[stale.length - 1][1];
    set({
      lastFailedSend: {
        content: last.content,
        targetRole: last.targetRole,
        requestId: last.requestId,
      },
    });
    setError("消息发送未确认，请重试");
  }

  /** 发送失败：精确删除这条本地乐观消息（不能等 Run 收尾按内容对账，会误删同内容的重试）。 */
  function rollbackOptimisticMessage(sessionId: string, localId: string): void {
    pendingOptimistic.delete(localId);
    set((state) => ({
      messagesBySession: {
        ...state.messagesBySession,
        [sessionId]: (state.messagesBySession[sessionId] ?? []).filter(
          (view) => view.id !== localId
        ),
      },
    }));
    if (get().currentSessionId === sessionId) syncLegacyMessages(sessionId);
  }

  /** 收到 Run 回执：把本地乐观消息绑定到该 Run，供收尾时判断「是否真的没送到」。 */
  function bindOptimisticRun(localId: string, runId: string): void {
    const entry = pendingOptimistic.get(localId);
    if (entry) pendingOptimistic.set(localId, { ...entry, runId });
  }

  function nextSeq(sessionId: string): number {
    const views = get().messagesBySession[sessionId] ?? [];
    return (
      views.reduce(
        (max, view) => (typeof view.seq === "number" && view.seq > max ? view.seq : max),
        0
      ) + 1
    );
  }

  /** 已加载消息里的最小 seq（忽略缺失 seq 的本地消息） */
  function minMessageSeq(views: readonly MessageView[]): number | null {
    let earliest: number | null = null;
    for (const view of views) {
      if (typeof view.seq !== "number" || !Number.isFinite(view.seq)) continue;
      if (earliest === null || view.seq < earliest) earliest = view.seq;
    }
    return earliest;
  }

  function findMessage(sessionId: string, messageId: string): MessageView | undefined {
    return (get().messagesBySession[sessionId] ?? []).find((view) => view.id === messageId);
  }

  /** 追加本地乐观用户消息，返回 localId 与本次幂等 requestId（服务端回执确认前一直保留） */
  function appendOptimisticUserMessage(
    sessionId: string,
    content: string,
    targetRole: Role | "all" = "all",
    requestId: string = newRequestId()
  ): { localId: string; requestId: string } {
    const state = get();
    const localId = `${LOCAL_MESSAGE_PREFIX}${newRequestId()}`;
    const view: MessageView = {
      id: localId,
      session_id: sessionId,
      seq: nextSeq(sessionId),
      sender_kind: "human",
      role_code: null,
      stage: phaseToStage(state.phase),
      content,
      status: "draft",
      run_id: null,
      audit_id: null,
      created_at: new Date().toISOString(),
    };
    mergeMessages(sessionId, [view]);
    pendingOptimistic.set(localId, {
      sessionId,
      content,
      targetRole,
      requestId,
      runId: null,
    });
    set({ streamingContent: "", error: null });
    return { localId, requestId };
  }

  return {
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
  };
}
