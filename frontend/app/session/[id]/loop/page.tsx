"use client";




/**
 * 闭环工作台（Loop Studio）页面。
 *
 * 数据来源全部是 store 里缓存的 LoopSnapshot：
 * - 首屏：`loadSession` → `sessionView.current_loop_id` → `hydrateLoopById`；
 * - 运行中：`loop.updated` 事件由 store 合并并兜底重新拉取快照；
 * - 决策后：`loop_decision` 回执里的 Run 被订阅，Run 收尾时 `finalizeRun` 会再刷新一次。
 *
 * 页面只做「渲染 + 交互」，所有判断都走 `lib/loopView.ts` 的纯函数，方便 node --test 覆盖。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { toast } from "@/components/Toast";
import { isApiError, getLoopArtifact, listLoops } from "@/lib/api";
import { SandboxPanel } from "@/components/loop/SandboxPanel";
import { useSessionStore } from "@/store/sessionStore";
import {
  LoopDecisionKind,
  LoopRoundView,
  LoopScoreCard,
  LoopSnapshot,
  SessionPhase,
} from "@/lib/contracts.generated";
import {
  SCOPE_LABELS,
  canRetryLoopRound,
  compareRounds,
  decisionAvailability,
  formatRound,
  formatScore,
  loopErrorText,
  loopStatusText,
  loopStatusTone,
  normalizeScoreCard,
  resolveLoopEntryState,
  roundSwitcherOptions,
  scoreVerdictText,
  selectLoopChoices,
  selectRound,
  validateStartForm,
  verdictTone,
} from "@/lib/loopView";
import {
  BTN_AMBER,
  BTN_DANGER,
  BTN_PRIMARY,
  BTN_SECONDARY,
  Badge,
  INPUT_CLASS,
  Section,
  Spinner,
} from "@/components/loop/LoopUiKit";
import {
  DecisionBar,
  StartLoopBar,
  type StartLoopFormValues,
} from "@/components/loop/LoopBars";
import {
  ArtifactPanel,
  LoopSummary,
  RoundComparisonBar,
  RoundSwitcher,
  StageTimeline,
} from "@/components/loop/LoopViews";
import { LeadBar } from "@/components/nav/LeadBar";
import { DeliveryNotePreview } from "@/components/loop/DeliveryNotePreview";
import {
  buildDeliveryNoteMarkdown,
  deliveryChecklist,
  deliveryDigest,
  deliveryNoteFileName,
} from "@/lib/deliveryNote";
import { leadFromSession } from "@/lib/lead";

// --------------------------------------------------------------------------- //
// 启动表单
// --------------------------------------------------------------------------- //

function readErrorLoopId(error: unknown): string | null {
  if (!isApiError(error)) return null;
  const details: unknown = error.details;
  if (!details || typeof details !== "object" || Array.isArray(details)) return null;
  const value = (details as Record<string, unknown>).loop_id;
  return typeof value === "string" && value ? value : null;
}

/**
 * store 操作返回 false 时的提示：store 已把真实原因写进 error（并弹了 toast），
 * 这里直接把原因带出来，不再让用户去「查看错误提示」；拿不到原因时只给结论。
 */
function actionFailureText(prefix: string): string {
  const reason = useSessionStore.getState().error;
  return reason ? `${prefix}：${reason}` : prefix;
}

