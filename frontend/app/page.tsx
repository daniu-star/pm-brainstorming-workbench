"use client";

import Link from "next/link";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { createSession, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/useAuth";
import {
  ArrowRightIcon,
  BrainIcon,
  LayersIcon,
  PlayIcon,
  SearchIcon,
  ShieldIcon,
  getRoleAvatarSrc,
} from "@/components/icons";
import { NavButtons } from "@/components/NavButtons";
import { Reveal } from "@/components/motion/Reveal";
import { useMagnetic, useSpotlight, useTilt } from "@/lib/interaction";
import dynamic from "next/dynamic";

// 历史抽屉只在点击后出现：延迟加载可减少首屏 JS（冷启动 FCP 的关键路径）。
const HistoryDrawer = dynamic(
  () => import("@/components/HistoryDrawer").then((mod) => mod.HistoryDrawer),
  { ssr: false }
);
import { useSessionStore } from "@/store/sessionStore";

const QUICK_STARTS = [
  "为企业知识库设计一套 AI 搜索与决策系统",
  "重新设计 SaaS 产品的激活与留存路径",
  "验证一款面向产品经理的 AI 工作台",
];

// 与后端八角色名册同序（ROLE_ORDER），头像来自 public/avatars。
const EXPERTS = [
  { id: "ops", name: "产品经理", caption: "范围与取舍" },
  { id: "designer", name: "前端设计师", caption: "层级与状态" },
  { id: "art", name: "美术组", caption: "风格与质感" },
  { id: "cto", name: "服务端开发", caption: "接口与成本" },
  { id: "client_dev", name: "客户端开发", caption: "端上与性能" },
  { id: "algo", name: "算法组", caption: "模型与评测" },
  { id: "qa", name: "测试组", caption: "风险与门禁" },
  { id: "user", name: "用户", caption: "需求与采用" },
];

const WORKFLOW = [
  { index: "01", title: "定义问题", body: "产品教练用关键追问校准用户、场景、替代方案与成功标准。" },
  { index: "02", title: "八位专家推演", body: "产品、设计、美术、服务端、客户端、算法、测试与用户八个席位交叉质询。" },
  { index: "03", title: "结构化沉淀", body: "把对话实时转化为功能、风险、洞察与待验证假设。" },
  { index: "04", title: "专业审计", body: "六个维度逐题判定，缺口与待补分开记，不给出笼统分数。" },
  { index: "05", title: "闭环打磨", body: "五阶段闭环推进到可验证产物，多轮评分迭代后再交付。" },
];


type PosterSpec = { src: string; kicker: string; title: string; body: string };

/** 海报卡：悬停才浮出名字，跟随光标一层暖光，卡片微倾 ≤3°。 */
function PosterCard({ poster }: { poster: PosterSpec }) {
  const spotRef = useSpotlight<HTMLDivElement>(0.1);
  const tiltRef = useTilt<HTMLDivElement>(3);
  return (
    <div ref={spotRef} className="spot-card">
      <figure ref={tiltRef} className="poster group relative overflow-hidden rounded-[4px] border border-[color:var(--v-line-soft)] bg-[var(--v-elev-1)]">
        <div className="relative h-[300px] overflow-hidden sm:h-[360px]">
          <img
            loading="lazy"
            decoding="async"
            src={poster.src}
            alt={`${poster.title} 海报`}
            className="size-full object-cover opacity-[0.9] saturate-[0.86] transition-transform duration-[560ms] ease-[cubic-bezier(.22,.61,.36,1)] group-hover:scale-[1.04]"
          />
          <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(8,12,17,0.10)_0%,rgba(8,12,17,0.62)_58%,rgba(8,12,17,0.96)_100%)]" />
          <figcaption className="absolute inset-x-0 bottom-0 p-5">
            <p className="font-mono text-[13px] tracking-[0.06em] text-[color:var(--v-teal-lit)]">{poster.kicker}</p>
            <h3 className="cap-title mt-2 text-[24px] font-semibold leading-[1.2] text-[color:var(--v-t1)]">{poster.title}</h3>
            <p className="cap-body mt-2 max-w-[24em] text-[15px] leading-[1.7] text-[color:var(--v-t3)]">{poster.body}</p>
          </figcaption>
        </div>
      </figure>
    </div>
  );
}

