"use client";

/**
 * 启动表单与决策条：从闭环工作台页面抽出的两块交互区（第 53 批，B 维单文件治理）。
 * 判断逻辑仍在 `lib/loopView.ts` 的纯函数里，这里只做渲染与本地表单状态。
 */

import Link from "next/link";
import { useState } from "react";
import {
  LoopDecisionKind,
  LoopSnapshot,
  SessionPhase,
} from "@/lib/contracts.generated";
import {
  SCOPE_LABELS,
  decisionAvailability,
  loopStatusText,
  loopStatusTone,
  validateStartForm,
} from "@/lib/loopView";
import {
  BTN_AMBER,
  BTN_DANGER,
  BTN_PRIMARY,
  Badge,
  INPUT_CLASS,
  Section,
  Spinner,
} from "@/components/loop/LoopUiKit";

export interface StartLoopFormValues {
  scope: "mvp" | "optimize";
  maxRounds: number;
  targetScore: number;
  focus: string;
}

export function StartLoopBar({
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
    <div className="w-full">
    <Section
      title="启动闭环工作台"
      extra={<Badge text="五阶段 × 多轮" />}
    >
      {/* v25 · 五阶段与全站统一为「澄清 → 提问 → 推演 → 审计 → 闭环」
          （旧文案「创意发散 → 假设验证 → 方案开发 → 测试验证 → 评分复盘」是第 4 套说法）。 */}
      <p className="mb-3 text-[15px] leading-relaxed text-[color:var(--v-t3)]">
        闭环会把一个问题按「澄清 → 提问 → 推演 → 审计 → 闭环」走完，每轮产出可用规格、
        检验结论、原型代码与测试报告；达到目标分后可交付，或继续迭代。
      </p>
      {error ? (
        <p className="mb-3 rounded-[4px] border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-[15px] text-[color:var(--v-danger)]">
          {error}
        </p>
      ) : null}
      <div className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">闭环范围</span>
          <div className="relative">
            <select
              className={`${INPUT_CLASS} appearance-none pr-10`}
              value={scope}
              onChange={(event) => setScope(event.target.value === "optimize" ? "optimize" : "mvp")}
            >
              <option value="mvp">{SCOPE_LABELS.mvp}</option>
              <option value="optimize">{SCOPE_LABELS.optimize}</option>
            </select>
            <span aria-hidden className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-[13px] leading-none text-[color:var(--v-t4)]">⌄</span>
          </div>
        </label>
        <label className="block">
          <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">最大轮次（1-5）</span>
          <input
            className={`${INPUT_CLASS} v-field-fill`}
            type="number"
            min={1}
            max={5}
            step={1}
            value={maxRounds}
            onChange={(event) => setMaxRounds(event.target.value)}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">目标分（60-100）</span>
          <input
            className={`${INPUT_CLASS} v-field-fill`}
            type="number"
            min={60}
            max={100}
            step={1}
            value={targetScore}
            onChange={(event) => setTargetScore(event.target.value)}
          />
        </label>
        <div className="block">
          <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">生效参数（只读）</span>
          <p className="flex min-h-11 items-center rounded-[4px] bg-[rgba(240,177,115,0.07)] px-3.5 py-2 text-[13px] leading-[1.6] text-[color:var(--v-t2)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.10)]">
            {SCOPE_LABELS[form.scope]} · 最多 {form.max_rounds} 轮 · 目标 {form.target_score} 分
          </p>
        </div>
      </div>
      <label className="mt-6 block">
        <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">聚焦说明（可选）</span>
        <textarea
          className={`${INPUT_CLASS} v-field-fill min-h-[72px] resize-none`}
          maxLength={2000}
          value={focus}
          placeholder="这一轮想重点解决什么？例如：只做最小可验证的单人协作流程"
          onChange={(event) => setFocus(event.target.value)}
        />
        <span className="mono mt-1 block text-right text-[13px] tabular-nums text-[color:var(--v-t4)]">{focus.length} / 2000</span>
      </label>
      {form.error ? <p className="mt-1 text-[15px] text-[color:var(--v-danger)]">{form.error}</p> : null}
      <button type="button" className={`mt-6 ${BTN_PRIMARY}`} disabled={busy || !form.ok} onClick={() => onSubmit({ scope: form.scope, maxRounds: form.max_rounds, targetScore: form.target_score, focus: form.focus, }) }>
        {busy ? (
          <span className="inline-flex items-center gap-2">
            <Spinner /> 正在启动
          </span>
        ) : (
          "启动闭环"
        )}
      </button>
    </Section>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// 决策条
// --------------------------------------------------------------------------- //

export function DecisionBar({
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
        <div className="mb-3 rounded-lg border border-[rgba(224,135,37,0.3)] bg-[rgba(224,135,37,0.1)] px-2.5 py-2 text-[15px] leading-relaxed text-[color:var(--v-amber)]">
          <span>{availability.stop.reason}</span>
          {phase === "auditing" ? (
            <Link
              href={`/session/${sessionId}/audit`}
              className="ml-2 font-medium text-[color:var(--v-amber-lit)] underline underline-offset-2 hover:text-[color:var(--v-amber-lit)]"
            >
              去结束审计
            </Link>
          ) : null}
        </div>
      ) : null}
      {availability.awaiting ? (
        <>
          <p className="mb-2 text-[15px] leading-relaxed text-[color:var(--v-t3)]">
            本轮已停在「等待决策」。继续迭代会新建下一轮；交付/停止会立即生成收尾 Run 并关闭闭环。
          </p>
          <label className="mb-3 block">
            <span className="mb-1 block text-[15px] text-[color:var(--v-t3)]">决策备注（可选）</span>
            <textarea
              className={`${INPUT_CLASS} min-h-[60px] resize-none`}
              maxLength={2000}
              value={note}
              placeholder="例如：补齐登录态用例后再交付"
              onChange={(event) => onNoteChange(event.target.value)}
            />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={BTN_AMBER} disabled={busy !== null || !availability.iterate.enabled} title={availability.iterate.enabled ? undefined : iterateReason} onClick={() => onDecide("iterate")}>
              {busy === "iterate" ? "提交中…" : "继续迭代"}
            </button>
            <button type="button" className={BTN_PRIMARY} disabled={busy !== null || !availability.ship.enabled} onClick={() => onDecide("ship")}>
              {busy === "ship" ? "提交中…" : "交付"}
            </button>
            <button type="button" className={BTN_DANGER} disabled={busy !== null || !availability.stop.enabled} onClick={() => onDecide("stop")}>
              {busy === "stop" ? "提交中…" : "停止"}
            </button>
          </div>
          {!availability.iterate.enabled && iterateReason ? (
            <p className="mt-2 text-[15px] text-[color:var(--v-amber)]">{iterateReason}</p>
          ) : null}
        </>
      ) : (
        <>
          <p className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">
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
              <button type="button" className={BTN_DANGER} disabled={busy !== null || abortBusy || !snapshot.latest_run_id} title={snapshot.latest_run_id ? undefined : "当前没有可中止的运行"} onClick={onAbort}>
                {abortBusy ? "中止中…" : "中止本轮"}
              </button>
              <span className="text-[15px] text-[color:var(--v-t3)]">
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
