"use client";

/**
 * V22 顶栏：一条 72px 的墨条，左边是 20px 琥珀方块与品牌，中间是 01–05 五段，
 * 右边是「产品全景」下拉与登录按钮；窄屏（<1024px）收进右侧菜单，补
 * 「产品全景 / 历史会话 / 设置 / 退出」入口（评审 D4）。
 *
 * v25 · P1-4：五段名与全站统一为「澄清 → 提问 → 推演 → 审计 → 闭环」
 * （id 与 href 是锚点/顺序，保持 01–05 不变）；底色提 .82 → .86，
 * 与 login / report / audit 的顶栏同一条 72px / 1248 / 96 起线。
 *
 * 下拉按动效规格：打开无延迟（hover 即刻、click 亦可），移开后停留 500ms 再收起，
 * 收起 140ms。用 useHoverIntent 的 closeDelay 参数，不要自己写 setTimeout。
 */
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BrandMark } from "@/components/brand/BrandMark";
import { HistoryDrawer } from "@/components/HistoryDrawer";
import { useEffect, useRef, useState } from "react";
import { useHoverIntent } from "@/lib/interaction";
import { api } from "@/lib/api";
import { authStatusNow, useAuth } from "@/lib/useAuth";
import { resetAuthVerification } from "@/components/auth/AuthGate";

const STAGES = [
  { id: "01", label: "澄清", href: "/#start" },
  { id: "02", label: "提问", href: "/product#brief" },
  { id: "03", label: "推演", href: "/product#seats" },
  { id: "04", label: "审计", href: "/product#audit" },
  { id: "05", label: "闭环", href: "/product#report" },
];

