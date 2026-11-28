"use client";

/**
 * Loop Studio 的领域视图：概要、回合切换/对比、阶段时间线、MVP/验证/原型/测试/评分卡、产物面板。
 *
 * 从 `app/session/[id]/loop/page.tsx` 抽出；只负责渲染，判断仍在 `lib/loopView.ts` 的纯函数里。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { getLoopArtifact, getLoopRound, isApiError } from "@/lib/api";
import type {
  LoopArtifactKind,
  LoopMvpSpec,
  LoopRoundView,
  LoopScoreCard,
  LoopSnapshot,
  LoopTestCase,
  LoopTestReport,
  LoopValidation,
  MvpFeature,
  PrototypeSpec,
  ValidationCheck,
} from "@/lib/contracts.generated";
import {
  NOT_GENERATED,
  SCOPE_LABELS,
  artifactTabs,
  blockerList,
  defaultArtifactTab,
  artifactTitle,
  checkResultLabel,
  checkResultTone,
  compareRounds,
  comparisonTone,
  currentStageKey,
  effortLabel,
  formatBytes,
  formatRound,
  formatScore,
  formatTimestamp,
  loopErrorText,
  loopStatusText,
  loopStatusTone,
  normalizeMvpSpec,
  normalizePrototype,
  normalizeScoreCard,
  normalizeTestReport,
  normalizeValidation,
  priorityLabel,
  roundProgress,
  roundScoreText,
  roundSwitcherOptions,
  scoreCapNotice,
  scoreDimensionRows,
  scoreVerdictText,
  selectRound,
  stageProgress,
  testReportStats,
  verdictLabel,
  verdictTone,
  type RoundComparison,
  type Tone,
  type RoundSwitcherOption,
} from "@/lib/loopView";
import {
  BTN_SECONDARY,
  Badge,
  EmptyHint,
  ProgressBar,
  Section,
  StringList,
  TONE_CHIP,
  TONE_DOT,
  TONE_TEXT,
} from "@/components/loop/LoopUiKit";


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
          <p className="text-[10px] text-zinc-500">当前轮 / 总轮</p>
          <p className="mt-0.5 text-sm font-semibold text-zinc-100">
            {formatRound(snapshot.current_round, snapshot.max_rounds)}
          </p>
        </div>
        <div>
          <p className="text-[10px] text-zinc-500">目标分</p>
          <p className="mt-0.5 text-sm font-semibold text-zinc-100">{snapshot.target_score}</p>
        </div>
        <div>
          <p className="text-[10px] text-zinc-500">查看轮次</p>
          <p className="mt-0.5 text-sm font-semibold text-zinc-100">
            {round ? `第 ${round.ordinal} 轮` : NOT_GENERATED}
          </p>
        </div>
        <div>
          <p className="text-[10px] text-zinc-500">该轮评分</p>
          <p className="mt-0.5 text-sm font-semibold text-zinc-100">{roundScoreText(round)}</p>
        </div>
        <div>
          <p className="text-[10px] text-zinc-500">当前阶段</p>
          <p className="mt-0.5 text-sm font-semibold text-zinc-100">
            {stageKey ? stageProgress(round).find((item) => item.stage === stageKey)?.label ?? "—" : "—"}
          </p>
        </div>
      </div>
      {skeleton ? (
        <p className="mt-3 rounded-lg border border-zinc-700/40 bg-dark-900/40 px-3 py-2 text-[11px] leading-relaxed text-zinc-400">
          暂无记录：闭环尚未推进到第 {round?.ordinal ?? snapshot.current_round} 轮，该轮还没有阶段与产物数据。
        </p>
      ) : null}
      {snapshot.focus ? (
        <p className="mt-3 rounded-lg border border-zinc-700/40 bg-dark-900/40 px-3 py-2 text-[11px] leading-relaxed text-zinc-300">
          <span className="text-zinc-500">聚焦：</span>
          {snapshot.focus}
        </p>
      ) : null}
      <p className="mt-2 text-[10px] text-zinc-600">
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
      extra={<span className="text-[10px] text-zinc-500">共 {options.length} 轮 · 历史轮只读</span>}
    >
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => (
          <button
            key={option.ordinal}
            type="button"
            onClick={() => onSelect(option.ordinal)}
            aria-pressed={option.active}
            className={`flex min-h-[40px] flex-col items-start justify-center rounded-xl border px-3 text-left transition-colors ${
              option.active
                ? "border-brand-500/50 bg-brand-600/15 text-brand-200"
                : "border-zinc-700/60 text-zinc-300 hover:border-zinc-600 hover:text-zinc-100"
            }`}
          >
            <span className="text-[11px] font-medium">{option.label}</span>
            <span className="text-[10px] text-zinc-500">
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
      <p className={`text-[11px] font-medium ${tone}`}>{comparison.summary}</p>
      <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
        <p className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2 text-[11px] text-zinc-300">
          <span className="text-zinc-500">总分：</span>
          {comparison.scoreDeltaText}
        </p>
        <p className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2 text-[11px] text-zinc-300">
          <span className="text-zinc-500">结论：</span>
          {comparison.verdictText}
          {comparison.verdictChanged ? <span className="ml-1 text-amber-300">（已变化）</span> : null}
        </p>
        <p className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2 text-[11px] text-zinc-300 sm:col-span-2">
          <span className="text-zinc-500">产物：</span>
          {comparison.artifactDeltaText}
        </p>
      </div>
      <div className="mt-2 space-y-1">
        {comparison.dimensionRows.map((row) => (
          <div key={row.key} className="flex items-center gap-2 text-[10px]">
            <span className="w-20 shrink-0 text-zinc-400">{row.label}</span>
            <span className="text-zinc-500">
              {row.before === null ? "—" : row.before} → {row.after === null ? "—" : row.after}
            </span>
            <span
              className={`ml-auto ${
                row.delta === null || row.delta === 0
                  ? "text-zinc-600"
                  : row.delta > 0
                    ? "text-emerald-300"
                    : "text-red-400"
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
      extra={<span className="text-[10px] text-zinc-500">已完成 {progress.done}/{progress.total}</span>}
    >
      <ol className="flex items-start gap-1">
        {stages.map((stage, index) => (
          <li key={stage.stage} className="min-w-0 flex-1">
            <div className="flex items-center">
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[10px] font-medium ${TONE_DOT[stage.tone]}`}
              >
                {index + 1}
              </span>
              {index < stages.length - 1 ? (
                <span
                  className={`h-px flex-1 ${
                    stage.status === "done" ? "bg-emerald-600/50" : "bg-zinc-700/60"
                  }`}
                />
              ) : null}
            </div>
            <p className="mt-1.5 truncate text-[11px] font-medium text-zinc-200" title={stage.hint}>
              {stage.label}
            </p>
            <p className={`text-[10px] ${TONE_TEXT[stage.tone]}`}>{stage.statusLabel}</p>
            {stage.summary ? (
              <p className="mt-0.5 line-clamp-2 text-[10px] leading-relaxed text-zinc-500">{stage.summary}</p>
            ) : null}
            {stage.errorCode ? (
              <p className="mt-0.5 break-all text-[10px] leading-relaxed text-red-400/80">
                {`错误码：${stage.errorCode}`}
              </p>
            ) : null}
          </li>
        ))}
      </ol>
      <div className="mt-3">
        <ProgressBar percent={progress.percent} tone={progress.failed > 0 ? "red" : "brand"} />
        {progress.failed > 0 ? (
          <p className="mt-1 text-[10px] text-red-400">有 {progress.failed} 个阶段失败，可继续迭代或停止闭环</p>
        ) : null}
      </div>
    </Section>
  );
}

// --------------------------------------------------------------------------- //
// 五类产物
// --------------------------------------------------------------------------- //

export function FeatureTable({ features }: { features: MvpFeature[] }) {
  if (features.length === 0) return <EmptyHint text="MVP 规格里没有功能项" />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[11px]">
        <thead>
          <tr className="text-left text-zinc-500">
            <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">功能</th>
            <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">优先级</th>
            <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">工作量</th>
            <th className="border-b border-zinc-700/60 py-1.5 font-medium">验收标准</th>
          </tr>
        </thead>
        <tbody>
          {features.map((feature) => (
            <tr key={feature.id} className="align-top">
              <td className="border-b border-zinc-800/40 py-1.5 pr-2">
                <p className="font-medium text-zinc-200">{feature.title}</p>
                {feature.description ? (
                  <p className="mt-0.5 text-[10px] leading-relaxed text-zinc-500">{feature.description}</p>
                ) : null}
              </td>
              <td className="border-b border-zinc-800/40 py-1.5 pr-2 text-zinc-300">
                {priorityLabel(feature.priority)}
              </td>
              <td className="border-b border-zinc-800/40 py-1.5 pr-2 whitespace-nowrap text-zinc-300">
                {effortLabel(feature.effort)}
              </td>
              <td className="border-b border-zinc-800/40 py-1.5 text-zinc-400">
                {feature.acceptance || NOT_GENERATED}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MvpSpecView({ spec }: { spec: LoopMvpSpec | null }) {
  if (!spec) return <EmptyHint text="MVP 规格尚未生成" />;
  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-semibold text-zinc-100">{spec.title}</p>
        {spec.summary ? (
          <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">{spec.summary}</p>
        ) : null}
      </div>
      <FeatureTable features={spec.features} />
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-zinc-400">关键假设</p>
        {spec.assumptions.length === 0 ? (
          <EmptyHint text={NOT_GENERATED} />
        ) : (
          <ul className="space-y-1.5">
            {spec.assumptions.map((assumption) => (
              <li key={assumption.id} className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2">
                <p className="text-[11px] leading-relaxed text-zinc-300">{assumption.statement}</p>
                {assumption.risk ? (
                  <p className="mt-0.5 text-[10px] text-amber-300/80">风险：{assumption.risk}</p>
                ) : null}
                {assumption.verification ? (
                  <p className="mt-0.5 text-[10px] text-zinc-500">验证：{assumption.verification}</p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
      {spec.not_in_scope.length > 0 ? (
        <div>
          <p className="mb-1.5 text-[11px] font-medium text-zinc-400">明确不做</p>
          <div className="flex flex-wrap gap-1.5">
            {spec.not_in_scope.map((item) => (
              <Badge key={item} text={item} />
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function ChecksTable({ checks }: { checks: ValidationCheck[] }) {
  if (checks.length === 0) return <EmptyHint text="还没有检验项" />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[11px]">
        <thead>
          <tr className="text-left text-zinc-500">
            <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">问题</th>
            <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">结果</th>
            <th className="border-b border-zinc-700/60 py-1.5 font-medium">证据数</th>
          </tr>
        </thead>
        <tbody>
          {checks.map((check) => (
            <tr key={check.id} className="align-top">
              <td className="border-b border-zinc-800/40 py-1.5 pr-2 text-zinc-300">
                <p>{check.question}</p>
                {check.notes ? <p className="mt-0.5 text-[10px] text-zinc-500">{check.notes}</p> : null}
              </td>
              <td className="border-b border-zinc-800/40 py-1.5 pr-2">
                <Badge text={checkResultLabel(check.result)} tone={checkResultTone(check.result)} />
              </td>
              <td className="border-b border-zinc-800/40 py-1.5 text-zinc-400">{check.evidence_refs.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ValidationView({ validation }: { validation: LoopValidation | null }) {
  if (!validation) return <EmptyHint text="假设检验尚未生成" />;
  return (
    <div className="space-y-3">
      <ChecksTable checks={validation.checks} />
      {validation.summary ? (
        <p className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-3 py-2 text-[11px] leading-relaxed text-zinc-300">
          {validation.summary}
        </p>
      ) : null}
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-zinc-400">仍未知</p>
        <StringList items={validation.unknowns} emptyText="没有记录未知项" />
      </div>
    </div>
  );
}

export function PrototypeView({ prototype }: { prototype: PrototypeSpec | null }) {
  if (!prototype) return <EmptyHint text="原型代码尚未生成" />;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-semibold text-zinc-100">{prototype.title}</p>
        {prototype.requires_human_build ? <Badge text="需人工落地" tone="amber" /> : null}
      </div>
      {prototype.summary ? (
        <p className="text-[11px] leading-relaxed text-zinc-400">{prototype.summary}</p>
      ) : null}
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2">
          <p className="text-[10px] text-zinc-500">入口文件</p>
          <p className="mt-0.5 break-all font-mono text-[11px] text-zinc-300">
            {prototype.entry_file || NOT_GENERATED}
          </p>
        </div>
        <div className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2">
          <p className="text-[10px] text-zinc-500">运行命令</p>
          <p className="mt-0.5 break-all font-mono text-[11px] text-zinc-300">
            {prototype.run_command || NOT_GENERATED}
          </p>
        </div>
      </div>
      {prototype.requires_human_build ? (
        <p className="rounded-xl border border-amber-700/40 bg-amber-900/20 px-3 py-2 text-[11px] leading-relaxed text-amber-300">
          原型代码由模型生成，未在真实环境构建运行；落地前需人工搭环境、补依赖并自测。
        </p>
      ) : null}
      {prototype.files.length === 0 ? (
        <EmptyHint text="没有原型文件" />
      ) : (
        <div className="space-y-2">
          {prototype.files.map((file) => (
            <div key={file.path} className="overflow-hidden rounded-lg border border-zinc-700/40 bg-dark-900/60">
              <div className="flex items-center gap-2 border-b border-zinc-700/40 px-2.5 py-1.5">
                <span className="break-all font-mono text-[11px] text-zinc-300">{file.path}</span>
                <span className="ml-auto text-[10px] text-zinc-500">{file.language}</span>
              </div>
              {file.purpose ? (
                <p className="px-2.5 pt-1.5 text-[10px] text-zinc-500">{file.purpose}</p>
              ) : null}
              <pre className="max-h-72 overflow-auto px-2.5 py-2 text-[11px] leading-relaxed text-zinc-300">
                <code>{file.content}</code>
              </pre>
            </div>
          ))}
        </div>
      )}
      {prototype.limitations ? (
        <div>
          <p className="mb-1.5 text-[11px] font-medium text-zinc-400">已知限制</p>
          <p className="text-[11px] leading-relaxed text-zinc-400">{prototype.limitations}</p>
        </div>
      ) : null}
    </div>
  );
}

export function TestReportView({ report }: { report: LoopTestReport | null }) {
  if (!report) return <EmptyHint text="测试报告尚未生成" />;
  const stats = testReportStats(report);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[
          { label: "总数", value: stats.total, tone: "zinc" as Tone },
          { label: "通过", value: stats.passed, tone: "emerald" as Tone },
          { label: "失败", value: stats.failed, tone: "red" as Tone },
          { label: "跳过", value: stats.skipped, tone: "zinc" as Tone },
        ].map((item) => (
          <div key={item.label} className="rounded-lg border border-zinc-700/40 bg-dark-900/40 px-2.5 py-2">
            <p className="text-[10px] text-zinc-500">{item.label}</p>
            <p className={`mt-0.5 text-sm font-semibold ${TONE_TEXT[item.tone]}`}>{item.value}</p>
          </div>
        ))}
      </div>
      {report.simulated ? (
        <p className="rounded-xl border border-amber-700/40 bg-amber-900/20 px-3 py-2 text-[11px] leading-relaxed text-amber-300">
          本报告为模拟执行结果（simulated），不等于真实构建/运行通过，交付前需人工复测。
        </p>
      ) : null}
      {report.cases.length === 0 ? (
        <EmptyHint text="没有测试用例" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-[11px]">
            <thead>
              <tr className="text-left text-zinc-500">
                <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">用例</th>
                <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">结果</th>
                <th className="border-b border-zinc-700/60 py-1.5 pr-2 font-medium">预期</th>
                <th className="border-b border-zinc-700/60 py-1.5 font-medium">证据</th>
              </tr>
            </thead>
            <tbody>
              {report.cases.map((testCase: LoopTestCase) => (
                <tr key={testCase.id} className="align-top">
                  <td className="border-b border-zinc-800/40 py-1.5 pr-2 text-zinc-300">
                    <p>{testCase.title}</p>
                    {testCase.steps.length > 0 ? (
                      <ol className="mt-0.5 list-decimal space-y-0.5 pl-3 text-[10px] text-zinc-500">
                        {testCase.steps.map((step, stepIndex) => (
                          <li key={`${testCase.id}-${stepIndex}`}>{step}</li>
                        ))}
                      </ol>
                    ) : null}
                  </td>
                  <td className="border-b border-zinc-800/40 py-1.5 pr-2">
                    <Badge text={checkResultLabel(testCase.status === "passed" ? "pass" : testCase.status === "failed" ? "fail" : "unknown")} tone={checkResultTone(testCase.status === "passed" ? "pass" : testCase.status === "failed" ? "fail" : "unknown")} />
                  </td>
                  <td className="border-b border-zinc-800/40 py-1.5 pr-2 text-zinc-400">{testCase.expected || NOT_GENERATED}</td>
                  <td className="border-b border-zinc-800/40 py-1.5 text-zinc-500">{testCase.evidence || NOT_GENERATED}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report.notes ? (
        <p className="text-[11px] leading-relaxed text-zinc-400">{report.notes}</p>
      ) : null}
    </div>
  );
}

export function ScorecardView({ card }: { card: LoopScoreCard | null }) {
  if (!card) return <EmptyHint text="评分卡尚未生成" />;
  const rows = scoreDimensionRows(card);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-lg font-semibold text-zinc-100">{formatScore(card)}</span>
        <Badge text={verdictLabel(card.verdict)} tone={verdictTone(card.verdict)} />
        <span className="text-[10px] text-zinc-500">
          生成方：{card.generated_by === "harness" ? "规则校验" : "模型"}
        </span>
        {card.hard_capped ? <Badge text="硬性封顶" tone="red" /> : null}
      </div>
      {scoreCapNotice(card) ? (
        <p className="text-[11px] leading-relaxed text-amber-300/90">{scoreCapNotice(card)}</p>
      ) : null}
      {rows.length === 0 ? (
        <EmptyHint text="没有维度评分" />
      ) : (
        <div className="space-y-2.5">
          {rows.map((row) => (
            <div key={row.key}>
              <div className="mb-1 flex items-center gap-2">
                <span className="text-[11px] text-zinc-300">{row.label}</span>
                <span className="ml-auto text-[10px] text-zinc-500">
                  {row.score}/{row.max}
                </span>
              </div>
              <ProgressBar
                percent={row.percent}
                tone={row.percent >= 80 ? "emerald" : row.percent >= 50 ? "amber" : "red"}
              />
              {row.reason ? (
                <p className="mt-1 text-[10px] leading-relaxed text-zinc-500">{row.reason}</p>
              ) : null}
            </div>
          ))}
        </div>
      )}
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-red-400">阻塞项</p>
        <StringList items={blockerList(card.blockers)} emptyText="暂无阻塞项" />
      </div>
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-emerald-300">亮点</p>
        <StringList items={card.highlights} emptyText="暂无亮点记录" />
      </div>
      <div>
        <p className="mb-1.5 text-[11px] font-medium text-brand-300">下一步建议</p>
        <StringList items={card.next_actions} emptyText="暂无下一步建议" />
      </div>
    </div>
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
          <span className="text-[10px] text-zinc-500">{artifactTitle(tab)}</span>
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
              className={`min-h-[32px] rounded-lg border px-2.5 text-[11px] font-medium transition-colors ${
                active
                  ? "border-brand-500/50 bg-brand-600/15 text-brand-300"
                  : "border-zinc-700/60 text-zinc-400 hover:text-zinc-200"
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
        <p className="text-[11px] text-zinc-500">正在读取第 {round?.ordinal} 轮产物…</p>
      ) : error ? (
        <div className="space-y-2">
          <p className="break-words rounded-lg border border-red-700/40 bg-red-900/20 px-2.5 py-2 text-[11px] leading-relaxed text-red-300">
            {error}
          </p>
          <button type="button" className={BTN_SECONDARY} onClick={() => setReloadKey((key) => key + 1)}>
            重试读取
          </button>
        </div>
      ) : payload ? (
        <div className="space-y-2">
          <p className="text-[10px] text-zinc-600">
            {artifactTitle(artifact.kind)} · {formatBytes(artifact.size_bytes)} ·{" "}
            {formatTimestamp(artifact.created_at)}
          </p>
          <HistoricalArtifactView kind={tab} payload={payload} />
        </div>
      ) : (
        <EmptyHint text="该轮产物内容为空。" />
      )}
      {!isLiveRound && round ? (
        <div className="mt-3 border-t border-zinc-800/60 pt-2">
          <p className="mb-1 text-[10px] text-zinc-500">该轮产物索引</p>
          <div className="flex flex-wrap gap-1.5">
            {selectedArtifacts.length === 0 ? (
              <span className="text-[10px] text-zinc-600">暂无产物记录</span>
            ) : (
              selectedArtifacts
                .slice()
                .sort(
                  (a, b) => ARTIFACT_KIND_ORDER.indexOf(a.kind) - ARTIFACT_KIND_ORDER.indexOf(b.kind)
                )
                .map((item) => (
                  <span
                    key={item.id}
                    className="rounded border border-zinc-700/50 px-1.5 py-0.5 text-[10px] text-zinc-400"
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
