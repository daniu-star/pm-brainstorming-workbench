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

  return (
    <section
      className={`rounded-[12px] border border-[color:var(--v-line)] bg-[rgba(18,24,31,0.52)] p-4 ${className}`}
      aria-label="六维状态"
    >
      <figure className="relative mb-3 overflow-hidden rounded-[8px] border border-[color:var(--v-line-soft)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/img/a2-evidence-wall.jpg"
          alt=""
          className="h-[64px] w-full object-cover opacity-70 saturate-[0.55]"
        />
        <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(12,17,22,0.20)_0%,rgba(12,17,22,0.90)_100%)]" />
      </figure>
      <div className="mb-1 flex items-baseline justify-between">
        <h2 className="text-[14px] font-semibold text-[color:var(--v-t1)]">六维状态</h2>
        <span className="text-[14px] tabular-nums text-[color:var(--v-t3)]">
          {`${covered}/${AUDIT_DIMENSIONS.length}`}
        </span>
      </div>
      <p className="mb-3 text-[14px] leading-relaxed text-[color:var(--v-t3)]">
        {audit
          ? auditProgressLabel(answered, states)
          : "审计开始后，每一维的结论会在这里逐条落定。"}
      </p>

      <ol className="space-y-1.5">
        {AUDIT_DIMENSIONS.map((key, index) => {
          const state = stateOf(states, key);
          const assessment = state?.assessment ?? "not_discussed";
          const openIssues = state?.openIssueIds.length ?? 0;
          return (
            <li
              key={key}
              className="rounded-[8px] border border-[color:var(--v-line-soft)] bg-[rgba(11,16,22,0.36)] px-3 py-2"
            >
              <div className="flex items-center gap-2">
                <span className="text-[14px] tabular-nums text-[color:var(--v-t4)]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="text-[14px] font-medium text-[color:var(--v-t1)]">
                  {dimensionLabel(key)}
                </span>
                <span
                  className={`ml-auto inline-flex items-center rounded-full border px-1.5 py-0.5 text-[14px] ${assessmentClass(assessment)}`}
                >
                  {assessmentLabel(assessment)}
                </span>
              </div>
              <div className="mt-1 flex items-center gap-2 text-[14px] text-[color:var(--v-t3)]">
                <span className="tabular-nums">
                  {state ? `问 ${state.askedCount} · 答 ${state.answeredCount}` : "未开始"}
                </span>
                {openIssues > 0 ? (
                  <span className="text-[color:var(--v-amber)]">{`${openIssues} 项待补`}</span>
                ) : null}
              </div>
              {state && state.rationale ? (
                <p className="mt-1 line-clamp-2 text-[14px] leading-relaxed text-[color:var(--v-t4)]">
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
