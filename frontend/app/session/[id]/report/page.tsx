"use client";

import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { StageTrack } from "@/components/layout/StageTrack";
import { ReportView } from "@/components/audit/AuditViews";
import { Chip } from "@/components/audit/AuditUiKit";
import { ShieldIcon } from "@/components/icons";
import { useSessionStore } from "@/store/sessionStore";
import { isAuditFinished, normalizeAudit } from "@/lib/auditView";
import { api, errorMessage } from "@/lib/api";

/**
 * 审计报告独立路由（评审 P0-10 / D7）：
 * 报告是产品唯一可带走的资产，必须能单独打开、单独分享、单独回看，
 * 不再只能从 /audit 的 finished 分支里看到。
 */
export default function ReportPage() {
  const params = useParams();
  const sessionIdParam = params?.id as string | undefined;

  const sessionId = useSessionStore((state) => state.currentSessionId);
  const sessionView = useSessionStore((state) => state.sessionView);
  const audits = useSessionStore((state) => state.audits);
  const auditErrors = useSessionStore((state) => state.auditErrors);
  const loadSession = useSessionStore((state) => state.loadSession);
  const hydrateAuditById = useSessionStore((state) => state.hydrateAuditById);

  useEffect(() => {
    if (!sessionIdParam) return;
    if (sessionId === sessionIdParam && sessionView) return;
    void loadSession(sessionIdParam);
  }, [sessionIdParam, sessionId, sessionView, loadSession]);

  const auditId = sessionView?.current_audit_id ?? null;
  useEffect(() => {
    if (!auditId) return;
    if (audits[auditId]) return;
    void hydrateAuditById(auditId);
  }, [auditId, audits, hydrateAuditById]);

  const [linkBusy, setLinkBusy] = useState(false);
  const [publicUrl, setPublicUrl] = useState<string | null>(null);
  const [linkError, setLinkError] = useState<string | null>(null);

  const createPublicLink = useCallback(async () => {
    if (!sessionIdParam) return;
    setLinkBusy(true);
    setLinkError(null);
    try {
      const res = await api<{ path: string }>(`/api/v2/sessions/${sessionIdParam}/report-link`, {
        method: "POST",
      });
      setPublicUrl(`${window.location.origin}${res.path}`);
    } catch (err) {
      setLinkError(errorMessage(err));
    } finally {
      setLinkBusy(false);
    }
  }, [sessionIdParam]);

  const audit = useMemo(
    () => (auditId ? normalizeAudit(audits[auditId]) : null),
    [auditId, audits]
  );
  const auditError = auditId ? auditErrors[auditId] ?? null : null;
  const finished = isAuditFinished(audit);

  return (
    <div className="min-h-screen bg-transparent">
      <PageAtmosphere plate="plate-paper-stack.webp" light="left" tone="amber" veil={0.66} />
      <div className="shrink-0 border-b border-[color:var(--v-line-soft)] bg-[rgba(14,20,25,0.72)] px-6 py-2.5">
        <StageTrack current={3} />
      </div>
      <header className="sticky top-0 z-10 flex min-h-[52px] items-center gap-3 border-b border-[color:var(--v-line-soft)] bg-[var(--v-bg)] px-4 backdrop-blur">
        <Link
          href={sessionIdParam ? `/session/${sessionIdParam}` : "/"}
          className="text-xs text-[color:var(--v-t3)] underline-offset-2 hover:text-[color:var(--v-t2)] hover:underline"
        >
          ← 返回工作台
        </Link>
        <Link
          href={sessionIdParam ? `/session/${sessionIdParam}/audit` : "/"}
          className="text-xs text-[color:var(--v-t3)] underline-offset-2 hover:text-[color:var(--v-t2)] hover:underline"
        >
          审计现场
        </Link>
        <div className="flex items-center gap-2">
          <ShieldIcon className="h-4 w-4 text-[color:var(--v-teal-lit)]" />
          <h1 className="text-sm font-semibold text-[color:var(--v-t1)]">审计报告</h1>
        </div>
        {audit ? (
          <div className="ml-auto flex items-center gap-2">
            <Chip text={audit.statusLabel} className={""} />
            <span className="text-[15px] text-[color:var(--v-t3)]">{`v${audit.productVersion}`}</span>
          </div>
        ) : null}
      </header>

      <main className="mx-auto w-full max-w-[900px] px-4 py-6">
        {auditError ? (
          <div className="rounded-[4px] border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] px-4 py-3 text-sm text-[color:var(--v-danger)]">
            报告读取失败，请刷新重试：{auditError.message}
          </div>
        ) : null}

        {audit && finished ? (
          <div className="mb-3 rounded-[4px] bg-[rgba(255,255,255,0.028)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-sm font-medium text-[color:var(--v-t1)]">分享给没有账号的人</div>
                <div className="mt-1 text-[13px] text-[color:var(--v-t3)]">
                  链接 30 天有效，知道链接即可只读查看本报告（不含问答原文与内部字段）。
                </div>
              </div>
              <button
                type="button"
                onClick={() => void createPublicLink()}
                disabled={linkBusy}
                className="inline-flex min-h-[44px] items-center rounded-lg bg-[rgba(143,201,219,0.90)] px-4 text-sm font-medium text-[var(--v-bg)] transition-colors hover:bg-[var(--v-teal)] disabled:cursor-not-allowed disabled:opacity-70"
              >
                {linkBusy ? "生成中…" : publicUrl ? "重新生成链接" : "生成公开链接"}
              </button>
            </div>
            {linkError ? (
              <p className="mt-2 text-[13px] text-[color:var(--v-danger)]">{linkError}</p>
            ) : null}
            {publicUrl ? (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <input
                  readOnly
                  value={publicUrl}
                  onFocus={(event) => event.currentTarget.select()}
                  className="min-h-[40px] min-w-0 flex-1 rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.55)] px-3 text-[13px] text-[color:var(--v-t2)]"
                  aria-label="公开报告链接"
                />
                <button
                  type="button"
                  onClick={() => {
                    void navigator.clipboard?.writeText(publicUrl);
                  }}
                  className="min-h-[40px] rounded-lg border border-[color:var(--v-line-strong)] px-3 text-[13px] font-medium text-[color:var(--v-t2)] hover:text-[color:var(--v-teal-lit)]"
                >
                  复制
                </button>
              </div>
            ) : null}
          </div>
        ) : null}

        {audit && finished ? (
          <ReportView audit={audit} />
        ) : null}

        {audit && !finished ? (
          <div className="rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6">
            <h2 className="text-lg font-semibold text-[color:var(--v-t1)]">报告尚未生成</h2>
            <p className="mt-2 text-sm leading-6 text-[color:var(--v-t3)]">
              当前审计状态为「{audit.statusLabel}」。完成审计后，结论、六维状态与待补清单会在这页独立呈现，
              也可以直接分享给没有账号的人。
            </p>
            <Link
              href={sessionIdParam ? `/session/${sessionIdParam}/audit` : "/"}
              className="mt-4 inline-flex min-h-[44px] items-center rounded-lg bg-[rgba(143,201,219,0.90)] px-4 text-sm font-medium text-[var(--v-bg)] hover:bg-[var(--v-teal)]"
            >
              回到审计现场
            </Link>
          </div>
        ) : null}

        {!audit && !auditError ? (
          <div className="rounded-[4px] bg-[rgba(255,255,255,0.028)] p-6 text-sm text-[color:var(--v-t3)]">
            正在读取报告…
          </div>
        ) : null}
      </main>
    </div>
  );
}
