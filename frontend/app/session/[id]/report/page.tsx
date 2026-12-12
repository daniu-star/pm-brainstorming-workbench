"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ReportView } from "@/components/audit/AuditViews";
import { useSessionStore } from "@/store/sessionStore";
import { isAuditFinished, normalizeAudit } from "@/lib/auditView";
import { api, errorMessage } from "@/lib/api";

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
    [auditId, audits],
  );
  const auditError = auditId ? auditErrors[auditId] ?? null : null;
  const finished = isAuditFinished(audit);

  return (
    <div className="relative isolate min-h-dvh text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" data-plate="report" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} />
        <div className="absolute inset-0 bg-[radial-gradient(720px_520px_at_82%_86%,rgba(6,9,13,0.88),transparent_68%)]" />
        <div
          className="absolute inset-0"
          style={{ background: "linear-gradient(180deg, rgba(10,12,16,0.82) 0%, rgba(10,12,16,0.80) 62%, rgba(8,10,13,0.88) 100%)" }}
        />
        <div className="bokeh" style={{ opacity: 0.18 }}>
          <i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "8%" }} />
        </div>
      </div>

      <header className="sticky top-0 z-20 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] backdrop-blur-xl">
        <div className="mx-auto flex h-[72px] w-full max-w-[1248px] items-center gap-4 px-6 lg:px-0">
          <Link
            href={sessionIdParam ? `/session/${sessionIdParam}` : "/"}
            className="inline-flex min-h-[44px] items-center text-[13px] text-[var(--v-t4)] transition-colors duration-150 hover:text-[var(--v-t1)]"
          >
            ← 返回工作台
          </Link>
          <span className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">REPORT</span>
          <span className="text-[13px] text-[var(--v-t3)]">
            {sessionIdParam ? `会话 ${sessionIdParam.slice(0, 8)}` : ""}
          </span>
          <div className="ml-auto flex items-center gap-3">
            {finished && sessionIdParam ? (
              <Link
                href={`/session/${sessionIdParam}/audit`}
                className="hidden min-h-11 items-center px-3 text-[13px] text-[var(--v-t4)] transition-colors duration-150 hover:text-[var(--v-t1)] sm:inline-flex"
              >
                审计现场
              </Link>
            ) : null}
            {audit ? (
              <span className="mono hidden text-[13px] text-[var(--v-t4)] sm:inline">
                {`v${audit.productVersion} · ${audit.statusLabel}`}
              </span>
            ) : null}
            {finished && sessionIdParam ? (
              <button
                type="button"
                onClick={() => void createPublicLink()}
                disabled={linkBusy}
                className="v-btn v-btn-line"
              >
                {linkBusy ? "生成中…" : publicUrl ? "重新生成链接" : "生成公开链接"}
              </button>
            ) : null}
          </div>
        </div>
      </header>

      <main id="main-content" className="mx-auto w-full max-w-[1248px] px-6 pb-28 pt-[40px] lg:px-0">
        <h1 className="sr-only">审计报告与六维结论</h1>
        {auditError ? (
          <p className="mb-6 text-[13px] text-[var(--v-danger)]">
            报告读取失败，请刷新重试：{auditError.message}
          </p>
        ) : null}

        {audit && finished ? (
          <div className="flex flex-col">
            <div className="mx-auto min-w-0 w-full max-w-[880px]">
              <ReportView audit={audit} />
            </div>

            <aside className="mx-auto mt-12 w-full max-w-[880px] border-t border-[rgba(255,255,255,0.12)] pt-6">
              <div className="flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
                <div className="max-w-[420px]">
                  <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">带走这份报告</p>
                  <p className="mt-3 text-[15px] leading-[1.78] text-[var(--v-t2)]">
                    链接 30 天有效，知道链接即可只读查看。不含问答原文，也不含内部字段。
                  </p>
                  <p className="mt-4 text-[13px] leading-[1.7] text-[var(--v-t4)]">
                    六维全部覆盖，才允许标记为已审计。缺口会跟着报告一起走。
                  </p>
                </div>

                <div className="w-full shrink-0 sm:w-[300px]">

                  {linkError ? (
                    <p className="mt-3 text-[13px] text-[var(--v-danger)]">{linkError}</p>
                  ) : null}

                  {publicUrl ? (
                    <div className="mt-3">
                      <input
                        readOnly
                        value={publicUrl}
                        onFocus={(event) => event.currentTarget.select()}
                        aria-label="公开报告链接"
                        className="v-field-line text-[13px]"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          void navigator.clipboard?.writeText(publicUrl);
                        }}
                        className="mt-2 inline-flex min-h-11 items-center text-[13px] text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                      >
                        复制链接
                      </button>
                    </div>
                  ) : null}

                  {sessionIdParam ? (
                    <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px]">
                      <Link
                        href={`/session/${sessionIdParam}/audit`}
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                      >
                        回到审计
                      </Link>
                      <Link
                        href={`/session/${sessionIdParam}/loop`}
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                      >
                        闭环工作台
                      </Link>
                      <Link
                        href={`/session/${sessionIdParam}/interview`}
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                        title="让面试官按这份报告问一轮，可只选文字模式"
                      >
                        面试演练
                      </Link>
                    </div>
                  ) : null}
                </div>
              </div>
            </aside>
          </div>
        ) : null}

        {audit && !finished ? (
          <div className="max-w-[640px]">
            <h1 className="serif text-[34px] leading-[1.24] text-[var(--v-t1)]">报告还没有生成</h1>
            <p className="mt-4 text-[15px] leading-[1.78] text-[var(--v-t3)]">
              当前状态「{audit.statusLabel}」。答完至少 3 题并覆盖六维之后，结论、证据与待补清单会在这页独立呈现。
            </p>
            <Link
              href={sessionIdParam ? `/session/${sessionIdParam}/audit` : "/"}
              className="v-btn v-btn-solid mt-6"
            >
              回到审计现场
            </Link>
          </div>
        ) : null}

        {!audit && !auditError ? (
          <p className="text-[13px] text-[var(--v-t4)]">正在读取报告…</p>
        ) : null}
      </main>
    </div>
  );
}
