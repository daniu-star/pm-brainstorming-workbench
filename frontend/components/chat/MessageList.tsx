"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSessionStore } from "@/store/sessionStore";
import { MessageBubble } from "./MessageBubble";
import { DiscussionRound } from "./DiscussionRound";
import { BrainIcon, getRoleAvatarSrc } from "@/components/icons";
import { ROLES } from "@/lib/types";
import type { Message } from "@/lib/types";
import type { MessageStage, MessageView } from "@/lib/contracts.generated";

const NEAR_BOTTOM_PX = 120;
/** 自动跟底的合并间隔：流式 token 再密，也最多每 80ms 滚动一次。 */
const AUTO_SCROLL_MIN_INTERVAL_MS = 80;
/** 读屏播报只取最后一条的短文本，避免整段汇报。 */
const LIVE_ANNOUNCE_MAX_CHARS = 60;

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

interface CachedDisplayItem {
  signature: string;
  item: DisplayItem;
}

/** 只覆盖会改变展示结果的字段：流式 token 只更新正在生成的那条，其余消息的签名不变。 */
function displaySignature(view: MessageView): string {
  return [
    view.id,
    view.sender_kind,
    view.role_code ?? "",
    view.stage ?? "",
    view.run_id ?? "",
    view.content,
    view.status,
  ].join("\u0000");
}

