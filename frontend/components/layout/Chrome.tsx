"use client";

/**
 * V22 顶栏：一条 64px 的墨条，左边是 20px 琥珀方块与品牌，中间是 01–05 五段，
 * 右边是「产品全景」下拉与登录按钮。
 *
 * 下拉按动效规格：打开无延迟（hover 即刻、click 亦可），移开后停留 500ms 再收起，
 * 收起 140ms。用 useHoverIntent 的 closeDelay 参数，不要自己写 setTimeout。
 */
import Link from "next/link";
import { BrandMark } from "@/components/brand/BrandMark";
import { useEffect, useRef } from "react";
import { useHoverIntent } from "@/lib/interaction";

const STAGES = [
  { id: "01", label: "写下", href: "/#start" },
  { id: "02", label: "澄清", href: "/product#brief" },
  { id: "03", label: "八席讨论", href: "/product#seats" },
  { id: "04", label: "六维审计", href: "/product#audit" },
  { id: "05", label: "报告", href: "/product#report" },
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
    <header
      className={
        bare
          ? "sticky top-0 z-40"
          : "sticky top-0 z-40 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.82)] backdrop-blur-xl"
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
        </div>
      </div>
    </header>
  );
}
