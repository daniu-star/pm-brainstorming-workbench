import Link from "next/link";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import {
  ArrowRightIcon,
  BrainIcon,
  CodeIcon,
  LayersIcon,
  PlayIcon,
  SearchIcon,
  ShieldIcon,
  SignalIcon,
  VideoIcon,
} from "@/components/icons";

const CAPABILITIES = [
  {
    code: "01 / DISCOVERY",
    icon: SearchIcon,
    title: "产品教练",
    description: "在讨论开始前，澄清目标用户、核心问题、现有替代方案、产品形态与成功标准。",
  },
  {
    code: "02 / SIMULATION",
    icon: BrainIcon,
    title: "多角色圆桌",
    description: "CTO、设计师、运营和目标用户从互相冲突的立场，对方案进行交叉推演。",
  },
  {
    code: "03 / SYNTHESIS",
    icon: LayersIcon,
    title: "实时产品画布",
    description: "把长对话压缩为可追溯的功能树，标记功能、风险、问题与关键洞察。",
  },
  {
    code: "04 / AUDIT",
    icon: VideoIcon,
    title: "AI 审计专业通话",
    description: "用专业视频通话体验承载六维压力测试，让审计过程更专注、更具仪式感。",
  },
];

const STEPS = [
  ["输入议题", "用一句话描述你正在推进、怀疑或难以取舍的产品方向。"],
  ["回答澄清", "产品教练通过 3–5 个问题建立完整的决策上下文。"],
  ["观察推演", "四位专家依次给出判断，你可以随时追问任一角色。"],
  ["进入审计", "在专业通话中回答连续质询，最终得到未解决缺口清单。"],
];

