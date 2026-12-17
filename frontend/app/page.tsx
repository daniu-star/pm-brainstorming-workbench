"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { createSession, listSessions } from "@/lib/api";
import type { SessionSummary } from "@/lib/types";
import { LEAD_LABELS, leadForLanding, leadForSummary, summaryStageText } from "@/lib/lead";
import { LeadBar } from "@/components/nav/LeadBar";
import { track } from "@/lib/analytics";
import { authStatusNow, useAuth } from "@/lib/useAuth";
import { Chrome } from "@/components/layout/Chrome";
import { useMagnetic, useRevealOnScroll, useSpotlight, useTilt } from "@/lib/interaction";

const QUICK_STARTS = [
  "为连锁门店做一套对账系统",
  "重新设计 SaaS 的激活路径",
  "验证一款面向产品经理的 AI 工作台",
];

/** 议题草稿：登录墙前后都不能丢。
 *
 * 落地页点「提交问题」时若未登录，会先弹登录；若用户选择「打开完整登录页」，
 * 页面会卸载重载，所以草稿写 localStorage、待续标志写 sessionStorage，
 * 登录后回到落地页会自动恢复草稿并续上创建。
 */
const DRAFT_KEY = "pm_problem_draft_v1";
const PENDING_KEY = "pm_pending_create_v1";

function readDraft(): string {
  try {
    return window.localStorage.getItem(DRAFT_KEY) ?? "";
  } catch {
    return "";
  }
}

function writeDraft(value: string) {
  try {
    if (value) window.localStorage.setItem(DRAFT_KEY, value);
    else window.localStorage.removeItem(DRAFT_KEY);
  } catch {
    /* 隐私模式忽略 */
  }
}

function setPendingCreate(on: boolean) {
  try {
    if (on) window.sessionStorage.setItem(PENDING_KEY, "1");
    else window.sessionStorage.removeItem(PENDING_KEY);
  } catch {
    /* 隐私模式忽略 */
  }
}

function hasPendingCreate(): boolean {
  try {
    return window.sessionStorage.getItem(PENDING_KEY) === "1";
  } catch {
    return false;
  }
}

/** 固定示例（演示数据，非真实会话）：右卡是原型结构示意，不随数据库变化。
 *
 * 这是**演示数据**，不能写成「最近一次审计」或「真实审计」；文案必须明确标注「示例」。
 * 真正的最新审计在登录后的工作台里。 */
// 三个维度、带序号：原型右卡就是这个结构。序号不是装饰，是「审计逐维编号」的证据。
const EXCERPT = [
  { id: "01", name: "问题真实性", verdict: "已核实", tone: "teal" },
  { id: "02", name: "方案有效性", verdict: "已核实", tone: "teal" },
  { id: "03", name: "技术风险", verdict: "存在缺口", tone: "red" },
];

const FLOW = [
  ["01", "澄清", "七个字段补齐范围与验收"],
  ["02", "提问", "八席轮流质询，把分歧留在台面上"],
  ["03", "推演", "按轮次把方案推到可判定"],
  ["04", "审计", "六维逐题判定，缺口分开记"],
  ["05", "闭环", "结论、证据与下一步"],
];

