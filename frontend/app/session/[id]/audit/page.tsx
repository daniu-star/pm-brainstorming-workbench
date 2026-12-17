"use client";

import { DimensionRail } from "@/components/audit/DimensionRail";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useSessionStore } from "@/store/sessionStore";
import { isApiError } from "@/lib/api";
import { track } from "@/lib/analytics";
import type { CommandReceipt, StartAuditRecovery } from "@/lib/contracts.generated";
import {
  AUDIT_LOAD_ERROR_TEXT,
  AUDIT_STATUS_CLASSES,
  answeredCount,
  auditErrorText,
  auditProgressLabel,
  auditStatusLabel,
  canControlAudit,
  canEndAudit,
  canRetryContinuation,
  canSubmitAnswer,
  CLOSING_POLL_DELAYS_MS,
  controlStatusHint,
  endReasonLabel,
  isAuditFinished,
  normalizeAudit,
  pickCurrentQuestion,
  resolveAuditEntryState,
  resolveAuditFailureRecoveryState,
  resolveAuditStaleness,
  resolveAuditStepFailureState,
  resolveClosingRecoveryState,
  resolveClosingRetryTarget,
  shouldResyncAuditAfterError,
} from "@/lib/auditView";
import { canStartAuditPhase } from "@/lib/phaseRouter";
import { LeadBar } from "@/components/nav/LeadBar";
import { leadFromSession } from "@/lib/lead";
import { ShieldIcon } from "@/components/icons";
import {
  BTN_AMBER,
  BTN_AMBER_LG,
  BTN_DANGER_LG,
  BTN_GHOST,
  BTN_GHOST_DANGER,
  BTN_SECONDARY,
  Chip,
  Section,
} from "@/components/audit/AuditUiKit";
import {
  AuditEntrySection,
  AuditFailureCard,
  AuditStepFailureCard,
  ClosingRecoveryCard,
  ContinuationNotice,
  CurrentQuestionCard,
  QuestionHistory,
  ReportView,
} from "@/components/audit/AuditViews";

/** 200 的 StartAuditRecovery 与 202 的 RunReceipt / ControlReceipt 判别 */
function isStartAuditRecovery(receipt: CommandReceipt): receipt is StartAuditRecovery {
  return !("run_id" in receipt) && !("control_id" in receipt);
}

/** 评审 P0（G-42）：至少回答 3 题才允许结束审计并生成报告，避免半份报告被当成结论。
 *  但审计可能只出 1–2 题（题目数量由模型按维度生成），此时门槛必须降到「全部题目」，
 *  否则会出现「题答完了、按钮永远灰」的死局。 */
const MIN_ANSWERS_TO_END = 3;

function endGate(totalQuestions: number): number {
  if (!Number.isFinite(totalQuestions) || totalQuestions <= 0) return MIN_ANSWERS_TO_END;
  return Math.min(MIN_ANSWERS_TO_END, totalQuestions);
}

/**
 * 重试请求没有把任务重新排队时的提示（P0-7）：
 * store 已把真实失败原因写进 error（并弹了 toast），这里直接把原因带出来，
 * 不再让用户去「看上方提示」；拿不到原因时只给结论与下一步，不编造原因。
 */
function notRequeuedText(subject: "任务" | "该步骤" = "任务"): string {
  const reason = useSessionStore.getState().error;
  if (reason) return `${subject}没有重新排队：${reason}`;
  return `${subject}没有重新排队：这次重试没有生效，稍后再点一次。`;
}

