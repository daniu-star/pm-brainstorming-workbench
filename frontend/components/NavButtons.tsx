"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { HistoryIcon, LoopIcon, PlusIcon, SettingsIcon, UserIcon, VideoIcon } from "@/components/icons";
import { useEffect, useRef } from "react";
import { useHoverIntent } from "@/lib/interaction";
import { QuotaBadge } from "@/components/quota/QuotaBadge";
import { api } from "@/lib/api";
import { markAuthExpired, useAuth } from "@/lib/useAuth";
import { useSessionStore } from "@/store/sessionStore";
import { resetAuthVerification } from "@/components/auth/AuthGate";

interface NavButtonsProps {
  currentPage: "landing" | "workbench" | "interview";
  sessionId?: string | null;
  onToggleHistory: () => void;
}

export function NavButtons({ currentPage, sessionId, onToggleHistory }: NavButtonsProps) {
  const router = useRouter();
  const { status } = useAuth();
  const isStreaming = useSessionStore((s) => s.isStreaming);
  const v2Phase = useSessionStore((s) => s.v2Phase);
  const hasSession = !!sessionId;
  // 「更多」菜单：移开不立刻消失（900ms 缓冲），否则从按钮斜着移进菜单会丢内容。
  const menu = useHoverIntent(900);
  const menuRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!menu.open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") menu.setOpen(false);
    };
    const onClick = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) menu.setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [menu]);
  // clarifying 阶段后端不允许 start_audit（state_machine.py:43），入口直接置灰；
  // auditing 仍可进入页面查看正在生成的报告，不能一起拦掉
  const auditBlocked = v2Phase === "clarifying";

  const handleNewChat = () => {
    if (isStreaming) {
      const confirmed = window.confirm("当前回复尚未完成，离开将丢弃，确定吗？");
      if (!confirmed) return;
    }
    router.push("/");
  };

  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      resetAuthVerification();
      // 退出后把 useAuth 缓存也置为匿名：否则未刷新页面时，落地页仍会显示「已登录」的顶栏（D3）。
      markAuthExpired();
      router.replace("/login");
      router.refresh();
    }
  };

  return (
    <div className="flex items-center gap-1.5">
      {status === "anonymous" ? (
        <button
          type="button"
          onClick={() =>
            window.dispatchEvent(
              new CustomEvent("pm:auth-required", {
                detail: { reason: "登录后才能创建会话、查看历史与导出报告。" },
              }),
            )
          }
          className="flex min-h-[44px] items-center justify-center gap-2 whitespace-nowrap rounded-[8px] bg-[var(--v-amber)] px-4 text-[15px] font-semibold text-[#1a1206] transition-colors duration-150 hover:bg-[#f2a852]"
        >
          <UserIcon size={16} />
          登录
        </button>
      ) : (
        <>
      <button type="button"
        onClick={onToggleHistory}
        className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.06)] rounded-lg transition-all duration-200 min-h-[44px] min-w-[44px] justify-center whitespace-nowrap"
        aria-label="历史会话"
      >
        <HistoryIcon size={16} />
        <span className="hidden sm:inline">历史会话</span>
      </button>

      <button type="button"
        onClick={handleNewChat}
        className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.06)] rounded-lg transition-all duration-200 min-h-[44px] min-w-[44px] justify-center whitespace-nowrap"
        aria-label="添加新对话"
      >
        <PlusIcon size={16} />
        <span className="hidden sm:inline">添加新对话</span>
      </button>

      {currentPage !== "interview" && (
        <button type="button"
          onClick={() => hasSession && !auditBlocked && router.push(`/session/${sessionId}/audit`)}
          disabled={!hasSession || auditBlocked}
          className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg transition-colors duration-150 min-h-[44px] min-w-[44px] justify-center whitespace-nowrap disabled:opacity-60 disabled:cursor-not-allowed text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)] hover:bg-[rgba(84,217,234,0.5)] disabled:hover:bg-transparent"
          aria-label="进入专家审计"
          title={
            !hasSession
              ? "请先创建会话"
              : auditBlocked
                ? "请先完成澄清或跳过引导，再进入专家审计"
                : "进入专家审计"
          }
        >
          <VideoIcon size={16} />
          <span className="hidden sm:inline">专家审计</span>
        </button>
      )}

      <QuotaBadge />

      {hasSession ? (
        <Link
          href={`/session/${sessionId}/loop`}
          className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-[color:var(--v-t3)] transition-all duration-200 hover:bg-[rgba(255,255,255,0.06)] hover:text-[color:var(--v-t2)] min-h-[44px] min-w-[44px] justify-center whitespace-nowrap"
          aria-label="闭环工作台"
        >
          <LoopIcon size={16} />
          <span className="hidden sm:inline">闭环</span>
        </Link>
      ) : null}

      {/* 一级入口收敛为 5 个（会话 / 新会话 / 审计与报告 / 闭环 / 设置）：
          模型、团队、权限三处收进设置页，不再与业务入口平铺（决议 D7）。 */}
      <div
        ref={menuRef}
        className="relative"
        onPointerEnter={menu.show}
        onPointerLeave={menu.hide}
      >
        <button
          type="button"
          onClick={() => {
            // 精确指针已经靠 hover 打开菜单，点击不应把它关掉；触屏才用点击开合。
            const fine = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
            if (!fine) menu.toggle();
          }}
          aria-haspopup="menu"
          aria-expanded={menu.open}
          aria-label="更多：模型、团队、权限与账号"
          className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.06)] rounded-lg transition-all duration-200 min-h-[44px] min-w-[44px] justify-center whitespace-nowrap"
        >
          <SettingsIcon size={16} />
          <span className="hidden sm:inline">更多</span>
        </button>
        {menu.open ? (
          <div
            role="menu"
            className="overlay menu-panel absolute right-0 top-[calc(100%+6px)] z-50 w-[176px] p-1.5"
          >
            {[
              { href: "/settings/llm", label: "模型配置" },
              { href: "/settings/team", label: "成员组" },
              { href: "/settings/access", label: "权限总览" },
              { href: "/settings/accounts", label: "账号与额度" },
            ].map((item) => (
              <Link
                key={item.href}
                href={item.href}
                role="menuitem"
                onClick={() => menu.setOpen(false)}
                className="block rounded-[4px] px-3 py-2 text-[13px] text-[color:var(--v-t2)] transition-colors duration-150 hover:bg-[rgba(255,255,255,0.05)] hover:text-[color:var(--v-t1)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[color:var(--v-teal-lit)]"
              >
                {item.label}
              </Link>
            ))}
          </div>
        ) : null}
      </div>

      <button type="button" onClick={() => void logout()} className="flex min-h-[44px] min-w-[44px] items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs text-[color:var(--v-t3)] transition-colors hover:bg-[rgba(255,255,255,0.06)] hover:text-[color:var(--v-t2)]" aria-label="退出登录">
        <UserIcon size={16} />
        <span className="hidden sm:inline">退出</span>
      </button>
        </>
      )}
    </div>
  );
}