export default function LandingPage() {
  const router = useRouter();
  const { status: authStatus } = useAuth();
  const [problem, setProblem] = useState("");
  const [recent, setRecent] = useState<SessionSummary[]>([]);
  // Round160：从报告页 / 交付终局「再启新议题」回到首页时，说明上一个议题的状态，
  // 避免用户以为跳回首页是「丢了刚才的东西」。
  const [fromPrev, setFromPrev] = useState<"ship" | "report" | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingCreate = useRef(false);
  const autoResumed = useRef(false);
  const createInFlight = useRef(false);

  const cardRef = useSpotlight<HTMLDivElement>(0.16);
  const tiltRef = useTilt<HTMLDivElement>(3);
  const magnetRef = useMagnetic<HTMLButtonElement>(6, 64);
  useRevealOnScroll();

  // 落地页浏览打点（F1）。
  useEffect(() => {
    track("landing_view");
  }, []);

  // 「再启新议题」回来时带 from=ship / from=report：只做一句上下文说明，不拦表单。
  useEffect(() => {
    try {
      const from = new URLSearchParams(window.location.search).get("from");
      if (from === "ship" || from === "report") setFromPrev(from);
    } catch {
      /* 隐私模式/异常 URL 忽略 */
    }
  }, []);

  // 已登录时把最近会话放到顶部：从工作台/报告页回到这里不用重写议题，
  // 点一下就能回到离开的地方（Round157）。
  useEffect(() => {
    if (authStatus !== "authed") {
      setRecent([]);
      return;
    }
    let cancelled = false;
    void listSessions({ limit: 3 })
      .then((page) => {
        if (!cancelled) setRecent(page.items ?? []);
      })
      .catch(() => {
        // 历史会话拉取失败不打扰落地页：表单照常可用
        if (!cancelled) setRecent([]);
      });
    return () => {
      cancelled = true;
    };
  }, [authStatus]);

  // 回到落地页时恢复未提交的议题草稿：从完整登录页回来也不会丢。
  useEffect(() => {
    const saved = readDraft();
    if (saved) setProblem((prev) => prev || saved);
  }, []);

  // 弹窗登录完成后自动继续被打断的「提交问题」。
  useEffect(() => {
    const onResolved = () => {
      if (!pendingCreate.current) return;
      pendingCreate.current = false;
      void handleCreate();
    };
    window.addEventListener("pm:auth-resolved", onResolved);
    return () => window.removeEventListener("pm:auth-resolved", onResolved);
  });

  // 从完整登录页回到落地页：草稿已恢复、登录态确认、离开前点过提交 → 自动续上。
  useEffect(() => {
    if (autoResumed.current || authStatus !== "authed" || !problem.trim()) return;
    if (pendingCreate.current || !hasPendingCreate()) return;
    autoResumed.current = true;
    void handleCreate();
  }, [authStatus, problem]);

  const updateProblem = (value: string) => {
    setProblem(value);
    writeDraft(value);
    if (error) setError(null);
  };

  const handleCreate = async () => {
    const value = problem.trim();
    if (!value) {
      setError("先写下要在动工之前审清楚的那件事。");
      return;
    }
    if (isCreating || createInFlight.current) return;
    // 登录成功的同一个事件回合里，渲染快照 authStatus 还没更新，必须再读一次模块级状态，
    // 否则会把自己重新弹回登录框（死循环）。
    if (authStatus !== "authed" && authStatusNow() !== "authed") {
      // 登录墙不丢议题：草稿落 localStorage、待续标志落 sessionStorage，登录后自动续上。
      writeDraft(value);
      setPendingCreate(true);
      pendingCreate.current = true;
      track("problem_submit", { authed: false });
      window.dispatchEvent(
        new CustomEvent("pm:auth-required", {
          detail: { reason: "创建会话需要先登录，登录后会自动继续，已写的议题不会丢。" },
        }),
      );
      return;
    }
    createInFlight.current = true;
    setIsCreating(true);
    setError(null);
    track("problem_submit", { authed: true });
    try {
      const session = await createSession(value);
      // Round157：建会话后保留草稿——回到落地页还能看到上次输入，不用重敲一遍。
      setPendingCreate(false);
      pendingCreate.current = false;
      track("session_created", { session_id: session.id });
      router.push(`/session/${session.id}`);
    } catch (err) {
      setPendingCreate(false);
      pendingCreate.current = false;
      autoResumed.current = false;
      setIsCreating(false);
      setError(err instanceof Error ? err.message : "暂时没能建立决策空间，已记录，点一次重试");
    } finally {
      createInFlight.current = false;
    }
  };

  return (
    <div className="relative isolate flex min-h-[900px] flex-col overflow-hidden text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-landing.jpg')" }} />
        {/* 角部补一层暖：底板右下是冷天空，直接露出来会被读成「冷光外溢」 */}
        <div
          className="absolute inset-0 bg-[radial-gradient(760px_460px_at_97%_92%,rgba(240,177,115,0.20),transparent_68%),radial-gradient(620px_380px_at_4%_97%,rgba(240,177,115,0.12),transparent_70%)]"
        />
        <div className="absolute inset-x-0 top-0 h-[150px] bg-[linear-gradient(180deg,rgba(6,9,13,0.72),rgba(6,9,13,0.28)_52%,transparent)]" />
        {/* 右卡后面必须有一团光：磨砂玻璃透出来的若不是光，就一定是黑——那是「实底」的唯一来源 */}
        <div className="absolute inset-0 bg-[radial-gradient(640px_560px_at_88%_40%,rgba(240,177,115,0.30),rgba(240,177,115,0.10)_46%,transparent_72%)]" />
        {/* 光点只留在版心之外：压字的散景就是把照片读成模板的原因。
            原型是「窗帘缝里的暖光」——光斑要从画面边角渗进来，不能铺在文字上。 */}
        <div className="bokeh" style={{ opacity: 0.62 }}>
          <i className="warm" style={{ width: 130, height: 130, left: "-3%", top: "-4%", opacity: 0.5 }} />
          <i className="warm" style={{ width: 84, height: 84, left: "9%", top: "-2%", opacity: 0.34 }} />
          <i className="warm" style={{ width: 58, height: 58, left: "21%", top: "2%", opacity: 0.22 }} />
          <i className="cool" style={{ width: 72, height: 72, left: "96%", top: "4%", opacity: 0.26 }} />
          <i className="warm" style={{ width: 64, height: 64, left: "97%", top: "88%", opacity: 0.3 }} />
          <i className="warm" style={{ width: 96, height: 96, left: "-3%", top: "90%", opacity: 0.42 }} />
          <i className="warm" style={{ width: 52, height: 52, left: "4%", top: "72%", opacity: 0.2 }} />
        </div>
      </div>

      <Chrome loginTone="solid" bare />

      <main
        id="main-content"
        className="mx-auto flex w-full max-w-[1248px] flex-1 flex-col px-6 lg:px-0"
      >
        <div className="pt-5">
          <LeadBar lead={leadForLanding()} quiet />
        </div>

        {authStatus === "authed" && recent.length > 0 ? (
          <section id="resume" aria-label="继续上次会话" className="scroll-mt-24 pt-5">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">继续上次会话</p>
              <p className="text-[13px] text-[color:var(--v-t4)]">不用重写议题，点一下回到离开的地方</p>
            </div>
            <ul className="grid gap-3 md:grid-cols-3">
              {recent.map((item) => {
                const itemLead = leadForSummary(item);
                const stageText = itemLead ? LEAD_LABELS[itemLead.stage] : summaryStageText(item.phase);
                const nextText = itemLead?.next?.label ?? "继续";
                return (
                  <li key={item.id}>
                    <Link
                      href={`/session/${item.id}`}
                      className="group flex min-h-[72px] items-center gap-3 rounded-xl border border-[rgba(255,255,255,0.10)] bg-[rgba(14,19,25,0.62)] px-4 py-3 transition-colors duration-150 hover:border-[rgba(240,177,115,0.42)] hover:bg-[rgba(20,26,33,0.78)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--v-amber)]"
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[15px] leading-[1.5] text-[var(--v-t1)]">
                          {item.problem_statement?.trim() || "未命名议题"}
                        </span>
                        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] leading-[1.5] text-[color:var(--v-t4)]">
                          <span className="text-[var(--v-amber)]">{stageText}</span>
                          <span aria-hidden="true">·</span>
                          <span>{`下一步：${nextText}`}</span>
                        </span>
                      </span>
                      <span
                        aria-hidden="true"
                        className="shrink-0 text-[15px] text-[color:var(--v-t4)] transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-[var(--v-amber)]"
                      >
                        →
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}

        <section className="relative pt-[56px] lg:pt-[104px]">
          <div className="w-full max-w-[588px]">
            <h1 className="serif text-[44px] leading-[1.12] tracking-[-0.01em] text-[var(--v-t1)] lg:text-[56px]">
              先审清楚，再动手
            </h1>
            <p className="mt-6 max-w-[460px] text-[17px] leading-[1.75] text-[var(--v-t3)]">
              八席各持立场，审计官逐题要证据。
            </p>
            <dl className="mt-10 flex items-stretch gap-10 border-t border-[rgba(255,255,255,0.10)] pt-7">
              {[
                ["8", "常驻八席"],
                ["6", "审计维度"],
                ["1", "份可带走的报告"],
              ].map(([value, label]) => (
                <div key={label} className="min-w-0">
                  <dt className="mono text-[24px] leading-[1.1] text-[var(--v-amber)]">{value}</dt>
                  <dd className="mt-1.5 text-[13px] leading-[1.4] text-[var(--v-t4)]">{label}</dd>
                </div>
              ))}
            </dl>

            {fromPrev ? (
              <p className="mt-6 rounded-[4px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3.5 py-2.5 text-[13px] leading-[1.7] text-[color:var(--v-amber)]" role="status">
                {fromPrev === "ship"
                  ? "上一个议题已交付：交付单在闭环工作台里，可以预览、复制或打印成 PDF。"
                  : "上一个议题已出审计报告：可以回报告页继续，或在这里开一个新议题。"}
              </p>
            ) : null}

            <form
              id="start"
              className="mt-9 scroll-mt-24 xl:absolute xl:left-0 xl:top-[404px] xl:mt-0 xl:w-[588px]"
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
                onChange={(event) => updateProblem(event.target.value)}
                placeholder="例：为连锁门店做一套对账系统"
                className="v-field min-h-[104px] resize-none px-5 py-5 text-[15px] leading-[1.6]"
                onKeyDown={(event) => {
                  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                    event.preventDefault();
                    void handleCreate();
                  }
                }}
              />

              <div className="mt-6 flex flex-wrap items-center gap-4">
                <button
                  ref={magnetRef}
                  type="submit"
                  disabled={isCreating}

                  className="v-btn v-btn-solid px-6"
                >
                  {isCreating ? "正在建立决策空间" : "提交问题，进入澄清"}
                  <span aria-hidden="true">→</span>
                </button>
              </div>

              <p className="mt-4 text-[13px] leading-[1.7] text-[color:var(--v-t4)]">
                全程留痕 · 结论可回溯 · 公开链接 30 天后自动失效
              </p>
              <p className="mt-1 text-[13px] leading-[1.7] text-[color:var(--v-t4)]">
                未登录也可以先写；提交时再登录，议题草稿会自动保留，登录后继续。
              </p>

              {error ? (
                <p role="alert" className="mt-4 text-[13px] text-[var(--v-danger)]">
                  {error}
                </p>
              ) : null}

            </form>
          </div>

          <div className="mt-12 hidden w-full max-w-[596px] lg:block xl:absolute xl:right-0 xl:top-[124px] xl:mt-0 xl:w-[596px]">
            <div ref={cardRef} className="spot-card relative">
              <div
                ref={tiltRef}
                data-tilt
                className="glass glass--text relative h-[480px] w-full max-w-[596px] p-10 xl:w-[596px]"
                style={{ ["--ink-deg" as string]: "196deg" }}
              >
                <span className="mono text-[13px] leading-[1.4] tracking-[0.14em] text-[var(--v-amber)]">
                  示例摘录 · 演示数据（非真实会话）
                </span>

                <p className="serif mt-6 text-[20px] leading-[1.42] text-[color:var(--v-t2)]">
                  两维有证据，一维是缺口
                </p>

                <div className="my-8 h-px w-full bg-[rgba(255,255,255,0.10)]" />

                <div className="flex flex-col gap-7" data-hover-group>
                  {EXCERPT.map((row) => (
                    <div
                      key={row.id}
                      data-hover-item
                      className="flex items-baseline gap-4 transition-opacity duration-100"
                    >
                      <span className="w-[176px] whitespace-nowrap text-[17px] leading-[1.6] text-[var(--v-t2)]">
                        <span className="mono mr-2 text-[13px] tabular-nums text-[color:var(--v-t4)]">
                          {row.id}
                        </span>
                        {row.name}
                      </span>
                      <span
                        className="v-dot"
                        style={{
                          background: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)",
                        }}
                      />
                      <span
                        className="text-[17px] leading-[1.6]"
                        style={{
                          color: row.tone === "red" ? "var(--v-danger)" : "var(--v-teal)",
                        }}
                      >
                        {row.verdict}
                      </span>
                    </div>
                  ))}
                </div>

                <div className="my-8 h-px w-full bg-[rgba(255,255,255,0.10)]" />

                <blockquote className="max-w-[500px] text-[17px] leading-[1.72] text-[var(--v-t2)]">
                  「对账耗时随门店数线性上升，4 家门店同时铺开后，财务每月多出 11 小时核对。」
                </blockquote>
                <p className="mt-4 text-[13px] leading-[1.5] text-[var(--v-t4)]">
                  示例数据 · 引自第 2 轮 · 服务端开发
                </p>

              </div>
            </div>
          </div>
        </section>
      </main>

      <section data-reveal data-reveal-step={1} className="mx-auto w-full max-w-[1248px] px-6 lg:px-0">
        <div className="grid gap-4 pt-9 lg:grid-cols-[653px_minmax(0,1fr)] lg:items-start lg:gap-0">
          <p className="mono shrink-0 text-[13px] leading-[1.4] tracking-[0.12em] text-[var(--v-amber)]">
            报告给出的下一步（示例）
          </p>
          <dl className="grid gap-4">
            <div>
              <dt className="text-[15px] leading-[1.6] text-[var(--v-t2)]">
                补数据库级租户约束
              </dt>
              <dd className="mt-1 text-[13px] leading-[1.4] text-[var(--v-t4)]">
                技术风险 · 示例数据
              </dd>
            </div>
            <div>
              <dt className="text-[15px] leading-[1.6] text-[var(--v-t2)]">
                写清对账时长的验收线，再重跑第一题
              </dt>
              <dd className="mt-1 text-[13px] leading-[1.4] text-[var(--v-t4)]">
                问题真实性 · 示例数据
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <footer data-reveal data-reveal-step={2} className="mx-auto flex w-full max-w-[1248px] shrink-0 items-center justify-between border-t border-[rgba(255,255,255,0.10)] px-6 pb-10 pt-6 lg:h-[94px] lg:px-1 lg:pb-0">
        <span className="text-[13px] leading-[1.4] text-[var(--v-t4)]">产品脑暴工作台</span>
        <span className="text-[13px] leading-[1.4] text-[var(--v-t4)]">
          答满 3 题即可生成报告，六维越全结论越稳
        </span>
      </footer>
    </div>
  );
}
