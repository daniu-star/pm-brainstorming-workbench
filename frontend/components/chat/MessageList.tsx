"use client";

import { useEffect, useMemo, useRef } from "react";
import { useSessionStore } from "@/store/sessionStore";
import { MessageBubble } from "./MessageBubble";
import { DiscussionRound } from "./DiscussionRound";
import { BrainIcon, getRoleAvatarSrc } from "@/components/icons";
import { ROLES } from "@/lib/types";
import type { Message } from "@/lib/types";
import type { MessageStage, MessageView } from "@/lib/contracts.generated";

const NEAR_BOTTOM_PX = 80;

/** v2 MessageStage 的中文标签 */
const STAGE_LABELS: Record<MessageStage, string> = {
  clarify: "澄清",
  brainstorm: "脑暴",
  audit: "审计",
  system: "系统",
};

const STAGE_COLORS: Record<MessageStage, string> = {
  clarify: "text-[color:var(--v-t2)] border-[rgba(206,224,242,0.24)] bg-transparent",
  brainstorm: "text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.30)] bg-[rgba(78,143,168,0.10)]",
  audit: "text-[#e0a49c] border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)]",
  system: "text-[color:var(--v-t3)] border-[rgba(110,125,139,0.40)] bg-[rgba(183,205,229,0.20)]",
};

