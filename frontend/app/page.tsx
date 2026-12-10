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
    <div className="relative flex min-h-[900px] flex-col overflow-hidden text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v22/plate-landing.webp')" }} />
        <div className="bokeh" style={{ opacity: 0.92 }}>
          <i style={{ width: 44, height: 44, left: "62%", top: "31%", opacity: 0.72 }} />
          <i style={{ width: 28, height: 28, left: "74%", top: "27%", opacity: 1 }} />
          <i className="warm" style={{ width: 54, height: 54, left: "82%", top: "44%", opacity: 0.58 }} />
          <i style={{ width: 34, height: 34, left: "69%", top: "59%", opacity: 0.62 }} />
          <i className="warm" style={{ width: 40, height: 40, left: "90%", top: "79%", opacity: 0.6 }} />
          <i className="warm" style={{ width: 70, height: 70, left: "24%", top: "84%", opacity: 0.62 }} />
          <i className="cool" style={{ width: 88, height: 88, left: "96%", top: "17%", opacity: 0.7 }} />
          <i style={{ width: 22, height: 22, left: "47%", top: "13%", opacity: 0.8 }} />
          <i style={{ width: 20, height: 20, left: "68%", top: "12%", opacity: 1 }} />
          <i style={{ width: 14, height: 14, left: "75%", top: "10%", opacity: 1 }} />
          <i className="warm" style={{ width: 18, height: 18, left: "86%", top: "15%", opacity: 1 }} />
          <i style={{ width: 16, height: 16, left: "35%", top: "90%", opacity: 1 }} />
        </div>
      </div>

      <Chrome current="01" />

      <main
        id="main-content"
        className="mx-auto flex w-full max-w-[1248px] flex-1 flex-col px-6 lg:px-0"
      >
        <section className="relative pt-[56px] lg:pt-[104px]">
          <div className="w-full max-w-[588px]">
            <p className="mono text-[12px] leading-[1.4] tracking-[0.14em] text-[var(--v-amber)]">
              DECISION DESK · 08 SEATS · 06 DIMENSIONS
            </p>
            <h1 className="serif mt-6 text-[40px] leading-[1.14] tracking-[-0.01em] text-[var(--v-t1)] lg:text-[52px]">
              写代码之前，
              <br />
              先把这件事审清楚
            </h1>
            <p className="mt-6 max-w-[520px] text-[15px] leading-[1.6] text-[var(--v-t3)]">
              把你要做的决定写下来。八位角色各持立场讨论，AI 面试官逐条追问，最后给你一份能贴上会签的审计报告。
            </p>

            <form
              id="start"
              className="mt-10 scroll-mt-24 lg:absolute lg:inset-x-0 lg:top-[448px] lg:mt-0"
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
                placeholder="例：为连锁门店做一套对账系统"
                className="v-field min-h-[104px] resize-none px-5 py-5 text-[15px] leading-[1.6]"
                onKeyDown={(event) => {
                  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                    event.preventDefault();
                    void handleCreate();
                  }
                }}
              />

              <div className="mt-4 flex flex-wrap items-center gap-4">
                <button
                  ref={magnetRef}
                  type="submit"
                  disabled={!problem.trim() || isCreating}
                  className="v-btn v-btn-solid px-6"
                >
                  {isCreating ? "正在建立决策空间" : "提交问题，进入澄清"}
                  <span aria-hidden="true">→</span>
                </button>
                <span className="mono text-[13px] text-[var(--v-t4)]">按 ⌘ ↵ 提交</span>
              </div>

              {error ? (
                <p role="alert" className="mt-4 text-[13px] text-[var(--v-danger)]">
                  {error}
                </p>
              ) : null}

              <p className="mt-5 text-[12px] leading-[1.4] text-[var(--v-t4)]">
                全程留痕 · 结论可回溯 · 公开链接 30 天后自动失效
              </p>
            </form>
          </div>

          <div className="mt-12 hidden lg:absolute lg:right-0 lg:top-[124px] lg:mt-0 lg:block">
            <div ref={cardRef} className="spot-card relative">
              <div
                ref={tiltRef}
                className="glass relative h-[520px] w-[596px] p-8"
                style={{ ["--ink-deg" as string]: "196deg" }}
              >
                <div className="flex items-baseline justify-between">
                  <span className="mono text-[12px] leading-[1.4] tracking-[0.14em] text-[var(--v-amber)]">
                    AUDIT EXCERPT
                  </span>
                  <span className="mono text-[12px] leading-[1.4] text-[var(--v-t4)]">
                    9631078a · v1
                  </span>
                </div>

                <p className="serif mt-5 text-[20px] leading-[1.4] text-[var(--v-t1)]">
                  六维里两维有证据支撑
                </p>

                <div className="my-6 h-px w-full bg-[rgba(255,255,255,0.10)]" />

                <div className="flex flex-col gap-5" data-hover-group>
                  {EXCERPT.map((row) => (
                    <div
                      key={row.id}
                      data-hover-item
                      className="flex items-baseline gap-3 transition-opacity duration-100"
                    >
                      <span className="mono w-[22px] text-[12px] leading-[1.4] text-[var(--v-t4)]">
                        {row.id}
                      </span>
                      <span className="w-[130px] text-[15px] leading-[1.6] text-[var(--v-t2)]">
                        {row.name}
                      </span>
                      <span
                        className="v-dot"
                        style={{
                          background: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)",
                        }}
                      />
                      <span
                        className="text-[15px] leading-[1.6]"
                        style={{
                          color: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)",
                        }}
                      >
                        {row.verdict}
                      </span>
                    </div>
                  ))}
                </div>

                <div className="my-6 h-px w-full bg-[rgba(255,255,255,0.10)]" />

                <blockquote className="max-w-[500px] text-[15px] leading-[1.6] text-[var(--v-t2)]">
                  「对账耗时随门店数线性上升，4 家门店同时铺开后，财务每月多出 11 小时核对。」
                </blockquote>
                <p className="mt-2.5 text-[12px] leading-[1.4] text-[var(--v-t4)]">
                  引自第 2 轮 · 服务端开发
                </p>

                <span className="mono absolute bottom-6 right-8 text-[11px] text-[rgba(246,242,234,0.38)]">
                  未做美化
                </span>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="mx-auto flex w-full max-w-[1248px] shrink-0 flex-col gap-4 px-6 py-6 lg:h-[94px] lg:flex-row lg:items-center lg:gap-0 lg:px-0 lg:py-0">
        <span className="mono w-[96px] shrink-0 text-[12px] leading-[1.4] text-[var(--v-t4)]">
          流程
        </span>
        <div className="flex flex-wrap items-center gap-x-9 gap-y-2">
          {FLOW.map(([id, title], index) => (
            <span key={id} className="inline-flex items-center gap-2.5">
              <em
                className="mono text-[12px] not-italic leading-[1.4]"
                style={{ color: index === 0 ? "var(--v-amber)" : "var(--v-t4)" }}
              >
                {id}
              </em>
              <span
                className="text-[13px] leading-[1.5]"
                style={{ color: index === 0 ? "var(--v-t2)" : "var(--v-t4)" }}
              >
                {title}
              </span>
            </span>
          ))}
        </div>
        <span className="mono ml-auto hidden text-[12px] leading-[1.4] text-[var(--v-t4)] lg:inline">
          产品脑暴工作台 · PM Brainstorm
        </span>
      </footer>
    </div>
  );
}
