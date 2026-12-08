"use client";

import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ReportView } from "@/components/audit/AuditViews";
import { isAuditFinished, normalizeAudit, type NormalizedAudit } from "@/lib/auditView";
import { apiUrl } from "@/lib/api";

/**
 * 公开报告页（评审 P0-10 的对外分支）：
 * /r/<token> 免登录只读，token 由所有者从报告页生成，30 天过期。
 * 只渲染后端白名单字段构建的审计快照，不接触会话消息与问答原文。
 */
export default function PublicReportPage() {
  const params = useParams();
  const token = params?.token as string | undefined;
  const [audit, setAudit] = useState<NormalizedAudit | null>(null);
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

  return (
    <div className="min-h-dvh bg-[var(--v-bg)]">
      <PageAtmosphere plate="plate-paper-stack.webp" light="right" tone="amber" veil={0.68} />
      <header className="sticky top-0 z-10 flex min-h-[56px] items-center gap-3 border-b border-[color:var(--v-line-soft)] bg-[rgba(12,17,22,0.92)] px-4 backdrop-blur">
        <span
          className="flex h-[26px] w-[26px] items-center justify-center rounded-[7px] text-[13px] font-semibold"
          style={{ background: "var(--v-teal)", color: "var(--v-bg)" }}
          aria-hidden
        >
          审
        </span>
        <span className="text-[13px] font-semibold text-[color:var(--v-t1)]">产品脑暴工作台</span>
        <span className="rounded-full border border-[color:var(--v-line)] px-2 py-0.5 text-[12px] text-[color:var(--v-t3)]">
          公开报告 · 只读
        </span>
        <Link
          href="/"
          className="ml-auto text-[13px] text-[color:var(--v-t3)] underline-offset-2 hover:text-[color:var(--v-teal-lit)] hover:underline"
        >
          了解这个产品 →
        </Link>
      </header>

      <main className="mx-auto w-full max-w-[900px] px-4 py-6">
        {loading ? (
          <div className="rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6 text-sm text-[color:var(--v-t3)]">
            正在读取报告…
          </div>
        ) : null}

        {error ? (
          <div className="rounded-[4px] border border-[rgba(196,87,74,0.32)] bg-[rgba(196,87,74,0.10)] p-6">
            <h1 className="text-base font-semibold text-[color:var(--v-t1)]">这份报告打不开</h1>
            <p className="mt-2 text-sm leading-6 text-[color:var(--v-t2)]">{error}</p>
            <p className="mt-2 text-[13px] text-[color:var(--v-t3)]">
              链接 30 天有效；过期或权限变更后，需要会话所有者重新生成。
            </p>
            <Link
              href="/"
              className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-[rgba(143,201,219,0.90)] px-4 text-sm font-medium text-[var(--v-bg)] hover:bg-[var(--v-teal)]"
            >
              去产品首页
            </Link>
          </div>
        ) : null}

        {audit && finished ? <ReportView audit={audit} readOnly /> : null}

        {audit && !finished ? (
          <div className="rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6">
            <h1 className="text-lg font-semibold text-[color:var(--v-t1)]">这份审计还没结束</h1>
            <p className="mt-2 text-sm leading-6 text-[color:var(--v-t3)]">
              当前状态为「{audit.statusLabel}」，结论尚未生成。等所有者结束后再打开这个链接。
            </p>
          </div>
        ) : null}
      </main>
    </div>
  );
}
