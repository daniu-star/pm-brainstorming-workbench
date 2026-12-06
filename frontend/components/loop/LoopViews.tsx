"use client";

/**
 * Loop Studio 的领域视图：概要、回合切换/对比、阶段时间线、产物面板。
 *
 * 五类产物内容视图（MVP/特性表/验证/原型/测试/评分卡）已拆到
 * `LoopArtifactViews.tsx`，这里重新导出以保持既有导入口径不变。
 *
 * 从 `app/session/[id]/loop/page.tsx` 抽出；只负责渲染，判断仍在 `lib/loopView.ts` 的纯函数里。
 */
import {
  useEffect,
  useState,
} from "react";
import {
  getLoopArtifact,
  getLoopRound,
  isApiError,
} from "@/lib/api";
import { AiGeneratedBadge } from "@/components/common/AiGeneratedBadge";
import type {
  LoopArtifactKind,
  LoopRoundView,
  LoopSnapshot,
} from "@/lib/contracts.generated";
import {
  NOT_GENERATED,
  SCOPE_LABELS,
  artifactTabs,
  defaultArtifactTab,
  artifactTitle,
  comparisonTone,
  currentStageKey,
  formatBytes,
  formatRound,
  formatTimestamp,
  loopErrorText,
  loopStatusText,
  loopStatusTone,
  normalizeMvpSpec,
  normalizePrototype,
  normalizeScoreCard,
  normalizeTestReport,
  normalizeValidation,
  roundProgress,
  roundScoreText,
  stageProgress,
  type RoundComparison,
  type RoundSwitcherOption,
} from "@/lib/loopView";
import {
  BTN_SECONDARY,
  Badge,
  EmptyHint,
  ProgressBar,
  Section,
  TONE_DOT,
  TONE_TEXT,
} from "@/components/loop/LoopUiKit";

import {
  ChecksTable,
  FeatureTable,
  MvpSpecView,
  PrototypeView,
  ScorecardView,
  TestReportView,
  ValidationView,
} from "@/components/loop/LoopArtifactViews";

// 拆分后仍从 LoopViews 导入这些视图的旧代码不受影响。
export {
  ChecksTable,
  FeatureTable,
  MvpSpecView,
  PrototypeView,
  ScorecardView,
  TestReportView,
  ValidationView,
};

// --------------------------------------------------------------------------- //
// 顶部概要
// --------------------------------------------------------------------------- //

export function LoopSummary({
  snapshot,
  round,
  isCurrent,
}: {
  snapshot: LoopSnapshot;
  round: LoopRoundView | null;
  isCurrent: boolean;
}) {
  const stageKey = currentStageKey(round);
  const skeleton = Boolean(round && round.started_at === "");
  return (
    <Section
      title="闭环概要"
      extra={
        <>
          <Badge text={SCOPE_LABELS[snapshot.scope]} />
          <Badge text={loopStatusText(snapshot)} tone={loopStatusTone(snapshot.status)} />
          {isCurrent ? null : <Badge text="历史闭环 · 只读" tone="amber" />}
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div>
          <p className="text-[14px] text-[color:var(--v-t3)]">当前轮 / 总轮</p>
          <p className="mt-0.5 text-sm font-semibold text-[color:var(--v-t1)]">
            {formatRound(snapshot.current_round, snapshot.max_rounds)}
          </p>
        </div>
        <div>
          <p className="text-[14px] text-[color:var(--v-t3)]">目标分</p>
          <p className="mt-0.5 text-sm font-semibold text-[color:var(--v-t1)]">{snapshot.target_score}</p>
        </div>
        <div>
          <p className="text-[14px] text-[color:var(--v-t3)]">查看轮次</p>
          <p className="mt-0.5 text-sm font-semibold text-[color:var(--v-t1)]">
            {round ? `第 ${round.ordinal} 轮` : NOT_GENERATED}
          </p>
        </div>
        <div>
          <p className="text-[14px] text-[color:var(--v-t3)]">该轮评分</p>
          <p className="mt-0.5 text-sm font-semibold text-[color:var(--v-t1)]">{roundScoreText(round)}</p>
        </div>
        <div>
          <p className="text-[14px] text-[color:var(--v-t3)]">当前阶段</p>
          <p className="mt-0.5 text-sm font-semibold text-[color:var(--v-t1)]">
            {stageKey ? stageProgress(round).find((item) => item.stage === stageKey)?.label ?? "—" : "—"}
          </p>
        </div>
      </div>
      {skeleton ? (
        <p className="mt-3 rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-3 py-2 text-[14px] leading-relaxed text-[color:var(--v-t3)]">
          暂无记录：闭环尚未推进到第 {round?.ordinal ?? snapshot.current_round} 轮，该轮还没有阶段与产物数据。
        </p>
      ) : null}
      {snapshot.focus ? (
        <p className="mt-3 rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-3 py-2 text-[14px] leading-relaxed text-[color:var(--v-t2)]">
          <span className="text-[color:var(--v-t3)]">聚焦：</span>
          {snapshot.focus}
        </p>
      ) : null}
      <p className="mt-2 text-[14px] text-[color:var(--v-dim)]">
        最近更新 {formatTimestamp(snapshot.updated_at)}
        {snapshot.latest_run_id ? ` · Run ${snapshot.latest_run_id}` : ""}
      </p>
    </Section>
  );
}

// --------------------------------------------------------------------------- //
// 轮次切换 / 多轮对比（R4 ③）
// --------------------------------------------------------------------------- //

export function RoundSwitcher({
  options,
  onSelect,
}: {
  options: RoundSwitcherOption[];
  onSelect: (ordinal: number) => void;
}) {
  if (options.length <= 1) return null;
  return (
    <Section
      title="轮次回看"
      extra={<span className="text-[14px] text-[color:var(--v-t3)]">共 {options.length} 轮 · 历史轮只读</span>}
    >
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => (
          <button
            key={option.ordinal}
            type="button"
            onClick={() => onSelect(option.ordinal)}
            aria-pressed={option.active}
            className={`flex min-h-[40px] flex-col items-start justify-center rounded-[12px] border px-3 text-left transition-colors ${
              option.active
                ? "border-[rgba(78,143,168,0.50)] bg-[rgba(48,107,127,0.15)] text-[color:var(--v-teal-lit)]"
                : "border-[color:var(--v-line)] text-[color:var(--v-t2)] hover:border-[color:var(--v-line)] hover:text-[color:var(--v-t1)]"
            }`}
          >
            <span className="text-[14px] font-medium">{option.label}</span>
            <span className="text-[14px] text-[color:var(--v-t3)]">
              {option.statusLabel} · {option.scoreText}
            </span>
          </button>
        ))}
      </div>
    </Section>
  );
}

