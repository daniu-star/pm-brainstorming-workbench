"use client";

/**
 * 审计页右栏：六维状态轨（CMP-09）。
 *
 * 只读展示，不改变任何审计逻辑：维度 key 来自 contracts 的 AUDIT_DIMENSIONS，
 * 评估状态来自后端 dimension_states；缺失维度显示「未讨论」，不编造结论。
 * 页面左侧仍是原问答/报告区，本组件不参与命令。
 */
import { AUDIT_DIMENSIONS } from "@/lib/contracts.generated";
import type { NormalizedAudit, NormalizedDimensionState } from "@/lib/auditViewNormalize";
import { assessmentClass, assessmentLabel, dimensionLabel } from "@/lib/auditViewLabels";
import { auditProgressLabel, answeredCount } from "@/lib/auditViewProgress";

function stateOf(
  states: NormalizedDimensionState[] | null | undefined,
  key: string
): NormalizedDimensionState | null {
  if (!states) return null;
  return states.find((item) => item.key === key) ?? null;
}

export function DimensionRail({
  audit,
  className = "",
}: {
  audit: NormalizedAudit | null;
  className?: string;
}) {
  const states = audit?.dimensionStates ?? null;
  const answered = answeredCount(audit);
  const covered = (states ?? []).filter(
    (state) =>
      state.assessment === "supported" ||
      state.assessment === "gap" ||
      state.assessment === "not_applicable"
  ).length;
  // 刻度轨：六段对应六维，状态只取自后端快照；缺失维度按「未讨论」显示，不编造。
  const railStates = AUDIT_DIMENSIONS.map(
    (key) => stateOf(states, key)?.assessment ?? "not_discussed"
  );
  const railCount = (names: readonly string[]) =>
    railStates.filter((state) => names.includes(state)).length;
  const railLabel = `六维覆盖刻度：支持 ${railCount(["supported"])}、缺口 ${railCount([
    "gap",
  ])}、待答 ${railCount(["awaiting_answer", "needs_clarification"])}、未讨论 ${railCount([
    "not_discussed",
  ])}、无关 ${railCount(["not_applicable"])}`;

  return (
    <section
      className={`min-w-0 ${className}`}
      aria-label="六维状态"
    >
      <div className="flex items-baseline justify-between">
        <h2 className="text-[13px] font-semibold tracking-[0.02em] text-[color:var(--v-t2)]">六维状态</h2>
        <span className="text-[13px] tabular-nums text-[color:var(--v-t3)]">
          {`${covered}/${AUDIT_DIMENSIONS.length}`}
        </span>
      </div>
      <div className="dim-rail mt-2.5" role="img" aria-label={railLabel}>
        {AUDIT_DIMENSIONS.map((key) => {
          const assessment = stateOf(states, key)?.assessment ?? "not_discussed";
          return <span key={key} className="dim-seg" data-state={assessment} />;
        })}
      </div>
      <p className="mt-1.5 border-b border-[color:var(--v-line-soft)] pb-3 text-[13px] leading-relaxed text-[color:var(--v-t3)]">
        {audit
          ? `${answered} 问已回答 · 覆盖 ${covered}/${AUDIT_DIMENSIONS.length}`
          : "审计开始后，每一维的结论会在这里逐条落定。"}
      </p>

      <ol data-hover-group className="divide-y divide-[color:var(--v-line-soft)]">
        {AUDIT_DIMENSIONS.map((key, index) => {
          const state = stateOf(states, key);
          const assessment = state?.assessment ?? "not_discussed";
          const openIssues = state?.openIssueIds.length ?? 0;
          return (
            <li
              key={key}
              data-hover-item
              className="py-3"
            >
              <div className="flex items-center gap-2">
                <span
                  className="dim-seg dim-seg-sm"
                  data-state={assessment}
                  aria-hidden="true"
                />
                <span className="text-[13px] tabular-nums text-[color:var(--v-t4)]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="text-[15px] font-medium text-[color:var(--v-t1)]">
                  {dimensionLabel(key)}
                </span>
                <span
                  className={`ml-auto inline-flex items-center rounded-full border px-1.5 py-0.5 text-[13px] ${assessmentClass(assessment)}`}
                >
                  {assessmentLabel(assessment)}
                </span>
              </div>
              <div className="mt-1.5 flex items-center gap-2 text-[13px] text-[color:var(--v-t3)]">
                <span className="tabular-nums">
                  {state ? `问 ${state.askedCount} · 答 ${state.answeredCount}` : "未开始"}
                </span>
                {openIssues > 0 ? (
                  <span className="text-[color:var(--v-amber)]">{`${openIssues} 项待补`}</span>
                ) : null}
                <span data-hover-caption className="ml-auto text-[color:var(--v-t2)]">
                  写进报告的这一维
                </span>
              </div>
              {state && state.rationale ? (
                <p className="mt-1.5 line-clamp-2 text-[13px] leading-relaxed text-[color:var(--v-t4)]">
                  {state.rationale}
                </p>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
