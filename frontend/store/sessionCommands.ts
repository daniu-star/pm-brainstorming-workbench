/**
 * 会话 Store 的命令动作簇（自 store/sessionStore.ts 抽出）：回执处理、命令派发、
 * 聊天/引导/审计/证据等动作。由 Store 注入 「set」/「get」 与消息簇、加载簇、
 * Run 流的内部函数；本模块不持有任何 React 状态。
 */

import {
  cancelRun as apiCancelRun,
  errorMessage,
  getAudit,
  newRequestId,
  retryFailed as apiRetryFailed,
  sendCommand as apiSendCommand,
} from "@/lib/api";
import type { Action, AuditSnapshot, CommandReceipt } from "@/lib/contracts.generated";
import { messageActionForPhase } from "@/lib/phaseRouter";
import { toast } from "@/components/Toast";
import {
  LOCAL_MESSAGE_PREFIX,
  isControlReceipt,
  isRunReceipt,
  isStartAuditRecovery,
  mapTargetRole,
} from "./sessionModel";
import type {
  AddEvidenceInput,
  FailedSend,
  RunState,
  SendCommandOptions,
  SessionState,
} from "./sessionModel";
import type { Role } from "@/lib/types";
import type { SessionGuard } from "@/lib/stateGuards";

export interface SessionCommandDeps {
  set: (
    partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)
  ) => void;
  get: () => SessionState;
  capture: () => SessionGuard;
  assertCurrent: (captured: SessionGuard) => boolean;
  pushWarning: (warning: string | null | undefined) => void;
  setError: (message: string | null) => void;
  hydrateAudit: (auditId: string, captured: SessionGuard) => Promise<boolean>;
  updateRunState: (runId: string, patch: Partial<RunState>) => void;
  bindOptimisticRun: (localId: string, runId: string) => void;
  rollbackOptimisticMessage: (sessionId: string, localId: string) => void;
  appendOptimisticUserMessage: (
    sessionId: string,
    content: string,
    targetRole?: Role | "all",
    requestId?: string
  ) => { localId: string; requestId: string };
  startLegacyStream: (
    endpoint: string,
    body: Record<string, unknown>,
    optimisticMessage?: string
  ) => void;
  getLastSent: () => FailedSend | null;
  setLastSent: (value: FailedSend | null) => void;
}

type SessionCommandActions = Pick<
  SessionState,
  | "sendMessage"
  | "sendToCoach"
  | "skipCoach"
  | "startInterview"
  | "answerInterview"
  | "sendCommand"
  | "cancelRun"
  | "retryFailedRun"
  | "addEvidence"
>;

export interface SessionCommands extends SessionCommandActions {
  applyReceipt: (receipt: CommandReceipt) => void;
  dispatchCommand: (
    action: Action,
    payload: object,
    captured: SessionGuard,
    options?: SendCommandOptions
  ) => Promise<CommandReceipt>;
}