export function RoundComparisonBar({ comparison }: { comparison: RoundComparison }) {
  if (!comparison.hasPrevious) return null;
  const tone = TONE_TEXT[comparisonTone(comparison.scoreDelta)];
  return (
    <Section
      title="对比上一轮"
      extra={
        <Badge
          text={`第 ${comparison.previousOrdinal} 轮 → 第 ${comparison.currentOrdinal} 轮`}
          tone={comparisonTone(comparison.scoreDelta)}
        />
      }
    >
      <p className={`text-[14px] font-medium ${tone}`}>{comparison.summary}</p>
      <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
        <p className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2 text-[14px] text-[color:var(--v-t2)]">
          <span className="text-[color:var(--v-t3)]">总分：</span>
          {comparison.scoreDeltaText}
        </p>
        <p className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2 text-[14px] text-[color:var(--v-t2)]">
          <span className="text-[color:var(--v-t3)]">结论：</span>
          {comparison.verdictText}
          {comparison.verdictChanged ? <span className="ml-1 text-[color:var(--v-amber)]">（已变化）</span> : null}
        </p>
        <p className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2 text-[14px] text-[color:var(--v-t2)] sm:col-span-2">
          <span className="text-[color:var(--v-t3)]">产物：</span>
          {comparison.artifactDeltaText}
        </p>
      </div>
      <div className="mt-2 space-y-1">
        {comparison.dimensionRows.map((row) => (
          <div key={row.key} className="flex items-center gap-2 text-[14px]">
            <span className="w-20 shrink-0 text-[color:var(--v-t3)]">{row.label}</span>
            <span className="text-[color:var(--v-t3)]">
              {row.before === null ? "—" : row.before} → {row.after === null ? "—" : row.after}
            </span>
            <span
              className={`ml-auto ${
                row.delta === null || row.delta === 0
                  ? "text-[color:var(--v-dim)]"
                  : row.delta > 0
                    ? "text-[color:var(--v-sage)]"
                    : "text-[color:var(--v-danger)]"
              }`}
            >
              {row.delta === null ? "无对比" : row.delta > 0 ? `+${row.delta}` : `${row.delta}`}
            </span>
          </div>
        ))}
      </div>
    </Section>
  );
}

// --------------------------------------------------------------------------- //
// 阶段时间线
// --------------------------------------------------------------------------- //

