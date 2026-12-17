"use client";

import { useCallback, useEffect, useMemo, useRef, useState, Suspense, useSyncExternalStore } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useSessionStore } from "@/store/sessionStore";
import {
  getMessagesError,
  retryHydrateMessages,
  subscribeMessagesError,
} from "@/store/sessionHydration";
import { Chrome } from "@/components/layout/Chrome";
import { LeadBar } from "@/components/nav/LeadBar";
import { ChatPanel } from "@/components/chat/ChatPanel";
import { CanvasPanel } from "@/components/canvas/CanvasPanel";
import { BriefCard } from "@/components/brief/BriefCard";
import { SharePanel } from "@/components/share/SharePanel";
import { ROLES } from "@/lib/types";
import { getRoleAvatarSrc } from "@/components/icons";
import { useRevealOnScroll } from "@/lib/interaction";
import { leadFromSession } from "@/lib/lead";
import { canManageShares, getCurrentEmail } from "@/lib/shares";

type MobileTab = "chat" | "brief" | "canvas";

/** 左轨八席：谁在讲就把谁放大到 54px，其余停在 42px。 */
function SeatRail({
  speakingRole,
  messages,
}: {
  speakingRole: string | null;
  messages: { role_name?: string }[];
}) {
  const spoke = useMemo(() => {
    const set = new Set<string>();
    for (const m of messages) if (m.role_name) set.add(m.role_name);
    return set;
  }, [messages]);

  return (
    <aside className="hidden w-[170px] shrink-0 xl:block" aria-label="八席">
      <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-t4)]">SEATS · 8</p>
      <ul className="mt-6 grid grid-cols-2 gap-x-3 gap-y-7" data-hover-group>
        {ROLES.map((role) => {
          const active = speakingRole === role.name || speakingRole === role.id;
          const spoken = spoke.has(role.name);
          return (
            <li key={role.id} data-hover-item className="group/seat relative">
              <span
                className="relative block overflow-hidden rounded-full transition-all duration-200"
                style={{
                  width: active ? 54 : 42,
                  height: active ? 54 : 42,
                  boxShadow: active
                    ? "0 0 0 2px var(--v-amber-2), 0 0 22px rgba(224,135,37,0.34)"
                    : spoken
                      ? "0 0 0 1px rgba(255,255,255,0.22)"
                      : "0 0 0 1px rgba(255,255,255,0.10)",
                  opacity: active || spoke.size === 0 ? 1 : spoken ? 1 : 0.55,
                }}
              >
                <img
                  src={getRoleAvatarSrc(role.id)}
                  alt=""
                  width={54}
                  height={54}
                  loading="lazy"
                  className="size-full object-cover"
                />
              </span>
              <span className="sr-only">{role.name}</span>
              <span
                data-hover-caption
                className="pointer-events-none absolute left-0 top-[48px] whitespace-nowrap text-[13px] leading-none text-[color:var(--v-t3)]"
              >
                {role.name}
              </span>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}

function WorkbenchContent() {
  useRevealOnScroll();
  const params = useParams();
  const router = useRouter();
  const {
    sessionId,
    loadSession,
    abortStream,
    unsubscribe,
    sessionView,
    sessionLoading,
    error,
    legacyMode,
    phase,
    messages,
    streamingRole,
  } = useSessionStore();
  const v2Phase = useSessionStore((state) => state.v2Phase);
  const productState = useSessionStore((state) => state.productState);
  const loops = useSessionStore((state) => state.loops);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [mobileTab, setMobileTab] = useState<MobileTab>("chat");
  const [myEmail, setMyEmail] = useState<string | null>(null);
  const [shareOpen, setShareOpen] = useState(false);
  const [canvasOpen, setCanvasOpen] = useState(false);
  const [messagesRetrying, setMessagesRetrying] = useState(false);
  const canvasDialogRef = useRef<HTMLDivElement>(null);
  const canvasReturnFocusRef = useRef<HTMLElement | null>(null);

  const targetId = (params?.id as string) ?? sessionId;
  // 首屏消息补齐失败：静默空会话会让用户以为「讨论没了」（P1-3），
  // 这里订阅 store 的失败态并给出「重试」。
  const messagesError = useSyncExternalStore(
    subscribeMessagesError,
    () => getMessagesError(targetId),
    () => null,
  );

  const handleRetryMessages = useCallback(async () => {
    if (!targetId || messagesRetrying) return;
    setMessagesRetrying(true);
    try {
      await retryHydrateMessages(targetId);
    } finally {
      setMessagesRetrying(false);
    }
  }, [targetId, messagesRetrying]);

  // 画布浮层：Escape 关闭 + 关闭后把焦点还给触发按钮（P1-7）。
  useEffect(() => {
    if (!canvasOpen) return;
    canvasReturnFocusRef.current = document.activeElement as HTMLElement | null;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setCanvasOpen(false);
    };
    window.addEventListener("keydown", onKey);
    const timer = window.setTimeout(() => canvasDialogRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
      const previous = canvasReturnFocusRef.current;
      if (previous && typeof previous.focus === "function" && previous.isConnected) {
        previous.focus();
      }
      canvasReturnFocusRef.current = null;
    };
  }, [canvasOpen]);

  // Round157：输入框的「查看画布」通过自定义事件打开浮层，避免把画布状态塞进全局 store。
  useEffect(() => {
    const open = () => setCanvasOpen(true);
    window.addEventListener("pm:open-canvas", open);
    return () => window.removeEventListener("pm:open-canvas", open);
  }, []);

  useEffect(() => {
    const id = params?.id as string;
    if (!id) return;
    let cancelled = false;
    loadSession(id)
      .then(() => {
        if (!cancelled) setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setLoadError(err instanceof Error ? err.message : "加载会话失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [params?.id, loadSession]);

  useEffect(() => {
    let cancelled = false;
    void getCurrentEmail().then((email) => {
      if (!cancelled) setMyEmail(email);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return () => {
      abortStream();
      unsubscribe();
    };
  }, [abortStream, unsubscribe]);

  const showAudit = Boolean(
    sessionView &&
      !legacyMode &&
      (sessionView.phase === "brainstorming" ||
        sessionView.phase === "auditing" ||
        sessionView.phase === "audit_completed"),
  );
  const canShare = Boolean(sessionView && canManageShares(sessionView.owner_email, myEmail));

  // Round157：顶部七步进度 + 下一步，一条线走到底，不再从顶栏跳 marketing 锚点。
  const hasProduct = Boolean(
    productState &&
      (productState.claims.length > 0 ||
        productState.options.length > 0 ||
        productState.decisions.length > 0 ||
        productState.experiments.length > 0 ||
        productState.unresolved_issues.length > 0),
  );
  const currentLoopId = sessionView?.current_loop_id ?? null;
  const loopStatus = currentLoopId ? loops[currentLoopId]?.status ?? null : null;
  const lead = leadFromSession({
    sessionId: targetId ?? "",
    v2Phase,
    currentLoopId,
    loopStatus,
    hasProduct,
    pathname: `/session/${targetId ?? ""}`,
    legacy: legacyMode,
  });
  const leadSecondary =
    lead?.stage === "canvas"
      ? { label: "查看画布", onClick: () => setCanvasOpen(true) }
      : lead?.stage === "loop" && !lead.live
        ? { label: "看报告", href: `/session/${targetId ?? ""}/report` }
        : null;

  const handleLeadNext = useCallback(() => {
    const next = lead?.next;
    if (!next) return;
    switch (next.intent) {
      case "brief": {
        // 澄清阶段的工作在简报卡里：窄屏切到「简报」tab，宽屏直接滚到右栏。
        const wide = window.matchMedia("(min-width: 1280px)").matches;
        if (!wide) setMobileTab("brief");
        window.setTimeout(() => {
          document.getElementById(wide ? "brief-desktop" : "brief-mobile")?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          });
        }, wide ? 0 : 80);
        break;
      }
      case "input": {
        const input = document.querySelector<HTMLTextAreaElement>("textarea");
        input?.focus();
        input?.scrollIntoView({ behavior: "smooth", block: "center" });
        break;
      }
      case "canvas":
        setCanvasOpen(true);
        break;
      default:
        if (next.href) router.push(next.href);
    }
  }, [lead, router]);

  if (loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[#070a0e]">
        <div className="text-center">
          <p className="mono text-[13px] tracking-[0.16em] text-[var(--v-amber)]">OPENING</p>
          <p className="serif mt-4 text-[24px] text-[var(--v-t1)]">正在召集八席</p>
          <div className="mt-6 flex justify-center gap-2">
            {ROLES.map((role, index) => (
              <span
                key={role.id}
                className="block size-9 overflow-hidden rounded-full opacity-70"
                style={{ animationDelay: `${index * 90}ms` }}
              >
                <img src={getRoleAvatarSrc(role.id)} alt="" className="size-full object-cover" />
              </span>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (!sessionView && !sessionLoading && (loadError || error)) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[#070a0e] px-6">
        <div className="max-w-[420px] text-center">
          <p className="mono text-[13px] tracking-[0.16em] text-[var(--v-danger)]">LOAD FAILED</p>
          <p className="serif mt-4 text-[24px] text-[var(--v-t1)]">这次会话没打开</p>
          <p className="mt-3 text-[13px] leading-[1.7] text-[var(--v-t4)]">
            {loadError ?? error}
          </p>
          <Link href="/" className="v-btn v-btn-line mt-6">
            回到首页
          </Link>
        </div>
      </div>
    );
  }

  const sessionMessages = messages ?? [];

  return (
    <div className="relative isolate flex h-dvh flex-col overflow-hidden text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} />
        <div className="bokeh" style={{ opacity: 0.55 }}>
          <i className="lg cool" style={{ width: 240, height: 240, right: "4%", top: "6%" }} />
          <i style={{ width: 11, height: 11, right: "18%", top: "22%" }} />
          <i className="warm" style={{ width: 16, height: 16, left: "12%", top: "62%" }} />
        </div>
      </div>

      <Chrome
        loginTone="line"
        sessionId={targetId}
        right={
          <div className="flex items-center gap-2">
            {canShare ? (
              <button
                type="button"
                onClick={() => setShareOpen((prev) => !prev)}
                aria-expanded={shareOpen}
                className="hidden min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)] sm:inline-flex"
              >
                {shareOpen ? "收起共享" : "共享"}
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => setCanvasOpen(true)}
              className="hidden min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)] md:inline-flex"
            >
              画布
            </button>
            {showAudit && targetId ? (
              <Link href={`/session/${targetId}/audit`} className="v-btn v-btn-line h-11 px-4 text-[13px]">
                {sessionView?.phase === "auditing"
                  ? "继续审计"
                  : sessionView?.phase === "audit_completed"
                    ? "看报告"
                    : "进入审计"}
              </Link>
            ) : null}
            {sessionView?.phase === "audit_completed" && targetId ? (
              <Link
                href={`/session/${targetId}/interview`}
                className="hidden min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)] xl:inline-flex"
              >
                面试演练
              </Link>
            ) : null}
          </div>
        }
      />

      <main id="main-content" className="mx-auto flex min-h-0 w-full max-w-[1248px] flex-1 flex-col overflow-hidden px-6 pb-6 pt-[24px] lg:px-0">
        {lead ? (
          <LeadBar
            lead={lead}
            onNext={handleLeadNext}
            secondary={leadSecondary}
            className="mb-5 shrink-0"
          />
        ) : null}
        <h1 className="serif max-w-[820px] text-[24px] leading-[1.34] text-[var(--v-t1)] sm:text-[34px]">
          {sessionView?.problem_statement ?? "未命名会话"}
        </h1>
        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1 text-[13px] text-[var(--v-t4)]">
          <span className="mono">
            {sessionView?.phase === "clarifying"
              ? "澄清中"
              : sessionView?.phase === "brainstorming"
                ? "八席讨论"
                : sessionView?.phase === "auditing"
                  ? "审计中"
                  : sessionView?.phase === "audit_completed"
                    ? "审计完成"
                    : "会话"}
          </span>
          <span className="mono">本段讨论 {sessionMessages.length} 条发言</span>
          {streamingRole ? <span className="text-[var(--v-amber)]">正在发言 · {streamingRole}</span> : null}
        </div>

        {messagesError ? (
          <div
            role="alert"
            className="mt-4 flex flex-wrap items-center gap-3 rounded-[4px] border border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.10)] px-4 py-3 text-[13px] text-[var(--v-t2)]"
          >
            <span className="min-w-0 flex-1">
              讨论消息没加载出来：{messagesError}。已有的讨论仍在服务端，重试即可继续。
            </span>
            <button
              type="button"
              onClick={() => void handleRetryMessages()}
              disabled={messagesRetrying}
              className="v-btn v-btn-line h-11 px-4 text-[13px] disabled:opacity-70"
            >
              {messagesRetrying ? "重试中…" : "重试"}
            </button>
          </div>
        ) : null}

        {shareOpen && targetId ? (
          <div className="mt-5">
            <SharePanel sessionId={targetId} myEmail={myEmail} onClose={() => setShareOpen(false)} />
          </div>
        ) : null}

        {/* 窄屏视图切换：讨论 / 简报 / 画布（<xl 时简报卡不在右栏，必须给入口，否则澄清阶段无确认/跳过按钮） */}
        <div className="mt-6 flex gap-1 border-b border-[rgba(255,255,255,0.10)] xl:hidden" role="tablist" aria-label="视图切换">
          {(["chat", "brief", "canvas"] as MobileTab[]).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={mobileTab === tab}
              onClick={() => setMobileTab(tab)}
              className="min-h-[44px] px-4 text-[13px] transition-colors duration-150"
              style={{ color: mobileTab === tab ? "var(--v-t1)" : "var(--v-t4)" }}
            >
              {tab === "chat" ? "讨论" : tab === "brief" ? "简报" : "画布"}
            </button>
          ))}
        </div>

        <div className="mt-6 flex min-h-0 flex-1 gap-8 overflow-hidden">
          <SeatRail speakingRole={streamingRole} messages={sessionMessages} />

          <div
            className={`min-h-0 min-w-0 flex-1 flex-col pt-5 md:max-w-[622px] ${
              mobileTab === "chat" ? "flex" : "hidden xl:flex"
            }`}
          >
            <ChatPanel isWorkbenchSide />
          </div>

          <div
            id="brief-desktop"
            data-reveal
            data-reveal-step={2}
            className="hidden min-h-0 w-[392px] shrink-0 flex-col xl:flex"
          >
            <BriefCard />
          </div>

          {mobileTab === "brief" ? (
            <div id="brief-mobile" className="flex min-h-0 flex-1 flex-col xl:hidden">
              <BriefCard />
            </div>
          ) : null}

          {mobileTab === "canvas" ? (
            <div className="flex min-h-0 flex-1 flex-col xl:hidden">
              <CanvasPanel onCollapse={() => setMobileTab("chat")} />
            </div>
          ) : null}
        </div>
      </main>

      {/* 画布：桌面用浮层面板，不再挤压讨论列 */}
      {canvasOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[rgba(4,6,9,0.72)] p-6 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="实时画布"
        >
          <div
            ref={canvasDialogRef}
            tabIndex={-1}
            className="solid relative flex h-[82vh] w-full max-w-[1100px] flex-col overflow-hidden outline-none"
          >
            <div className="flex items-center justify-between border-b border-[rgba(255,255,255,0.10)] px-6 py-4">
              <span className="text-[13px] text-[var(--v-t2)]">实时画布</span>
              <button
                type="button"
                onClick={() => setCanvasOpen(false)}
                className="v-btn v-btn-line h-11 px-4 text-[13px]"
              >
                收起
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-auto">
              <CanvasPanel onCollapse={() => setCanvasOpen(false)} />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default function WorkbenchPage() {
  return (
    <Suspense
      fallback={<div className="flex min-h-dvh items-center justify-center bg-[#070a0e]" />}
    >
      <WorkbenchContent />
    </Suspense>
  );
}
