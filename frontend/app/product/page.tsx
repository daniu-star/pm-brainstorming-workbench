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
    description: "八位专家从互相冲突的立场，对方案进行交叉推演。",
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
    title: "六维审计",
    description: "六个维度逐题判定，缺口与待补分开记，每问都留证据。",
  },
];

const STEPS = [
  ["输入议题", "用一句话描述你正在推进、怀疑或难以取舍的产品方向。"],
  ["回答澄清", "产品教练通过 3–5 个问题建立完整的决策上下文。"],
  ["交叉推演", "八位专家交叉质询，你可以随时追问任一角色，也可以只盯有分歧的那一位。"],
  ["进入审计", "逐题回答六维质询，得到一份带证据与缺口清单的报告。"],
];

export default function ProductPage() {
  return (
    <main className="product-cinema min-h-dvh overflow-hidden text-[color:var(--v-t1)]">
      <PageAtmosphere plate="doc-reading-room.webp" light="right" tone="amber" veil={0.62} />
      <header className="fixed inset-x-0 top-0 z-30 border-b border-white/10 bg-[rgba(12,17,22,0.90)] px-5 safe-top">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between">
          <Link href="/" className="flex min-h-[44px] items-center gap-3">
            <span className="flex size-9 items-center justify-center rounded-lg border border-[rgba(99,194,222,0.30)] bg-[rgba(78,143,168,0.10)] text-[color:var(--v-teal-lit)]">
              <BrainIcon size={18} />
            </span>
            <span className="text-[15px] font-semibold text-[color:var(--v-t1)]">PM Brainstorm</span>
          </Link>
          <div className="flex items-center gap-2">
            <Link
              href="/login"
              className="inline-flex h-11 min-h-[44px] items-center rounded-lg px-3 text-[13px] font-medium text-[color:var(--v-t2)] transition-colors duration-150 hover:text-[color:var(--v-t1)]"
            >
              登录
            </Link>
            <Link
              href="/"
              className="inline-flex h-11 min-h-[44px] items-center gap-2 rounded-lg bg-[var(--v-teal)] px-4 text-[13px] font-semibold text-[#031014] transition-colors duration-150 hover:bg-[rgba(143,201,219,1)]"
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
            <div className="mb-7 flex items-center gap-3 text-[13px] font-semibold uppercase text-[color:var(--v-teal-lit)]">
              <span className="h-px w-12 bg-[rgba(143,201,219,0.50)]" />
              Product Intelligence Film / 2026
            </div>
            <h1 className="text-balance text-[34px] font-semibold leading-[1.02] text-[color:var(--v-t1)] md:text-[52px]">
              决策先摊开，
              <span className="block text-[color:var(--v-teal-lit)]">结论后落地。</span>
            </h1>
            <p className="mt-7 max-w-xl text-pretty text-[17px] leading-8 text-[color:var(--v-t3)]">
              PM Brainstorm 把产品决策摊到一张台面上：八位专家轮流出招，澄清问题、制造观点冲突、沉淀结构，
              最后用六维审计逐题判定你的方案。
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              <Link
                href="/"
                className="inline-flex h-12 items-center gap-2 rounded-lg bg-[var(--v-teal)] px-6 text-[15px] font-semibold text-[#031014] hover:bg-[rgba(143,201,219,1)]"
              >
                进入决策空间
                <ArrowRightIcon size={15} />
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex h-12 items-center gap-2 rounded-lg border border-white/15 px-6 text-[15px] font-medium text-[color:var(--v-t2)] hover:border-white/30 hover:text-[color:var(--v-t1)]"
              >
                <PlayIcon size={15} />
                观看工作方式
              </a>
            </div>
          </div>

          <div className="cinema-reveal grid gap-4">
            <figure className="relative overflow-hidden rounded-[4px] border border-[color:var(--v-line)]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
            loading="lazy"
            decoding="async"
                src="/media/plate-typewriter.webp"
                alt="八位专家在同一张台面上推演"
                className="h-[190px] w-full object-cover saturate-[0.62]"
              />
              <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(12,17,22,0.10)_0%,rgba(12,17,22,0.52)_58%,rgba(12,17,22,0.92)_100%)]" />
              <figcaption className="absolute inset-x-5 bottom-4 text-[15px] tracking-[0.08em] text-[color:var(--v-t2)]">
                同一张台面 · 八位专家同时在场
              </figcaption>
            </figure>
          <div
            className="relative overflow-hidden border-l-2 border-[color:var(--v-amber)] py-2 pl-6"
            aria-label="审计报告摘录"
          >
            <p className="text-[13px] uppercase tracking-[0.06em] text-[color:var(--v-t3)]">
              审计报告摘录 · 六维判定
            </p>
            <h2 className="mt-3 text-balance text-[24px] leading-[1.35] text-[color:var(--v-t1)]">
              六维里两维有证据支撑，一维存在缺口。
            </h2>
            <p className="mt-3 max-w-[46ch] text-[15px] leading-[1.75] text-[color:var(--v-t2)]">
              可推进，但不能按原承诺的 40% 提速上线：先补对账实测与多租户约束，再谈上线判定。
            </p>
            <ol className="mt-7 divide-y divide-[color:var(--v-line-soft)]">
              {[
                ["问题有效性", "已支撑", "三条访谈与试点数据把问题指向同一处：对账耗时随门店数线性上升"],
                ["方案有效性", "已支撑", "方案在同一批门店跑通，但对账时间只降 18%，低于承诺的 40%"],
                ["技术风险", "存在缺口", "多租户隔离依赖应用层过滤，缺数据库级约束"],
                ["商业可行性", "待补", "定价还没定，续费率假设没有证据"],
                ["用户采用", "待补", "只有 12 位用户的访谈，样本偏小"],
                ["执行风险", "未讨论", "上线后的回滚演练还没做"],
              ].map(([name, state, note]) => (
                <li key={name} className="grid grid-cols-[96px_64px_1fr] items-baseline gap-3 py-3">
                  <span className="text-[13px] text-[color:var(--v-t1)]">{name}</span>
                  <span className="text-[13px] text-[color:var(--v-t3)]">{state}</span>
                  <span className="text-[13px] leading-[1.6] text-[color:var(--v-t2)]">{note}</span>
                </li>
              ))}
            </ol>
            <p className="mt-5 text-[13px] text-[color:var(--v-t3)]">
              取自本机一次真实审计会话（4 问，v1），未做美化。
            </p>
          </div>
          </div>
        </div>
      </section>

      <section className="border-y border-white/10 bg-[#080d13] px-5 py-24 lg:px-8">
        <div className="mx-auto max-w-7xl">
          <div className="max-w-3xl">
            <p className="text-[13px] font-semibold uppercase text-[color:var(--v-teal-lit)]">The system</p>
            <h2 className="mt-4 text-balance text-[34px] font-semibold text-[color:var(--v-t1)]">
              四个能力模块，组成一条完整决策链
            </h2>
          </div>

          <div className="mt-12 grid gap-px overflow-hidden rounded-[4px] border border-white/10 bg-white/10 md:grid-cols-2">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              return (
                <article key={item.title} className="group bg-[#090f16] p-7 transition-colors duration-150 hover:bg-[#0c151f]">
                  <div className="flex items-start justify-between">
                    <Icon size={22} className="text-[color:var(--v-teal-lit)]" />
                    <span className="font-mono text-[15px] text-[color:var(--v-t3)]">{item.code}</span>
                  </div>
                  <h3 className="mt-10 text-[24px] font-semibold text-[color:var(--v-t1)]">{item.title}</h3>
                  <p className="mt-3 max-w-lg text-pretty text-[15px] leading-7 text-[color:var(--v-t3)]">{item.description}</p>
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
              <p className="text-[13px] font-semibold uppercase text-[color:var(--v-teal-lit)]">Field guide</p>
              <h2 className="mt-4 text-balance text-[34px] font-semibold text-[color:var(--v-t1)]">四步完成一次产品闭环</h2>
              <p className="mt-5 text-pretty text-[15px] leading-7 text-[color:var(--v-t3)]">
                无需学习复杂框架，方法论已经嵌进对话、审计与闭环三段流程。
                让你专注于判断本身。
              </p>
              <div className="mt-8 flex items-center gap-3 rounded-[4px] border border-[rgba(99,194,222,0.18)] bg-[rgba(99,194,222,0.08)] p-4">
                <ShieldIcon size={20} className="shrink-0 text-[color:var(--v-teal-lit)]" />
                <p className="text-[13px] leading-5 text-[color:var(--v-t1)]">
                  审计覆盖六个维度：问题有效性、方案有效性、技术风险、商业可行性、用户采用、执行风险。
                </p>
              </div>
            </div>

            <ol className="space-y-3">
              {STEPS.map(([title, body], index) => (
                <li key={title} className="grid grid-cols-[3rem_1fr] gap-4 rounded-[4px] border border-white/10 bg-white/[0.02] p-5">
                  <span className="font-mono text-[15px] text-[color:var(--v-teal-lit)] tabular-nums">0{index + 1}</span>
                  <div>
                    <h3 className="text-[15px] font-semibold text-[color:var(--v-t1)]">{title}</h3>
                    <p className="mt-2 text-pretty text-[15px] leading-7 text-[color:var(--v-t3)]">{body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </section>

      <section className="border-t border-white/10 px-5 py-24 lg:px-8">
        <div className="mx-auto max-w-5xl text-center">
          <div className="mx-auto flex size-12 items-center justify-center rounded-[4px] border border-[rgba(99,194,222,0.20)] bg-[rgba(78,143,168,0.10)] text-[color:var(--v-teal-lit)]">
            <SignalIcon size={21} />
          </div>
          <h2 className="mt-7 text-balance text-[34px] font-semibold text-[color:var(--v-t1)]">
            下一次重要评审之前，先让 AI 审计一遍。
          </h2>
          <p className="mx-auto mt-5 max-w-2xl text-pretty text-[15px] leading-7 text-[color:var(--v-t3)]">
            用更低的成本暴露错误假设，用更清晰的证据推动组织共识。
          </p>
          <Link
            href="/"
            className="mt-9 inline-flex h-12 items-center gap-2 rounded-lg bg-[var(--v-teal)] px-7 text-[15px] font-semibold text-[#031014] hover:bg-[rgba(143,201,219,1)]"
          >
            创建第一次产品推演
            <ArrowRightIcon size={15} />
          </Link>
        </div>
      </section>

      <footer className="border-t border-white/10 px-5 py-8">
        <div className="mx-auto flex max-w-7xl items-center justify-between text-[13px] text-[color:var(--v-t3)]">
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
