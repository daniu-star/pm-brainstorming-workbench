"use client";

import { useEffect, useState } from "react";
import { useSessionStore } from "@/store/sessionStore";
import { displayChatError, latestChatFailure, latestPartialBrainstormRun, queuedRunHint } from "@/lib/chatNotices";
import { shouldShowStartDiscussion } from "@/lib/phaseRouter";
import { DiscussionRoster } from "./DiscussionRoster";
import { MessageList } from "./MessageList";
import { RoleSelector } from "./RoleSelector";
import { InputBox } from "./InputBox";
import { InterviewBanner } from "./InterviewBanner";

export function ChatPanel({ isWorkbenchSide = false }: { isWorkbenchSide?: boolean } = {}) {
  const {
    phase,
    v2Phase,
    runs,
    currentSessionId,
    error,
    clearError,
    messages,
    messagesBySession,
    lastFailedSend,
    clearLastFailedSend,
    lastFailedRunId,
    retryFailedRun,
    sendMessage,
    isStreaming,
    streamingRole,
  } = useSessionStore();

  // 「开始讨论」的 once 守卫：点击后在回执到达（runs 出现 brainstorm）前禁用，防止重复提交
  const [discussionRequested, setDiscussionRequested] = useState(false);
  // 部分成功提示条被用户手动关闭的 Run（按 runId 记，换会话/换 Run 自动重新出现）
  const [dismissedPartialRunId, setDismissedPartialRunId] = useState<string | null>(null);
  // 排队计时：只在真的有 queued Run 时才启动定时器（5s tick），避免无意义重渲染
  const [queuedNowMs, setQueuedNowMs] = useState(() => Date.now());
  // 提示条折叠：默认只露出最上面一条，其余收进「展开」，避免三块横幅吃掉对话视口
  const [noticesOpen, setNoticesOpen] = useState(false);

  useEffect(() => {
    setDiscussionRequested(false);
    setDismissedPartialRunId(null);
  }, [currentSessionId]);

  useEffect(() => {
    // 请求失败时解除守卫，允许重试；成功后由 runs / 消息证据接管（横幅自然消失）
    if (error) setDiscussionRequested(false);
  }, [error]);

  const retrySend = () => {
    if (!lastFailedSend || isStreaming) return;
    const { content, targetRole, requestId } = lastFailedSend;
    clearLastFailedSend();
    // 复用首次的 request_id：同一 Idempotency-Key 让后端把重试识别为同一条命令（FE-03）
    sendMessage(content, targetRole, requestId ? { requestId } : undefined);
  };

  // 澄清结束进入脑暴后，尚无 brainstorm 产物时给一个显式的「开始讨论」入口，
  // 不点按钮就不会发请求（避免页面一进来就自动开跑）。
  // 产物判断以持久化消息为准（刷新后 runs 为空，仅靠内存会在 F5 后重复开 Run）。
  const sessionMessages = currentSessionId
    ? messagesBySession[currentSessionId] ?? []
    : [];
  // 失败 Run 不算「已有脑暴产物」：否则 401/超时后「开始讨论」会被永久隐藏，
  // 而空态文案仍在提示点这个不存在的按钮（CHAT-01）。
  const hasBrainstormRun = Object.values(runs).some(
    (run) => run.sessionId === currentSessionId && run.action === "brainstorm" && run.status !== "failed"
  );
  // 脑暴 Run 失败：错误条给「重试上一步」，复用 store.retryFailedRun（backend retry_run 支持）
  const chatFailure = latestChatFailure(runs, currentSessionId);
  const failedBrainstormRunId = (() => {
    if (!chatFailure) return null;
    const run = runs[chatFailure.runId];
    return run?.action === "brainstorm" ? chatFailure.runId : null;
  })();
  const retryBrainstorm = async () => {
    if (!failedBrainstormRunId || isStreaming) return;
    setDiscussionRequested(true);
    try {
      // retryFailedRun 失败时返回 false（store 已写 error）：保留错误条与按钮，
      // 不能 clearError 把刚写入的失败原因抹掉（FE-DX-01 / CHAT-02）。
      const ok = await retryFailedRun(failedBrainstormRunId);
      if (ok) clearError();
      else setDiscussionRequested(false);
    } catch {
      // 失败原因由 store 写回 error / runs，错误条保留可再次重试
      setDiscussionRequested(false);
    }
  };
  // 部分成功的脑暴 Run：有专家本轮失败（AC-14），给「重试失败专家」入口；
  // 它不是失败，不能塞进错误条（会显示空错误文案），单独用琥珀色提示条。
  const hasQueuedRun = Object.values(runs).some(
    (run) => run.sessionId === currentSessionId && run.status === "queued"
  );
  useEffect(() => {
    if (!hasQueuedRun) return;
    setQueuedNowMs(Date.now());
    const timer = setInterval(() => setQueuedNowMs(Date.now()), 5000);
    return () => clearInterval(timer);
  }, [hasQueuedRun]);
  // Worker 没起来时命令会一直排队：超过 45s 明确提示可执行的启动命令
  const queuedHint = queuedRunHint(runs, currentSessionId, { nowMs: queuedNowMs });

  const partialBrainstormRunId = latestPartialBrainstormRun(runs, currentSessionId);
  const showPartialBrainstorm =
    partialBrainstormRunId !== null && partialBrainstormRunId !== dismissedPartialRunId;
  const retryPartialBrainstorm = async () => {
    if (!partialBrainstormRunId || isStreaming) return;
    try {
      // 成功时 Run 状态离开 partial_succeeded，提示条自然消失；失败时保留以便再试
      await retryFailedRun(partialBrainstormRunId);
    } catch {
      // 失败原因由 store 写回 error / runs，提示条保留可再次重试
    }
  };
  const showStartDiscussion = shouldShowStartDiscussion({
    v2Phase,
    phase,
    hasBrainstormRun,
    messages: sessionMessages,
  });

  const requestDiscussion = () => {
    if (discussionRequested || isStreaming) return;
    setDiscussionRequested(true);
    sendMessage("开始讨论", "all");
  };

  const auditing = v2Phase ? v2Phase === "auditing" : phase === "interview";
  const chatTitle = v2Phase
    ? v2Phase === "auditing"
      ? "AI 审计官"
      : v2Phase === "audit_completed"
        ? "审计已完成"
        : v2Phase === "clarifying"
          ? "产品教练 · 思路梳理"
          : "产品脑暴群聊"
    : phase === "interview"
      ? "AI 面试官"
      : phase === "coach"
        ? "产品教练 · 思路梳理"
        : "产品脑暴群聊";

  // 刷新后 store.error 已经清空，但失败原因可以从后端恢复（见 store.hydrateFailedRun）：
  // 同一条错误条渲染「上次任务失败原因」，否则用户只看到消息没有回复（CHAT-03）。
  const displayError = displayChatError(error, runs, currentSessionId);

  const noticeItems: string[] = [];
  if (displayError) noticeItems.push(displayError);
  if (queuedHint) noticeItems.push(queuedHint);
  const noticeTotal = noticeItems.length + (showStartDiscussion ? 1 : 0) + (showPartialBrainstorm ? 1 : 0);

  return (
    <div className="warm-pane flex flex-col h-full min-h-0">
      {/* Chat header — group name */}
      <div className="h-11 border-b border-[color:rgba(255,228,196,0.10)] flex items-center px-5 shrink-0">
        <span className="text-sm font-medium text-[color:var(--v-t2)]">
          {chatTitle}
        </span>
        <span className="ml-auto text-[15px] text-[color:var(--v-t3)]">
          {messages.length} 条消息
        </span>
      </div>

      {/* 工作台左轨已有八席名册；这里只在审计/画布等独立场景显示紧凑名册，避免同屏两套头像 */}
      {!auditing && !isWorkbenchSide ? <DiscussionRoster activeRole={isStreaming ? streamingRole : null} compact /> : null}

      {noticeTotal > 1 ? (
        <div className="mx-4 mt-2 flex items-center gap-2 text-[13px] text-[var(--v-t3)]">
          <span className="tabular-nums">{`${noticeTotal} 条状态提示`}</span>
          <button
            type="button"
            onClick={() => setNoticesOpen((v) => !v)}
            aria-expanded={noticesOpen}
            className="js-notice-toggle min-h-11 px-2 text-[13px] text-[var(--v-t3)] underline-offset-2 hover:text-[var(--v-t2)] hover:underline"
          >
            {noticesOpen ? "收起" : "展开"}
          </button>
        </div>
      ) : null}

      <div className={noticeTotal > 1 && !noticesOpen ? "hidden" : "contents"}>
      {displayError && (
        <div
          role="alert"
          className="mx-4 mt-2 flex items-center gap-2 rounded-[6px] border border-[rgba(196,87,74,0.22)] bg-[rgba(196,87,74,0.07)] px-3 py-1.5 text-[13px] leading-[1.5] text-[color:var(--v-danger)]"
        >
          <span className="min-w-0 flex-1 break-words">{displayError}</span>
          <span className="flex shrink-0 items-center gap-1">
            {failedBrainstormRunId ? (
              <button type="button"
                onClick={() => void retryBrainstorm()}
                disabled={isStreaming}
                className="min-h-[44px] px-2 text-xs font-medium text-[#e0a49c] underline underline-offset-2 hover:text-red-100 disabled:cursor-not-allowed disabled:opacity-70"
              >
                重试上一步
              </button>
            ) : null}
            <button type="button"
              onClick={clearError}
              aria-label="关闭错误提示"
              className="text-[#e0a49c] hover:text-[#e0a49c] ml-2 shrink-0 min-h-[44px] min-w-[44px] flex items-center justify-center"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
          </span>
        </div>
      )}

      {lastFailedSend && !isStreaming && (
        <div className="mx-4 mt-2 flex items-center gap-2 rounded-[6px] border border-[rgba(224,135,37,0.22)] bg-[rgba(224,135,37,0.07)] px-3 py-1.5 text-[13px] leading-[1.5] text-[color:var(--v-amber)]">
          <span className="truncate">
            发送失败{lastFailedSend.content ? `：${lastFailedSend.content.slice(0, 24)}${lastFailedSend.content.length > 24 ? "…" : ""}` : ""}
          </span>
          <span className="flex items-center gap-1 shrink-0">
            <button type="button"
              onClick={retrySend}
              className="min-h-[44px] px-3 text-xs font-medium text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)] underline underline-offset-2"
            >
              重试
            </button>
            <button type="button"
              onClick={clearLastFailedSend}
              aria-label="放弃重试"
              className="min-h-[44px] min-w-[40px] flex items-center justify-center text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)]"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
          </span>
        </div>
      )}

      {queuedHint && (
        <div
          role="status"
          className="mx-4 mt-2 rounded-[6px] border border-[color:var(--v-line-soft)] bg-[rgba(255,255,255,0.04)] px-3 py-1.5 text-[13px] leading-[1.5] text-[color:var(--v-t3)] break-words"
        >
          {queuedHint}
        </div>
      )}

      {showPartialBrainstorm && (
        <div className="mx-4 mt-2 flex items-center gap-2 rounded-[6px] border border-[rgba(224,135,37,0.22)] bg-[rgba(224,135,37,0.07)] px-3 py-1.5 text-[13px] leading-[1.5] text-[color:var(--v-amber)]">
          <span className="min-w-0 flex-1 break-words">有专家本轮失败，可重试失败专家补齐</span>
          <span className="flex shrink-0 items-center gap-1">
            <button type="button"
              onClick={() => void retryPartialBrainstorm()}
              disabled={isStreaming}
              className="min-h-[44px] px-3 text-xs font-medium text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)] underline underline-offset-2 disabled:cursor-not-allowed disabled:opacity-70"
            >
              重试失败专家
            </button>
            <button type="button"
              onClick={() => setDismissedPartialRunId(partialBrainstormRunId)}
              aria-label="关闭部分失败提示"
              className="min-h-[44px] min-w-[40px] flex items-center justify-center text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)]"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
          </span>
        </div>
      )}

      {showStartDiscussion && (
        <div className="mx-4 mt-2 flex flex-wrap items-center gap-2 rounded-[6px] border border-[color:var(--v-line-soft)] bg-transparent px-3 py-1.5">
          <span className="text-xs text-[color:var(--v-t2)]">简报已就绪，八位专家可以开始讨论了。</span>
          <button type="button"
            onClick={requestDiscussion}
            disabled={isStreaming || discussionRequested}
            className="ml-auto inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.25)] px-3 text-xs font-medium text-[color:var(--v-teal-lit)] transition-colors hover:bg-[rgba(48,107,127,0.35)] disabled:cursor-not-allowed disabled:opacity-70"
          >
            {discussionRequested ? "提交中…" : "开始讨论"}
          </button>
        </div>
      )}

      {auditing || v2Phase === "audit_completed" || (!v2Phase && phase === "interview") ? (
        <InterviewBanner />
      ) : null}

      </div>

      <MessageList />

      {phase === "brainstorm" && messages.length > 0 && <RoleSelector />}

      <InputBox />
    </div>
  );
}
