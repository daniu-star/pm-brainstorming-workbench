"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ReportView } from "@/components/audit/AuditViews";
import { useSessionStore } from "@/store/sessionStore";
import { isAuditFinished, normalizeAudit } from "@/lib/auditView";
import { api, errorMessage } from "@/lib/api";
import { trackReportShare } from "@/lib/analytics";
import { LeadBar } from "@/components/nav/LeadBar";
import { leadFromSession } from "@/lib/lead";

/** 刊头日期：只用到日，容忍后端返回空/坏的 ISO 串。 */
function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** 链接到期日：后端给 epoch 秒，展示到日即可。 */
function formatEpochDay(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return "—";
  return formatDate(new Date(value * 1000).toISOString());
}

export default function ReportPage() {
  const params = useParams();
  const sessionIdParam = params?.id as string | undefined;

  const sessionId = useSessionStore((state) => state.currentSessionId);
  const sessionView = useSessionStore((state) => state.sessionView);
  const audits = useSessionStore((state) => state.audits);
  const auditErrors = useSessionStore((state) => state.auditErrors);
  const loadSession = useSessionStore((state) => state.loadSession);
  const hydrateAuditById = useSessionStore((state) => state.hydrateAuditById);
  const v2Phase = useSessionStore((state) => state.v2Phase);
  const legacyMode = useSessionStore((state) => state.legacyMode);
  const loops = useSessionStore((state) => state.loops);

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
  const [linkRevoked, setLinkRevoked] = useState(false);
  // 后端 report-link 响应带 expires_at（epoch 秒）：把到期日显示出来，
  // 否则用户不知道分享出去的链接哪天会失效（07-growth P2）。
  const [linkExpiresAt, setLinkExpiresAt] = useState<number | null>(null);

  const createPublicLink = useCallback(async () => {
    if (!sessionIdParam) return;
    setLinkBusy(true);
    setLinkError(null);
    try {
      const res = await api<{ path: string; expires_at?: number }>(
        `/api/v2/sessions/${sessionIdParam}/report-link`,
        { method: "POST" },
      );
      setPublicUrl(`${window.location.origin}${res.path}`);
      setLinkExpiresAt(
        typeof res.expires_at === "number" && Number.isFinite(res.expires_at)
          ? res.expires_at
          : null,
      );
      setLinkRevoked(false);
      trackReportShare("report", sessionIdParam);
    } catch (err) {
      setLinkError(errorMessage(err));
    } finally {
      setLinkBusy(false);
    }
  }, [sessionIdParam]);

  const revokePublicLink = useCallback(async () => {
    if (!sessionIdParam) return;
    setLinkBusy(true);
    setLinkError(null);
    try {
      await api<{ revoked: number }>(`/api/v2/sessions/${sessionIdParam}/report-link`, {
        method: "DELETE",
      });
      setPublicUrl(null);
      setLinkExpiresAt(null);
      setLinkRevoked(true);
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

  // ── 刊头数据：全部来自已有可选字段，缺字段时回落到「—」，不假设后端新字段 ──
  const report = audit?.report ?? null;
  const dimensionStates = report?.dimensionStates?.length
    ? report.dimensionStates
    : audit?.dimensionStates ?? [];
  const countAssessment = (names: readonly string[]) =>
    dimensionStates.filter((state) => names.includes(state.assessment)).length;
  const supportedCount = countAssessment(["supported"]);
  const gapCount = countAssessment(["gap"]);
  const pendingCount = countAssessment(["awaiting_answer", "needs_clarification"]);
  const idleCount = dimensionStates.filter((state) => state.assessment === "not_discussed").length;
  const coveredCount = supportedCount + gapCount + countAssessment(["not_applicable"]);
  const auditNo = audit ? `AUD-${audit.id.slice(0, 8).toUpperCase()}` : "—";
  const issuedDate = formatDate(audit?.updatedAt ?? audit?.createdAt);
  const issuedBy = report?.generatedBy?.trim() || "规则兜底";
  const topic = sessionView?.problem_statement?.trim() ?? "";
  const railLabel = `六维覆盖刻度：支撑 ${supportedCount}、缺口 ${gapCount}、待答 ${pendingCount}、未讨论 ${idleCount}`;
  const currentLoopId = sessionView?.current_loop_id ?? null;
  const currentLoopStatus = currentLoopId ? (loops[currentLoopId]?.status ?? null) : null;
  // Round157：报告是审计完成的落点，进度条停在第 5 步，主 CTA 直接推进入闭环。
  const lead = leadFromSession({
    sessionId: sessionIdParam ?? "",
    v2Phase,
    currentLoopId,
    loopStatus: currentLoopStatus,
    hasProduct: true,
    pathname: `/session/${sessionIdParam ?? ""}/report`,
    legacy: legacyMode,
  });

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
          </div>
        </div>
      </header>

      <div className="mx-auto w-full max-w-[1248px] px-6 pt-4 lg:px-0">
        {lead ? <LeadBar lead={lead} /> : null}
      </div>

      <main id="main-content" className="mx-auto w-full max-w-[1248px] px-6 pb-28 pt-[36px] lg:px-0">
        {auditError ? (
          <p className="mb-6 text-[13px] text-[var(--v-danger)]">
            报告读取失败，请刷新重试：{auditError.message}
          </p>
        ) : null}

        {audit && finished ? (
          <div className="report-mast">
            {/* 刊头：报告标题 / 审计编号 / 日期 / 签发 / 六维覆盖，与页眉同一条 1248 起线 */}
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="mono text-[13px] tracking-[0.16em] text-[var(--v-amber)]">AUDIT REPORT</span>
              <span className="mono text-[13px] text-[var(--v-t4)]">{`· ${auditNo}`}</span>
              <span className="mono text-[13px] text-[var(--v-t4)]">{`· ${issuedDate}`}</span>
              {report?.endReasonLabel ? (
                <span className="text-[13px] text-[var(--v-t3)]">{`· ${report.endReasonLabel}`}</span>
              ) : null}
            </div>
            <h1 className="serif mt-5 line-clamp-3 max-w-[980px] text-[40px] leading-[1.16] tracking-[-0.01em] text-[var(--v-t1)]">
              {topic || "六维审计报告"}
            </h1>
            <p className="mt-4 max-w-[820px] text-[15px] leading-[1.78] text-[var(--v-t3)]">
              {`共 ${audit.questionCount} 个问题收敛成这份结论；每一维的证据、缺口与下一步实验都在正文里，可以直接带进评审会。`}
            </p>

            <div className="mt-6 flex flex-wrap items-end justify-between gap-x-10 gap-y-5 border-t border-[rgba(240,177,115,0.22)] pt-4">
              <div className="min-w-0">
                <p className="mono text-[13px] tracking-[0.12em] text-[var(--v-t4)]">六维覆盖</p>
                <div className="mt-2 flex items-center gap-3">
                  <div className="dim-rail" role="img" aria-label={railLabel}>
                    {Array.from({ length: 6 }).map((_, index) => (
                      <span
                        key={index}
                        className="dim-seg"
                        data-state={dimensionStates[index]?.assessment ?? "not_discussed"}
                      />
                    ))}
                  </div>
                  <span className="mono text-[13px] text-[var(--v-t3)]">
                    {`${coveredCount}/${dimensionStates.length || 6}`}
                  </span>
                </div>
              </div>
              <dl className="flex flex-wrap items-baseline gap-x-8 gap-y-3">
                {(
                  [
                    ["题数", audit.questionCount],
                    ["已支撑", supportedCount],
                    ["缺口", gapCount],
                    ["待补", pendingCount],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label} className="min-w-0">
                    <dt className="mono text-[13px] tracking-[0.12em] text-[var(--v-t4)]">{label}</dt>
                    <dd className="mono mt-1 text-[20px] leading-none text-[var(--v-t1)]">{value}</dd>
                  </div>
                ))}
              </dl>
              <div className="min-w-0">
                <p className="mono text-[13px] tracking-[0.12em] text-[var(--v-t4)]">签发</p>
                <p className="mt-1 text-[13px] text-[var(--v-t2)]">
                  {`${issuedBy}${report?.humanRevised ? " · 已人工复核" : ""}`}
                </p>
              </div>
            </div>

            {/* 正文与右侧签发栏同走 1248 版心（原来正文单独 880 居中，和页眉错位 184px） */}
            <div className="mt-10 grid gap-x-12 gap-y-12 lg:grid-cols-[minmax(0,880px)_minmax(0,304px)] lg:justify-between">
              <div className="min-w-0">
                <ReportView audit={audit} />
              </div>

              <aside className="min-w-0 lg:sticky lg:top-[96px] lg:self-start">
                <div className="border-t border-[rgba(255,255,255,0.12)] pt-5">
                  <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">签发信息</p>
                  <dl className="mt-3 space-y-2 text-[13px]">
                    {(
                      [
                        ["审计编号", auditNo],
                        ["日期", issuedDate],
                        ["签发", `${issuedBy}${report?.humanRevised ? " · 复核" : ""}`],
                        ["覆盖", `${coveredCount}/${dimensionStates.length || 6}`],
                        ["状态", audit.statusLabel],
                      ] as const
                    ).map(([label, value]) => (
                      <div key={label} className="flex items-baseline justify-between gap-4">
                        <dt className="text-[color:var(--v-t4)]">{label}</dt>
                        <dd className="mono text-right text-[color:var(--v-t2)]">{value}</dd>
                      </div>
                    ))}
                  </dl>
                  {report?.missingFields?.length ? (
                    <p className="mt-3 text-[13px] leading-[1.7] text-[var(--v-amber)]">
                      {`缺 ${report.missingFields.length} 项字段：${report.missingFields.join("、")}`}
                    </p>
                  ) : null}
                </div>

                <div className="mt-7 border-t border-[rgba(255,255,255,0.12)] pt-5">
                  <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">带走这份报告</p>
                  <p className="mt-3 text-[13px] leading-[1.7] text-[var(--v-t2)]">
                    链接 30 天有效，知道链接即可只读查看；可随时撤销，撤销后旧链接立即失效。不含问答原文，也不含内部字段。
                  </p>
                  <p className="mt-2 text-[13px] leading-[1.7] text-[var(--v-t4)]">
                    至少答满 3 题才能生成报告；没覆盖到的维度会以缺口写进结论。
                  </p>

                  <button
                    type="button"
                    onClick={() => void createPublicLink()}
                    disabled={linkBusy}
                    className="v-btn v-btn-amberline mt-4 w-full"
                  >
                    {linkBusy ? "处理中…" : publicUrl ? "重新生成链接（旧链接作废）" : "生成公开链接"}
                  </button>

                  {linkError ? (
                    <p className="mt-3 text-[13px] text-[var(--v-danger)]">{linkError}</p>
                  ) : null}

                  {linkRevoked && !publicUrl ? (
                    <p className="mt-3 text-[13px] leading-[1.7] text-[var(--v-amber)]" role="status">
                      链接已撤销，旧链接立即失效。需要分享时重新生成即可。
                    </p>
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
                      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard?.writeText(publicUrl);
                            trackReportShare("report", sessionIdParam);
                          }}
                          className="inline-flex min-h-11 items-center text-[13px] text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                        >
                          复制链接
                        </button>
                        <button
                          type="button"
                          onClick={() => void revokePublicLink()}
                          disabled={linkBusy}
                          className="inline-flex min-h-11 items-center text-[13px] text-[var(--v-danger)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)] disabled:opacity-60"
                        >
                          撤销公开链接
                        </button>
                      </div>
                      {linkExpiresAt ? (
                        <p className="mt-2 text-[13px] leading-[1.7] text-[var(--v-t4)]" role="status">
                          {`链接有效期至 ${formatEpochDay(linkExpiresAt)}，到期后需要重新生成。`}
                        </p>
                      ) : null}
                    </div>
                  ) : null}
                </div>

                {sessionIdParam ? (
                  <div className="mt-7 border-t border-[rgba(255,255,255,0.12)] pt-5">
                    <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">继续</p>
                    <Link
                      href={`/session/${sessionIdParam}/loop`}
                      className="v-btn v-btn-solid mt-3 w-full justify-center"
                    >
                      {currentLoopId ? "查看闭环进度" : "进入闭环工作台"}
                    </Link>
                    <div className="mt-3 flex flex-col items-start gap-1 text-[13px]">
                      <Link
                        href={`/session/${sessionIdParam}/audit`}
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                      >
                        回到审计
                      </Link>
                      <Link
                        href="/?from=report"
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                      >
                        审一个新议题
                      </Link>
                      <Link
                        href={`/session/${sessionIdParam}/interview`}
                        className="inline-flex min-h-11 items-center text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[var(--v-t1)]"
                        title="让面试官按这份报告问一轮，可只选文字模式"
                      >
                        面试演练
                      </Link>
                    </div>
                  </div>
                ) : null}
              </aside>
            </div>

            <footer className="mt-14">
              <div className="report-folio">
                <span className="mono text-[13px] tracking-[0.12em] text-[var(--v-t4)]">
                  {`${auditNo} · 六维审计报告`}
                </span>
                <span className="mono text-[13px] text-[var(--v-t4)]">{`第 1 页 · ${issuedDate}`}</span>
              </div>
            </footer>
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