export function StageTimeline({ round }: { round: LoopRoundView | null }) {
  const stages = stageProgress(round);
  const progress = roundProgress(round);
  return (
    <Section
      title="阶段时间线"
      extra={<span className="text-[14px] text-[color:var(--v-t3)]">已完成 {progress.done}/{progress.total}</span>}
    >
      <ol className="flex items-start gap-1">
        {stages.map((stage, index) => (
          <li key={stage.stage} className="min-w-0 flex-1">
            <div className="flex items-center">
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[14px] font-medium ${TONE_DOT[stage.tone]}`}
              >
                {index + 1}
              </span>
              {index < stages.length - 1 ? (
                <span
                  className={`h-px flex-1 ${
                    stage.status === "done" ? "bg-[rgba(104,147,116,0.50)]" : "bg-[rgba(183,205,229,0.60)]"
                  }`}
                />
              ) : null}
            </div>
            <p className="mt-1.5 truncate text-[14px] font-medium text-[color:var(--v-t2)]" title={stage.hint}>
              {stage.label}
            </p>
            <p className={`text-[14px] ${TONE_TEXT[stage.tone]}`}>{stage.statusLabel}</p>
            {stage.summary ? (
              <p className="mt-0.5 line-clamp-2 text-[14px] leading-relaxed text-[color:var(--v-t3)]">{stage.summary}</p>
            ) : null}
            {stage.errorCode ? (
              <p className="mt-0.5 break-all text-[14px] leading-relaxed text-[color:var(--v-danger)]">
                {`错误码：${stage.errorCode}`}
              </p>
            ) : null}
          </li>
        ))}
      </ol>
      <div className="mt-3">
        <ProgressBar percent={progress.percent} tone={progress.failed > 0 ? "red" : "brand"} />
        {progress.failed > 0 ? (
          <p className="mt-1 text-[14px] text-[color:var(--v-danger)]">有 {progress.failed} 个阶段失败，可继续迭代或停止闭环</p>
        ) : null}
      </div>
    </Section>
  );
}

const ARTIFACT_KIND_ORDER: LoopArtifactKind[] = [
  "mvp_spec",
  "validation",
  "prototype",
  "test_report",
  "scorecard",
];

/** 历史轮产物内容按「该轮 artifact id」读取，绝不用快照里的 latest-of-kind 冒充其它轮。 */
export function HistoricalArtifactView({
  kind,
  payload,
}: {
  kind: LoopArtifactKind;
  payload: Record<string, unknown>;
}) {
  if (kind === "mvp_spec") return <MvpSpecView spec={normalizeMvpSpec(payload)} />;
  if (kind === "validation") return <ValidationView validation={normalizeValidation(payload)} />;
  if (kind === "prototype") return <PrototypeView prototype={normalizePrototype(payload)} />;
  if (kind === "test_report") return <TestReportView report={normalizeTestReport(payload)} />;
  return <ScorecardView card={normalizeScoreCard(payload)} />;
}

export function ArtifactPanel({
  snapshot,
  round,
  loopId,
  isCurrent,
}: {
  snapshot: LoopSnapshot;
  round: LoopRoundView | null;
  loopId: string;
  isCurrent: boolean;
}) {
  // 只有「当前闭环的当前轮」才能用快照（快照产物是 latest-of-kind）；
  // 回看同一闭环的旧轮次也必须按 round.artifacts 取，否则会把最新一轮的内容当成历史轮（LOOP-01）。
  const isLiveRound = isCurrent && round !== null && round.ordinal === snapshot.current_round;
  const tabs = artifactTabs(isLiveRound ? snapshot : null, round);
  const [tab, setTab] = useState<LoopArtifactKind>(() =>
    defaultArtifactTab(isLiveRound ? snapshot : null, round)
  );
  const [payload, setPayload] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    setTab(defaultArtifactTab(isLiveRound ? snapshot : null, round));
    // 闭环 / 轮次 / 只读态切换时重置 Tab；同一上下文内的快照刷新保留用户选择
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot.loop_id, round?.ordinal, isLiveRound]);

  useEffect(() => {
    if (!tabs.some((item) => item.kind === tab && item.available)) {
      setTab(defaultArtifactTab(isLiveRound ? snapshot : null, round));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot.loop_id, round?.ordinal, isLiveRound, tab]);

  const selectedArtifacts = round ? round.artifacts : [];
  const artifact = selectedArtifacts.find((item) => item.kind === tab) ?? null;
  const skeleton = round?.started_at === "";

  useEffect(() => {
    setPayload(null);
    setError(null);
    if (isLiveRound || !artifact || !loopId) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    void (async () => {
      try {
        // 先用该轮最新索引兜底（快照可能早于产物重新生成），再按 artifact id 取内容
        const freshRound = await getLoopRound(loopId, round?.ordinal ?? snapshot.current_round);
        const freshArtifact = freshRound.artifacts.find((item) => item.kind === tab) ?? artifact;
        const response = await getLoopArtifact(loopId, freshArtifact.id);
        if (!cancelled) setPayload(response.payload ?? null);
      } catch (err) {
        if (!cancelled) {
          setError(
            loopErrorText(
              isApiError(err) ? err.code : null,
              isApiError(err) ? err.message : "读取该轮产物失败"
            )
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isLiveRound, artifact?.id, loopId, tab, reloadKey, round?.ordinal]);

  return (
    <Section
      title={`第 ${round?.ordinal ?? snapshot.current_round} 轮产物`}
      extra={
        <>
          {isLiveRound ? null : <Badge text="历史轮次 · 只读" tone="amber" />}
          <AiGeneratedBadge title="该产物由模型生成，未经真实环境验证前不要当作结论" />
          <span className="text-[14px] text-[color:var(--v-t3)]">{artifactTitle(tab)}</span>
        </>
      }
    >
      <div className="mb-3 flex flex-wrap gap-1.5">
        {tabs.map((item) => {
          const active = item.kind === tab;
          return (
            <button
              key={item.kind}
              type="button"
              onClick={() => setTab(item.kind)}
              className={`min-h-[32px] rounded-lg border px-2.5 text-[14px] font-medium transition-colors ${
                active
                  ? "border-[rgba(78,143,168,0.50)] bg-[rgba(48,107,127,0.15)] text-[color:var(--v-teal-lit)]"
                  : "border-[color:var(--v-line)] text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
              } ${item.available ? "" : "opacity-60"}`}
            >
              {item.title}
              {item.available ? "" : "（未生成）"}
            </button>
          );
        })}
      </div>
      {skeleton ? (
        <EmptyHint text="暂无记录：该轮尚未开始，还没有产物。" />
      ) : isLiveRound ? (
        <>
          {tab === "mvp_spec" ? <MvpSpecView spec={snapshot.mvp_spec} /> : null}
          {tab === "validation" ? <ValidationView validation={snapshot.validation} /> : null}
          {tab === "prototype" ? <PrototypeView prototype={snapshot.prototype} /> : null}
          {tab === "test_report" ? <TestReportView report={snapshot.test_report} /> : null}
          {tab === "scorecard" ? <ScorecardView card={snapshot.scorecard} /> : null}
        </>
      ) : !artifact ? (
        <EmptyHint text={`第 ${round?.ordinal ?? snapshot.current_round} 轮没有${artifactTitle(tab)}产物。`} />
      ) : loading ? (
        <p className="text-[14px] text-[color:var(--v-t3)]">正在读取第 {round?.ordinal} 轮产物…</p>
      ) : error ? (
        <div className="space-y-2">
          <p className="break-words rounded-lg border border-[rgba(140,58,49,0.40)] bg-[rgba(196,87,74,0.1)] px-2.5 py-2 text-[14px] leading-relaxed text-[#e0a49c]">
            {error}
          </p>
          <button type="button" className={BTN_SECONDARY} onClick={() => setReloadKey((key) => key + 1)}>
            重试读取
          </button>
        </div>
      ) : payload ? (
        <div className="space-y-2">
          <p className="text-[14px] text-[color:var(--v-dim)]">
            {artifactTitle(artifact.kind)} · {formatBytes(artifact.size_bytes)} ·{" "}
            {formatTimestamp(artifact.created_at)}
          </p>
          <HistoricalArtifactView kind={tab} payload={payload} />
        </div>
      ) : (
        <EmptyHint text="该轮产物内容为空。" />
      )}
      {!isLiveRound && round ? (
        <div className="mt-3 border-t border-[color:var(--v-line)] pt-2">
          <p className="mb-1 text-[14px] text-[color:var(--v-t3)]">该轮产物索引</p>
          <div className="flex flex-wrap gap-1.5">
            {selectedArtifacts.length === 0 ? (
              <span className="text-[14px] text-[color:var(--v-dim)]">暂无产物记录</span>
            ) : (
              selectedArtifacts
                .slice()
                .sort(
                  (a, b) => ARTIFACT_KIND_ORDER.indexOf(a.kind) - ARTIFACT_KIND_ORDER.indexOf(b.kind)
                )
                .map((item) => (
                  <span
                    key={item.id}
                    className="rounded border border-[color:var(--v-line)] px-1.5 py-0.5 text-[14px] text-[color:var(--v-t3)]"
                  >
                    {artifactTitle(item.kind)} · {formatBytes(item.size_bytes)}
                  </span>
                ))
            )}
          </div>
        </div>
      ) : null}
    </Section>
  );
}
