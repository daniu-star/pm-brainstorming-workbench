/**
 * 会话 Store 的闭环（loop）动作簇（自 store/sessionStore.ts 抽出）：快照落库、
 * 按 id 拉取、启动闭环、提交决策。由 Store 注入 「set」/「get」 与命令派发、拉取实现，
 * 与命令簇解耦，避免 sessionStore.ts 主文件继续膨胀。
 */

import type {
  Action,
  CommandReceipt,
  LoopDecisionPayload,
  LoopSnapshot,
  StartLoopPayload,
} from "@/lib/contracts.generated";
import { normalizeDecisionNote, validateStartForm } from "@/lib/loopView";
import { acceptLoopVersion } from "@/lib/stateGuards";
import type { SessionGuard } from "@/lib/stateGuards";
import { MAX_WARNINGS, isRunReceipt } from "./sessionModel";
import type {
  DecideLoopInput,
  SendCommandOptions,
  SessionState,
  StartLoopInput,
} from "./sessionModel";

export interface SessionLoopDeps {
  set: (
    partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)
  ) => void;
  get: () => SessionState;
  capture: () => SessionGuard;
  assertCurrent: (captured: SessionGuard) => boolean;
  dispatchCommand: (
    action: Action,
    payload: object,
    captured: SessionGuard,
    options?: SendCommandOptions
  ) => Promise<CommandReceipt>;
  fetchLoop: (loopId: string, captured: SessionGuard) => Promise<boolean>;
}

type SessionLoopActions = Pick<
  SessionState,
  "hydrateLoop" | "hydrateLoopById" | "startLoop" | "decideLoop"
>;

export function createSessionLoop(deps: SessionLoopDeps): SessionLoopActions {
  const { set, get, capture, assertCurrent, dispatchCommand, fetchLoop } = deps;

  return {
    hydrateLoop: (snapshot: LoopSnapshot) => {
      if (!snapshot || !snapshot.loop_id) return;
      set((state) => {
        const sessionId = state.currentSessionId;
        const belongsToCurrent = !sessionId || !snapshot.session_id || snapshot.session_id === sessionId;
        const previous = state.loops[snapshot.loop_id];
        // loop_version 单调（FE-AUDIT-01）：一轮闭环内有多条 loop.updated、finalizeRun、
        // 决策后刷新并发写回，旧响应后到会把 awaiting_decision 改回 running 并锁死决策键。
        const acceptance = acceptLoopVersion(previous?.loop_version ?? 0, snapshot.loop_version);
        if (!acceptance.accepted) {
          return {
            loopLoading: false,
            stateWarnings: acceptance.warning
              ? [...state.stateWarnings, acceptance.warning].slice(-MAX_WARNINGS)
              : state.stateWarnings,
          };
        }
        return {
          loops: { ...state.loops, [snapshot.loop_id]: snapshot },
          loopId: belongsToCurrent ? snapshot.loop_id : state.loopId,
          loopLoading: false,
          loopErrors: { ...state.loopErrors, [snapshot.loop_id]: null },
        };
      });
    },

    hydrateLoopById: async (loopId: string) => {
      if (!loopId) return false;
      const existing = get().loops[loopId];
      set({ loopLoading: !existing });
      return fetchLoop(loopId, capture());
    },

    startLoop: async (input: StartLoopInput = {}) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      const state = get();
      const form = validateStartForm({
        scope: input.scope,
        maxRounds: input.maxRounds,
        targetScore: input.targetScore,
        focus: input.focus,
      });
      // 契约 §4：expected_product_version 必须是当前产品版本，不能用 0/undefined，
      // 否则后端会按「乐观锁基线 0」直接 VERSION_CONFLICT。
      const productVersion =
        state.productVersion || state.sessionView?.current_product_version || 1;
      const payload: StartLoopPayload = {
        scope: form.scope,
        max_rounds: form.max_rounds,
        target_score: form.target_score,
        focus: form.focus,
        expected_product_version: productVersion,
      };
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand("start_loop", payload, captured);
      if (isRunReceipt(receipt) && receipt.loop_id) {
        // 立刻把 current_loop_id 指到新闭环：否则页面在首轮 Run 结束前会按
        // sessionView.current_loop_id 判定「当前闭环」失败，退化成「历史闭环 · 只读」，
        // 决策/中止入口全部消失（loop-state-sync）。
        set((prev) =>
          prev.sessionView ? { sessionView: { ...prev.sessionView, current_loop_id: receipt.loop_id! } } : {},
        );
        await get().hydrateLoopById(receipt.loop_id);
      }
      return receipt;
    },

    decideLoop: async (input: DecideLoopInput) => {
      const captured = capture();
      if (!captured.sessionId) throw new Error("会话尚未加载");
      const payload: LoopDecisionPayload = {
        loop_id: input.loopId,
        expected_loop_version: Math.max(1, Math.round(input.expectedLoopVersion)),
        decision: input.decision,
        note: normalizeDecisionNote(input.note),
      };
      set({ isStreaming: true, error: null });
      const receipt = await dispatchCommand("loop_decision", payload, captured);
      // ship/stop 的 Run 可能同步结束、iterate 会立刻推进轮次：回执后先刷新一次快照，
      // 之后 Run 收尾时 finalizeRun 还会再刷一次（幂等）。
      await get().hydrateLoopById(input.loopId);
      return receipt;
    },
  };
}