export default function ProductPage() {
  return (
    <main className="product-cinema min-h-dvh overflow-hidden text-[color:var(--v-t1)]">
      <PageAtmosphere photo="bg-dusk-void.jpg" light="right" tone="amber" veil={0.58} />
      <header className="fixed inset-x-0 top-0 z-30 border-b border-white/10 bg-[rgba(12,17,22,0.90)] px-5 safe-top">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between">
          <Link href="/" className="flex items-center gap-3">
            <span className="flex size-9 items-center justify-center rounded-lg border border-[rgba(84,217,234,0.30)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
              <BrainIcon size={18} />
            </span>
            <span className="text-sm font-semibold text-[color:var(--v-t1)]">PM Brainstorm</span>
          </Link>
          <div className="flex items-center gap-2">
            <Link
              href="/login"
              className="inline-flex h-10 items-center rounded-lg px-3 text-xs font-medium text-[color:var(--v-t2)] transition-colors duration-150 hover:text-[color:var(--v-t1)]"
            >
              登录
            </Link>
            <Link
              href="/"
              className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--v-teal)] px-4 text-xs font-semibold text-[#031014] transition-colors duration-150 hover:bg-[rgba(143,201,219,1)]"
            >
              开始使用
              <ArrowRightIcon size={14} />
            </Link>
          </div>
        </div>
      </header>

      <section className="relative mx-auto flex min-h-dvh max-w-7xl items-center px-5 pb-16 pt-28 lg:px-8">
        <div className="grid w-full items-center gap-14 lg:grid-cols-[0.9fr_1.1fr]">
          <div className="cinema-reveal">
            <div className="mb-7 flex items-center gap-3 text-[14px] font-semibold uppercase text-[color:var(--v-teal-lit)]">
              <span className="h-px w-12 bg-[rgba(143,201,219,0.50)]" />
              Product Intelligence Film / 2026
            </div>
            <h1 className="text-balance text-5xl font-semibold leading-[1.02] text-[color:var(--v-t1)] md:text-7xl">
              产品决策，
              <span className="block text-[color:var(--v-teal-lit)]">不再依赖孤独思考。</span>
            </h1>
            <p className="mt-7 max-w-xl text-pretty text-base leading-8 text-[color:var(--v-t3)]">
              PM Brainstorm 是面向产品经理的 AI 决策推演系统。
              它不是另一个聊天机器人，而是一间随时待命的产品作战室：
              负责澄清问题、制造观点冲突、沉淀结构，并审计你的方案。
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              <Link
                href="/"
                className="inline-flex h-12 items-center gap-2 rounded-lg bg-[var(--v-teal)] px-6 text-sm font-semibold text-[#031014] hover:bg-[rgba(143,201,219,1)]"
              >
                进入决策空间
                <ArrowRightIcon size={15} />
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex h-12 items-center gap-2 rounded-lg border border-white/15 px-6 text-sm font-medium text-[color:var(--v-t2)] hover:border-white/30 hover:text-[color:var(--v-t1)]"
              >
                <PlayIcon size={15} />
                观看工作方式
              </a>
            </div>
          </div>

          <div className="cinema-reveal grid gap-4">
            <figure className="relative overflow-hidden rounded-[12px] border border-[color:var(--v-line)]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/img/band-product.jpg"
                alt="四种角色在同一张台面上推演"
                className="h-[190px] w-full object-cover saturate-[0.62]"
              />
              <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(12,17,22,0.10)_0%,rgba(12,17,22,0.52)_58%,rgba(12,17,22,0.92)_100%)]" />
              <figcaption className="absolute inset-x-5 bottom-4 text-[14px] tracking-[0.08em] text-[color:var(--v-t2)]">
                同一张台面 · 四种角色同时在场
              </figcaption>
            </figure>
          <div className="film-frame rounded-[12px] p-5 md:p-8">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[14px] uppercase text-[color:var(--v-t3)]">Decision Signal / Live</p>
                <h2 className="mt-1 text-sm font-semibold text-[color:var(--v-t1)]">产品方案审计态势</h2>
              </div>
              <span className="flex items-center gap-2 text-[14px] text-[color:var(--v-sage)]">
                <span className="size-1.5 rounded-full bg-[rgba(127,169,140,1)]" />
                运行中
              </span>
            </div>

            <div className="film-rule my-6" />

            <div className="grid gap-5 sm:grid-cols-[1.1fr_0.9fr]">
              <div className="rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-[14px] uppercase text-[color:var(--v-t3)]">Risk exposure</span>
                  <span className="font-mono text-xs text-[color:var(--v-teal-lit)] tabular-nums">68 / 100</span>
                </div>
                <svg viewBox="0 0 420 170" className="mt-4 w-full" role="img" aria-label="产品风险趋势图">
                  <defs>
                    <linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
                      <stop offset="0%" stopColor="#67e8f9" stopOpacity="0.28" />
                      <stop offset="100%" stopColor="#67e8f9" stopOpacity="0" />
                    </linearGradient>
                  </defs>
                  {[30, 70, 110, 150].map((y) => (
                    <line key={y} x1="0" y1={y} x2="420" y2={y} stroke="rgba(255,255,255,.08)" />
                  ))}
                  <path
                    d="M0 140 C55 132 70 86 122 101 S205 126 245 72 S330 36 420 49 V170 H0Z"
                    fill="url(#area)"
                  />
                  <path
                    d="M0 140 C55 132 70 86 122 101 S205 126 245 72 S330 36 420 49"
                    fill="none"
                    stroke="#67e8f9"
                    strokeWidth="3"
                  />
                  <circle cx="420" cy="49" r="5" fill="#67e8f9" />
                </svg>
                <div className="mt-3 flex justify-between text-[14px] text-[color:var(--v-t3)]">
                  <span>问题定义</span>
                  <span>方案推演</span>
                  <span>专业审计</span>
                </div>
              </div>

              <div className="space-y-3">
                {[
                  ["问题证据", 82],
                  ["方案聚焦", 71],
                  ["技术可行", 64],
                  ["商业闭环", 48],
                ].map(([label, score]) => (
                  <div key={label as string} className="rounded-lg border border-white/10 bg-white/[0.02] p-3">
                    <div className="flex items-center justify-between text-[14px]">
                      <span className="text-[color:var(--v-t3)]">{label}</span>
                      <span className="font-mono text-[color:var(--v-t2)] tabular-nums">{score}%</span>
                    </div>
                    <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/10">
                      <div className="h-full rounded-full bg-[var(--v-teal)]" style={{ width: `${score}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-5 grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-white/10 bg-white/10 text-center">
              {[
                ["17", "关键洞察"],
                ["09", "显性风险"],
                ["06", "待验证假设"],
              ].map(([value, label]) => (
                <div key={label} className="bg-[var(--v-card)] px-3 py-4">
                  <div className="font-mono text-xl font-semibold text-[color:var(--v-t1)] tabular-nums">{value}</div>
                  <div className="mt-1 text-[14px] text-[color:var(--v-t3)]">{label}</div>
                </div>
              ))}
            </div>
          </div>
          </div>
        </div>
      </section>

      <section className="border-y border-white/10 bg-[#080d13] px-5 py-24 lg:px-8">
        <div className="mx-auto max-w-7xl">
          <div className="max-w-3xl">
            <p className="text-xs font-semibold uppercase text-[color:var(--v-teal-lit)]">The system</p>
            <h2 className="mt-4 text-balance text-4xl font-semibold text-[color:var(--v-t1)] md:text-5xl">
              四个能力模块，组成一条完整决策链
            </h2>
          </div>

          <div className="mt-12 grid gap-px overflow-hidden rounded-[12px] border border-white/10 bg-white/10 md:grid-cols-2">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              return (
                <article key={item.title} className="group bg-[#090f16] p-7 transition-colors duration-150 hover:bg-[#0c151f]">
                  <div className="flex items-start justify-between">
                    <Icon size={22} className="text-[color:var(--v-teal-lit)]" />
                    <span className="font-mono text-[14px] text-[color:var(--v-t3)]">{item.code}</span>
                  </div>
                  <h3 className="mt-10 text-xl font-semibold text-[color:var(--v-t1)]">{item.title}</h3>
                  <p className="mt-3 max-w-lg text-pretty text-sm leading-7 text-[color:var(--v-t3)]">{item.description}</p>
                </article>
              );
            })}
          </div>
        </div>
      </section>

      <section id="how-it-works" className="scroll-mt-20 px-5 py-24 lg:px-8">
        <div className="mx-auto max-w-7xl">
          <div className="grid gap-16 lg:grid-cols-[0.8fr_1.2fr]">
            <div>
              <p className="text-xs font-semibold uppercase text-[color:var(--v-teal-lit)]">Field guide</p>
              <h2 className="mt-4 text-balance text-4xl font-semibold text-[color:var(--v-t1)]">四步完成一次产品审计</h2>
              <p className="mt-5 text-pretty text-sm leading-7 text-[color:var(--v-t3)]">
                无需学习复杂框架。系统把成熟的产品方法论放进对话与审计流程，
                让你专注于判断本身。
              </p>
              <div className="mt-8 flex items-center gap-3 rounded-[12px] border border-[rgba(84,217,234,0.15)] bg-[rgba(84,217,234,0.5)] p-4">
                <ShieldIcon size={20} className="shrink-0 text-[color:var(--v-teal-lit)]" />
                <p className="text-xs leading-5 text-[color:var(--v-t1)]">
                  审计覆盖问题有效性、方案有效性、技术风险、商业可行性、用户采用和执行风险。
                </p>
              </div>
            </div>

            <ol className="space-y-3">
              {STEPS.map(([title, body], index) => (
                <li key={title} className="grid grid-cols-[3rem_1fr] gap-4 rounded-[12px] border border-white/10 bg-white/[0.02] p-5">
                  <span className="font-mono text-sm text-[color:var(--v-teal-lit)] tabular-nums">0{index + 1}</span>
                  <div>
                    <h3 className="text-sm font-semibold text-[color:var(--v-t1)]">{title}</h3>
                    <p className="mt-2 text-pretty text-xs leading-6 text-[color:var(--v-t3)]">{body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </section>

      <section className="border-t border-white/10 px-5 py-24 lg:px-8">
        <div className="mx-auto max-w-5xl text-center">
          <div className="mx-auto flex size-12 items-center justify-center rounded-[12px] border border-[rgba(84,217,234,0.20)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
            <SignalIcon size={21} />
          </div>
          <h2 className="mt-7 text-balance text-4xl font-semibold text-[color:var(--v-t1)] md:text-5xl">
            下一次重要评审之前，先让 AI 审计一遍。
          </h2>
          <p className="mx-auto mt-5 max-w-2xl text-pretty text-sm leading-7 text-[color:var(--v-t3)]">
            用更低的成本暴露错误假设，用更清晰的证据推动组织共识。
          </p>
          <Link
            href="/"
            className="mt-9 inline-flex h-12 items-center gap-2 rounded-lg bg-[var(--v-teal)] px-7 text-sm font-semibold text-[#031014] hover:bg-[rgba(143,201,219,1)]"
          >
            创建第一次产品推演
            <ArrowRightIcon size={15} />
          </Link>
        </div>
      </section>

      <footer className="border-t border-white/10 px-5 py-8">
        <div className="mx-auto flex max-w-7xl items-center justify-between text-[14px] text-[color:var(--v-t3)]">
          <span>PM Brainstorm © 2026</span>
          <span className="hidden items-center gap-2 sm:flex">
            <CodeIcon size={12} />
            Built for product decisions
          </span>
        </div>
      </footer>
    </main>
  );
}
