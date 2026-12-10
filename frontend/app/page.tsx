"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { createSession } from "@/lib/api";
import { useAuth } from "@/lib/useAuth";
import { Chrome } from "@/components/layout/Chrome";
import { useMagnetic, useSpotlight, useTilt } from "@/lib/interaction";

const QUICK_STARTS = [
  "为连锁门店做一套对账系统",
  "重新设计 SaaS 的激活路径",
  "验证一款面向产品经理的 AI 工作台",
];

/** 一次真实审计的摘录（会话 9631078A，维度状态未做美化）。 */
const EXCERPT = [
  { id: "01", name: "问题有效性", verdict: "已核实", tone: "teal" },
  { id: "02", name: "方案有效性", verdict: "已核实", tone: "teal" },
  { id: "03", name: "技术风险", verdict: "存在缺口", tone: "red" },
];

const FLOW = [
  ["01", "写下来", "一句话说清要决定什么"],
  ["02", "澄清", "七个字段补齐范围与验收"],
  ["03", "八席讨论", "八位角色交叉质询两轮以上"],
  ["04", "六维审计", "逐题判定，缺口分开记"],
  ["05", "报告", "结论、证据、下一步"],
];

export default function LandingPage() {
  const router = useRouter();
  const { status: authStatus } = useAuth();
  const [problem, setProblem] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingCreate = useRef(false);

  const cardRef = useSpotlight<HTMLDivElement>(0.16);
  const tiltRef = useTilt<HTMLDivElement>(3);
  const magnetRef = useMagnetic<HTMLButtonElement>(6, 64);

  // 登录完成后自动继续被打断的「提交问题」。
  useEffect(() => {
    const onResolved = () => {
      if (!pendingCreate.current) return;
      pendingCreate.current = false;
      void handleCreate();
    };
    window.addEventListener("pm:auth-resolved", onResolved);
    return () => window.removeEventListener("pm:auth-resolved", onResolved);
  });

  // 匿名首次进入主动给登录入口：只弹一次，正在输入时不打扰。
  useEffect(() => {
    if (authStatus !== "anonymous") return;
    try {
      if (window.sessionStorage.getItem("pm_login_nudge_v2")) return;
    } catch {
      return;
    }
    const timer = window.setTimeout(() => {
      const active = document.activeElement;
      const typing =
        active instanceof HTMLElement &&
        (active.tagName === "TEXTAREA" || active.tagName === "INPUT" || active.isContentEditable);
      if (typing || document.querySelector('[role="dialog"]')) return;
      try {
        window.sessionStorage.setItem("pm_login_nudge_v2", "1");
      } catch {
        /* 隐私模式忽略 */
      }
      window.dispatchEvent(
        new CustomEvent("pm:auth-required", {
          detail: { reason: "登录后会保存你的会话、审计报告与闭环记录。" },
        }),
      );
    }, 1600);
    return () => window.clearTimeout(timer);
  }, [authStatus]);

  const handleCreate = async () => {
    if (!problem.trim() || isCreating) return;
    if (authStatus !== "authed") {
      pendingCreate.current = true;
      window.dispatchEvent(
        new CustomEvent("pm:auth-required", {
          detail: { reason: "创建会话需要先登录，登录后会自动继续。" },
        }),
      );
      return;
    }
    setIsCreating(true);
    setError(null);
    try {
      const session = await createSession(problem.trim());
      router.push(`/session/${session.id}`);
    } catch (err) {
      setIsCreating(false);
      setError(err instanceof Error ? err.message : "创建会话失败，请确认后端服务已启动");
    }
  };

  return (
    <div className="relative min-h-dvh overflow-hidden text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div
          className="plate"
          style={{ backgroundImage: "url('/media/v22/plate-landing.webp')" }}
        />
        <div className="bokeh" style={{ opacity: 0.9 }}>
          <i className="lg" style={{ width: 220, height: 220, left: "6%", top: "8%" }} />
          <i className="xl warm" style={{ width: 320, height: 320, left: "2%", top: "44%" }} />
          <i style={{ width: 14, height: 14, left: "22%", top: "26%" }} />
          <i className="warm" style={{ width: 22, height: 22, left: "16%", top: "62%" }} />
          <i style={{ width: 10, height: 10, left: "34%", top: "78%" }} />
          <i className="lg cool" style={{ width: 160, height: 160, right: "8%", top: "12%" }} />
          <i className="warm" style={{ width: 18, height: 18, right: "22%", top: "34%" }} />
          <i style={{ width: 11, height: 11, right: "12%", top: "56%" }} />
          <i className="lg warm" style={{ width: 240, height: 240, right: "2%", bottom: "6%" }} />
          <i className="cool" style={{ width: 13, height: 13, left: "58%", top: "18%" }} />
        </div>
      </div>

      <Chrome current="01" />

      <main id="main-content">
        <section className="mx-auto grid max-w-[1440px] items-center gap-10 px-6 pb-14 pt-16 lg:grid-cols-[612px_612px] lg:gap-6 lg:px-10 lg:pb-20 lg:pt-24">
          {/* 左：主张 + 入口 */}
          <div className="max-w-[612px]">
            <p className="mono text-[12px] tracking-[0.16em] text-[var(--v-amber)]">
              DECISION DESK · 08 SEATS · 06 DIMENSIONS
            </p>
            <h1 className="serif mt-6 text-[40px] leading-[1.14] tracking-[-0.01em] text-[var(--v-t1)] sm:text-[52px]">
              写代码之前，
              <br />
              先把这件事审清楚
            </h1>
            <p className="mt-6 max-w-[480px] text-[15px] leading-[1.78] text-[var(--v-t3)]">
              八位专家围同一张台面推演，六维审计逐题追问。每条结论都保留出处，缺口不写成「没问题」。
            </p>

            <form
              id="start"
              className="mt-10 scroll-mt-24"
              onSubmit={(event) => {
                event.preventDefault();
                void handleCreate();
              }}
            >
              <label htmlFor="problem" className="sr-only">
                你在决定什么
              </label>
              <textarea
                id="problem"
                value={problem}
                onChange={(event) => setProblem(event.target.value)}
                rows={3}
                placeholder="例：为连锁门店做一套对账系统"
                className="v-field min-h-[104px] resize-none text-[17px] leading-[1.6]"
                onKeyDown={(event) => {
                  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                    event.preventDefault();
                    void handleCreate();
                  }
                }}
              />

              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
                {QUICK_STARTS.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => setProblem(item)}
                    className="inline-flex min-h-[32px] items-center text-[13px] text-[var(--v-t4)] underline-offset-4 transition-colors duration-150 hover:text-[var(--v-t2)] hover:underline"
                  >
                    {item}
                  </button>
                ))}
              </div>

              <div className="mt-6 flex flex-wrap items-center gap-4">
                <button
                  ref={magnetRef}
                  type="submit"
                  disabled={!problem.trim() || isCreating}
                  className="v-btn v-btn-solid h-[48px] px-6"
                >
                  {isCreating ? "正在建立决策空间" : "提交问题，进入澄清"}
                  <span aria-hidden="true">→</span>
                </button>
                <span className="mono text-[12px] text-[var(--v-t4)]">按 ⌘ ↵ 提交</span>
              </div>

              {error ? (
                <p role="alert" className="mt-4 text-[13px] text-[var(--v-danger)]">
                  {error}
                </p>
              ) : null}

              <p className="mt-6 text-[12px] leading-[1.7] text-[var(--v-t4)]">
                全程留痕 · 结论可回溯 · 公开链接 30 天后自动失效
              </p>
            </form>
          </div>

          {/* 右：一次真实审计的摘录，玻璃后面是同一张图 */}
          <div className="relative hidden justify-self-end lg:block">
            <div ref={cardRef} className="spot-card relative">
              <div
                ref={tiltRef}
                className="glass relative h-[520px] w-[596px] px-10 py-9"
                style={{ ["--ink-deg" as string]: "200deg" }}
              >
                <div className="flex items-baseline justify-between">
                  <span className="mono text-[12px] tracking-[0.16em] text-[var(--v-amber)]">
                    AUDIT EXCERPT
                  </span>
                  <span className="mono text-[12px] text-[var(--v-t4)]">9631078A · v1</span>
                </div>

                <p className="serif mt-7 text-[24px] leading-[1.34] text-[var(--v-t1)]">
                  六维里两维有证据支撑，一维存在缺口
                </p>

                <div className="mt-8" data-hover-group>
                  {EXCERPT.map((row) => (
                    <div
                      key={row.id}
                      data-hover-item
                      className="group/row flex items-baseline gap-4 border-b border-[rgba(255,255,255,0.10)] py-3.5 transition-opacity duration-100"
                    >
                      <span className="mono w-6 text-[12px] text-[var(--v-t4)]">{row.id}</span>
                      <span className="text-[15px] text-[var(--v-t1)]">{row.name}</span>
                      <span className="ml-auto flex items-center gap-2 text-[13px]">
                        <span
                          className="v-dot"
                          style={{
                            background: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)",
                          }}
                        />
                        <span style={{ color: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)" }}>
                          {row.verdict}
                        </span>
                      </span>
                    </div>
                  ))}
                </div>

                <blockquote className="mt-7 border-l-2 border-[rgba(255,255,255,0.18)] pl-4 text-[15px] leading-[1.8] text-[var(--v-t3)]">
                  「对账耗时随门店数线性上升，4 家门店同时铺开后，财务每月多出 11 小时核对。」
                </blockquote>
                <p className="mt-3 text-[12px] text-[var(--v-t4)]">引自第 2 轮 · 服务端开发</p>

                <span className="absolute bottom-9 right-10 mono text-[11px] text-[rgba(246,242,234,0.38)]">
                  未做美化
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 五段流程：一条发丝线，不画成卡片 */}
        <section className="mx-auto max-w-[1440px] px-6 pb-20 lg:px-10">
          <div className="border-t border-[rgba(255,255,255,0.10)] pt-8">
            <ol className="grid gap-6 sm:grid-cols-2 lg:grid-cols-5">
              {FLOW.map(([id, title, note]) => (
                <li key={id} data-hover-group className="group/item">
                  <div className="flex items-baseline gap-3">
                    <span className="mono text-[12px] text-[var(--v-amber)]">{id}</span>
                    <span className="text-[15px] text-[var(--v-t1)]">{title}</span>
                  </div>
                  <p
                    data-hover-caption
                    className="mt-2 text-[13px] leading-[1.7] text-[var(--v-t4)]"
                  >
                    {note}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </main>

      <footer className="border-t border-[rgba(255,255,255,0.08)] px-6 py-8 lg:px-10">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 text-[12px] text-[var(--v-t4)]">
          <span>产品脑暴工作台 · PM Brainstorm</span>
          <span className="flex items-center gap-6">
            <Link href="/product" className="transition-colors duration-150 hover:text-[var(--v-t2)]">
              产品全景
            </Link>
            <Link href="/login" className="transition-colors duration-150 hover:text-[var(--v-t2)]">
              登录
            </Link>
          </span>
        </div>
      </footer>
    </div>
  );
}
