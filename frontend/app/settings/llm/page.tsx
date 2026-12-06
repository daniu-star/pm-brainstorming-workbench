"use client";

import Link from "next/link";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { ArrowRightIcon, ShieldIcon } from "@/components/icons";
import { LlmConfigForm } from "@/components/llm/LlmConfigForm";
import { QuotaMeter } from "@/components/quota/QuotaMeter";
import { SettingsTabs } from "@/components/layout/SettingsTabs";

export default function LlmSettingsPage() {
  return (
    <main id="main-content" className="mx-auto flex min-h-dvh w-full max-w-[1080px] flex-col gap-5 px-6 py-10">
      <PageAtmosphere photo="bg-dusk-void.jpg" light="left" tone="mixed" veil={0.66} />
      <div className="relative -mx-6 -mt-10 mb-1 h-[190px] overflow-hidden">
        <img src="/img/poster-altitude.jpg" alt="" className="size-full object-cover opacity-55 saturate-[0.62]" />
        <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(13,19,26,0.20)_0%,rgba(13,19,26,0.62)_58%,rgba(13,19,26,0.96)_100%)]" />
        <div className="absolute inset-x-0 bottom-0 h-px bg-[linear-gradient(90deg,transparent,rgba(99,194,222,0.55),transparent)]" />
      </div>
      <header className="flex flex-col gap-2">
        <Link
          href="/"
          className="inline-flex w-fit items-center gap-1 text-xs text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回工作台
        </Link>
        <div className="flex items-center gap-2">
          <ShieldIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="text-xl font-semibold text-[color:var(--v-t1)]">模型 API 设置</h1>
        </div>
        <p className="text-sm leading-6 text-[color:var(--v-t3)]">
          填写你自己的模型接口与密钥。平台不代付模型费用，因此每个账户都需要各自的 Key；
          密钥在服务端加密保存，接口只回显末 4 位。
        </p>
      </header>

      <SettingsTabs current="llm" />

      <section className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-5">
        <LlmConfigForm />
      </section>

      <QuotaMeter />

      <section className="rounded-[12px] border border-[rgba(183,205,229,0.80)] bg-[rgba(12,17,22,0.60)] p-4 text-xs leading-6 text-[color:var(--v-t3)]">
        <p className="font-medium text-[color:var(--v-t3)]">怎么拿到 Key</p>
        <p className="mt-1">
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
