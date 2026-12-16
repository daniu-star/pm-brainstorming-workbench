"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { LoginForm } from "@/components/auth/LoginForm";
import { BrandMark } from "@/components/brand/BrandMark";
import { useRef } from "react";
import { useRevealOnScroll, useSpotlight, useTilt } from "@/lib/interaction";

const POINTS = [
  ["01", "八席不会客气", "产品、设计、美术、服务端、客户端、算法、测试与用户各说各的立场。"],
  ["02", "审计官逐题要证据", "六维里每一维都要落到一句可核对的话，缺什么就写缺什么。"],
  ["03", "报告可以带走", "结论、证据与下一步在同一页，公开链接 30 天内只读可见。"],
];

function LoginShell() {
  const searchParams = useSearchParams();
  const cardRef = useRef<HTMLDivElement | null>(null);
  useRevealOnScroll();
  useSpotlight<HTMLDivElement>(0.16, cardRef);
  useTilt<HTMLDivElement>(2.2, cardRef);
  const next = searchParams.get("next") ?? undefined;

  return (
    <div className="relative isolate min-h-dvh overflow-hidden text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" data-plate="login" style={{ backgroundImage: "url('/media/v24/plate-login.jpg')" }} />
        <div className="bokeh" style={{ opacity: 0.62 }}>
          <i className="lg warm" style={{ width: 260, height: 260, left: "4%", top: "52%" }} />
          <i style={{ width: 12, height: 12, left: "30%", top: "22%" }} />
          <i className="warm" style={{ width: 18, height: 18, left: "18%", top: "68%" }} />
          <i className="cool" style={{ width: 11, height: 11, right: "24%", top: "26%" }} />
        </div>
      </div>

      {/* G12 / v25 · P1-4：顶栏与 Chrome 非 bare 态同一规格（z-40 / 底边 0.10 / 底色 0.86 /
          72px 高 / max-w 1248 / 96 起线 / 品牌 20px）。右侧收益提示原来与卡片下方那句
          「登录后会保存你的会话、审计报告与闭环记录。未登录也可以先把问题写下来。」
          重复且口径不一致，已合并为一处，放在卡片下方（见 section 末尾的 p）。 */}
      <header className="sticky top-0 z-40 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] backdrop-blur-xl">
        <div className="mx-auto flex h-[72px] w-full max-w-[1248px] items-center gap-8 px-6 lg:px-0">
          <Link href="/" className="flex min-h-[44px] items-center gap-3" aria-label="返回首页">
            <BrandMark size={20} ink="amber" />
            <span className="text-[15px] font-semibold text-[var(--v-t1)]">产品脑暴工作台</span>
          </Link>
        </div>
      </header>

      <main id="main-content" className="mx-auto grid w-full max-w-[1248px] items-center gap-12 px-6 pb-16 pt-[92px] lg:grid-cols-[600px_392px] lg:justify-start lg:gap-[144px] lg:px-0 lg:pb-0">
        <section className="hidden max-w-[664px] lg:block">
          <p className="mono w-fit rounded-[2px] bg-[rgba(6,9,13,0.72)] px-2 py-1 text-[13px] tracking-[0.16em] text-[var(--v-amber-lit)]">
            PM BRAINSTORM · 决策台
          </p>
          <h1 className="serif mt-6 text-[52px] leading-[1.14] tracking-[-0.01em] text-[var(--v-t1)]">
            八席先吵一遍，
            <br />
            再由审计官逐条追问
          </h1>
          <p className="mt-6 max-w-[520px] text-[15px] leading-[1.78] text-[var(--v-t3)]">
            把一句模糊的产品直觉放进流程，出来的是可以拿去开会的东西：问题定义、分歧点、两条证据、三条缺口。
          </p>

          <dl className="mt-12 max-w-[560px]">
            {POINTS.map(([id, title, body], index) => (
              <div
                key={id}
                data-reveal
                data-reveal-step={index + 1}
                className="grid grid-cols-[48px_160px_1fr] items-baseline gap-4 border-t border-[rgba(255,255,255,0.10)] py-4"
              >
                <dt className="mono text-[13px] text-[var(--v-amber)]">{id}</dt>
                <dt className="text-[15px] text-[var(--v-t1)]">{title}</dt>
                <dd className="text-[13px] leading-[1.7] text-[var(--v-t4)]">{body}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section data-reveal data-reveal-step={2} className="relative w-full max-w-[392px] justify-self-end">
          <div ref={cardRef} data-tilt className="glass glass--text spot-card overflow-hidden px-8 py-8">
            <LoginForm next={next} />
          </div>
          <p className="mt-6 text-[13px] leading-[1.7] text-[var(--v-t4)]">
            登录后会话、报告与闭环记录会跟着账户走；未登录也能先写下问题。
          </p>
        </section>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-dvh bg-[#070a0e]" />}>
      <LoginShell />
    </Suspense>
  );
}