/** RoleCode → 展示名（同时作为 MessageBubble 的 role_name，兼容 ROLE_MAP 中文别名） */
const ROLE_CODE_LABELS: Record<string, string> = {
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

function roleDisplayName(role: string | null | undefined): string {
  if (!role) return "";
  return ROLE_CODE_LABELS[role] ?? role;
}

interface DisplayItem {
  /** 稳定 key：v2 用 message_id，legacy 用序号 */
  key: string;
  message: Message;
  stage?: MessageStage;
  roleCode?: string;
  /** 同一条 run 产出的消息共享 run_id：脑暴按轮折叠靠它 */
  runId?: string | null;
  /** 流式占位（尚未完成的消息） */
  draft?: boolean;
}

type Row =
  | { kind: "single"; key: string; item: DisplayItem }
  | { kind: "round"; key: string; items: DisplayItem[] };

function viewToMessage(view: MessageView): Message {
  const isHuman = view.sender_kind === "human";
  return {
    role: isHuman ? "user" : "assistant",
    content: view.content,
    ...(isHuman ? {} : { role_name: roleDisplayName(view.role_code) }),
  };
}

export function MessageList() {
  const {
    messages,
    messagesBySession,
    messagePages,
    earlierLoading,
    loadEarlierMessages,
    currentSessionId,
    isStreaming,
    streamingContent,
    streamingRole,
    streamingMessageId,
  } = useSessionStore();

  const containerRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const isAtBottomRef = useRef(true);

  // v2 消息（按 session 隔离）；v2 不可用时回退旧 messages 数组
  const sessionViews = currentSessionId ? messagesBySession[currentSessionId] : undefined;
  const useV2 = Array.isArray(sessionViews) && sessionViews.length > 0;

  const pageState = currentSessionId ? messagePages[currentSessionId] : undefined;
  const hasEarlier = Boolean(useV2 && pageState?.hasEarlier);
  const earlierCount =
    hasEarlier && pageState?.earliestSeq ? pageState.earliestSeq - 1 : 0;
  const loadingEarlier = Boolean(currentSessionId && earlierLoading?.[currentSessionId]);

  const items = useMemo<DisplayItem[]>(() => {
    if (useV2) {
      const seen = new Set<string>();
      const list: DisplayItem[] = [];
      for (const view of sessionViews as MessageView[]) {
        // 消息按 message_id 去重（store 已合并，这里做防御性兜底）
        if (!view || !view.id || seen.has(view.id)) continue;
        seen.add(view.id);
        if (view.sender_kind === "system") continue;
        list.push({
          key: view.id,
          message: viewToMessage(view),
          stage: view.stage,
          roleCode: view.role_code,
          runId: view.run_id,
          draft: view.status === "draft",
        });
      }
      return list;
    }
    return messages.map((msg, index) => ({
      key: `legacy-${index}`,
      message: msg,
    }));
  }, [useV2, sessionViews, messages]);

  // 同一 run 的脑暴消息收成「一轮讨论」，只有一条的仍按单条气泡展示
    const rows = useMemo<Row[]>(() => {
    const out: Row[] = [];
    for (const item of items) {
      const prev = out[out.length - 1];
      const groupable = item.stage === "brainstorm" && Boolean(item.runId) && item.draft !== true;
      if (groupable && prev && prev.kind === "round" && prev.items[0].runId === item.runId) {
        prev.items.push(item);
      } else if (groupable) {
        out.push({ kind: "round", key: `round-${item.runId}`, items: [item] });
      } else {
        out.push({ kind: "single", key: item.key, item });
      }
    }
    return out.map((row) =>
      row.kind === "round" && row.items.length < 2
        ? { kind: "single" as const, key: row.items[0].key, item: row.items[0] }
        : row
    );
  }, [items]);

  // 流式占位：同一 message_id 出现时替换而非追加
  const streamingItem = useMemo<DisplayItem | null>(() => {
    if (!isStreaming || !streamingContent) return null;
    if (streamingMessageId && items.some((item) => item.key === streamingMessageId)) return null;
    return {
      key: streamingMessageId ? `streaming-${streamingMessageId}` : "streaming-placeholder",
      message: {
        role: "assistant",
        content: streamingContent,
        ...(streamingRole ? { role_name: roleDisplayName(streamingRole) } : {}),
      },
      draft: true,
    };
  }, [isStreaming, streamingContent, streamingMessageId, streamingRole, items]);

  function handleScroll() {
    const el = containerRef.current;
    if (!el) return;
    isAtBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX;
  }

  useEffect(() => {
    if (isAtBottomRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [items.length, streamingContent]);

  const rendered = streamingItem ? [...items, streamingItem] : items;
  const showTyping = isStreaming && !streamingContent;
  const isLoading = isStreaming && showTyping;

  if (rendered.length === 0 && !isLoading) {
    return (
      <div className="flex-1 flex flex-col min-h-0">
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center px-8 max-w-md">
            <div className="mb-5 flex justify-center">
              <BrainIcon size={56} className="text-[color:var(--v-dim)]" />
            </div>
            <h3 className="text-lg font-medium text-[color:var(--v-t2)] mb-1.5">准备开始脑暴</h3>
            <p className="text-sm text-[color:var(--v-t3)] leading-relaxed">
              还没有消息。可以先在下方补充想法；简报就绪后，八位角色会按问题自动分配发言人，在这里依次发言
            </p>
            <div className="mt-6 flex items-center justify-center gap-3">
              {ROLES.map((r) => (
                <div key={r.id} className="flex flex-col items-center gap-1.5">
                  <div
                    className="w-10 h-10 rounded-full overflow-hidden bg-[var(--v-card)]"
                    style={{ border: "1px solid rgba(206,224,242,0.22)" }}
                  >
                    <img
                      src={getRoleAvatarSrc(r.id)}
                      alt={r.name}
                      loading="lazy"
                      className="w-full h-full object-cover"
                    />
                  </div>
                  <span className="text-[15px] text-[color:var(--v-t3)]">{r.name}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 z-20 h-[30px] bg-[linear-gradient(180deg,rgba(43,36,28,1)_0,rgba(43,36,28,1)_19px,rgba(43,36,28,0.55)_25px,rgba(43,36,28,0)_30px)]"
      />
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="min-h-0 flex-1 overflow-y-auto px-2 pb-3 pt-5"
        aria-live="polite"
        aria-busy={isStreaming}
      >
      <div className="space-y-1 px-1">
        {hasEarlier ? (
          <div className="flex justify-center mb-2">
            <button type="button" onClick={() => void loadEarlierMessages()} disabled={loadingEarlier} className="text-xs text-[color:var(--v-t3)] bg-[var(--v-card)] px-3 py-1.5 rounded-full border border-[color:var(--v-line)] hover:text-[color:var(--v-t2)] disabled:opacity-70 disabled:cursor-not-allowed">
              {loadingEarlier
                ? "加载中…"
                : earlierCount > 0
                  ? `加载更早（还有 ${earlierCount} 条）`
                  : "加载更早"}
            </button>
          </div>
        ) : null}
        <div className="flex justify-center mb-3">
          <span className="text-xs text-[color:var(--v-t3)] bg-[rgba(163,190,219,0.07)] px-3 py-1 rounded-full border border-[color:var(--v-line-soft)]">
            讨论开始
          </span>
        </div>

        {rows.map((row, index) => {
          if (row.kind === "round") {
            const roundNumber =
              rows.slice(0, index + 1).filter((entry) => entry.kind === "round").length;
            const isLive = isStreaming && index === rows.length - 1;
            return (
              <div key={row.key} className="msg-enter py-0.5">
                <DiscussionRound
                  roundNumber={roundNumber}
                  live={isLive}
                  items={row.items.map((entry) => ({
                    key: entry.key,
                    message: entry.message,
                    roleCode: entry.roleCode,
                  }))}
                />
              </div>
            );
          }
          const item = row.item;
          const prevRow = index > 0 ? rows[index - 1] : undefined;
          const prevStage = prevRow && prevRow.kind === "single" ? prevRow.item.stage : undefined;
          const showStage = item.stage && item.stage !== prevStage;
          const isCopyDraft = item.draft === true;
          return (
            <div key={row.key} className="msg-enter">
              {showStage && item.stage ? (
                <div className="flex px-1 mb-1.5 mt-2">
                  <span
                    className={`text-[15px] leading-none px-2 py-1 rounded-full border ${
                      STAGE_COLORS[item.stage] ?? "text-[color:var(--v-t3)] border-[rgba(110,125,139,0.40)]"
                    }`}
                  >
                    {STAGE_LABELS[item.stage] ?? item.stage}
                  </span>
                </div>
              ) : null}
              <MessageBubble message={item.message} isStreaming={isCopyDraft} />
            </div>
          );
        })}

        {isLoading ? (
          <div className="flex gap-3 mb-4 px-1">
            <div className="w-9 h-9 rounded-full border border-[color:var(--v-line)] bg-[var(--v-card)] flex items-center justify-center shrink-0 mt-0.5">
              <span className="text-[15px] text-[color:var(--v-t3)]">…</span>
            </div>
            <div className="flex items-center gap-2 pt-2">
              <div className="flex items-center gap-1">
                <span className="w-1.5 h-1.5 bg-[rgba(154,166,178,1)] rounded-full typing-dot" style={{ animationDelay: "0ms" }} />
                <span className="w-1.5 h-1.5 bg-[rgba(154,166,178,1)] rounded-full typing-dot" style={{ animationDelay: "150ms" }} />
                <span className="w-1.5 h-1.5 bg-[rgba(154,166,178,1)] rounded-full typing-dot" style={{ animationDelay: "300ms" }} />
              </div>
              <span className="text-xs text-[color:var(--v-t3)]">
                {streamingRole ? `${roleDisplayName(streamingRole)} 正在输入...` : "思考中..."}
              </span>
            </div>
          </div>
        ) : null}

        <div ref={bottomRef} />
        </div>
      </div>
    </div>
  );
}