export function createSessionCommands(deps: SessionCommandDeps): SessionCommands {
  const { set, get, capture, assertCurrent, pushWarning, setError } = deps;
  const { hydrateAudit, updateRunState, bindOptimisticRun, rollbackOptimisticMessage } = deps;
  const { appendOptimisticUserMessage, startLegacyStream, getLastSent, setLastSent } = deps;

  function applyReceipt(receipt: CommandReceipt): void {
    if (isStartAuditRecovery(receipt)) {
      const runId = receipt.current_run_id ?? receipt.latest_run_id;
      set((current) => ({
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
              current_audit_id: receipt.audit_id,
            }
          : current.sessionView,
        isStreaming: Boolean(runId),
      }));
      if (runId) get().subscribeRun(runId);
      else void hydrateAudit(receipt.audit_id, capture());
      pushWarning("已有进行中的审计，已继续该审计");
      return;
    }
    if (isControlReceipt(receipt)) {
      set((current) => ({
        // 控制回执没有可等待的 Run 时清零 streaming，否则输入框会一直处于禁用态
        isStreaming: Boolean(receipt.related_run_id),
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
            }
          : current.sessionView,
      }));
      // 结束/取消审计后后端会派生一个收尾 Run（生成报告）：订阅它，
      // 完成后 finalizeRun 会重新拉会话与审计快照（无 related_run_id 时页面轮询兜底）
      if (receipt.related_run_id) get().subscribeRun(receipt.related_run_id);
      pushWarning("结束/取消审计请求已提交");
      return;
    }
    if (isRunReceipt(receipt)) {
      const runState: RunState = {
        runId: receipt.run_id,
        sessionId: receipt.session_id,
        status: receipt.status,
        action: receipt.action,
        lastEventSeq: get().lastEventSeq[receipt.run_id] ?? 0,
        errorCode: null,
        errorMessage: null,
      };
      set((current) => ({
        runs: { ...current.runs, [receipt.run_id]: runState },
        activeRunId: receipt.run_id,
        isStreaming: true,
        error: null,
        lastFailedRunId: null,
        // 回执到位 = 这条命令已被后端接受，旧的「发送失败」重试条必须失效，
        // 否则用户再点一次重试会重复发送（FE-01）
        lastFailedSend: null,
        sessionView: current.sessionView
          ? {
              ...current.sessionView,
              session_version: Math.max(
                current.sessionView.session_version,
                receipt.session_version
              ),
              current_audit_id: receipt.audit_id ?? current.sessionView.current_audit_id,
              active_run_id: receipt.run_id,
            }
          : current.sessionView,
      }));
      get().subscribeRun(receipt.run_id);
      return;
    }
    // 未知回执形态：兜底刷新会话
    void get().reloadSession();
  }

  async function dispatchCommand(
    action: Action,
    payload: object,
    captured: SessionGuard,
    options: SendCommandOptions = {}
  ): Promise<CommandReceipt> {
    const sessionId = captured.sessionId;
    if (!sessionId) throw new Error("会话尚未加载");
    const expected =
      options.expectedSessionVersion ?? get().sessionView?.session_version ?? null;
    try {
      const receipt = await apiSendCommand(sessionId, action, payload as never, {
        expectedSessionVersion: expected,
        requestId: options.requestId,
      });
      if (!assertCurrent(captured)) return receipt;
      applyReceipt(receipt);
      // 回执到了：把乐观消息绑定到本次 Run；收尾时只有「已绑定但未确认」才算发送失败
      if (options.localId && isRunReceipt(receipt)) {
        bindOptimisticRun(options.localId, receipt.run_id);
      }
      return receipt;
    } catch (error) {
      if (assertCurrent(captured)) {
        // 发送失败必须立刻精确回滚这条草稿，否则重试成功后会残留一条同内容占位，
        // 被 Run 收尾的按内容对账误判成「消息发送未确认」（FE-01）。
        if (options.localId) rollbackOptimisticMessage(sessionId, options.localId);
        setError(errorMessage(error));
        set({ isStreaming: false });
        // 只有聊天发送失败才挂出「重试」条：普通命令失败不能复用上一条聊天内容重发
        const last = getLastSent();
        if (options.localId && last) set({ lastFailedSend: last });
      }
      throw error;
    }
  }

  return {
    applyReceipt,
    dispatchCommand,

    sendMessage: (content: string, targetRole: Role | "all", options?: { requestId?: string }) => {
      const state = get();
      if (!state.sessionId) return;
      // 重试复用首次的 request_id：响应丢失后重试不会让后端重复执行命令（FE-03）
      const retryRequestId =
        state.lastFailedSend &&
        state.lastFailedSend.content === content &&
        state.lastFailedSend.targetRole === targetRole
          ? state.lastFailedSend.requestId
          : undefined;
      const requestId = options?.requestId ?? retryRequestId ?? newRequestId();
      setLastSent({ content, targetRole, requestId });

      if (state.legacyMode) {
        startLegacyStream(
          "/api/brainstorm/message",
          { session_id: state.sessionId, content, target_role: targetRole },
          content
        );
        return;
      }

      const sessionId = state.currentSessionId;
      if (!sessionId) return;
      const optimistic = appendOptimisticUserMessage(sessionId, content, targetRole, requestId);
      set({
        isStreaming: true,
        error: null,
        streamingContent: "",
        streamingRole: null,
        streamingMessageId: null,
      });
      const captured = capture();
      // 审计结束后旧 phase 仍是 interview，必须按 v2 阶段原值路由：
      // 只有 auditing 才发 answer_audit，其余（含 audit_completed）发 brainstorm
      const action: Action = state.v2Phase
        ? messageActionForPhase(state.v2Phase)
        : state.phase === "coach" || state.phase === "define"
          ? "clarify"
          : "brainstorm";
      const payload: Record<string, unknown> =
        action === "clarify"
          ? { content }
          : { content, target: mapTargetRole(targetRole) };
      void dispatchCommand(action, payload, captured, {
        requestId: optimistic.requestId,
        localId: optimistic.localId,
      }).catch(() => undefined);
    },

    sendToCoach: (content: string) => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        startLegacyStream(
          "/api/brainstorm/coach",
          { session_id: state.sessionId, content },
          content
        );
        return;
      }
      const sessionId = state.currentSessionId;
      if (!sessionId) return;
      // 兼容旧链接（?problem=）：会话创建时后端已写入同内容的 clarify 消息并启动首个 Run
      // （backend/api/v2/common.py:397-429），这里再发一次会撞 SESSION_BUSY。
      const duplicated = (state.messagesBySession[sessionId] ?? []).some(
        (view) =>
          view.sender_kind === "human" &&
          view.stage === "clarify" &&
          !view.id.startsWith(LOCAL_MESSAGE_PREFIX) &&
          view.content === content
      );
      if (duplicated) return;
      const optimistic = appendOptimisticUserMessage(sessionId, content);
      set({ isStreaming: true, error: null, streamingContent: "", streamingRole: null });
      void dispatchCommand("clarify", { content }, capture(), {
        requestId: optimistic.requestId,
        localId: optimistic.localId,
      }).catch(() => undefined);
    },

    skipCoach: () => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        get().sendMessage("（跳过引导，直接开始脑暴）", "all");
        return;
      }
      set({ isStreaming: true, error: null });
      void dispatchCommand("skip_clarification", {}, capture()).catch(() => undefined);
    },

    startInterview: () => {
      const state = get();
      if (!state.sessionId) return;
      if (state.legacyMode) {
        startLegacyStream("/api/interview/start", { session_id: state.sessionId });
        return;
      }
      const productVersion =
        state.productVersion || state.sessionView?.current_product_version || 1;
      set({ isStreaming: true, error: null });
      // 后端 StartAuditPayload 是 StrictModel(extra=forbid)：字段名必须是
      // expected_product_version（早期写 product_version 会被 422 拒绝）
      void dispatchCommand(
        "start_audit",
        { expected_product_version: productVersion },
        capture()
      ).catch(() => undefined);
    },

    answerInterview: async (answer: string): Promise<boolean> => {
      const state = get();
      if (!state.sessionId) return false;
      if (state.legacyMode) {
        startLegacyStream(
          "/api/interview/respond",
          { session_id: state.sessionId, answer },
          answer
        );
        return true;
      }
      const captured = capture();
      const sessionId = captured.sessionId;
      if (!sessionId) return false;
      const auditId = get().sessionView?.current_audit_id ?? null;
      let audit: AuditSnapshot | null = auditId ? get().audits[auditId] ?? null : null;
      try {
        if (!audit && auditId) audit = await getAudit(auditId);
      } catch (error) {
        if (assertCurrent(captured)) setError(errorMessage(error));
        return false;
      }
      if (!assertCurrent(captured)) return false;
      const activeQuestionId = audit?.active_question_id ?? null;
      if (!audit || !activeQuestionId) {
        setError("当前没有待回答的审计问题");
        return false;
      }
      set({ isStreaming: true, error: null });
      const optimistic = appendOptimisticUserMessage(sessionId, answer);
      try {
        await dispatchCommand(
          "answer_audit",
          { audit_id: audit.id, question_id: activeQuestionId, answer },
          captured,
          { requestId: optimistic.requestId, localId: optimistic.localId }
        );
        return true;
      } catch (error) {
        if (assertCurrent(captured)) setError(errorMessage(error));
        return false;
      }
    },

    sendCommand: async (action, payload, options = {}) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand(action, payload ?? {}, captured, options);
      return receipt;
    },

    cancelRun: async (runId?: string) => {
      const state = get();
      const targetId = runId ?? state.activeRunId ?? state.sessionView?.active_run_id ?? null;
      if (!targetId) return false;
      try {
        const run = await apiCancelRun(targetId);
        if (get().currentSessionId !== run.session_id) return false;
        updateRunState(run.id, {
          status: run.status,
          action: run.action,
          errorCode: run.error_code,
          errorMessage: run.error_message,
        });
        return true;
      } catch (error) {
        // 调用方（loop/audit 页）必须能区分「已提交」与「失败」：
        // 只 toast 不返回结果会让页面把 409/500 当成功提示（FE-DX-01）。
        setError(errorMessage(error));
        toast.error(errorMessage(error));
        return false;
      }
    },

    retryFailedRun: async (runId?: string) => {
      const state = get();
      const targetId = runId ?? state.lastFailedRunId ?? state.activeRunId ?? null;
      if (!targetId) return false;
      try {
        const receipt = await apiRetryFailed(targetId, {
          expectedSessionVersion: state.sessionView?.session_version ?? null,
        });
        if (get().currentSessionId !== receipt.session_id) return false;
        applyReceipt(receipt);
        return true;
      } catch (error) {
        setError(errorMessage(error));
        toast.error(errorMessage(error));
        return false;
      }
    },

    addEvidence: async (input: AddEvidenceInput) => {
      const captured = capture();
      if (!captured.sessionId) return false;
      const excerpt = input.excerpt.trim();
      if (excerpt.length === 0) {
        setError("证据内容不能为空");
        return false;
      }
      try {
        await dispatchCommand(
          "add_evidence",
          {
            kind: input.kind ?? "user_statement",
            title: input.title?.trim() || undefined,
            excerpt,
            source_uri: input.source_uri?.trim() || null,
            source_date: input.source_date?.trim() || null,
          },
          captured
        );
        return true;
      } catch (error) {
        // dispatchCommand 已写入 error；这里补一条 toast，让用户知道这次录入没保存
        toast.error(errorMessage(error));
        return false;
      }
    },
  };
}