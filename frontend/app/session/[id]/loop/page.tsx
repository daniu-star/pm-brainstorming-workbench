"use client";



/**
 * 闭环工作室（Loop Studio）页面。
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
import { LayersIcon } from "@/components/icons";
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
  ArtifactPanel,
  LoopSummary,
  RoundComparisonBar,
  RoundSwitcher,
  StageTimeline,
} from "@/components/loop/LoopViews";

// --------------------------------------------------------------------------- //
// 启动表单
// --------------------------------------------------------------------------- //

export interface StartLoopFormValues {
  scope: "mvp" | "optimize";
  maxRounds: number;
  targetScore: number;
  focus: string;
}

function StartLoopBar({
  busy,
  error,
  onSubmit,
}: {
  busy: boolean;
  error: string | null;
  onSubmit: (values: StartLoopFormValues) => void;
}) {
  const [scope, setScope] = useState<"mvp" | "optimize">("mvp");
  const [maxRounds, setMaxRounds] = useState("3");
  const [targetScore, setTargetScore] = useState("85");
  const [focus, setFocus] = useState("");
  const form = validateStartForm({ scope, maxRounds, targetScore, focus });

  return (
    <Section
      title="启动闭环工作室"
      extra={<Badge text="五阶段 × 多轮" tone="brand" />}
    >
      <p className="mb-3 text-[11px] leading-relaxed text-zinc-500">
        闭环会按「创意发散 → 假设验证 → 方案开发 → 测试验证 → 评分复盘」推进，每轮产出可用规格、
        检验结论、原型代码与测试报告；达到目标分后可交付，或继续迭代。
      </p>
      {error ? (
        <p className="mb-3 rounded-xl border border-red-800/40 bg-red-900/20 px-3 py-2 text-[11px] text-red-400">
          {error}
        </p>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-[11px] text-zinc-500">闭环范围</span>
          <select
            className={INPUT_CLASS}
            value={scope}
            onChange={(event) => setScope(event.target.value === "optimize" ? "optimize" : "mvp")}
          >
            <option value="mvp">{SCOPE_LABELS.mvp}</option>
            <option value="optimize">{SCOPE_LABELS.optimize}</option>
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-[11px] text-zinc-500">最大轮次（1-5）</span>
          <input
            className={INPUT_CLASS}
            type="number"
            min={1}
            max={5}
            step={1}
            value={maxRounds}
            onChange={(event) => setMaxRounds(event.target.value)}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-[11px] text-zinc-500">目标分（60-100）</span>
          <input
            className={INPUT_CLASS}
            type="number"
            min={60}
            max={100}
            step={1}
            value={targetScore}
            onChange={(event) => setTargetScore(event.target.value)}
          />
        </label>
        <div className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2">
          <p className="text-[10px] text-zinc-500">生效参数</p>
          <p className="mt-0.5 text-[11px] text-zinc-300">
            {SCOPE_LABELS[form.scope]} · 最多 {form.max_rounds} 轮 · 目标 {form.target_score} 分
          </p>
        </div>
      </div>
      <label className="mt-3 block">
        <span className="mb-1 block text-[11px] text-zinc-500">聚焦说明（可选）</span>
        <textarea
          className={`${INPUT_CLASS} min-h-[72px] resize-y`}
          maxLength={2000}
          value={focus}
          placeholder="这一轮想重点解决什么？例如：只做最小可验证的单人协作流程"
          onChange={(event) => setFocus(event.target.value)}
        />
        <span className="mt-1 block text-right text-[10px] text-zinc-600">{focus.length}/2000</span>
      </label>
      {form.error ? <p className="mt-1 text-[11px] text-red-400">{form.error}</p> : null}
      <button
        type="button"
        className={`mt-3 ${BTN_PRIMARY}`}
        disabled={busy || !form.ok}
        onClick={() =>
          onSubmit({
            scope: form.scope,
            maxRounds: form.max_rounds,
            targetScore: form.target_score,
            focus: form.focus,
          })
        }
      >
        {busy ? (
          <span className="inline-flex items-center gap-2">
            <Spinner /> 正在启动
          </span>
        ) : (
          "启动闭环"
        )}
      </button>
    </Section>
  );
}

// --------------------------------------------------------------------------- //
// 决策条
// --------------------------------------------------------------------------- //

function DecisionBar({
  snapshot,
  phase,
  sessionId,
  busy,
  abortBusy,
  note,
  onNoteChange,
  onDecide,
  onAbort,
}: {
  snapshot: LoopSnapshot;
  /** 会话 v2 阶段：审计进行中时三键必须禁用（backend ACTION_PHASES 只允许 brainstorming/audit_completed） */
  phase: SessionPhase | null;
  sessionId: string;
  busy: LoopDecisionKind | null;
  abortBusy: boolean;
  note: string;
  onNoteChange: (value: string) => void;
  onDecide: (decision: LoopDecisionKind) => void;
  onAbort: () => void;
}) {
  const availability = decisionAvailability(snapshot, phase);
  const iterateReason = availability.iterate.reason;
  // 阶段门控时三键全禁：给一条明确原因 + 「去结束审计」入口
  const phaseBlocked = availability.awaiting && !availability.stop.enabled;
  return (
    <Section
      title="本轮决策"
      sticky={availability.awaiting}
      extra={<Badge text={loopStatusText(snapshot)} tone={loopStatusTone(snapshot.status)} />}
    >
      {phaseBlocked ? (
        <div className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-2 text-[11px] leading-relaxed text-amber-300">
          <span>{availability.stop.reason}</span>
          {phase === "auditing" ? (
            <Link
              href={`/session/${sessionId}/audit`}
              className="ml-2 font-medium text-amber-200 underline underline-offset-2 hover:text-amber-100"
            >
              去结束审计
            </Link>
          ) : null}
        </div>
      ) : null}
      {availability.awaiting ? (
        <>
          <p className="mb-2 text-[11px] leading-relaxed text-zinc-400">
            本轮已停在「等待决策」。继续迭代会新建下一轮；交付/停止会立即生成收尾 Run 并关闭闭环。
          </p>
          <label className="mb-3 block">
            <span className="mb-1 block text-[11px] text-zinc-500">决策备注（可选）</span>
            <textarea
              className={`${INPUT_CLASS} min-h-[60px] resize-y`}
              maxLength={2000}
              value={note}
              placeholder="例如：补齐登录态用例后再交付"
              onChange={(event) => onNoteChange(event.target.value)}
            />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className={BTN_AMBER}
              disabled={busy !== null || !availability.iterate.enabled}
              title={availability.iterate.enabled ? undefined : iterateReason}
              onClick={() => onDecide("iterate")}
            >
              {busy === "iterate" ? "提交中…" : "继续迭代"}
            </button>
            <button
              type="button"
              className={BTN_PRIMARY}
              disabled={busy !== null || !availability.ship.enabled}
              onClick={() => onDecide("ship")}
            >
              {busy === "ship" ? "提交中…" : "交付"}
            </button>
            <button
              type="button"
              className={BTN_DANGER}
              disabled={busy !== null || !availability.stop.enabled}
              onClick={() => onDecide("stop")}
            >
              {busy === "stop" ? "提交中…" : "停止"}
            </button>
          </div>
          {!availability.iterate.enabled && iterateReason ? (
            <p className="mt-2 text-[10px] text-amber-300">{iterateReason}</p>
          ) : null}
        </>
      ) : (
        <>
          <p className="text-[11px] leading-relaxed text-zinc-400">
            {snapshot.status === "running"
              ? `第 ${snapshot.current_round} 轮正在执行；如果长时间没有进展，可以中止本轮后重新开启闭环。`
              : snapshot.status === "shipped"
                ? "闭环已交付：规格、检验、原型、测试与评分卡均已归档。"
                : snapshot.status === "stopped"
                  ? "闭环已停止：本轮产物保留，可重新开启新闭环。"
                  : snapshot.status === "failed"
                    ? "闭环执行失败：请查看阶段时间线里的失败阶段，或重新开启闭环。"
                    : "闭环当前没有待决策动作。"}
          </p>
          {snapshot.status === "running" ? (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                className={BTN_DANGER}
                disabled={busy !== null || abortBusy || !snapshot.latest_run_id}
                title={snapshot.latest_run_id ? undefined : "当前没有可中止的运行"}
                onClick={onAbort}
              >
                {abortBusy ? "中止中…" : "中止本轮"}
              </button>
              <span className="text-[10px] text-zinc-500">
                只中止当前运行，已生成的部分产物会保留。
              </span>
            </div>
          ) : null}
        </>
      )}
    </Section>
  );
}

