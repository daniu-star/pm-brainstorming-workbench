"use client";

import Link from "next/link";
import { Chrome } from "@/components/layout/Chrome";
import { useRevealOnScroll } from "@/lib/interaction";

const CAPABILITIES = [
  {
    code: "01",
    title: "产品教练",
    description: "讨论开始前，用七个字段补齐上下文：目标用户、使用场景、核心问题、现有替代方案、产品形态 5 个核心字段，加约束条件与成功标准 2 个验收字段。",
  },
  {
    code: "02",
    title: "八席圆桌",
    description: "八席从互相冲突的立场交叉推演，分歧留在台面上，不折叠成共识。",
  },
  {
    code: "03",
    title: "实时画布",
    description: "长对话压成可追溯的功能树，功能、风险、问题与洞察各归各位。",
  },
  {
    code: "04",
    title: "六维审计",
    description: "六个维度逐题判定，缺口与待补分开记，每一问都留证据。",
  },
];

const STEPS = [
  ["澄清", "写下议题，产品教练用几个关键问题把决策上下文补齐。"],
  ["提问", "八席轮流提问，你可以追问任一席位，也可以只盯有分歧的那一位。"],
  ["推演", "每轮讨论都落到产物上，功能、风险与待验证假设逐轮更新。"],
  ["审计", "逐题回答六维质询，拿到一份带证据与缺口的报告。"],
  ["闭环", "按结论继续迭代、上线或停止，每轮产物标注是否需要人工落地。"],
];

const DIMENSIONS = [
    ["问题真实性", "已完成", "三条访谈与试点数据把问题指向同一处：对账耗时随门店数线性上升"],
    ["方案有效性", "已完成", "方案在同一批门店跑通，但对账时间只降 18%，低于承诺的 40%"],
    ["技术风险", "存在缺口", "多租户隔离依赖应用层过滤，缺数据库级约束"],
    ["商业闭环", "待补", "定价还没定，续费率假设没有证据"],
    ["用户采用", "待补", "只有 12 位用户的访谈，样本偏小"],
    ["执行风险", "未讨论", "上线后的回滚演练还没做"],
];