export function Chrome({
  current = "01",
  sessionId,
  right,
  loginTone = "solid",
  bare = false,
}: {
  current?: string;
  sessionId?: string | null;
  right?: React.ReactNode;
  loginTone?: "solid" | "line";
  /** 透明栏：用于有整幅底板的首屏（落地页/登录页），栏本身不画底色。 */
  bare?: boolean;
}) {
  const menu = useHoverIntent(500);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const router = useRouter();
  const pathname = usePathname();
  const { status: authStatus, refresh: refreshAuth } = useAuth();
  const authed = authStatus === "authed";
  // 窄屏收纳菜单（<1024px）：375 宽下补「历史会话 / 设置 / 退出 / 产品全景」入口，
  // 桌面（lg+）继续用原有的一级导航与产品全景下拉，布局不变（评审 D4）。
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileRef = useRef<HTMLDivElement | null>(null);
  // 历史会话抽屉：窄屏菜单里的「历史会话」入口打开它（匿名点击先走登录，登录成功后自动打开）。
  const [historyOpen, setHistoryOpen] = useState(false);
  const pendingHistory = useRef(false);

  const openHistory = () => {
    setMobileOpen(false);
    if (authed || authStatusNow() === "authed") {
      setHistoryOpen(true);
      return;
    }
    pendingHistory.current = true;
    window.dispatchEvent(
      new CustomEvent("pm:auth-required", {
        detail: { reason: "查看历史会话需要先登录，登录后会自动打开。", next: pathname || "/" },
      }),
    );
  };

  // 登录弹窗成功后（AuthDialogHost 派发 pm:auth-resolved）自动打开历史会话。
  useEffect(() => {
    const onResolved = () => {
      if (pendingHistory.current && authStatusNow() === "authed") {
        pendingHistory.current = false;
        setHistoryOpen(true);
      }
    };
    window.addEventListener("pm:auth-resolved", onResolved);
    return () => window.removeEventListener("pm:auth-resolved", onResolved);
  }, []);

  const logout = async () => {
    setMobileOpen(false);
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      // 退出后 AuthGate 必须重新校验：否则 authVerified 仍为 true，未登录也能进受保护页（D3）。
      resetAuthVerification();
      await refreshAuth();
      router.replace("/login");
    }
  };

  // 路由变化时收起移动端菜单（点完菜单项跳转后不残留）。
  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    const onClick = (event: MouseEvent) => {
      if (!mobileRef.current?.contains(event.target as Node)) setMobileOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [mobileOpen]);

  useEffect(() => {
    if (!menu.open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") menu.setOpen(false);
    };
    const onClick = (event: MouseEvent) => {
      if (!wrapRef.current?.contains(event.target as Node)) menu.setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [menu]);

  return (
    <>
      <header
        className={
        bare
          ? "sticky top-0 z-40"
          : "sticky top-0 z-40 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] backdrop-blur-xl"
      }
    >
      <div className="mx-auto flex h-[72px] w-full max-w-[1248px] items-center gap-8 px-6 lg:px-0">
        <Link
          href="/"
          className="flex min-h-[44px] items-center gap-3"
          aria-label="产品脑暴工作台 首页"
        >
          <BrandMark size={20} ink="amber" />
          <span className="text-[15px] font-semibold tracking-[0.01em] text-[var(--v-t1)]">
            产品脑暴工作台
          </span>
        </Link>

        <nav aria-label="阶段" className="hidden items-center gap-1 lg:flex">
          {STAGES.map((stage) => {
            const active = stage.id === current;
            return (
              <Link
                key={stage.id}
                href={stage.href}
                aria-current={active ? "step" : undefined}
                className="group inline-flex min-h-[44px] items-center gap-2 rounded-[4px] px-2.5 text-[13px] transition-colors duration-150 hover:text-[var(--v-t1)]"
                style={{ color: active ? "var(--v-t1)" : "var(--v-t4)" }}
              >
                <span
                  className="mono tabular-nums"
                  style={{ color: active ? "var(--v-amber)" : "inherit" }}
                >
                  {stage.id}
                </span>
                <span>{stage.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex items-center gap-2">
          {right}
          <div ref={wrapRef} className="relative hidden md:block">
            <button
              type="button"
              aria-expanded={menu.open}
              aria-haspopup="menu"
              onPointerEnter={menu.show}
              onPointerLeave={menu.hide}
              onFocus={menu.show}
              onClick={() => menu.setOpen((v) => !v)}
              className="inline-flex min-h-11 items-center gap-2 rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)]"
            >
              产品全景
              <svg width="9" height="6" viewBox="0 0 9 6" aria-hidden="true" fill="none">
                <path d="M1 1.5 4.5 5 8 1.5" stroke="currentColor" strokeWidth="1.2" />
              </svg>
            </button>
            {menu.open ? (
              <div
                role="menu"
                className="menu-panel absolute right-0 top-[calc(100%+8px)] w-[240px] rounded-[4px] border border-[rgba(255,255,255,0.12)] bg-[rgba(9,13,18,0.97)] p-1.5 shadow-[0_24px_60px_-24px_rgba(0,0,0,0.7)]"
              >
                {[
                  ["产品全景", "/product", "一条流水线，五个阶段"],
                  ["八席讨论", "/product#seats", "谁在场，谁负责什么"],
                  ["六维审计", "/product#audit", "判定标准与证据要求"],
                  ["使用记录", sessionId ? `/session/${sessionId}` : "/", "回到最近一次会话"],
                ].map(([label, href, note]) => (
                  <Link
                    key={label}
                    role="menuitem"
                    href={href}
                    className="block rounded-[4px] px-3 py-2.5 transition-colors duration-150 hover:bg-[rgba(255,255,255,0.06)]"
                  >
                    <span className="block text-[13px] text-[var(--v-t1)]">{label}</span>
                    <span className="mt-0.5 block text-[13px] text-[var(--v-t4)]">{note}</span>
                  </Link>
                ))}
              </div>
            ) : null}
          </div>
          {authed ? (
            <div className="hidden items-center gap-1 lg:flex">
              <Link
                href="/settings/llm"
                className="inline-flex min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)]"
              >
                设置
              </Link>
              <button
                type="button"
                onClick={() => void logout()}
                className="inline-flex min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)]"
              >
                退出
              </button>
            </div>
          ) : (
          <Link
            href="/login"
            className={
              loginTone === "solid"
                ? "inline-flex min-h-11 items-center rounded-[4px] bg-[var(--v-amber-2)] px-4 text-[13px] font-semibold text-[#1a1206] transition-colors duration-150 hover:bg-[#f2a852]"
                : "inline-flex min-h-11 items-center rounded-[4px] px-3 text-[13px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)]"
            }
          >
            登录
          </Link>
          )}

          {/* 窄屏收纳菜单：产品全景 + 八席/六维 + 历史会话 + 设置/退出（375 宽可用，桌面不显示）。 */}
          <div ref={mobileRef} className="relative lg:hidden">
            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              aria-label={mobileOpen ? "关闭菜单" : "打开菜单"}
              aria-expanded={mobileOpen}
              aria-haspopup="menu"
              aria-controls="chrome-mobile-menu"
              className="inline-flex size-11 items-center justify-center rounded-[4px] text-[var(--v-t3)] transition-colors duration-150 hover:text-[var(--v-t1)]"
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                {mobileOpen ? (
                  <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                ) : (
                  <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                )}
              </svg>
            </button>
            {mobileOpen ? (
              <div
                id="chrome-mobile-menu"
                role="menu"
                aria-label="站点导航"
                className="menu-panel absolute right-0 top-[calc(100%+8px)] z-50 w-[264px] max-w-[calc(100vw-48px)] rounded-[4px] border border-[rgba(255,255,255,0.12)] bg-[rgba(9,13,18,0.97)] p-1.5 shadow-[0_24px_60px_-24px_rgba(0,0,0,0.7)]"
              >
                {[
                  ["产品全景", "/product", "一条流水线，五个阶段"],
                  ["八席讨论", "/product#seats", "谁在场，谁负责什么"],
                  ["六维审计", "/product#audit", "判定标准与证据要求"],
                ].map(([label, href, note]) => (
                  <Link
                    key={label}
                    role="menuitem"
                    href={href}
                    onClick={() => setMobileOpen(false)}
                    className="block rounded-[4px] px-3 py-2.5 transition-colors duration-150 hover:bg-[rgba(255,255,255,0.06)]"
                  >
                    <span className="block text-[13px] text-[var(--v-t1)]">{label}</span>
                    <span className="mt-0.5 block text-[13px] text-[var(--v-t4)]">{note}</span>
                  </Link>
                ))}
                <button
                  type="button"
                  role="menuitem"
                  onClick={openHistory}
                  className="block w-full rounded-[4px] px-3 py-2.5 text-left transition-colors duration-150 hover:bg-[rgba(255,255,255,0.06)]"
                >
                  <span className="block text-[13px] text-[var(--v-t1)]">历史会话</span>
                  <span className="mt-0.5 block text-[13px] text-[var(--v-t4)]">
                    {authed ? "查看全部会话与进度" : "登录后查看全部会话"}
                  </span>
                </button>
                {authed ? (
                  <>
                    <div className="my-1 h-px bg-[rgba(255,255,255,0.08)]" role="presentation" />
                    <Link
                      role="menuitem"
                      href="/settings/llm"
                      onClick={() => setMobileOpen(false)}
                      className="block rounded-[4px] px-3 py-2.5 text-[13px] text-[var(--v-t2)] transition-colors duration-150 hover:bg-[rgba(255,255,255,0.06)] hover:text-[var(--v-t1)]"
                    >
                      设置
                    </Link>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => void logout()}
                      className="block w-full rounded-[4px] px-3 py-2.5 text-left text-[13px] text-[var(--v-t2)] transition-colors duration-150 hover:bg-[rgba(255,255,255,0.06)] hover:text-[var(--v-t1)]"
                    >
                      退出登录
                    </button>
                  </>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
        </div>
      </header>
      <HistoryDrawer isOpen={historyOpen} onClose={() => setHistoryOpen(false)} />
    </>
  );
}
