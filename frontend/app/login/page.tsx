"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { LoginForm } from "@/components/auth/LoginForm";

function LoginShell() {
  const searchParams = useSearchParams();
  const next = searchParams.get("next") ?? undefined;

  return (
    <main className="relative flex min-h-dvh overflow-hidden bg-transparent text-[color:var(--v-t1)]">
      <PageAtmosphere photo="bg-silk-drape.jpg" light="left" tone="teal" veil={0.44} />
      <div className="landing-grid" aria-hidden="true" />
      <div className="landing-vignette" aria-hidden="true" />

      <div className="relative z-10 mx-auto grid w-full max-w-[1180px] items-center gap-16 px-8 py-16 lg:grid-cols-[1.05fr_420px]">
        <div className="relative hidden lg:block">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -inset-x-10 -inset-y-8 overflow-hidden rounded-[18px]"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/img/poster-altitude.jpg"
              alt=""
              className="h-full w-full object-cover opacity-[0.88] saturate-[0.78]"
            />
            <div className="absolute inset-0 bg-[linear-gradient(104deg,rgba(10,15,21,0.90)_0%,rgba(10,15,21,0.74)_38%,rgba(10,15,21,0.28)_70%,rgba(10,15,21,0.04)_100%)]" />
            <div className="absolute inset-0 bg-[radial-gradient(720px_520px_at_8%_-10%,rgba(190,216,240,0.34),transparent_66%)]" />
          </div>
          <div className="relative z-10">
            <p className="label">PM BRAINSTORM</p>
            <h1 className="mt-5 text-[52px] font-bold leading-[1.16]">
              先过审，
              <br />
              再上线。
            </h1>
            <p className="lead mt-6 max-w-[440px]">
              八位专家同一张台面，六维审计逐题追问，结论可回溯到原话。
            </p>
            <dl className="mt-12 grid max-w-[420px] gap-5">
              <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
                <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">08</dt>
                <dd className="meta">常驻席位：产品经理、前端设计、美术、服务端、客户端、算法、测试、用户</dd>
              </div>
              <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
                <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">06</dt>
                <dd className="meta">审计维度：证据、用户接受、落地成本逐项判定</dd>
              </div>
              <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
                <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">05</dt>
                <dd className="meta">闭环阶段：从澄清到上线判定，每轮产物标注落地状态</dd>
              </div>
            </dl>
          </div>
        </div>

        <section className="relative w-full max-w-[420px] overflow-hidden rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)]">
          <LoginForm next={next} />
        </section>
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-dvh bg-[var(--v-bg)]" />}>
      <LoginShell />
    </Suspense>
  );
}
