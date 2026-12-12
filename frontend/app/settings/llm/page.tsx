"use client";

import Link from "next/link";
import { useRef } from "react";
import { ArrowRightIcon, ShieldIcon } from "@/components/icons";
import { LlmConfigForm } from "@/components/llm/LlmConfigForm";
import { QuotaMeter } from "@/components/quota/QuotaMeter";
import { SettingsTabs } from "@/components/layout/SettingsTabs";
import { useRevealOnScroll, useSpotlight } from "@/lib/interaction";

export default function LlmSettingsPage() {
  const formRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.14, formRef);
  useRevealOnScroll();
  return (
    <main id="main-content" className="relative isolate mx-auto flex min-h-dvh w-full max-w-[1248px] flex-col gap-8 px-6 py-10 lg:px-0">
      <div aria-hidden className="pointer-events-none plate-layer"><div className="plate plate--fixed" data-plate="settings" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} /><div className="bokeh" style={{ opacity: 0.3 }}><i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "8%" }} /></div></div><div aria-hidden className="pointer-events-none plate-scrim" />

      <SettingsTabs current="llm" />

      <header className="flex flex-col gap-2 pb-2">
        <p className="text-[13px] tracking-[0.06em] text-[color:var(--v-t4)]">设定 · 01 · 模型接口决定讨论能不能跑起来</p>
        <Link
          href="/"
          className="inline-flex min-h-11 w-fit items-center gap-1 text-[13px] text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回工作台
        </Link>
        <div className="flex items-start gap-3">
          <ShieldIcon size={28} className="mt-1 shrink-0 text-[color:var(--v-teal-lit)]" />
          <h1 className="serif text-[34px] leading-[1.24] text-[color:var(--v-t1)]">模型 API 设置</h1>
        </div>
        <p className="text-sm leading-6 text-[color:var(--v-t3)]">
          填写你自己的模型接口与密钥。平台不代付模型费用，因此每个账户都需要各自的 Key；
          密钥在服务端加密保存，接口只回显末 4 位。
        </p>
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,720px)_minmax(0,380px)] lg:items-start lg:gap-x-20">
        <section ref={formRef} className="spot-card border-t border-[rgba(255,255,255,0.14)] pt-8">
          <h2 className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">填写接口</h2>
          <p className="mt-1.5 text-[13px] leading-[1.7] text-[color:var(--v-t3)]">三项都要填全，保存后会自动跑一次极小请求验证连通。</p>
          <div className="mt-6">
            <LlmConfigForm />
          </div>
        </section>

        <aside className="flex flex-col gap-6 lg:sticky lg:top-24 lg:pt-[7px]">
          <QuotaMeter />
        </aside>
      </div>

      <section className="max-w-[760px] border-t border-[rgba(255,255,255,0.10)] pt-6 text-[13px] leading-[1.75] text-[color:var(--v-t3)]">
        <p className="text-[color:var(--v-t2)]">怎么拿到 Key</p>
        <p className="mt-1.5">
          DeepSeek：登录 platform.deepseek.com 创建 API Key，接口地址填 https://api.deepseek.com/v1，模型填
          deepseek-flash。OpenAI 兼容的其它服务同理，只要接口支持 /chat/completions。
        </p>
        <p className="mt-2">
          如果保存成功但测试提示 401/402，通常是 Key 无效或余额不足；提示 404 一般是 base_url
          少了 /v1 或模型名写错。
        </p>
      </section>
    </main>
  );
}