function AuditPageContent() {
  const params = useParams();
  const searchParams = useSearchParams();
  const sessionIdParam = params?.id as string | undefined;
  const auditParam = searchParams?.get("audit") ?? null;

  const sessionId = useSessionStore((state) => state.currentSessionId);
  const sessionView = useSessionStore((state) => state.sessionView);
  const audits = useSessionStore((state) => state.audits);
  const auditErrors = useSessionStore((state) => state.auditErrors);
  const messagesBySession = useSessionStore((state) => state.messagesBySession);
  const productVersion = useSessionStore((state) => state.productVersion);
  const sessionLoading = useSessionStore((state) => state.sessionLoading);
  const legacyMode = useSessionStore((state) => state.legacyMode);
  const isStreaming = useSessionStore((state) => state.isStreaming);
  const loadSession = useSessionStore((state) => state.loadSession);
  const sendCommand = useSessionStore((state) => state.sendCommand);
  const resumeRunSubscription = useSessionStore((state) => state.resumeRunSubscription);
  const hydrateAuditById = useSessionStore((state) => state.hydrateAuditById);
  const reloadSession = useSessionStore((state) => state.reloadSession);
  const v2Phase = useSessionStore((state) => state.v2Phase);
  const loops = useSessionStore((state) => state.loops);
  const lastFailedRunId = useSessionStore((state) => state.lastFailedRunId);
  const retryFailedRun = useSessionStore((state) => state.retryFailedRun);
  const runs = useSessionStore((state) => state.runs);
  // 失败 Run 的 audit_id 只能从 RunSnapshot 取（store 的 RunState 没有该字段），
  // 用来判定失败是否属于当前审计，避免把别的审计/会话的失败误显示到这里。
  const runSnapshots = useSessionStore((state) => state.runSnapshots);

  const currentLoopId = sessionView?.current_loop_id ?? null;
  const currentLoopStatus = currentLoopId ? (loops[currentLoopId]?.status ?? null) : null;
  // Round157：审计页也挂同一条七步进度条，用户从讨论进审计后仍有「下一步」。
  const lead = leadFromSession({
    sessionId: sessionIdParam ?? "",
    v2Phase,
    currentLoopId,
    loopStatus: currentLoopStatus,
    hasProduct: true,
    pathname: `/session/${sessionIdParam ?? ""}/audit`,
    legacy: legacyMode,
  });
  // Round159：答题页就是审计步的落点（live）——「下一步：继续答题」是页内滚动到当前题，
  // 不再给一个指向本页的链接。
  const handleLeadNext = useCallback(() => {
    const target = document.getElementById("audit-current") ?? document.getElementById("audit-end-controls");
    target?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const [starting, setStarting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  /** 动作失败的 error.code：判定是否需要重新同步时只看它，不匹配中文文案（DX-07） */
  const [actionErrorCode, setActionErrorCode] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  // 「回答已提交」只对提交时的问题有效：审计推进到下一题后自动不再展示。
  const [answeredQuestionId, setAnsweredQuestionId] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  // 「结束审计并生成报告」的二次确认（PRD-08）：误点会导致审计被提前收尾
  const [confirmEnd, setConfirmEnd] = useState(false);
  // 已提交结束/取消请求但没有可订阅的收尾 Run：靠轮询等后端把审计推进到终态
  const [closeRequested, setCloseRequested] = useState(false);
  // closing 退避轮询耗尽（60s 封顶）后置 true：渲染「重试生成报告」恢复入口
  const [closingPollExhausted, setClosingPollExhausted] = useState(false);

  // 1) 进入页面先确保会话已加载（直接访问 /session/{id}/audit 时 store 可能是空的）
  useEffect(() => {
    if (!sessionIdParam) return;
    if (sessionId === sessionIdParam && sessionView) return;
    void loadSession(sessionIdParam);
  }, [sessionIdParam, sessionId, sessionView, loadSession]);

  // 1b) UX-D1：工作台卸载时会 abortStream + unsubscribe（session/[id]/page.tsx），
  // 客户端跳转到审计页不会重新挂载工作台，因此这里必须显式续订运行中的 Run，
  // 否则审计「进行中」页面从此不再自动推进（只能手动刷新）。
  useEffect(() => {
    if (!sessionIdParam) return;
    if (sessionId !== sessionIdParam) return;
    resumeRunSubscription();
  }, [sessionIdParam, sessionId, sessionView?.active_run_id, resumeRunSubscription]);

  // 2) 有审计 id 就拉快照：?audit=<id> 优先，否则用会话上的 current_audit_id
  const auditId = auditParam ?? sessionView?.current_audit_id ?? null;
  const [auditLoading, setAuditLoading] = useState(false);
  // hydrateAuditById 把握取失败写进 auditErrors 并返回 false：这里只负责收尾 loading
  const reloadAudit = useCallback(
    async (targetId: string): Promise<boolean> => {
      setAuditLoading(true);
      try {
        return await hydrateAuditById(targetId);
      } finally {
        setAuditLoading(false);
      }
    },
    [hydrateAuditById]
  );
  useEffect(() => {
    if (!auditId) return;
    void reloadAudit(auditId);
  }, [auditId, reloadAudit]);

  const audit = useMemo(
    () => (auditId ? normalizeAudit(audits[auditId]) : null),
    [auditId, audits]
  );
  const auditError = auditId ? auditErrors[auditId] ?? null : null;
  const activeQuestion = audit ? pickCurrentQuestion(audit) : null;
  const visibleActionNotice =
    actionNotice === "回答已提交" &&
    answeredQuestionId !== null &&
    answeredQuestionId !== (activeQuestion?.id ?? null)
      ? null
      : actionNotice;

  const sessionVersion = sessionView?.session_version ?? null;
  const expectedProductVersion = productVersion || sessionView?.current_product_version || 1;
  const currentMessageViews = sessionId ? messagesBySession[sessionId] ?? [] : [];
  const finished = isAuditFinished(audit);
  // 结束审计门槛：答题数不足时按钮置灰并给出当前进度（G-42）。
  const answeredNow = audit ? answeredCount(audit) : 0;
  const minAnswers = endGate(audit?.questionCount ?? 0);
  const canEndNow = answeredNow >= minAnswers;
  const dimensionCovered = (audit?.dimensionStates ?? []).filter(
    (state) => state.assessment === "supported" || state.assessment === "gap" || state.assessment === "not_applicable"
  ).length;
  // 只有 brainstorming / audit_completed 允许发起（重新）审计（state_machine.py:43）
  const canRestart = finished && Boolean(v2Phase && canStartAuditPhase(v2Phase));
  // 读取失败 ≠ 没有审计：非 404 的失败只渲染错误态 + 重试，禁止渲染成「开始审计」
  const entryState = resolveAuditEntryState({
    auditId,
    hasAudit: Boolean(audit),
    auditError,
    auditLoading,
    sessionLoading,
    legacyMode,
    starting,
    v2Phase,
    sessionLoaded: Boolean(sessionView),
  });

  const handleStartAudit = useCallback(async () => {
    // UX-D3：会话快照未加载时 start_audit 缺少 expected_product_version 依据，直接拦住并给可见提示
    if (!sessionView) {
      setActionError("会话状态尚未加载，点「重新加载会话」再试。");
      setActionErrorCode(null);
      return;
    }
    setStarting(true);
    setActionError(null);
    setActionErrorCode(null);
    setActionNotice(null);
    try {
      const receipt = await sendCommand(
        "start_audit",
        { expected_product_version: expectedProductVersion },
        { expectedSessionVersion: sessionVersion }
      );
      // 200 StartAuditRecovery：说明已有审计实例，直接续用，绝不重复建审计
      if (isStartAuditRecovery(receipt)) {
        setActionNotice("已有进行中的审计，已继续该审计");
        await hydrateAuditById(receipt.audit_id);
      } else {
        setActionNotice("审计已启动");
        // 重新审计 / 首次审计：立即拉新一轮审计快照（不必等轮询）
        if (receipt.audit_id) await hydrateAuditById(receipt.audit_id);
      }
    } catch (error) {
      setActionErrorCode(isApiError(error) ? error.code : null);
      setActionError(
        isApiError(error)
          ? auditErrorText(error.code, error.message)
          : auditErrorText(null, "启动审计失败")
      );
    } finally {
      setStarting(false);
    }
  }, [sendCommand, expectedProductVersion, sessionVersion, hydrateAuditById, sessionView]);

  const handleAnswer = useCallback(
    async (answer: string) => {
      if (!audit) return;
      const question = pickCurrentQuestion(audit);
      if (!question) return;
      setSubmitting(true);
      setActionError(null);
    setActionErrorCode(null);
      try {
        await sendCommand(
          "answer_audit",
          { audit_id: audit.id, question_id: question.id, answer },
          { expectedSessionVersion: sessionVersion }
        );
        setAnsweredQuestionId(question.id);
        setActionNotice("回答已提交");
        track("audit_answer", {
          session_id: sessionIdParam ?? "",
          question_id: question.id,
          ordinal: answeredCount(audit) + 1,
        });
        // 不依赖 SSE：主动回读快照，保证问题卡立即前进（断线/延迟时也能用）。
        await hydrateAuditById(audit.id);
      } catch (error) {
        setActionErrorCode(isApiError(error) ? error.code : null);
        setActionError(
          isApiError(error)
            ? auditErrorText(error.code, error.message)
            : auditErrorText(null, "回答提交失败")
        );
      } finally {
        setSubmitting(false);
      }
    },
    [audit, sendCommand, sessionVersion, hydrateAuditById, sessionIdParam]
  );

  const handleControl = useCallback(
    async (action: "end_audit" | "cancel_audit") => {
      if (!audit) return;
      setActionError(null);
    setActionErrorCode(null);
      setActionNotice(null);
      try {
        const receipt = await sendCommand(
          action,
          { audit_id: audit.id },
          { expectedSessionVersion: sessionVersion }
        );
        const controlStatus = "control_id" in receipt ? receipt.status : null;
        // 只有在没有收尾 Run 可订阅时才需要页面轮询兜底
        if ("control_id" in receipt && !receipt.related_run_id) setCloseRequested(true);
        setActionNotice(
          `${action === "end_audit" ? "结束审计请求" : "取消审计请求"}：${controlStatusHint(
            controlStatus
          )}`
        );
        setConfirmCancel(false);
        await hydrateAuditById(audit.id);
      } catch (error) {
        setActionErrorCode(isApiError(error) ? error.code : null);
        setActionError(
          isApiError(error)
            ? auditErrorText(error.code, error.message)
            : auditErrorText(null, "请求失败")
        );
      }
    },
    [audit, sendCommand, sessionVersion, hydrateAuditById]
  );

  // 刷新失败时也走同一错误态（store 已把失败写进 auditErrors）
  const handleRefresh = useCallback(async () => {
    const targetId = audit?.id ?? auditId;
    if (!targetId) return;
    setActionError(null);
    setActionErrorCode(null);
    const ok = await reloadAudit(targetId);
    // 只有 store 里确实记了读取失败才报错（切会话导致的守卫失效不算失败）
    if (!ok && useSessionStore.getState().auditErrors[targetId]) {
      setActionError(AUDIT_LOAD_ERROR_TEXT);
      setActionErrorCode(null);
    }
  }, [audit, auditId, reloadAudit]);

  // pending_continuation：重试上一问失败的 Run（store 会订阅新 Run 并回执）
  // DX-R3-02：刷新后 store 的 lastFailedRunId 被清空，此时改用 start_audit 拿到
  // StartAuditRecovery.latest_run_id（后端 _maybe_audit_recovery 指向失败的回答 Run）再重试，
  // 避免「重试继续」变成永久失败的死按钮。
  const handleRetryContinuation = useCallback(async () => {
    setActionError(null);
    setActionErrorCode(null);
    if (lastFailedRunId) {
      try {
        const ok = await retryFailedRun(lastFailedRunId);
        if (!ok) {
          // store 已把真实错误写进 error/toast；这里不能提示成功（FE-DX-01），直接把原因带出来，不复述「见上方提示」
          setActionError(notRequeuedText());
          return;
        }
        setActionNotice("已重新排队重试该任务");
      } catch (error) {
        setActionErrorCode(isApiError(error) ? error.code : null);
        setActionError(
          isApiError(error)
            ? auditErrorText(error.code, error.message)
            : auditErrorText(null, "重试失败")
        );
      }
      return;
    }
    if (!sessionView) {
      setActionError("会话状态尚未加载，点「刷新审计状态」再试。");
      return;
    }
    try {
      const receipt = await sendCommand(
        "start_audit",
        { expected_product_version: expectedProductVersion },
        { expectedSessionVersion: sessionVersion }
      );
      if (isStartAuditRecovery(receipt)) {
        const recoverRunId = receipt.latest_run_id ?? receipt.current_run_id ?? null;
        await hydrateAuditById(receipt.audit_id);
        if (recoverRunId) {
          const ok = await retryFailedRun(recoverRunId);
          if (!ok) setActionError(notRequeuedText());
          return;
        }
      } else if (receipt.audit_id) {
        await hydrateAuditById(receipt.audit_id);
      }
      setActionNotice("已重新发起审计，最新进度见下方。");
    } catch (error) {
      setActionErrorCode(isApiError(error) ? error.code : null);
      setActionError(
        isApiError(error)
          ? auditErrorText(error.code, error.message)
          : auditErrorText(null, "重试失败")
      );
    }
  }, [
    lastFailedRunId,
    retryFailedRun,
    sessionView,
    sendCommand,
    expectedProductVersion,
    sessionVersion,
    hydrateAuditById,
  ]);

  const handleEndAudit = useCallback(() => {
    const answered = audit ? answeredCount(audit) : 0;
    const required = endGate(audit?.questionCount ?? 0);
    if (answered < required) {
      setConfirmEnd(false);
      setActionNotice(`至少回答 ${required} 题后才能生成报告（当前 ${answered}/${required}）`);
      return;
    }
    setConfirmEnd(false);
    void handleControl("end_audit");
  }, [audit, handleControl]);

  // failed 审计的「重试生成报告」：优先重试已知失败 Run；刷新后没记录时用 start_audit 回执恢复。
  /** 卡片内的「结束审计并生成报告」：滚到控制条并展开二次确认。 */
  const requestEndFromCard = useCallback(() => {
    setConfirmEnd(true);
    window.setTimeout(() => {
      document.getElementById("audit-end-controls")?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 0);
  }, []);

  const handleRetryFailedAudit = useCallback(async () => {
    setActionError(null);
    setActionErrorCode(null);
    if (lastFailedRunId) {
      const ok = await retryFailedRun(lastFailedRunId);
      if (!ok) setActionError("报告没有重新开始生成，具体原因见上方提示。");
      return;
    }
    await handleRetryContinuation();
  }, [lastFailedRunId, retryFailedRun, handleRetryContinuation]);

  // closing 超时/失败后的「重试生成报告」：有 failed run 就重试该 run，否则重拉快照
  const handleRetryReport = useCallback(() => {
    setActionError(null);
    setActionErrorCode(null);
    if (
      resolveClosingRetryTarget(lastFailedRunId) === "retry_failed_run" &&
      lastFailedRunId
    ) {
      void retryFailedRun(lastFailedRunId).then((ok) => {
        if (!ok) setActionError("报告没有重新开始生成，具体原因见上方提示。");
      });
      return;
    }
    void handleRefresh();
  }, [lastFailedRunId, retryFailedRun, handleRefresh]);

  // 审计收尾（closing）但没有可订阅的收尾 Run 时，按 1s/2s/4s… 退避轮询快照（≤60s）。
  // 依赖 id/status 而非整个 audit 对象，避免每次轮询结果都重置退避序列。
  const auditIdentity = audit?.id ?? null;
  const auditStatus = audit?.status ?? null;
  const auditFinished = isAuditFinished(audit);
  // 阶段/审计对象变化后重新计时，避免上一轮的超时状态污染新状态
  useEffect(() => {
    setClosingPollExhausted(false);
  }, [auditIdentity, auditStatus]);
  useEffect(() => {
    const waitingClose = auditStatus === "closing" || (closeRequested && !auditFinished);
    if (!auditIdentity || !waitingClose || isStreaming) return;
    let cancelled = false;
    let index = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const tick = () => {
      if (cancelled) return;
      if (index >= CLOSING_POLL_DELAYS_MS.length) {
        setClosingPollExhausted(true);
        return;
      }
      const delay = CLOSING_POLL_DELAYS_MS[index];
      index += 1;
      timer = setTimeout(() => {
        if (cancelled) return;
        void hydrateAuditById(auditIdentity).finally(() => {
          if (!cancelled) tick();
        });
      }, delay);
    };
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [auditIdentity, auditStatus, auditFinished, closeRequested, isStreaming, hydrateAuditById]);

  // 开场/回答阶段的失败（审计仍停在 opening/active）：重试失败的 Run。
  // backend/api/v2/runs.py:188-200 + command_service.retry_run 支持任意 failed Run。
  const handleRetryStep = useCallback(async () => {
    setActionError(null);
    setActionErrorCode(null);
    if (!lastFailedRunId) {
      setActionError("没有待重试的失败步骤，点「刷新审计状态」看看当前进度。");
      return;
    }
    try {
      const ok = await retryFailedRun(lastFailedRunId);
      if (!ok) {
        setActionError(notRequeuedText("该步骤"));
        return;
      }
      setActionNotice("已重新排队重试该步骤");
    } catch (error) {
      setActionErrorCode(isApiError(error) ? error.code : null);
      setActionError(
        isApiError(error)
          ? auditErrorText(error.code, error.message)
          : auditErrorText(null, "重试失败")
      );
    }
  }, [lastFailedRunId, retryFailedRun]);

  const closingRecovery = resolveClosingRecoveryState({
    status: auditStatus,
    pollExhausted: closingPollExhausted,
    hasFailedRun: Boolean(lastFailedRunId),
  });

  // 失败审计：失败原因优先取失败 Run 的 error_message，其次取原始 end_reason（DX-R3-01）
  const auditFailure = resolveAuditFailureRecoveryState({
    status: auditStatus,
    endReasonRaw: audit?.endReasonRaw ?? null,
    hasFailedRun: Boolean(lastFailedRunId),
    runErrorText: lastFailedRunId ? runs[lastFailedRunId]?.errorMessage ?? null : null,
  });

  // 开场/回答阶段失败：Run 已 failed，但审计快照仍停在 opening/active（后端只终结 Run）。
  // 失败 Run 归属当前审计才认领（RunSnapshot.audit.id 对比；快照缺失时用 action 兜底）。
  const failedRun = lastFailedRunId ? runs[lastFailedRunId] ?? null : null;
  const failedRunAuditId = lastFailedRunId
    ? runSnapshots[lastFailedRunId]?.audit?.id ?? null
    : null;
  const failedRunBelongsToAudit = Boolean(
    lastFailedRunId &&
      (failedRunAuditId
        ? failedRunAuditId === auditId
        : failedRun &&
          (failedRun.action === "start_audit" || failedRun.action === "answer_audit" || failedRun.action === "end_audit") &&
          auditId === sessionView?.current_audit_id)
  );
  const stepFailure = resolveAuditStepFailureState({
    status: auditStatus,
    failedRunBelongsToAudit,
    endReasonRaw: audit?.endReasonRaw ?? null,
    runErrorText: failedRun?.errorMessage ?? null,
  });

  // 报告过期：修订已确认简报会把产品版本 +1，旧审计仍可读但结论已不是当前版本
  // （docs/superpowers/specs/...-prd-v4.md:464「旧报告显示基于历史版本」）。
  const staleness = resolveAuditStaleness({
    auditProductVersion: audit?.productVersion ?? null,
    currentProductVersion: expectedProductVersion,
  });

  // VERSION_CONFLICT 等需要重新同步：提示 + 重载会话与审计快照
  useEffect(() => {
    if (!shouldResyncAuditAfterError(actionErrorCode)) return;
    if (actionError) setActionNotice(actionError);
    setActionError(null);
    setActionErrorCode(null);
    void reloadSession().then(() => (auditId ? hydrateAuditById(auditId) : undefined));
  }, [actionError, actionErrorCode, reloadSession, hydrateAuditById, auditId]);

  return (
    <div className="relative isolate min-h-dvh text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10 bg-[#080b0f]">
        <div className="paper-grain pointer-events-none absolute inset-0" />
        <div
          className="plate"
          data-plate="audit"
          style={{ backgroundImage: "url('/media/v24/plate-audit.jpg')" }}
        />
        <div
          className="absolute inset-0 opacity-[0.26]"
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.040) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.040) 1px, transparent 1px)",
            backgroundSize: "80px 80px",
          }}
        />
        <div
          className="absolute inset-0 opacity-70"
          style={{
            background:
              "radial-gradient(760px 520px at 84% -8%, rgba(240,177,115,0.10), transparent 66%), radial-gradient(680px 500px at 6% 108%, rgba(127,179,201,0.08), transparent 68%), radial-gradient(130% 95% at 50% 45%, transparent 52%, rgba(0,0,0,0.42) 100%)",
          }}
        />
      </div>
      <header className="sticky top-0 z-20 border-b border-[rgba(255,255,255,0.10)] bg-[rgba(6,9,13,0.86)] backdrop-blur-xl">
        <div className="mx-auto flex min-h-[72px] w-full max-w-[1248px] items-center gap-5 px-6 lg:px-0">
        <Link
          href={sessionIdParam ? `/session/${sessionIdParam}` : "/"}
          className="inline-flex min-h-11 shrink-0 items-center text-[13px] text-[color:var(--v-t3)] underline-offset-2 hover:text-[color:var(--v-t2)] hover:underline"
        >
          ← 返回工作台
        </Link>
        <div className="flex items-center gap-2">
          <ShieldIcon className="h-4 w-4 text-[color:var(--v-teal-lit)]" />
          <h1 className="text-sm font-semibold text-[color:var(--v-t1)]">专家审计</h1>
        </div>
        {v2Phase === "audit_completed" && sessionIdParam ? (
          <Link
            href={`/session/${sessionIdParam}/loop`}
            className="inline-flex min-h-11 shrink-0 items-center rounded-[8px] px-4 text-[15px] text-[color:var(--v-t2)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.20)] hover:bg-[rgba(255,255,255,0.04)]"
          >
            进入闭环工作台 →
          </Link>
        ) : null}
        {finished && sessionIdParam ? (
          <Link
            href={`/session/${sessionIdParam}/report`}
            className="v-btn v-btn-line min-h-11 shrink-0 px-4 text-[15px]"
          >
            在报告页打开 →
          </Link>
        ) : null}
        {audit ? (
          <div className="ml-auto flex shrink-0 items-center gap-2">
            <Chip text={audit.statusLabel} className={AUDIT_STATUS_CLASSES[audit.status]} />
            <span className="text-[13px] tabular-nums text-[color:var(--v-t4)]" title={`审计版本 v${audit.productVersion}`}>
              {`v${audit.productVersion}`}
            </span>
            <button type="button"
              onClick={() => {
                void handleRefresh();
              }}
              aria-label="刷新审计状态"
              title="刷新审计状态"
              className="v-btn v-btn-sm v-btn-line h-11 w-11 px-0 leading-none text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
            >
              ↻
            </button>
          </div>
        ) : null}
        </div>
      </header>

      <details className="mx-auto w-full max-w-[1248px] px-6 pt-4 lg:hidden">
        <summary className="cursor-pointer list-none text-[13px] text-[color:var(--v-t3)]">
          六维状态 · 窄屏展开
        </summary>
        <div className="pt-2">
          <DimensionRail audit={audit} />
        </div>
      </details>

      <div className="mx-auto w-full max-w-[1248px] px-6 pt-4 lg:px-0">
        {lead ? <LeadBar lead={lead} onNext={handleLeadNext} /> : null}
      </div>

      <main className="mx-auto flex w-full max-w-[1248px] items-start gap-10 px-6 py-[32px] lg:px-0">
        <div className="flex min-h-[calc(100vh-136px)] w-full min-w-0 flex-1 flex-col gap-6">
        {visibleActionNotice ? (
          <div className="rounded-[4px] border border-[rgba(84,122,95,0.40)] bg-[rgba(52,80,63,0.20)] px-3 py-2 text-xs text-[color:var(--v-sage)]">
            {visibleActionNotice}
          </div>
        ) : null}
        {actionError ? (
          <div className="rounded-[4px] border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[color:var(--v-danger)]">
            {actionError}
          </div>
        ) : null}
        {audit && staleness.stale ? (
          <div className="space-y-1.5 rounded-[4px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-xs text-[color:var(--v-amber)]">
            <p className="leading-relaxed">{staleness.text}</p>
            <div className="flex flex-wrap items-center gap-2">
              {canRestart ? (
                <button type="button" onClick={() => void handleStartAudit()} disabled={starting || isStreaming} className={BTN_AMBER}>
                  {starting ? "重新审计中…" : "重新审计"}
                </button>
              ) : null}
              <Link
                href={`/session/${sessionIdParam ?? ""}`}
                className="v-btn v-btn-sm v-btn-line text-[color:var(--v-t2)]"
              >
                返回工作台
              </Link>
            </div>
          </div>
        ) : null}

        {!audit ? (
          <AuditEntrySection
            entryState={entryState}
            auditId={auditId}
            sessionId={sessionIdParam}
            hasSessionView={Boolean(sessionView)}
            sessionLoading={sessionLoading}
            expectedProductVersion={expectedProductVersion}
            auditLoading={auditLoading}
            starting={starting}
            onReloadAudit={(id) => {
              void reloadAudit(id);
            }}
            onReload={() => {
              if (auditId) void reloadAudit(auditId);
              else void reloadSession();
            }}
            onStart={() => {
              void handleStartAudit();
            }}
            onReloadSession={() => {
              if (sessionIdParam) void loadSession(sessionIdParam);
            }}
          />
        ) : (
          <>
            {finished ? (
              <>
                <AuditFailureCard
                  auditFailure={auditFailure}
                  sessionId={sessionIdParam}
                  onRetry={handleRetryFailedAudit}
                  disabled={isStreaming}
                />
                <details open className="solid relative w-full px-8 py-8">
                  <summary className="flex cursor-pointer list-none items-baseline justify-between gap-4 [&::-webkit-details-marker]:hidden">
                    <span className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">
                      AUDIT COMPLETE
                    </span>
                    <span className="text-[13px] text-[var(--v-t4)]">收起完整报告</span>
                  </summary>
                  <h2 className="serif mt-4 text-[24px] leading-[1.3] text-[var(--v-t1)]">
                    六维结果已生成。
                  </h2>
                  <p className="mt-3 max-w-[560px] text-[15px] leading-[1.7] text-[var(--v-t3)]">
                    判据、缺口与出处都在下面，可以导出，也可以生成 30 天有效的公开链接。
                  </p>
                  <div className="mt-8 border-t border-[rgba(255,255,255,0.10)] pt-8">
                    <ReportView
                      audit={audit}
                      onRestart={canRestart ? handleStartAudit : undefined}
                      restarting={starting}
                    />
                  </div>
                </details>
              </>
            ) : null}

            {!finished ? (
              <>
                <AuditStepFailureCard
                  stepFailure={stepFailure}
                  sessionId={sessionIdParam}
                  onRetry={handleRetryStep}
                  disabled={isStreaming || !lastFailedRunId}
                />
                <ClosingRecoveryCard
                  visible={audit.status === "closing"}
                  closingRecovery={closingRecovery}
                  failureText={
                    failedRun?.errorMessage && failedRunBelongsToAudit
                      ? failedRun.errorMessage
                      : null
                  }
                  sessionId={sessionIdParam}
                  onRetry={handleRetryReport}
                  disabled={isStreaming}
                />
                {canSubmitAnswer(audit) ? (
                  <div id="audit-current" className="scroll-mt-24">
                  <CurrentQuestionCard
                    audit={audit}
                    submitting={submitting || isStreaming}
                    onSubmit={handleAnswer}
                    onRetry={handleRetryContinuation}
                    onEnd={handleEndAudit}
                    canEndNow={canEndNow}
                    minAnswers={minAnswers}
                    onRequestEnd={requestEndFromCard}
                  />
                  </div>
                ) : canRetryContinuation(audit, false) ? (
                  <ContinuationNotice
                    busy={submitting || isStreaming}
                    onRetry={handleRetryContinuation}
                    onEnd={handleEndAudit}
                  />
                ) : stepFailure.show ? null : (
                  <Section title="当前问题">
                    <div className="text-sm text-[color:var(--v-t3)]">{`审计${auditStatusLabel(
                      audit.status
                    )}，暂无待回答的问题`}</div>
                  </Section>
                )}
              </>
            ) : null}

            <div className="w-full">
              <Section title={`问题记录（${audit.questions.length}）`} collapsible>
                <QuestionHistory audit={audit} messages={currentMessageViews} />
              </Section>
            </div>

            {canControlAudit(audit) ? (
              <div
                id="audit-end-controls"
                className="mt-2 w-full scroll-mt-8 border-t border-[color:var(--v-line-soft)] pt-5"
              >
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <span className="mono text-[13px] tracking-[0.14em] text-[color:var(--v-amber)]">
                  结束与取消
                </span>
                <span className="text-[13px] text-[color:var(--v-t4)]">
                  {canEndAudit(audit)
                    ? canEndNow
                      ? "可以生成报告"
                      : `待答满 ${minAnswers} 题（当前 ${answeredNow}/${minAnswers}）`
                    : "审计准备中，暂时只能取消"}
                </span>
              </div>
                <div className="flex flex-wrap items-center gap-2">
                  {canEndAudit(audit) ? (
                    canEndNow ? (
                      confirmEnd ? (
                        <>
                          <button type="button"
                            onClick={handleEndAudit}
                            disabled={submitting || isStreaming}
                            className={BTN_AMBER_LG}
                          >
                            确认结束并生成报告
                          </button>
                          <button type="button"
                            onClick={() => setConfirmEnd(false)}
                            className={BTN_GHOST}
                          >
                            继续回答
                          </button>
                        </>
                      ) : (
                        <button type="button"
                          onClick={() => setConfirmEnd(true)}
                          disabled={submitting || isStreaming}
                          className={BTN_SECONDARY}
                        >
                          结束审计并生成报告
                        </button>
                      )
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <button type="button" disabled className={`${BTN_SECONDARY} cursor-not-allowed opacity-60`}>
                          结束审计并生成报告
                        </button>
                        <span className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                          {`至少回答 ${minAnswers} 题后才能生成报告（当前 ${answeredNow}/${minAnswers}）`}
                        </span>
                      </div>
                    )
                  ) : (
                    <span className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">
                      审计还在准备中，可取消但暂不能结束并生成报告。
                    </span>
                  )}
                  {confirmCancel ? (
                    <>
                      <button type="button"
                        onClick={() => {
                          void handleControl("cancel_audit");
                        }}
                        disabled={submitting || isStreaming}
                        className={BTN_DANGER_LG}
                      >
                        确认取消（不会生成结论）
                      </button>
                      <button type="button"
                        onClick={() => setConfirmCancel(false)}
                        className={BTN_GHOST}
                      >
                        放弃
                      </button>
                    </>
                  ) : (
                    <button type="button"
                      onClick={() => setConfirmCancel(true)}
                      disabled={submitting || isStreaming}
                      className={BTN_GHOST_DANGER}
                    >
                      取消审计
                    </button>
                  )}
                </div>
                <div className="mt-2 text-[13px] leading-relaxed text-[color:var(--v-t4)]">
                  结束或取消会先排进队列，正在生成的那一步会先停下。
                </div>
              </div>
            ) : null}

            {canControlAudit(audit) ? (
              <p className="text-[13px] leading-relaxed text-[color:var(--v-dim)]">
                {`审计 ${audit.id.slice(0, 8)} · 产品版本 v${audit.productVersion} · 审计版本 ${audit.auditVersion} · 已答 ${answeredNow}/${audit.questions.length} 题`}
              </p>
            ) : null}

            <div className="lg:hidden">
            <Section title="审计信息" collapsible>
              <div className="space-y-1 text-[13px] text-[color:var(--v-t3)]">
                <div>{`审计 ID：${audit.id}`}</div>
                <div>{`产品版本：v${audit.productVersion} · 审计版本：${audit.auditVersion}`}</div>
                {audit.endReasonRaw ? (
                  <div>{`结束原因：${endReasonLabel(audit.endReasonRaw)}`}</div>
                ) : null}
                {audit.closeRequested ? <div>已请求收尾</div> : null}
              </div>
            </Section>
            </div>
          </>
        )}
        </div>

        <aside className="sticky top-[84px] hidden max-h-[calc(100vh-104px)] w-[300px] shrink-0 overflow-y-auto rounded-[12px] bg-[rgba(6,9,13,0.86)] px-6 py-6 lg:block">
          <DimensionRail audit={audit} />
          {audit ? (
            <>
              <div className="mt-4">
                <Section title="审计信息" collapsible>
                  <div className="space-y-1 text-[13px] text-[color:var(--v-t3)]">
                    <div>{`审计 ID：${audit.id}`}</div>
                    <div>{`产品版本：v${audit.productVersion} · 审计版本：${audit.auditVersion}`}</div>
                    {audit.endReasonRaw ? (
                      <div>{`结束原因：${endReasonLabel(audit.endReasonRaw)}`}</div>
                    ) : null}
                    {audit.closeRequested ? <div>已请求收尾</div> : null}
                  </div>
                </Section>
              </div>
            </>
          ) : null}
        </aside>
      </main>
    </div>
  );
}

export default function AuditPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-dvh items-center justify-center">
          <div className="h-10 w-10 animate-spin rounded-full border-2 border-[rgba(78,143,168,0.30)] border-t-brand-500" />
        </div>
      }
    >
      <AuditPageContent />
    </Suspense>
  );
}
