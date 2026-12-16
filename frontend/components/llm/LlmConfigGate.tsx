"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrainIcon, ShieldIcon } from "@/components/icons";
import { gateState, isGateAllowedPath, type LlmConfigView } from "@/lib/llmConfig";
import {
  bootstrapRevision,
  clearBootstrapCache,
  loadLlmConfig,
  subscribeBootstrapCache,
} from "@/lib/bootstrap";
import { errorMessage, isUnauthenticated } from "@/lib/api";

/**
 * 强制「自带模型密钥」闸门：登录后只要账户还没配置自己的模型 API，
 * 所有业务页面都会被这块面板挡住，直到用户在 /settings/llm 里保存成功。
 *
 * 判定逻辑在 `lib/llmConfig.ts::gateState`（纯函数，有单测），这里只负责渲染。
 */
export function LlmConfigGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [view, setView] = useState<LlmConfigView | null>(null);
  const [failed, setFailed] = useState(false);
  // 401（登录态失效）单独承状态：旧实现在这里直接 return，view 永远为 null，
  // 于是整屏停在「正在检查模型配置…」永不退出（评审 P0：401 白屏）。
  const [unauthorized, setUnauthorized] = useState(false);
  const [bypassNotice, setBypassNotice] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  // 订阅配置缓存失效：保存配置 / 新账号首登 / 401 之后清缓存会 +1，effect 重新拉取，
  // 否则「保存成功但闸门还停在旧结果」或「配置变化后不重渲染」（评审 D1/D2）。
  const [revision, setRevision] = useState<number>(bootstrapRevision);

  useEffect(() => subscribeBootstrapCache(() => setRevision(bootstrapRevision())), []);

  useEffect(() => {
    if (isGateAllowedPath(pathname)) return;
    let cancelled = false;
    loadLlmConfig()
      .then((next) => {
        if (cancelled) return;
        setView(next);
        setFailed(false);
        setUnauthorized(false);
        setBypassNotice(null);
      })
      .catch((err) => {
        if (cancelled) return;
        // 401 是「登录态失效」：AuthGate 会跳登录页，但闸门自己必须退出 loading，
        // 否则两者互相等待，用户看到永久白屏（评审 P0 / G-03）。
        if (isUnauthenticated(err)) {
          setUnauthorized(true);
          setFailed(false);
          setBypassNotice(null);
          return;
        }
        // 读失败不能静默放行：必须告诉用户「应用可能不可用」并给出重试入口，
        // 否则用户进入后每次操作都失败，却以为是自己配置错了（第 42 批）。
        setFailed(true);
        setBypassNotice(errorMessage(err) || "读取失败");
      });
    return () => {
      cancelled = true;
    };
  }, [pathname, revision]);

  const retry = (): void => {
    if (retrying) return;
    setRetrying(true);
    setFailed(false);
    setUnauthorized(false);
    setView(null);
    clearBootstrapCache();
    loadLlmConfig()
      .then((next) => {
        setView(next);
        setBypassNotice(null);
      })
      .catch((err) => {
        if (isUnauthenticated(err)) {
          setUnauthorized(true);
          setFailed(false);
          setBypassNotice(null);
          return;
        }
        setFailed(true);
        setBypassNotice(errorMessage(err) || "读取失败");
      })
      .finally(() => setRetrying(false));
  };

  const state = gateState({ pathname, view, failed });

  // 白名单页面（登录页/介绍页/配置页）不渲染任何闸门 UI：
  // 上面 effect 里本来就不发请求，但用户可能从别的页面导航过来，
  // 此时 failed/bypassNotice 还是上一页的残留，会把「模型配置读取失败」
  // 的横幅挂到登录页上（第 42 批线上复现）。
  if (isGateAllowedPath(pathname)) return <>{children}</>;

  // 登录态失效：给可操作出口，不再停留在 loading（评审 P0 / G-03）。
  if (unauthorized) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[var(--v-bg)] px-4 py-10">
        <div className="w-full max-w-md rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6 shadow-2xl">
          <h1 className="text-lg font-semibold text-[color:var(--v-t1)]">登录状态已失效</h1>
          <p className="mt-3 text-sm leading-6 text-[color:var(--v-t3)]">
            当前页面需要登录后才能继续。重新登录会回到本页，已填写的会话不会丢失。
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-2">
            <Link
              href={`/login?next=${encodeURIComponent(pathname || "/")}`}
              className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[rgba(143,201,219,0.90)] px-4 text-sm font-medium text-[var(--v-bg)] transition-colors hover:bg-[var(--v-teal)]"
            >
              重新登录
            </Link>
            <button type="button" onClick={retry} className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[color:var(--v-line-strong)] px-4 text-sm text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.05)]">
              {retrying ? "重试中…" : "我已登录，重试"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (state === "ready") return <>{children}</>;

  if (state === "bypass") {
    return (
      <>
        <div
          role="status"
          className="sticky top-0 z-40 flex flex-wrap items-center justify-center gap-2 bg-[rgba(224,135,37,0.15)] px-4 py-2 text-center text-xs text-[color:var(--v-amber-lit)]"
        >
          <span>
            模型配置读取失败（网络不稳），功能可能不可用：{bypassNotice ?? "未知原因"}
          </span>
          <button type="button" onClick={retry} className="min-h-[44px] rounded-md border border-[rgba(224,135,37,0.60)] px-2 py-1 font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(224,135,37,0.20)]">
            {retrying ? "重试中…" : "重试读取"}
          </button>
        </div>
        {children}
      </>
    );
  }

  if (state === "loading") {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[var(--v-bg)]">
        <div className="text-center">
          <BrainIcon size={38} className="mx-auto animate-pulse text-[color:var(--v-teal-lit)]" />
          <p className="mt-4 text-sm text-[color:var(--v-t3)]">正在检查模型配置…</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh items-center justify-center bg-[var(--v-bg)] px-4 py-10">
      <div className="w-full max-w-lg rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6 shadow-2xl">
        <div className="flex items-center gap-2 text-[color:var(--v-teal-lit)]">
          <ShieldIcon size={22} />
          <h1 className="text-lg font-semibold text-[color:var(--v-t1)]">先配置你自己的模型 API</h1>
        </div>
        <p className="mt-3 text-sm leading-6 text-[color:var(--v-t3)]">
          平台前期免费使用，但模型调用由你自己的 API Key 支付，所以需要先填写接口地址、模型名称与密钥。
          密钥加密后保存在服务端，之后只显示末 4 位，任何时候都不会回显完整内容。
        </p>
        <ul className="mt-3 space-y-1.5 text-xs text-[color:var(--v-t3)]">
          <li>· 任何 OpenAI 兼容接口都可以：DeepSeek、OpenAI、自建代理或中转站</li>
          <li>· 建议模型名与实际接口一致，例如 deepseek-flash、gpt-4o-mini</li>
          <li>· 保存后会用一次极小请求测试连通性，失败会给出上游原始原因</li>
        </ul>
        <Link
          href="/settings/llm"
          className="mt-5 flex min-h-[44px] w-full items-center justify-center rounded-lg bg-[rgba(143,201,219,0.90)] px-4 py-2 text-sm font-medium text-[var(--v-bg)] transition-colors hover:bg-[var(--v-teal)]"
        >
          去填写模型配置
        </Link>
        <p className="mt-3 text-center text-[15px] text-[color:var(--v-dim)]">
          配置完成后回到任意页面即可继续，无需重新登录
        </p>
      </div>
    </div>
  );
}