// --------------------------------------------------------------------------- //
// 页面主体
// --------------------------------------------------------------------------- //

function readErrorLoopId(error: unknown): string | null {
  if (!isApiError(error)) return null;
  const details: unknown = error.details;
  if (!details || typeof details !== "object" || Array.isArray(details)) return null;
  const value = (details as Record<string, unknown>).loop_id;
  return typeof value === "string" && value ? value : null;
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
          setActionError(isApiError(error) ? loopErrorText(error.code, error.message) : "启动闭环失败，请稍后重试");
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
          setActionError("读取该闭环失败，请重试。");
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
          setActionError(isApiError(error) ? loopErrorText(error.code, error.message) : "提交决策失败，请稍后重试");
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
    if (typeof window !== "undefined" && !window.confirm("确定中止本轮？已生成的部分产物会保留。")) return;
    setAbortBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      // cancelRun 返回 false 表示请求失败（store 已写 error）：不能提示成功（FE-DX-01）
      const ok = await cancelRun(runId);
      if (!ok) {
        setActionError("中止请求未成功，请查看错误提示后重试");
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
        setActionError("重试本轮失败，请查看错误提示后重试");
        return;
      }
      setNotice("已重新提交本轮，正在刷新状态…");
      await hydrateLoopById(currentLoop.loop_id);
    } finally {
      setRetryBusy(false);
    }
  }, [currentLoop, retryFailedRun, hydrateLoopById]);

  return (
    <div className="min-h-screen bg-dark-900 bg-mesh">
      <header className="sticky top-0 z-10 flex min-h-[52px] items-center gap-3 border-b border-zinc-800/50 bg-dark-900/80 px-4 backdrop-blur">
        <Link
          href={sessionId ? `/session/${sessionId}` : "/"}
          className="text-xs text-zinc-500 underline-offset-2 hover:text-zinc-300 hover:underline"
        >
          ← 返回工作台
        </Link>
        <LayersIcon size={16} className="text-brand-400" />
        <h1 className="text-sm font-semibold text-zinc-100">循环工作室</h1>
        {currentLoop ? (
          <>
            <Badge text={loopStatusText(currentLoop)} tone={loopStatusTone(currentLoop.status)} />
            <span className="hidden text-[11px] text-zinc-500 sm:inline">
              {formatRound(currentLoop.current_round, currentLoop.max_rounds)} · 目标 {currentLoop.target_score} 分
            </span>
            {currentLoop.scorecard ? (
              <span className="hidden items-center gap-1.5 sm:flex">
                <span className="text-[11px] text-zinc-500">{formatScore(currentLoop.scorecard)}</span>
                <Badge
                  text={scoreVerdictText(currentLoop)}
                  tone={verdictTone(currentLoop.scorecard.verdict)}
                />
              </span>
            ) : null}
          </>
        ) : null}
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={refreshing}
          className="ml-auto inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-zinc-700/60 px-2.5 text-[11px] text-zinc-400 transition-colors hover:text-zinc-200 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {refreshing ? <Spinner /> : null}
          刷新
        </button>
      </header>

      <main className="mx-auto w-full max-w-3xl space-y-3 px-4 py-4">
        {notice ? (
          <div className="rounded-xl border border-emerald-700/40 bg-emerald-900/20 px-3 py-2 text-xs text-emerald-300">
            {notice}
          </div>
        ) : null}
        {actionError ? (
          <div className="rounded-xl border border-red-800/40 bg-red-900/20 px-3 py-2 text-xs text-red-400">
            {actionError}
          </div>
        ) : null}
        {stateWarnings.length > 0 ? (
          <div className="flex items-start gap-2 rounded-xl border border-amber-700/40 bg-amber-900/20 px-3 py-2 text-xs text-amber-300">
            <span className="min-w-0 flex-1">{stateWarnings[stateWarnings.length - 1]}</span>
            <button
              type="button"
              onClick={clearStateWarnings}
              className="shrink-0 text-amber-200/80 hover:text-amber-100"
              aria-label="关闭告警"
            >
              关闭
            </button>
          </div>
        ) : null}

        {entry.showLoading ? (
          <Section title="加载中">
            <div className="flex items-center gap-2 text-[11px] text-zinc-500">
              <Spinner /> 正在读取会话与闭环状态…
            </div>
          </Section>
        ) : null}

        {entry.showGate ? (
          <Section title="暂不可用">
            <p className="text-[11px] leading-relaxed text-zinc-400">{entry.gateText}</p>
            <button
              type="button"
              className={`${BTN_SECONDARY} mt-3`}
              disabled={refreshing}
              onClick={() => void refresh()}
            >
              {refreshing ? "刷新中…" : "刷新状态"}
            </button>
          </Section>
        ) : null}

        {entry.showLoadError ? (
          <Section title="闭环读取失败">
            <p className="mb-3 text-[11px] leading-relaxed text-red-400">{entry.loadErrorText}</p>
            <button type="button" className={BTN_SECONDARY} onClick={() => void refresh()}>
              重试
            </button>
          </Section>
        ) : null}

        {entry.showStartPanel && !currentLoop ? (
          <StartLoopBar busy={startBusy} error={entry.loadErrorText || actionError} onSubmit={(values) => void handleStart(values)} />
        ) : null}

        {entry.showLoop && currentLoop ? (
          <>
            {loopChoices.length > 1 ? (
              <Section
                title="历史闭环"
                extra={<Badge text={`${loopChoices.length} 个闭环`} />}
              >
                <label htmlFor="loop-history" className="mb-2 block text-[11px] leading-relaxed text-zinc-500">
                  同一会话下的闭环都在这里；切换后概要与产物会整体替换，历史闭环只读回看。
                </label>
                <select
                  id="loop-history"
                  value={currentLoop.loop_id}
                  disabled={historyBusy}
                  onChange={(event) => void handleSelectLoop(event.target.value)}
                  className="min-h-[40px] w-full max-w-md rounded-lg border border-zinc-700/60 bg-dark-900/60 px-2 text-[11px] text-zinc-200 disabled:opacity-60"
                >
                  {loopChoices.map((item) => (
                    <option key={item.loop_id} value={item.loop_id}>
                      {`闭环 ${item.loop_id.slice(0, 8)} · 第 ${item.current_round}/${item.max_rounds} 轮 · ${loopStatusText(item)}`}
                      {item.loop_id === sessionView?.current_loop_id ? "（当前）" : ""}
                    </option>
                  ))}
                </select>
                {historyBusy ? <p className="mt-1 text-[10px] text-zinc-500">切换中…</p> : null}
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
            ) : (
              <Section title="本轮决策" extra={<Badge text="历史闭环 · 只读" tone="amber" />}>
                <p className="text-[11px] leading-relaxed text-zinc-500">
                  历史闭环只读回看；需要继续迭代 / 交付，请先在「历史闭环」里切回当前闭环。
                </p>
              </Section>
            )}
            {isCurrentLoop && canRetryLoopRound(currentLoop) ? (
              <Section title="本轮失败" extra={<Badge text="可恢复" />}>
                <p className="mb-3 text-[11px] leading-relaxed text-red-400">
                  本轮运行失败，已生成的部分产物会保留。可以直接重试本轮（后端 retry_run 支持 loop 子 Run）。
                </p>
                {failedRunError ? (
                  <p className="mb-3 break-words rounded-lg border border-red-700/40 bg-red-900/20 px-2.5 py-2 text-[11px] leading-relaxed text-red-300">
                    {`失败原因：${failedRunError}`}
                  </p>
                ) : null}
                <button
                  type="button"
                  className={BTN_SECONDARY}
                  disabled={retryBusy}
                  onClick={() => void handleRetryRound()}
                >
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
                    <p className="mb-3 text-[11px] leading-relaxed text-zinc-400">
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

        <p className="pt-1 text-center text-[10px] text-zinc-600">
          闭环工作室 · 五阶段推进 · 每轮产物均标注是否需人工落地
        </p>
      </main>
    </div>
  );
}

export default function LoopPage() {
  return <LoopPageContent />;
}