function LoopPageContent() {
  const params = useParams<{ id: string }>();
  const sessionId = params?.id ?? null;

  const sessionView = useSessionStore((state) => state.sessionView);
  const v2Phase = useSessionStore((state) => state.v2Phase);
  const sessionLoading = useSessionStore((state) => state.sessionLoading);
  const legacyMode = useSessionStore((state) => state.legacyMode);
  const loadSession = useSessionStore((state) => state.loadSession);
  const reloadSession = useSessionStore((state) => state.reloadSession);
  const hydrateLoopById = useSessionStore((state) => state.hydrateLoopById);
  const startLoop = useSessionStore((state) => state.startLoop);
  const decideLoopAction = useSessionStore((state) => state.decideLoop);
  const cancelRun = useSessionStore((state) => state.cancelRun);
  const retryFailedRun = useSessionStore((state) => state.retryFailedRun);
  const loops = useSessionStore((state) => state.loops);
  const runs = useSessionStore((state) => state.runs);
  const loopId = useSessionStore((state) => state.loopId);
  const loopLoading = useSessionStore((state) => state.loopLoading);
  const loopErrors = useSessionStore((state) => state.loopErrors);
  const stateWarnings = useSessionStore((state) => state.stateWarnings);
  const clearStateWarnings = useSessionStore((state) => state.clearStateWarnings);

  const [startBusy, setStartBusy] = useState(false);
  const [decideBusy, setDecideBusy] = useState<LoopDecisionKind | null>(null);
  const [abortBusy, setAbortBusy] = useState(false);
  const [retryBusy, setRetryBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  /** 首次会话读取是否已结束：区分「还没开始读」与「读完仍无快照」（DX-02） */
  const [sessionSettled, setSessionSettled] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [decisionNote, setDecisionNote] = useState("");
  const [newLoopOpen, setNewLoopOpen] = useState(false);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    setSessionSettled(false);
    void loadSession(sessionId).finally(() => {
      if (!cancelled) setSessionSettled(true);
    });
    return () => {
      cancelled = true;
    };
  }, [sessionId, loadSession]);

  const currentLoopId = loopId ?? sessionView?.current_loop_id ?? null;
  const currentLoop = currentLoopId ? loops[currentLoopId] ?? null : null;
  // Round157：闭环页的顶部七步进度条（闭环/交付步 live，下一步在本页内滚动到决策区）。
  const lead = leadFromSession({
    sessionId: sessionId ?? "",
    v2Phase,
    currentLoopId,
    loopStatus: currentLoop?.status ?? null,
    hasProduct: true,
    pathname: `/session/${sessionId ?? ""}/loop`,
    legacy: legacyMode,
    // 还没有闭环时，顶部「下一步」落在启动面板上（而不是空喊一句「进入闭环工作台」）。
    atLoopStart: !currentLoopId,
  });
  const shipped = currentLoop?.status === "shipped";
  const deliverySummary = currentLoop ? deliveryDigest(currentLoop) : [];
  const deliveryChecklistItems = currentLoop ? deliveryChecklist(currentLoop) : [];
  // Round160：交付单从「只能下载的文件」升级为可预览 / 可复制 / 可打印——
  // 同一份 Markdown 既用于导出，也用于预览浮层与打印版；来源链接带上站点域名，
  // 导出后在飞书/Notion/邮件里仍然可点。
  const deliveryMarkdown = useMemo(
    () =>
      currentLoop && shipped
        ? buildDeliveryNoteMarkdown({
            sessionId: sessionId ?? "",
            problemStatement: sessionView?.problem_statement ?? "",
            loop: currentLoop,
            origin: typeof window !== "undefined" ? window.location.origin : "",
          })
        : "",
    [currentLoop, shipped, sessionId, sessionView?.problem_statement],
  );
  const deliveryFileName = useMemo(
    () => deliveryNoteFileName(sessionView?.problem_statement ?? "", new Date()),
    [sessionView?.problem_statement],
  );
  const [deliveryPreviewOpen, setDeliveryPreviewOpen] = useState(false);
  // Round159：交付单导出完全在前端拼装（数据都来自已加载的闭环快照），不新增后端接口。
  const handleExportDelivery = () => {
    if (!deliveryMarkdown) return;
    const blob = new Blob([deliveryMarkdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = deliveryFileName;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  };
  // ---- 历史轮次回看 / 多轮对比 / 历史闭环切换（R4 ③） ----
  const [selectedOrdinal, setSelectedOrdinal] = useState<number | null>(null);
  const [historyLoops, setHistoryLoops] = useState<LoopSnapshot[] | null>(null);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [comparisonCards, setComparisonCards] = useState<{
    previous: LoopScoreCard | null;
    current: LoopScoreCard | null;
  }>({ previous: null, current: null });

  const selectedRound = useMemo(
    () => (currentLoop ? selectRound(currentLoop.rounds, selectedOrdinal, currentLoop.current_round) : null),
    [currentLoop, selectedOrdinal]
  );
  const roundOptions = useMemo(
    () => roundSwitcherOptions(currentLoop?.rounds ?? [], selectedRound?.ordinal ?? null),
    [currentLoop, selectedRound?.ordinal]
  );
  const previousRound = useMemo(() => {
    if (!currentLoop || !selectedRound) return null;
    return (
      currentLoop.rounds
        .filter((item) => item.ordinal < selectedRound.ordinal)
        .sort((a, b) => a.ordinal - b.ordinal)
        .pop() ?? null
    );
  }, [currentLoop, selectedRound]);
  const isCurrentLoop = currentLoop
    ? currentLoop.loop_id === (sessionView?.current_loop_id ?? currentLoop.loop_id)
    : true;
  const comparison = useMemo(
    () => compareRounds(previousRound, selectedRound, comparisonCards.previous, comparisonCards.current),
    [previousRound, selectedRound, comparisonCards]
  );
  const loopChoices = useMemo(
    // 只保留当前会话的闭环：缓存跨会话保留，不过滤会把别人的闭环显示成本会话历史（FE-DX-02）
    () => selectLoopChoices(historyLoops, loops, sessionId),
    [historyLoops, loops, sessionId],
  );

  useEffect(() => {
    // 切换闭环时回到「当前轮」，避免把上一闭环的 ordinal 带过来
    setSelectedOrdinal(null);
  }, [currentLoopId]);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    void listLoops(sessionId, { limit: 20 })
      .then((page) => {
        if (!cancelled) setHistoryLoops(page.items);
      })
      .catch(() => {
        // 历史闭环列表失败不影响主流程：仍可从已缓存的 loops 切换
        if (!cancelled) setHistoryLoops(null);
      });
    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  useEffect(() => {
    if (!currentLoop || !selectedRound) {
      setComparisonCards({ previous: null, current: null });
      return;
    }
    let cancelled = false;
    const loadCard = async (round: LoopRoundView | null): Promise<LoopScoreCard | null> => {
      if (!round) return null;
      if (round.ordinal === currentLoop.current_round && currentLoop.scorecard) {
        return currentLoop.scorecard;
      }
      const artifact = round.artifacts.find((item) => item.kind === "scorecard");
      if (!artifact) return null;
      try {
        const response = await getLoopArtifact(currentLoop.loop_id, artifact.id);
        return normalizeScoreCard(response.payload);
      } catch {
        return null;
      }
    };
    void Promise.all([loadCard(previousRound), loadCard(selectedRound)]).then(([previous, current]) => {
      if (!cancelled) setComparisonCards({ previous, current });
    });
    return () => {
      cancelled = true;
    };
  }, [currentLoop, selectedRound, previousRound]);
  const currentLoopError = useMemo(() => {
    if (currentLoopId && loopErrors[currentLoopId]) return loopErrors[currentLoopId];
    const first = Object.keys(loopErrors).find((key) => loopErrors[key]);
    return first ? loopErrors[first] : null;
  }, [currentLoopId, loopErrors]);

  useEffect(() => {
    if (sessionView?.current_loop_id && !loops[sessionView.current_loop_id]) {
      void hydrateLoopById(sessionView.current_loop_id);
    }
  }, [sessionView?.current_loop_id, loops, hydrateLoopById]);

  const entry = resolveLoopEntryState({
    sessionLoading,
    // 会话快照是否已加载：只有拿到 sessionView 才算已加载（DX-R3-03）
    sessionLoaded: Boolean(sessionView),
    // 读完仍没有 sessionView 且不在加载中 = 读取失败，必须给「重试」而不是阶段门文案
    sessionLoadFailed: sessionSettled && !sessionView && !sessionLoading,
    sessionPhase: sessionView?.phase ?? null,
    legacyMode,
    loop: currentLoop,
    loopLoading,
    loopError: currentLoopError,
  });

  // 下一步：loop/ship 步都停在本页，滚动到决策区（未起闭环时滚到启动表单）。
  const handleLeadNext = useCallback(() => {
    const shippedNow = currentLoop?.status === "shipped";
    const target = document.getElementById(
      shippedNow
        ? "delivery-note"
        : entry.showStartPanel && !currentLoop
          ? "loop-start"
          : "loop-decision",
    );
    target?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [entry.showStartPanel, currentLoop]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setActionError(null);
    try {
      // 没有 loop 时（会话读取失败 / 尚未启动）也要能重试：退化为重读会话（DX-02）
      if (currentLoopId) await hydrateLoopById(currentLoopId);
      await reloadSession();
    } finally {
      setRefreshing(false);
    }
  }, [currentLoopId, hydrateLoopById, reloadSession]);

  const handleStart = useCallback(
    async (values: StartLoopFormValues) => {
      setStartBusy(true);
      setActionError(null);
      setNotice(null);
      try {
        await startLoop({
          scope: values.scope,
          maxRounds: values.maxRounds,
          targetScore: values.targetScore,
          focus: values.focus,
        });
        setNotice("闭环已启动，第 1 轮已排队");
        setNewLoopOpen(false);
      } catch (error) {
        if (isApiError(error) && error.code === "LOOP_ACTIVE") {
          const activeLoopId = readErrorLoopId(error) ?? sessionView?.current_loop_id ?? null;
          if (activeLoopId) {
            await hydrateLoopById(activeLoopId);
            setNotice("已有进行中的闭环，已切换到该闭环");
          } else {
            setActionError(loopErrorText(error.code, error.message));
          }
        } else if (isApiError(error) && (error.code === "VERSION_CONFLICT" || error.code === "LOOP_VERSION_CONFLICT")) {
          if (currentLoopId) await hydrateLoopById(currentLoopId);
          const text = loopErrorText(error.code, error.message);
          setActionError(text);
          toast.error(text);
        } else {
          setActionError(isApiError(error) ? loopErrorText(error.code, error.message) : "启动闭环失败，稍后重试");
        }
      } finally {
        setStartBusy(false);
      }
    },
    [startLoop, sessionView?.current_loop_id, hydrateLoopById, currentLoopId]
  );

  /** 历史闭环切换：hydrate 后 store.loopId 指向所选闭环，主视图整体切换（只读回看）。 */
  const handleSelectLoop = useCallback(
    async (targetLoopId: string) => {
      if (!targetLoopId || targetLoopId === currentLoopId) return;
      setHistoryBusy(true);
      setActionError(null);
      setNotice(null);
      try {
        const ok = await hydrateLoopById(targetLoopId);
        if (ok) {
          setSelectedOrdinal(null);
          setNotice(
            targetLoopId === sessionView?.current_loop_id
              ? "已回到当前闭环"
              : "已切换到历史闭环（只读回看，产物与评分均为该闭环记录）"
          );
        } else {
          setActionError("读取该闭环失败，重试即可。");
        }
      } finally {
        setHistoryBusy(false);
      }
    },
    [currentLoopId, hydrateLoopById, sessionView?.current_loop_id]
  );

  const handleDecide = useCallback(
    async (decision: LoopDecisionKind) => {
      if (!currentLoop) return;
      setDecideBusy(decision);
      setActionError(null);
      setNotice(null);
      try {
        await decideLoopAction({
          loopId: currentLoop.loop_id,
          expectedLoopVersion: currentLoop.loop_version,
          decision,
          note: decisionNote,
        });
        setNotice(
          decision === "iterate"
            ? "已提交继续迭代，下一轮正在排队"
            : decision === "ship"
              ? "已提交交付，闭环即将完成"
              : "已提交停止"
        );
        setDecisionNote("");
      } catch (error) {
        if (
          isApiError(error) &&
          (error.code === "VERSION_CONFLICT" ||
            error.code === "LOOP_VERSION_CONFLICT" ||
            error.code === "LOOP_NOT_AWAITING_DECISION" ||
            error.code === "LOOP_ROUNDS_EXHAUSTED")
        ) {
          await hydrateLoopById(currentLoop.loop_id);
          const text = loopErrorText(error.code, error.message);
          setActionError(text);
          if (error.code === "VERSION_CONFLICT" || error.code === "LOOP_VERSION_CONFLICT") {
            toast.error(text);
          }
        } else {
          setActionError(isApiError(error) ? loopErrorText(error.code, error.message) : "提交决策失败，稍后重试");
        }
      } finally {
        setDecideBusy(null);
      }
    },
    [currentLoop, decideLoopAction, decisionNote, hydrateLoopById]
  );

  const finished = currentLoop
    ? currentLoop.status === "shipped" || currentLoop.status === "stopped" || currentLoop.status === "failed"
    : false;

  // 失败 Run 的真实错误文案（RunState.errorMessage），比只给错误码更能指导恢复（PRD-07）
  const failedRunError = currentLoop?.latest_run_id
    ? runs[currentLoop.latest_run_id]?.errorMessage ?? null
    : null;

  const handleAbort = useCallback(async () => {
    if (!currentLoop) return;
    const runId = currentLoop.latest_run_id;
    if (!runId) {
      setActionError("当前没有可中止的运行");
      return;
    }
    if (typeof window !== "undefined" && !window.confirm("中止后已生成的部分产物会保留。")) return;
    setAbortBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      // cancelRun 返回 false 表示请求失败（store 已写 error）：不能提示成功（FE-DX-01）
      const ok = await cancelRun(runId);
      if (!ok) {
        setActionError(actionFailureText("中止请求未成功"));
        return;
      }
      setNotice("已请求中止本轮，正在刷新状态…");
      await hydrateLoopById(currentLoop.loop_id);
    } finally {
      setAbortBusy(false);
    }
  }, [currentLoop, cancelRun, hydrateLoopById]);

  // 轮次失败后的「重试本轮」：后端 retry_run 支持 loop 子 Run（PRD-07）
  const handleRetryRound = useCallback(async () => {
    if (!currentLoop?.latest_run_id) {
      setActionError("当前没有可重试的运行");
      return;
    }
    setRetryBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      const ok = await retryFailedRun(currentLoop.latest_run_id);
      if (!ok) {
        setActionError(actionFailureText("重试本轮失败"));
        return;
      }
      setNotice("已重新提交本轮，正在刷新状态…");
      await hydrateLoopById(currentLoop.loop_id);
    } finally {
      setRetryBusy(false);
    }
  }, [currentLoop, retryFailedRun, hydrateLoopById]);

  return (
    <div className="relative isolate min-h-dvh text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-report.jpg')" }} />
        <div className="plate-scrim" />
      </div>
      <header className="sticky top-0 z-20 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] backdrop-blur-xl">
        <div className="mx-auto flex min-h-[72px] w-full max-w-[1248px] items-center gap-4 px-6 lg:px-0">
        <Link
          href={sessionId ? `/session/${sessionId}` : "/"}
          className="inline-flex min-h-11 items-center text-[13px] text-[color:var(--v-t4)] transition-colors duration-150 hover:text-[color:var(--v-t1)]"
        >
          ← 返回工作台
        </Link>
        <h1 className="serif text-[24px] leading-[1.2] text-[color:var(--v-t1)]">闭环工作台</h1>
        {currentLoop ? (
          <>
            <Badge text={loopStatusText(currentLoop)} tone={loopStatusTone(currentLoop.status)} />
            <span className="hidden text-[15px] text-[color:var(--v-t3)] sm:inline">
              {formatRound(currentLoop.current_round, currentLoop.max_rounds)} · 目标 {currentLoop.target_score} 分
            </span>
            {currentLoop.scorecard ? (
              <span className="hidden items-center gap-1.5 sm:flex">
                <span className="text-[15px] text-[color:var(--v-t3)]">{formatScore(currentLoop.scorecard)}</span>
                <Badge
                  text={scoreVerdictText(currentLoop)}
                  tone={verdictTone(currentLoop.scorecard.verdict)}
                />
              </span>
            ) : null}
          </>
        ) : null}
        <button type="button" onClick={() => void refresh()} disabled={refreshing} className="ml-auto inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[color:var(--v-line)] px-2.5 text-[15px] text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)] disabled:cursor-not-allowed disabled:opacity-70">
          {refreshing ? <Spinner /> : null}
          刷新
        </button>
        </div>
      </header>

      <main id="main-content" className="relative mx-auto w-full max-w-[928px] space-y-8 px-6 pb-16 pt-8">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 -inset-y-10 -z-10 bg-[linear-gradient(180deg,rgba(6,9,13,0.86),rgba(6,9,13,0.70)_46%,rgba(6,9,13,0.84))] [mask-image:radial-gradient(130%_100%_at_50%_50%,#000_58%,transparent_100%)]"
        />
        {lead ? <LeadBar lead={lead} onNext={handleLeadNext} /> : null}
        <div>
          <span className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">CLOSED LOOP · 05</span>
          <h2 className="serif mt-3 text-[34px] leading-[1.24]">逐轮迭代，产物落成</h2>
          <p className="mt-3 text-[15px] leading-[1.78] text-[var(--v-t3)]">
            每轮产物标注是否需要人工落地；分数与上线判定由六维审计结论驱动。
          </p>
        </div>
        {notice ? (
          <div className="rounded-[4px] border border-[rgba(84,122,95,0.40)] bg-[rgba(52,80,63,0.20)] px-3 py-2 text-xs text-[color:var(--v-sage)]">
            {notice}
          </div>
        ) : null}
        {actionError ? (
          <div className="rounded-[4px] border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[color:var(--v-danger)]">
            {actionError}
          </div>
        ) : null}
        {stateWarnings.length > 0 ? (
          <div className="flex items-start gap-2 rounded-[4px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-xs text-[color:var(--v-amber)]">
            <span className="min-w-0 flex-1">{stateWarnings[stateWarnings.length - 1]}</span>
            <button type="button" onClick={clearStateWarnings} className="shrink-0 text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)]" aria-label="关闭告警">
              关闭
            </button>
          </div>
        ) : null}

        {entry.showLoading ? (
          <Section title="加载中">
            <div className="flex items-center gap-2 text-[15px] text-[color:var(--v-t3)]">
              <Spinner /> 正在读取会话与闭环状态…
            </div>
          </Section>
        ) : null}

        {entry.showGate ? (
          <Section title="暂不可用">
            <p className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">{entry.gateText}</p>
            <button type="button" className={`${BTN_SECONDARY} mt-3`} disabled={refreshing} onClick={() => void refresh()}>
              {refreshing ? "刷新中…" : "刷新状态"}
            </button>
          </Section>
        ) : null}

        {entry.showLoadError ? (
          <Section title="闭环读取失败">
            <p className="mb-3 text-[15px] leading-relaxed text-[color:var(--v-danger)]">{entry.loadErrorText}</p>
            <button type="button" className={BTN_SECONDARY} onClick={() => void refresh()}>
              重试
            </button>
          </Section>
        ) : null}

        {entry.showStartPanel && !currentLoop ? (
          <div id="loop-start" className="scroll-mt-24">
            <StartLoopBar busy={startBusy} error={entry.loadErrorText || actionError} onSubmit={(values) => void handleStart(values)} />
          </div>
        ) : null}

        {entry.showLoop && currentLoop ? (
          <>
            {loopChoices.length > 1 ? (
              <Section
                title="历史闭环"
                extra={<Badge text={`${loopChoices.length} 个闭环`} />}
              >
                <label htmlFor="loop-history" className="mb-2 block text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                  同一会话下的闭环都在这里；切换后概要与产物会整体替换，历史闭环只读回看。
                </label>
                <select
                  id="loop-history"
                  value={currentLoop.loop_id}
                  disabled={historyBusy}
                  onChange={(event) => void handleSelectLoop(event.target.value)}
                  className="min-h-[44px] w-full max-w-md rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-2 text-[15px] text-[color:var(--v-t2)] disabled:opacity-60"
                >
                  {loopChoices.map((item) => (
                    <option key={item.loop_id} value={item.loop_id}>
                      {`闭环 ${item.loop_id.slice(0, 8)} · 第 ${item.current_round}/${item.max_rounds} 轮 · ${loopStatusText(item)}`}
                      {item.loop_id === sessionView?.current_loop_id ? "（当前）" : ""}
                    </option>
                  ))}
                </select>
                {historyBusy ? <p className="mt-1 text-[15px] text-[color:var(--v-t3)]">切换中…</p> : null}
              </Section>
            ) : null}
            <LoopSummary snapshot={currentLoop} round={selectedRound} isCurrent={isCurrentLoop} />
            <RoundSwitcher options={roundOptions} onSelect={setSelectedOrdinal} />
            <StageTimeline round={selectedRound} />
            <ArtifactPanel
              snapshot={currentLoop}
              round={selectedRound}
              loopId={currentLoop.loop_id}
              isCurrent={isCurrentLoop}
            />
            <RoundComparisonBar comparison={comparison} />
            <SandboxPanel loopId={currentLoop.loop_id} readOnly={!isCurrentLoop} />
            {isCurrentLoop ? (
              <div id="loop-decision" className="scroll-mt-24">
                <DecisionBar
                  snapshot={currentLoop}
                  phase={v2Phase ?? sessionView?.phase ?? null}
                  sessionId={sessionId ?? ""}
                  busy={decideBusy}
                  abortBusy={abortBusy}
                  note={decisionNote}
                  onNoteChange={setDecisionNote}
                  onDecide={(decision) => void handleDecide(decision)}
                  onAbort={() => void handleAbort()}
                />
              </div>
            ) : (
              <Section title="本轮决策" extra={<Badge text="历史闭环 · 只读" tone="amber" />}>
                <p className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                  历史闭环只读回看；要继续迭代或交付，先在「历史闭环」里切回当前闭环。
                </p>
              </Section>
            )}
            {isCurrentLoop && shipped ? (
              <div id="delivery-note" className="scroll-mt-24">
              <Section title="产品已落地" extra={<Badge text="交付完成" tone="emerald" />}>
                <p className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                  本轮闭环已交付：上面的产物面板是本轮交付单，含需求、方案、原型与验证结论。导出后是一份可以直接转发的 Markdown 交付单。
                </p>
                {deliverySummary.length ? (
                  <p className="mt-2 text-[15px] leading-relaxed text-[color:var(--v-t2)]">
                    {deliverySummary.join(" · ")}
                  </p>
                ) : null}
                {deliveryChecklistItems.length ? (
                  <ul className="mt-4 grid gap-1.5 sm:grid-cols-2" aria-label="交付验收清单">
                    {deliveryChecklistItems.map((item) => (
                      <li key={item.id} className="flex items-center gap-2 text-[15px] text-[color:var(--v-t2)]">
                        <span aria-hidden="true" className={item.ready ? "text-[color:var(--v-sage)]" : "text-[color:var(--v-t4)]"}>
                          {item.ready ? "●" : "○"}
                        </span>
                        <span>{item.label}</span>
                        <span className="text-[13px] text-[color:var(--v-t4)]">{item.ready ? "已生成" : "未生成"}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                <div className="mt-4 flex flex-wrap gap-2">
                  <button type="button" className={BTN_PRIMARY} onClick={() => setDeliveryPreviewOpen(true)}>
                    预览交付单
                  </button>
                  <button type="button" className={BTN_SECONDARY} onClick={handleExportDelivery}>
                    导出交付单（Markdown）
                  </button>
                  <Link href={sessionId ? `/session/${sessionId}/report` : "/"} className={BTN_SECONDARY}>
                    看交付报告
                  </Link>
                  <Link href={sessionId ? `/session/${sessionId}/audit` : "/"} className={BTN_SECONDARY}>
                    回看审计
                  </Link>
                  <Link href="/?from=ship" className={BTN_SECONDARY}>
                    再启新议题
                  </Link>
                </div>
              </Section>
              </div>
            ) : null}
            {isCurrentLoop && canRetryLoopRound(currentLoop) ? (
              <Section title="本轮失败" extra={<Badge text="可恢复" />}>
                <p className="mb-3 text-[15px] leading-relaxed text-[color:var(--v-danger)]">
                  本轮运行失败，已生成的部分产物会保留。可以直接重试本轮（后端 retry_run 支持 loop 子 Run）。
                </p>
                {failedRunError ? (
                  <p className="mb-3 break-words rounded-lg border border-[rgba(140,58,49,0.40)] bg-[rgba(196,87,74,0.1)] px-2.5 py-2 text-[15px] leading-relaxed text-[#e0a49c]">
                    {`失败原因：${failedRunError}`}
                  </p>
                ) : null}
                <button type="button" className={BTN_SECONDARY} disabled={retryBusy} onClick={() => void handleRetryRound()}>
                  {retryBusy ? "重试中…" : "重试本轮"}
                </button>
              </Section>
            ) : null}
            {isCurrentLoop && finished ? (
              <Section title="开启新闭环" extra={<Badge text="可选" />}>
                {newLoopOpen ? (
                  <StartLoopBar
                    busy={startBusy}
                    error={actionError}
                    onSubmit={(values) => void handleStart(values)}
                  />
                ) : (
                  <>
                    <p className="mb-3 text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                      当前闭环已结束，产物会保留；需要继续打磨时可以开启新的闭环。
                    </p>
                    <button type="button" className={BTN_SECONDARY} onClick={() => setNewLoopOpen(true)}>
                      开启新闭环
                    </button>
                  </>
                )}
              </Section>
            ) : null}
          </>
        ) : null}

        <p className="border-t border-[rgba(255,255,255,0.08)] pt-5 text-[13px] text-[color:var(--v-t4)]">
          闭环工作台 · 五阶段推进 · 每轮产物均标注是否需人工落地
        </p>
      </main>
      <DeliveryNotePreview
        open={deliveryPreviewOpen && deliveryMarkdown !== ""}
        title={sessionView?.problem_statement ?? "交付单"}
        markdown={deliveryMarkdown}
        fileName={deliveryFileName}
        onClose={() => setDeliveryPreviewOpen(false)}
      />
    </div>
  );
}

export default function LoopPage() {
  return <LoopPageContent />;
}
