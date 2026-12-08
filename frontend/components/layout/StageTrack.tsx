"use client";

/**
 * The one stage instrument. Five fixed stages, one meaning:
 * 澄清 -> 提问 -> 推演 -> 审计 -> 闭环
 *
 * Replaces the three stacked "hint bars" the workbench used to stack under the
 * header. It is presentational only: callers map their own state machine onto
 * `current`; nothing here reads the store.
 */
const LABELS = ["澄清", "提问", "推演", "审计", "闭环"] as const;

export type StageIndex = 0 | 1 | 2 | 3 | 4;

/** Map backend phases (v2 + legacy) onto the five stages. */
export function stageFromPhase(v2Phase?: string | null, legacyPhase?: string | null): StageIndex {
  const phase = v2Phase ?? legacyPhase ?? "";
  switch (phase) {
    case "clarifying":
    case "coach":
      return 0;
    case "interview":
    case "interviewing":
      return 1;
    case "brainstorming":
    case "brainstorm":
      return 2;
    case "auditing":
      return 3;
    // 审计完成仍停在「审计」这一段：报告出来了不等于已经进入闭环
    case "audit_completed":
      return 3;
    case "brainstorm":
      return 2;
    default:
      return 0;
  }
}

export function StageTrack({ current, className = "" }: { current: StageIndex; className?: string }) {
  return (
    <div className={`stage-track min-w-[320px] max-w-[520px] flex-1 ${className}`} role="list" aria-label="当前推进阶段">
      {LABELS.map((label, index) => {
        const state = index < current ? "done" : index === current ? "now" : "todo";
        return (
          <div key={label} className="seg" data-state={state} role="listitem" aria-current={state === "now" ? "step" : undefined}>
            {label}
          </div>
        );
      })}
    </div>
  );
}
