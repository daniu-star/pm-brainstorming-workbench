"use client";

import { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useSessionStore } from "@/store/sessionStore";
import { Header } from "@/components/Header";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { StageTrack, stageFromPhase } from "@/components/layout/StageTrack";
import { ChatPanel } from "@/components/chat/ChatPanel";
import { CanvasPanel } from "@/components/canvas/CanvasPanel";
import { BriefCard } from "@/components/brief/BriefCard";
import { HistoryDrawer } from "@/components/HistoryDrawer";
import { ROLES } from "@/lib/types";
import { ArrowRightIcon } from "@/components/icons";
import { getRoleAvatarSrc } from "@/components/icons";
import { BrainIcon } from "@/components/icons";
import { shouldShowLoopEntry } from "@/lib/loopView";
import { SharePanel } from "@/components/share/SharePanel";
import { canManageShares, getCurrentEmail } from "@/lib/shares";

type MobileTab = "canvas" | "chat";

function WorkbenchContent() {
  const params = useParams();
  const {
    sessionId,
    loadSession,
    abortStream,
    unsubscribe,
    isHistoryOpen,
    toggleHistory,
    sessionView,
    sessionLoading,
    error,
    legacyMode,
    phase,
  } = useSessionStore();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [mobileTab, setMobileTab] = useState<MobileTab>("chat");
  const [myEmail, setMyEmail] = useState<string | null>(null);
  useEffect(() => {
    try {
      setCanvasOpen(window.localStorage.getItem("pm_canvas_open") === "1");
    } catch {
      /* 隐私模式下不可写，保持默认收起 */
    }
  }, []);

  const toggleCanvas = () => {
    setCanvasOpen((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("pm_canvas_open", next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  };
  const [shareOpen, setShareOpen] = useState(false);
  /** 画布默认收起：工作台的主角是「讨论」，画布需要时再展开（偏好记忆在 localStorage） */
  const [canvasOpen, setCanvasOpen] = useState(false);

  useEffect(() => {
    const id = params?.id as string;
    if (!id) return;
    let cancelled = false;
    // 初始问题已由后端 create_session_core 写入并启动首个 clarify Run
    // （backend/api/v2/common.py:397-429）：这里只加载会话，绝不再发一次 clarify。
    loadSession(id)
      .then(() => {
        if (cancelled) return;
        setLoading(false);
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

  // Cleanup SSE / run subscription on unmount. Switching sessions only
  // cancels the local subscription — it never cancels the server-side run.
  useEffect(() => {
    return () => {
      abortStream();
      unsubscribe();
    };
  }, [abortStream, unsubscribe]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--v-bg)] bg-mesh bg-grid">
        <div className="text-center">
          <div className="mb-6 flex justify-center">
            <BrainIcon size={48} className="text-[color:var(--v-teal-lit)] animate-pulse" />
          </div>
          <div className="text-[color:var(--v-t2)] text-lg font-medium mb-2">正在召集专家团队...</div>
          <div className="text-[color:var(--v-t3)] text-sm mb-6">产品经理 · 前端设计师 · 美术组 · 服务端开发 · 客户端开发 · 算法组 · 测试组 · 用户</div>
          <div className="flex justify-center gap-4">
            {ROLES.map((r, i) => (
              <div
                key={r.id}
                className="w-10 h-10 rounded-full overflow-hidden animate-bounce"
                style={{
                  border: `1.5px solid ${r.color}30`,
                  animationDelay: `${i * 0.15}s`,
                }}
              >
                <img src={getRoleAvatarSrc(r.id)} alt={r.name} loading="lazy" className="w-full h-full object-cover" />
              </div>
            ))}
          </div>
          <div className="mt-4 w-48 h-1 bg-[rgba(255,255,255,0.06)] rounded-full mx-auto overflow-hidden">
            <div className="h-full bg-[rgba(78,143,168,0.50)] rounded-full animate-pulse" style={{ width: "60%" }} />
          </div>
        </div>
      </div>
    );
  }

  if (!sessionView && !loading && !sessionLoading && (loadError || error)) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--v-bg)] bg-mesh bg-grid">
        <div className="text-center max-w-md">
          <div className="text-[color:var(--v-danger)] text-lg font-semibold mb-2">加载失败</div>
          <div className="text-[color:var(--v-t3)] text-sm mb-4">{loadError ?? error}</div>
          <div className="flex items-center justify-center gap-4">
            <button type="button" onClick={() => { const id = params?.id as string; if (!id) return; setLoading(true); setLoadError(null); void loadSession(id).finally(() => setLoading(false)); }} className="text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)] text-sm underline">
              重试
            </button>
            <a href="/" className="text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] text-sm underline">
              返回首页
            </a>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex flex-col bg-[var(--v-bg)] bg-mesh">
      <PageAtmosphere plate="plate-night-window.webp" light="right" tone="teal" veil={0.60} />
      <Header />
      <HistoryDrawer isOpen={isHistoryOpen} onClose={toggleHistory} />
      <main id="main-content" className="flex min-h-0 flex-1 flex-col">
        <h1 className="sr-only">产品决策工作台</h1>

      {/* 一条阶段轨 + 当前可用动作：原先三条提示条合并为一条，动作仍各自独立 */}
      <div className="shrink-0 border-b border-[color:var(--v-line-soft)] bg-[rgba(14,20,25,0.72)] px-6 py-3">
        <div className="flex flex-wrap items-end gap-x-8 gap-y-2">
          <StageTrack current={stageFromPhase(sessionView?.phase, phase)} />
          <div className="ml-auto flex items-center gap-2">
            {sessionView && canManageShares(sessionView.owner_email, myEmail) ? (
              <button type="button" onClick={() => setShareOpen((prev) => !prev)} aria-expanded={shareOpen} aria-label="共享这个会话" className="v-btn v-btn-quiet h-11 min-h-11 px-3 text-[15px]">
                {shareOpen ? "收起共享" : "共享会话"}
              </button>
            ) : null}
            {(() => {
              if (legacyMode || !sessionView) return null;
              if (
                sessionView.phase !== "brainstorming" &&
                sessionView.phase !== "auditing" &&
                sessionView.phase !== "audit_completed"
              ) {
                return null;
              }
              const targetId = (params?.id as string) ?? sessionId;
              if (!targetId) return null;
              const auditing = sessionView.phase === "auditing";
              return (
                <Link
                  href={`/session/${targetId}/audit`}
                  className="v-btn v-btn-ghost h-11 min-h-11 px-3 text-[15px] text-[color:var(--v-teal-lit)]"
                >
                  {auditing ? "继续审计" : sessionView.phase === "audit_completed" ? "查看报告" : "进入审计"}
                </Link>
              );
            })()}
            {(() => {
              if (!sessionView) return null;
              if (!shouldShowLoopEntry({ v2Phase: sessionView.phase, legacyMode })) return null;
              const targetId = (params?.id as string) ?? sessionId;
              if (!targetId) return null;
              return (
                <Link href={`/session/${targetId}/loop`} className="v-btn v-btn-ghost h-11 min-h-11 px-3 text-[15px]">
                  闭环工作室
                </Link>
              );
            })()}
          </div>
        </div>
      </div>

      {shareOpen ? (
        <SharePanel
          sessionId={(params?.id as string) ?? sessionId ?? ""}
          myEmail={myEmail}
          onClose={() => setShareOpen(false)}
        />
      ) : null}

      {/* Mobile view switcher (< md) */}
      <div
        className="flex shrink-0 border-b border-[color:var(--v-line-soft)] bg-[rgba(12,17,22,0.60)] md:hidden"
        role="tablist"
        aria-label="工作台视图切换"
      >
        <button type="button"
          role="tab"
          aria-selected={mobileTab === "canvas"}
          onClick={() => setMobileTab("canvas")}
          className={`flex-1 min-h-[44px] text-xs font-medium transition-colors ${
            mobileTab === "canvas"
              ? "text-[color:var(--v-teal-lit)] border-b-2 border-[var(--v-teal)] bg-[rgba(78,143,168,0.5)]"
              : "text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
          }`}
        >
          画布
        </button>
        <button type="button"
          role="tab"
          aria-selected={mobileTab === "chat"}
          onClick={() => setMobileTab("chat")}
          className={`flex-1 min-h-[44px] text-xs font-medium transition-colors ${
            mobileTab === "chat"
              ? "text-[color:var(--v-teal-lit)] border-b-2 border-[var(--v-teal)] bg-[rgba(78,143,168,0.5)]"
              : "text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
          }`}
        >
          聊天
        </button>
      </div>

      <div className="mx-auto flex w-full max-w-[1240px] flex-1 flex-col gap-5 overflow-hidden px-6 py-5 md:flex-row">
        {/* LEFT: canvas card — 桌面默认收成一条竖轨，点开才是工作面 */}
        {/* 窄屏：画布 tab 选中时必须能看，不受桌面收起偏好影响 */}
        <div
          className={`flex-1 flex-col min-w-0 min-h-0 overflow-hidden bg-[rgba(255,255,255,0.018)] ${
            mobileTab === "canvas" ? "flex" : "hidden"
          } ${canvasOpen ? "md:flex" : "md:hidden"}`}
        >
          <CanvasPanel onCollapse={toggleCanvas} />
        </div>
        {!canvasOpen ? (
          <button
            type="button"
            onClick={toggleCanvas}
            aria-label="展开实时画布"
            title="展开实时画布"
            className="hidden min-h-[44px] shrink-0 flex-col items-center justify-center gap-3 border-l border-[color:var(--v-line-soft)] py-5 text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-teal-lit)] md:flex md:w-[64px]"
          >
            <ArrowRightIcon size={16} className="-rotate-90" />
            <span className="text-[13px] tracking-[0.06em]" style={{ writingMode: "vertical-rl" }}>
              实时画布
            </span>
          </button>
        ) : null}
        {/* RIGHT: conversation card — where decisions are made */}
        <div
          className={`flex-1 flex-col min-w-0 min-h-0 overflow-hidden border-t border-[color:var(--v-line-soft)] md:border-t-0 md:border-l md:border-[color:var(--v-line-soft)] md:pl-6 ${
            canvasOpen ? "md:flex-none md:w-[440px]" : "md:flex-1"
          } ${mobileTab === "chat" ? "flex" : "hidden"} md:flex`}
        >
          <BriefCard />
          <ChatPanel />
        </div>
      </div>
      </main>
    </div>
  );
}

export default function WorkbenchPage() {
  return (
    <Suspense fallback={
      <div className="min-h-screen flex items-center justify-center bg-[var(--v-bg)] bg-mesh bg-grid">
        <div className="w-10 h-10 border-2 border-[rgba(78,143,168,0.30)] border-t-brand-500 rounded-full animate-spin" />
      </div>
    }>
      <WorkbenchContent />
    </Suspense>
  );
}