/** 读屏播报用的短文本：压掉换行与多余空白，超长截断。 */
function briefText(content: string, max = LIVE_ANNOUNCE_MAX_CHARS): string {
  const text = content.replace(/\s+/g, " ").trim();
  if (text.length <= max) return text;
  return `${text.slice(0, max)}…`;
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
  const isAtBottomRef = useRef(true);
  // 低噪声读屏播报：只在「新回复落地」时更新一行短文本，流式逐 token 期间不更新。
  const [liveAnnouncement, setLiveAnnouncement] = useState("");
  const lastAnnouncedKeyRef = useRef<string | null>(null);
  const announcedSessionRef = useRef<string | null>(currentSessionId ?? null);
  // 按 id 复用未变化消息的 DisplayItem / Message 引用，React.memo 才能真正跳过重渲染。
  const displayCacheRef = useRef(new Map<string, CachedDisplayItem>());
  const rafIdRef = useRef<number | null>(null);
  const scrollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastFollowAtRef = useRef(0);

  // v2 消息（按 session 隔离）；v2 不可用时回退旧 messages 数组
  const sessionViews = currentSessionId ? messagesBySession[currentSessionId] : undefined;
  const useV2 = Array.isArray(sessionViews) && sessionViews.length > 0;

  const pageState = currentSessionId ? messagePages[currentSessionId] : undefined;
  const hasEarlier = Boolean(useV2 && pageState?.hasEarlier);
  const earlierCount =
    hasEarlier && pageState?.earliestSeq ? pageState.earliestSeq - 1 : 0;
  const loadingEarlier = Boolean(currentSessionId && earlierLoading?.[currentSessionId]);

  const items = useMemo<DisplayItem[]>(() => {
    const cache = displayCacheRef.current;
    const nextCache = new Map<string, CachedDisplayItem>();
    const keep = (view: MessageView): DisplayItem => {
      const signature = displaySignature(view);
      const cached = cache.get(view.id);
      const item: DisplayItem =
        cached && cached.signature === signature
          ? cached.item
          : {
              key: view.id,
              message: viewToMessage(view),
              stage: view.stage,
              roleCode: view.role_code,
              runId: view.run_id,
              draft: view.status === "draft",
            };
      nextCache.set(view.id, { signature, item });
      return item;
    };
    let list: DisplayItem[];
    if (useV2) {
      const seen = new Set<string>();
      list = [];
      for (const view of sessionViews as MessageView[]) {
        // 消息按 message_id 去重（store 已合并，这里做防御性兜底）
        if (!view || !view.id || seen.has(view.id)) continue;
        seen.add(view.id);
        if (view.sender_kind === "system") continue;
        list.push(keep(view));
      }
    } else {
      list = messages.map((msg, index) => ({
        key: `legacy-${index}`,
        message: msg,
      }));
    }
    displayCacheRef.current = nextCache;
    return list;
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

  const rendered = streamingItem ? [...items, streamingItem] : items;
  const showTyping = isStreaming && !streamingContent;
  const isLoading = isStreaming && showTyping;

  function handleScroll() {
    const el = containerRef.current;
    if (!el) return;
    isAtBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX;
  }

  const cancelScheduledFollow = useCallback(() => {
    if (rafIdRef.current !== null) {
      if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(rafIdRef.current);
      rafIdRef.current = null;
    }
    if (scrollTimerRef.current !== null) {
      clearTimeout(scrollTimerRef.current);
      scrollTimerRef.current = null;
    }
  }, []);

  /**
   * 自动跟底：rAF + 80ms 合并，流式 token 再密也只滚一次；
   * 用 `scrollTop = scrollHeight` 直接落底（不用 smooth），避免每个 token 重置动画。
   */
  const scheduleFollowBottom = useCallback(() => {
    if (rafIdRef.current !== null || scrollTimerRef.current !== null) return;
    const run = () => {
      rafIdRef.current = null;
      if (!isAtBottomRef.current) return;
      const el = containerRef.current;
      if (!el) return;
      lastFollowAtRef.current = Date.now();
      el.scrollTop = el.scrollHeight;
    };
    const delay = Math.max(0, AUTO_SCROLL_MIN_INTERVAL_MS - (Date.now() - lastFollowAtRef.current));
    const scheduleFrame = () => {
      if (typeof requestAnimationFrame === "function") {
        rafIdRef.current = requestAnimationFrame(run);
      } else {
        run();
      }
    };
    if (delay > 0) {
      scrollTimerRef.current = setTimeout(() => {
        scrollTimerRef.current = null;
        scheduleFrame();
      }, delay);
    } else {
      scheduleFrame();
    }
  }, []);

  // 会话切换：恢复「跟随底部」，避免上一个会话的滚动位置让新会话停在顶部。
  useEffect(() => {
    isAtBottomRef.current = true;
    cancelScheduledFollow();
    const el = containerRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [currentSessionId, cancelScheduledFollow]);

  // 新消息 / 流式内容更新：只有用户停在底部附近（<120px）才自动跟随。
  // 依赖完整的 items（而不只是 items.length）：同一条流式草稿的内容增长也会触发跟底。
  useEffect(() => {
    if (isAtBottomRef.current) scheduleFollowBottom();
  }, [items, streamingContent, isLoading, scheduleFollowBottom]);

  useEffect(() => cancelScheduledFollow, [cancelScheduledFollow]);

  // 低噪声读屏播报：流式逐 token 期间不更新 live region；只在一条助手消息落地后播报
  // 一次「新回复：角色：短文本」。用户自己的消息与「加载更早」不播报。
  const streamingDraftActive = isStreaming && (streamingContent.length > 0 || isLoading);
  const lastItem = items.length > 0 ? items[items.length - 1] : null;
  const lastItemKey = lastItem?.key ?? null;
  useEffect(() => {
    const sessionKey = currentSessionId ?? null;
    if (announcedSessionRef.current !== sessionKey) {
      // 切会话：先把当前最后一条记为已读，避免把上一个会话的尾巴播报出来。
      announcedSessionRef.current = sessionKey;
      lastAnnouncedKeyRef.current = lastItemKey;
      setLiveAnnouncement("");
      return;
    }
    if (streamingDraftActive) return;
    if (!lastItemKey) {
      lastAnnouncedKeyRef.current = null;
      return;
    }
    if (lastAnnouncedKeyRef.current === lastItemKey) return;
    lastAnnouncedKeyRef.current = lastItemKey;
    if (!lastItem || lastItem.message.role !== "assistant") return;
    const brief = briefText(lastItem.message.content ?? "");
    if (!brief) return;
    const who = lastItem.message.role_name ? `${lastItem.message.role_name}：` : "";
    setLiveAnnouncement(`新回复：${who}${brief}`);
  }, [currentSessionId, streamingDraftActive, lastItem, lastItemKey]);

  const isEmpty = rendered.length === 0 && !isLoading;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      {/* 独立 live region：不挂在整个滚动容器上，读屏不会每来一个 token 就重读整段历史 */}
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {liveAnnouncement}
      </div>
      {isEmpty ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex flex-1 items-center justify-center">
            <div className="text-center px-8 max-w-md">
              <div className="mb-5 flex justify-center">
                <BrainIcon size={56} className="text-[color:var(--v-dim)]" />
              </div>
              <h3 className="text-lg font-medium text-[color:var(--v-t2)] mb-1.5">准备开始脑暴</h3>
              <p className="text-sm text-[color:var(--v-t3)] leading-relaxed">
                还没有消息。可以先在下方补充想法；简报就绪后，八席会按问题自动分配发言人，在这里依次发言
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
      ) : (
        <>
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-0 top-0 z-20 h-[30px] bg-[linear-gradient(180deg,rgba(43,36,28,1)_0,rgba(43,36,28,1)_19px,rgba(43,36,28,0.55)_25px,rgba(43,36,28,0)_30px)]"
          />
          <div
            ref={containerRef}
            onScroll={handleScroll}
            className="min-h-0 flex-1 overflow-y-auto px-2 pb-3 pt-5"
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

        </div>
          </div>
        </>
      )}
    </div>
  );
}