export default function ProductPage() {
  useRevealOnScroll();

  return (
    <main className="relative min-h-dvh overflow-hidden text-[color:var(--v-t1)]">
      <div className="plate" data-plate="product" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} />
      <div className="bokeh" style={{ opacity: 0.4 }}>
        <i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "10%" }} />
      </div>
      <Chrome current="01" loginTone="line" />

      <section className="relative mx-auto w-full max-w-[1248px] px-6 pb-16 pt-14 lg:px-0">
        <div className="grid gap-12 lg:grid-cols-[612px_612px] lg:gap-6">
          <div data-reveal>
            <p className="font-mono text-[13px] tracking-[0.02em] text-[color:var(--v-t3)]">
              写在动工之前
            </p>
            <h1 className="serif mt-5 text-balance text-[40px] leading-[1.2] text-[color:var(--v-t1)] lg:text-[52px]">
              决策先摊开，
              <br />
              结论后落地。
            </h1>
            <p className="mt-6 max-w-[560px] text-[17px] leading-[1.75] text-[color:var(--v-t2)]">
              八席轮流质询，把分歧留在台面上，再由六维审计逐题判定你的方案。
              每条结论都保留出处，缺口不写成「没问题」。
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-4">
              <Link href="/" className="v-btn v-btn-solid h-12 px-6">
                写下第一个议题
              </Link>
              <a href="#how-it-works" className="inline-flex min-h-11 items-center text-[15px] text-[color:var(--v-t3)] underline-offset-4 hover:text-[color:var(--v-t2)] hover:underline">
                看它怎么跑一遍
              </a>
            </div>
            <dl className="mt-10 grid grid-cols-3 gap-6 border-t border-[rgba(255,255,255,0.12)] pt-6">
              {[
                ["8", "常驻八席", "从产品到测试，每个席位带自己的立场与禁区"],
                ["6", "审计维度", "逐题质询，答不上来的维度如实记为未覆盖"],
                ["1", "份可带走报告", "结论保留出处，公开链接 30 天后失效"],
              ].map(([num, label, note]) => (
                <div key={label}>
                  <dt className="mono text-[24px] leading-none text-[color:var(--v-amber)]">{num}</dt>
                  <dd className="mt-2 text-[15px] text-[color:var(--v-t2)]">{label}</dd>
                  <dd className="mt-1 text-[13px] leading-[1.65] text-[color:var(--v-t4)]">{note}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div className="glass glass--text glass--warm px-8 py-7" data-reveal style={{ "--reveal-delay": "1" } as React.CSSProperties}>
            <p className="font-mono text-[13px] tracking-[0.02em] text-[color:var(--v-t3)]">
              AUDIT EXCERPT · 六维判定
            </p>
            <h2 className="serif mt-4 text-balance text-[24px] leading-[1.34] text-[color:var(--v-t1)]">
              六维里两维有证据，一维缺口，三维待补。
            </h2>
            <p className="mt-3 text-[15px] leading-[1.75] text-[color:var(--v-t2)]">
              可以推进，但不能按原承诺的 40% 提速上线：先补对账实测与多租户约束。
            </p>
            <ol className="mt-6 space-y-0" data-hover-group>
              {DIMENSIONS.map(([name, state, note], index) => (
                <li key={name}>
                  {index > 0 ? <div className="v-rule" /> : null}
                  <div
                    data-hover-item
                    className="grid grid-cols-[92px_62px_1fr] items-baseline gap-3 py-3 transition-opacity duration-150"
                  >
                    <span className="text-[13px] text-[color:var(--v-t1)]">{name}</span>
                    <span
                      className={
                        state === "已完成"
                          ? "text-[13px] text-[color:var(--v-teal)]"
                          : state === "存在缺口"
                            ? "text-[13px] text-[color:var(--v-danger)]"
                            : state === "待补"
                              ? "text-[13px] text-[color:var(--v-amber)]"
                              : "text-[13px] text-[color:var(--v-t4)]"
                      }
                    >
                      {state}
                    </span>
                    <span className="text-[13px] leading-[1.6] text-[color:var(--v-t3)]">{note}</span>
                  </div>
                </li>
              ))}
            </ol>
            <p className="mt-5 text-[13px] text-[color:var(--v-t3)]">
              示例审计摘录（演示数据，非真实会话）。
            </p>
          </div>
        </div>

        <div className="v-rule mt-14" />
        <ol className="grid gap-x-10 gap-y-8 py-8 sm:grid-cols-2 lg:grid-cols-4" data-reveal>
          {CAPABILITIES.map((item, index) => (
            <li key={item.title} className="group/step" data-reveal>
              <div className="flex items-baseline gap-3">
                <span className="font-mono text-[13px] text-[color:var(--v-amber)]">{item.code}</span>
                <h3 className="text-[17px] text-[color:var(--v-t1)]">{item.title}</h3>
              </div>
              <p className="mt-3 text-[15px] leading-[1.72] text-[color:var(--v-t3)]">{item.description}</p>
              <span className="mt-4 block h-px w-0 bg-[var(--v-amber)] transition-all duration-300 group-hover/step:w-10" aria-hidden="true" />
            </li>
          ))}
        </ol>
        <div className="v-rule" />
      </section>

      <section id="how-it-works" className="relative mx-auto w-full max-w-[1248px] scroll-mt-24 px-6 py-16 lg:px-0">
        <div className="grid gap-12 lg:grid-cols-[420px_1fr] lg:gap-16">
          <div data-reveal>
            <p className="font-mono text-[13px] tracking-[0.02em] text-[color:var(--v-t3)]">FIELD GUIDE</p>
            <h2 className="serif mt-4 text-balance text-[34px] leading-[1.24] text-[color:var(--v-t1)]">
              五步走完一次决策闭环
            </h2>
            <p className="mt-5 text-[15px] leading-[1.8] text-[color:var(--v-t2)]">
              每一步都按固定流程走，你只需要判断。
            </p>
            <div className="glass mt-8 px-6 py-5">
              <p className="font-mono text-[13px] text-[color:var(--v-amber)]">六个维度</p>
              <p className="mt-2 text-[15px] leading-[1.7] text-[color:var(--v-t2)]">
                问题真实性 · 方案有效性 · 技术风险 · 商业闭环 · 用户采用 · 执行风险
              </p>
            </div>
          </div>

          <ol className="divide-y divide-[rgba(255,255,255,0.10)]" data-reveal>
            {STEPS.map(([title, body], index) => (
              <li key={title} className="grid grid-cols-[48px_1fr] gap-5 py-6">
                <span className="font-mono text-[20px] tabular-nums text-[color:var(--v-amber)]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div>
                  <h3 className="text-[20px] text-[color:var(--v-t1)]">{title}</h3>
                  <p className="mt-2 text-[15px] leading-[1.75] text-[color:var(--v-t3)]">{body}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="relative mx-auto w-full max-w-[1248px] px-6 py-20 lg:px-0">
        <div className="v-rule" />
        <div className="py-16" data-reveal>
          <h2 className="serif text-balance text-[34px] leading-[1.24] text-[color:var(--v-t1)]">
            下一次评审之前，先让它审计一遍。
          </h2>
          <p className="mt-5 max-w-[620px] text-[15px] leading-[1.8] text-[color:var(--v-t2)]">
            用更低的成本暴露错误假设，用更清楚的证据推动共识。
          </p>
          <div className="mt-9 flex flex-wrap items-center gap-4">
            <Link href="/" className="v-btn v-btn-solid h-12 px-6">
              创建第一次推演
            </Link>
            <Link href="/login" className="v-btn v-btn-line h-12 px-6">
              先登录
            </Link>
          </div>
        </div>
        <div className="v-rule" />
        <div className="flex flex-wrap items-center justify-between gap-3 py-6 text-[13px] text-[color:var(--v-t3)]">
          <span>PM Brainstorm © 2026</span>
          <span className="font-mono">8 SEATS · 6 DIMENSIONS · 1 REPORT</span>
        </div>
      </section>
    </main>
  );
}