export default function LandingPage() {
  const router = useRouter();
  // 交互原语：卡片微倾 ≤3°、CTA 磁吸 ≤8px；触屏与减少动效时 hook 自行停用。
  const tiltRef = useTilt<HTMLDivElement>(2.8);
  const magnetRef = useMagnetic<HTMLAnchorElement>(7, 58);
  const submitRef = useMagnetic<HTMLButtonElement>(9, 72);
  const [problem, setProblem] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { isHistoryOpen, toggleHistory } = useSessionStore();
  const { status: authStatus } = useAuth();
  const pendingCreate = useRef(false);

  // 登录完成后自动继续被打断的「开始推演」动作。
  useEffect(() => {
    const onResolved = () => {
      if (!pendingCreate.current) return;
      pendingCreate.current = false;
      void handleCreate();
    };
    window.addEventListener("pm:auth-resolved", onResolved);
    return () => window.removeEventListener("pm:auth-resolved", onResolved);
  });

  // 匿名首次进入时主动给出登录入口：只弹一次（sessionStorage 记忆），
  // 若用户已经在输入就不再打扰。
  useEffect(() => {
    if (authStatus !== "anonymous") return;
    try {
      if (window.sessionStorage.getItem("pm_login_nudge_v1")) return;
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
        window.sessionStorage.setItem("pm_login_nudge_v1", "1");
      } catch {
        /* 隐私模式忽略 */
      }
      window.dispatchEvent(
        new CustomEvent("pm:auth-required", {
          detail: { reason: "登录后会保存你的会话、审计报告与闭环记录。" },
        }),
      );
    }, 1400);
    return () => window.clearTimeout(timer);
  }, [authStatus]);

  const handleCreate = async () => {
    if (!problem.trim() || isCreating) return;
    if (authStatus !== "authed") {
      // 未登录：先弹登录窗，登录成功后由 pm:auth-resolved 续跑。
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
      // 第 42 批：迁到 v2（自动带 Idempotency-Key + 瞬时故障重试），
      // 否则网关抖动一次就会「建会话失败」，用户连产品都进不去。
      const session = await createSession(problem.trim());
      // 初始问题由 POST /api/session 写入并启动首个 clarify Run，链接不再携带 problem
      router.push(`/session/${session.id}`);
    } catch (err) {
      setIsCreating(false);
      setError(err instanceof Error ? err.message : "创建会话失败，请确认后端服务已启动");
    }
  };

  return (
    <main id="main-content" className="landing-shell min-h-dvh overflow-hidden text-[color:var(--v-t1)]">
      <PageAtmosphere
        plate="plate-proof-desk.webp"
        media={{ src: "loop-night-desk.mp4", poster: "plate-proof-desk.webp" }}
        light="left"
        tone="amber"
        veil={0.58}
      />

      <header className="fixed inset-x-0 top-0 z-30 border-b border-[color:var(--v-line-soft)] bg-[rgba(13,19,25,0.88)] px-5 backdrop-blur safe-top">
        <div className="mx-auto flex h-16 max-w-[1320px] items-center justify-between">
          <Link href="/" className="flex min-h-[44px] items-center gap-3" aria-label="PM Brainstorm 首页">
            <span className="flex size-8 items-center justify-center rounded-[6px] border border-[color:var(--v-line)] bg-[rgba(78,143,168,0.14)] text-[color:var(--v-teal-lit)]">
              <BrainIcon size={16} />
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.005em] text-[color:var(--v-t1)]">产品脑暴工作台</span>
          </Link>

          <div className="flex items-center gap-2">
            <Link
              href="/product"
              className="hidden h-11 min-h-[44px] items-center gap-2 rounded-[6px] border border-[color:var(--v-line)] px-4 text-[15px] text-[color:var(--v-t2)] transition-colors duration-150 hover:border-[color:var(--v-line-strong)] hover:text-[color:var(--v-t1)] sm:flex"
            >
              产品全景
            </Link>
            <NavButtons currentPage="landing" sessionId={null} onToggleHistory={toggleHistory} />
          </div>
        </div>
      </header>

      <HistoryDrawer isOpen={isHistoryOpen} onClose={toggleHistory} />

      {/* hero: 左侧主张，右侧推演入口 */}
      <section className="hero-rise relative z-10 mx-auto grid min-h-dvh max-w-[1320px] items-center gap-12 px-8 pb-16 pt-24 lg:grid-cols-[minmax(0,1fr)_470px]">
        <div className="hero-reveal">
          <p className="text-[15px] font-medium tracking-[0.06em] text-[color:var(--v-teal-lit)]">
            产品决策工作台 · 五阶段
          </p>
          <h1 className="v-display mt-5 text-balance text-[52px] leading-[1.14] tracking-[-0.012em] text-[color:var(--v-t1)]">
            先过审，
            <span className="text-[color:var(--v-teal-lit)]">再上线。</span>
          </h1>
          <p className="mt-6 max-w-[512px] text-pretty text-[17px] leading-[1.84] text-[color:var(--v-t2)]">
            八位专家同一张台面，六维审计逐题追问，结论可回溯到原话。
          </p>

          <div className="mt-10 flex flex-wrap items-center gap-3">
            <a
              ref={magnetRef}
              href="#start"
              className="inline-flex h-[52px] items-center gap-2 rounded-[8px] border border-[color:var(--v-line)] px-6 text-[15px] text-[color:var(--v-t1)] transition-colors duration-150 hover:border-[color:var(--v-line-strong)] hover:bg-[rgba(255,255,255,0.03)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[color:var(--v-teal-lit)]"
            >
              写下你要决定的事
              <span aria-hidden="true" className="text-[color:var(--v-teal-lit)]">↓</span>
            </a>
            <Link
              href="/product"
              className="inline-flex h-[52px] items-center gap-2 px-2 text-[15px] text-[color:var(--v-t3)] transition-colors duration-150 hover:text-[color:var(--v-t1)]"
            >
              <PlayIcon size={15} />
              看一场演示
            </Link>
          </div>

          <dl className="mt-14 grid max-w-[512px] grid-cols-3 gap-6 border-t border-[color:var(--v-line-soft)] pt-7">
            {[
              ["08", "常驻席位", "产品经理、前端设计、美术、服务端、客户端、算法、测试、用户"],
              ["06", "审计维度", "证据、用户接受、落地成本逐项判定"],
              ["05", "闭环阶段", "从澄清到上线判定"],
            ].map(([value, label, note]) => (
              <div key={label}>
                <dd className="font-mono text-[24px] font-semibold leading-none tracking-[-0.01em] text-[color:var(--v-t1)] tabular-nums">
                  {value}
                </dd>
                <dt className="mt-2 text-[15px] text-[color:var(--v-t2)]">{label}</dt>
                <p className="mt-1 text-[15px] leading-[1.6] text-[color:var(--v-dim)]">{note}</p>
              </div>
            ))}
          </dl>
        </div>

        {/* 推演入口：创建会话（能力不变，仅换形态） */}
        <div id="start" className="scroll-mt-24">
          <div ref={tiltRef} className="overflow-hidden rounded-[4px] border border-[color:var(--v-line)] bg-[var(--v-elev-2)] shadow-2xl will-change-transform">
            <div className="border-b border-[color:var(--v-line-soft)] px-6 py-3.5">
              <h2 className="text-[15px] font-semibold text-[color:var(--v-t1)]">开始一次推演</h2>
            </div>

            <div className="group/names grid grid-cols-2 gap-px border-b border-[color:var(--v-line-soft)] bg-[var(--v-line-soft)]">
              {EXPERTS.map((expert) => (
                <div key={expert.id} className="peer-dim flex items-center gap-2.5 bg-[var(--v-elev-2)] px-4 py-2">
                  <img
                    src={getRoleAvatarSrc(expert.id)}
                    alt=""
                    width={26}
                    height={26}
                    loading="lazy"
                    decoding="async"
                    className="size-[26px] shrink-0 rounded-full object-cover"
                  />
                  <span className="min-w-0">
                    <span className="block text-[15px] leading-tight text-[color:var(--v-t2)]">{expert.name}</span>
                    <span className="role-caption block text-[13px] leading-tight text-[color:var(--v-dim)]">{expert.caption}</span>
                  </span>
                </div>
              ))}
            </div>

            <div className="p-6 pt-5">
              <label htmlFor="product-direction" className="mb-2.5 block text-[15px] font-medium tracking-[0.04em] text-[color:var(--v-dim)]">
                你在决定什么
              </label>
              <textarea
                id="product-direction"
                value={problem}
                onChange={(event) => setProblem(event.target.value)}
                placeholder="例如：需要重新设计企业 SaaS 的新用户激活路径，但不确定流失发生在哪个环节。"
                rows={3}
                className="w-full resize-none rounded-[8px] border border-[color:var(--v-line)] bg-[var(--v-elev-0)] px-4 py-3 text-[15px] leading-[1.7] text-[color:var(--v-t1)] outline-none transition-colors duration-150 placeholder:text-[color:var(--v-dim)] focus:border-[color:var(--v-teal)] focus-visible:ring-2 focus-visible:ring-[color:var(--v-teal-deep)]"
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    handleCreate();
                  }
                }}
              />

              <div className="mt-3 flex flex-wrap gap-2">
                {QUICK_STARTS.map((item) => (
                  <button type="button" key={item} onClick={() => setProblem(item)} className="inline-flex min-h-[44px] items-center rounded-[6px] border border-[color:var(--v-line-soft)] px-2.5 py-2 text-left text-[15px] text-[color:var(--v-dim)] transition-colors duration-150 hover:border-[color:var(--v-line)] hover:text-[color:var(--v-t2)]">
                    {item}
                  </button>
                ))}
              </div>

              {error && (
                <p role="alert" className="mt-4 rounded-[6px] border border-[rgba(196,87,74,0.32)] bg-[rgba(196,87,74,0.12)] px-3 py-2 text-[15px] text-[#e0a49c]">
                  {error}
                </p>
              )}

              <button ref={submitRef} type="button" onClick={handleCreate} disabled={!problem.trim() || isCreating} className="mt-5 flex h-[46px] w-full items-center justify-center gap-2 rounded-[8px] bg-[var(--v-teal)] text-[15px] font-medium text-[#04121a] transition-colors duration-150 hover:bg-[var(--v-teal-lit)] disabled:cursor-not-allowed disabled:bg-[var(--v-elev-3)] disabled:text-[color:var(--v-dim)]">
                {isCreating ? (
                  <>
                    <span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
                    正在建立决策空间
                  </>
                ) : (
                  <>
                    提交问题，进入澄清
                    <ArrowRightIcon size={16} />
                  </>
                )}
              </button>
            </div>

          </div>
        </div>
      </section>


      {/* 海报墙：把六维审计、闭环、会话库做成三张可读的招贴 */}
      <Reveal as="section" className="relative z-10 px-8 pb-6">
        <div className="mx-auto max-w-[1320px]">
          <div className="poster-grid grid gap-4 md:grid-cols-3">
            {[
              { src: "/media/doc-letterpress.webp", kicker: "AUDIT", title: "证据墙", body: "六维逐题判定，缺口与待补分开记。" },
              { src: "/media/plate-paper-stack.webp", kicker: "LOOP", title: "三块石头", body: "每一轮都留下可落地的产物与判定。" },
              { src: "/media/doc-paper-scan.webp", kicker: "LIBRARY", title: "档案抽屉", body: "会话、版本、报告都在同一个索引里。" },
            ].map((poster) => (
              <PosterCard key={poster.src} poster={poster} />
            ))}
          </div>
        </div>
      </Reveal>
      {/* 五阶段：从问题到上线判定 */}
      <Reveal as="section" className="relative z-10 border-t border-[color:var(--v-line-soft)] px-8 py-20">
        <div className="mx-auto max-w-[1320px]">
          <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
            <div>
              <h2 className="max-w-2xl text-balance text-[34px] font-semibold leading-[1.24] tracking-[-0.015em] text-[color:var(--v-t1)]">
                一条把直觉变成证据的流水线
              </h2>
              <p className="mt-3 max-w-[560px] text-[15px] leading-[1.8] text-[color:var(--v-t2)]">
                每一步都留下可判定的产物：问题定义、角色提问、结构化画布、六维审计、闭环落地。
              </p>
            </div>
            <Link href="/product" className="inline-flex min-h-[44px] items-center gap-2 text-[15px] text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)]">
              查看完整产品介绍
              <ArrowRightIcon size={15} />
            </Link>
          </div>

          <ol className="mt-12 divide-y divide-[color:var(--v-line-soft)] border-y border-[color:var(--v-line-soft)]">
            {WORKFLOW.map((item) => (
              <li key={item.index} className="grid gap-3 py-5 md:grid-cols-[64px_220px_minmax(0,1fr)] md:items-baseline">
                <span className="font-mono text-[15px] text-[color:var(--v-teal)] tabular-nums">{item.index}</span>
                <h3 className="text-[17px] font-semibold text-[color:var(--v-t1)]">{item.title}</h3>
                <p className="text-[15px] leading-[1.75] text-[color:var(--v-t2)]">{item.body}</p>
              </li>
            ))}
          </ol>

          <div className="mt-12 grid gap-4 md:grid-cols-3">
            {[
              { icon: LayersIcon, title: "结构化，不是聊天记录", body: "功能、风险、问题、洞察沉淀到同一张画布，随时可回看。" },
              { icon: ShieldIcon, title: "审计式压力测试", body: "六个维度逐题判定，找的是盲区与不可证伪的假设。" },
              { icon: SearchIcon, title: "结论保留出处", body: "每条结论都能回到提出它的角色与原话。" },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <article key={item.title} className="rounded-[4px] border border-[color:var(--v-line-soft)] bg-[var(--v-elev-1)] p-5">
                  <Icon size={18} className="text-[color:var(--v-teal)]" />
                  <h3 className="mt-4 text-[15px] font-semibold text-[color:var(--v-t1)]">{item.title}</h3>
                  <p className="mt-2 text-[15px] leading-[1.7] text-[color:var(--v-t2)]">{item.body}</p>
                </article>
              );
            })}
          </div>
        </div>
      </Reveal>

      <footer className="relative z-10 border-t border-[color:var(--v-line-soft)] px-8 py-8 text-center text-[15px] text-[color:var(--v-dim)]">
        产品脑暴工作台 · PM Brainstorm
      </footer>
    </main>
  );
}
