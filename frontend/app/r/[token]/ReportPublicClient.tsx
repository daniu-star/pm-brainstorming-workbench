"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ReportView } from "@/components/audit/AuditViews";
import { BrandMark } from "@/components/brand/BrandMark";
import { isAuditFinished, normalizeAudit, type NormalizedAudit } from "@/lib/auditView";
import { apiUrl } from "@/lib/api";
import { useRevealOnScroll, useSpotlight } from "@/lib/interaction";

/**
 * 公开报告页（评审 P0-10 的对外分支）客户端部分：
 * /r/<token> 免登录只读，token 由所有者从报告页生成，30 天过期。
 * 只渲染后端白名单字段构建的审计快照，不接触会话消息与问答原文。
 *
 * 页面壳（title/description/openGraph/referrer）放在同目录 page.tsx 的
 * generateMetadata 里，由服务端先渲染：分享出去时链接预览不再是通用站点标题
 * （评审 P1-5）。技术失败只影响 metadata 回退，不影响本组件的渲染/错误文案。
 */
export default function ReportPublicClient({ token }: { token?: string }) {
  const [audit, setAudit] = useState<NormalizedAudit | null>(null);
  const [problemStatement, setProblemStatement] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token) {
      setError("链接不完整，请向分享者索取完整地址。");
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetch(apiUrl(`/api/v2/public/reports/${encodeURIComponent(token)}`))
      .then(async (res) => {
        const body = await res.json().catch(() => null);
        if (!res.ok) {
          throw new Error(
            body?.error?.message ?? body?.detail ?? `读取失败（HTTP ${res.status}）`
          );
        }
        return body;
      })
      .then((body) => {
        if (cancelled) return;
        const normalized = normalizeAudit(body?.audit);
        if (!normalized) {
          setError("报告格式无法识别，可能来自更早的版本。");
          return;
        }
        setAudit(normalized);
        setProblemStatement(
          typeof body?.problem_statement === "string" ? body.problem_statement.trim() : ""
        );
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "读取失败，请稍后重试。");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const finished = isAuditFinished(audit);

  // 六种交互：正文做光标聚光，报告各段进入视口渐显。
  const panelRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.12, panelRef);
  useRevealOnScroll();

  return (
    <div className="relative isolate min-h-dvh text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-report.jpg')" }} />
        <div className="plate-scrim" />
      </div>
      <header className="sticky top-0 z-20 flex min-h-[72px] items-center gap-3 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] px-4 backdrop-blur-xl lg:px-10">
        <span className="flex h-[26px] w-[26px] items-center justify-center" aria-hidden>
          <BrandMark size={22} ink="amber" />
        </span>
        <span className="text-[13px] font-semibold text-[color:var(--v-t1)]">产品脑暴工作台</span>
        <span className="rounded-[2px] border border-[rgba(224,135,37,0.40)] px-2 py-0.5 text-[13px] text-[color:var(--v-amber-lit)]">
          公开报告 · 只读
        </span>
        <Link
          href="/"
          className="ml-auto text-[13px] text-[color:var(--v-t3)] underline-offset-2 hover:text-[color:var(--v-teal-lit)] hover:underline"
        >
          了解这个产品 →
        </Link>
      </header>

      <main
        id="main-content"
        ref={panelRef}
        className="spot-card mx-auto w-full max-w-[880px] px-6 pb-24 pt-12 lg:px-0"
      >
        {loading ? (
          <div className="flex items-center gap-3 text-[15px] text-[color:var(--v-t3)]">
            <span className="h-5 w-5 animate-spin rounded-full border border-[rgba(255,255,255,0.16)] border-t-[var(--v-amber-2)]" />
            正在读取报告…
          </div>
        ) : null}

        {error ? (
          <div className="border-t border-[rgba(255,255,255,0.14)] pt-8">
            <p className="mono text-[13px] tracking-[0.14em] text-[color:var(--v-amber)]">PUBLIC REPORT</p>
            <h1 className="serif mt-4 text-[34px] leading-[1.24]">这份报告打不开</h1>
            <p className="mt-4 max-w-[640px] text-[15px] leading-[1.78] text-[color:var(--v-t2)]">{error}</p>
            <p className="mt-2 max-w-[640px] text-[13px] leading-[1.7] text-[color:var(--v-t4)]">
              链接 30 天有效；过期或被所有者撤销后，需要会话所有者重新生成。
            </p>
            <Link href="/" className="v-btn v-btn-solid mt-8">去产品首页</Link>
          </div>
        ) : null}

        {audit && finished ? (
          <>
            {problemStatement ? (
              <section className="mb-10" data-reveal>
                <p className="mono text-[13px] tracking-[0.14em] text-[color:var(--v-amber)]">审计议题</p>
                <p className="serif mt-3 text-[24px] leading-[1.42] text-[color:var(--v-t1)]">
                  {problemStatement}
                </p>
              </section>
            ) : null}
            <ReportView audit={audit} readOnly />
            <div className="mt-14 border-t border-[rgba(255,255,255,0.12)] pt-6" data-reveal>
              <p className="text-[15px] leading-[1.78] text-[color:var(--v-t2)]">
                想知道自己的产品还缺哪几块证据？写下议题，八席讨论、六维质询，最后带走一份可回看的报告。
              </p>
              <Link href="/" className="v-btn v-btn-solid mt-4">
                打开产品脑暴工作台
              </Link>
            </div>
          </>
        ) : null}

        {audit && !finished ? (
          <div className="border-t border-[rgba(255,255,255,0.14)] pt-8">
            <p className="mono text-[13px] tracking-[0.14em] text-[color:var(--v-amber)]">PUBLIC REPORT</p>
            <h1 className="serif mt-4 text-[34px] leading-[1.24]">这份审计还没结束</h1>
            <p className="mt-4 max-w-[640px] text-[15px] leading-[1.78] text-[color:var(--v-t3)]">
              当前状态为「{audit.statusLabel}」，结论尚未生成。等所有者结束后再打开这个链接。
            </p>
          </div>
        ) : null}
      </main>
    </div>
  );
}
