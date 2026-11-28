/**
 * 闭环工作室（Loop Studio）视图层纯函数。
 *
 * 为什么单独抽一个模块：Loop 页面的判断（阶段时间线补位、当前轮选择、决策按钮可用性、
 * 快照归一化）都是「有输入就有确定输出」的纯逻辑，放在这里可以用 node --test 直接覆盖，
 * 避免为了测试去装 jsdom/RTL。页面只负责把这里的输出渲染成 Tailwind 组件。
 *
 * 三条硬规则：
 * 1. 绝不 `as` 强转后端数据：所有外部数据先过 `normalizeXxx`，字段缺失/类型不对就退回安全默认值；
 * 2. 绝不编造内容：缺失的产物显示「未生成」，而不是空字符串或假数据；
 * 3. 不 import React / 不依赖 DOM，保证纯函数（tsconfig.test.json 会单独编译本文件）。
 */


import { LOOP_ARTIFACT_KINDS, LOOP_ROUNDS_DEFAULT, LOOP_SCORE_KEYS, LOOP_SCORE_MAX, LOOP_STAGES, LOOP_STAGE_STATUSES, LOOP_STATUSES, LOOP_VERDICTS, MAX_LOOP_ROUNDS, MIN_LOOP_ROUNDS } from "./contracts.generated";
import type { LoopRoundView, LoopScoreCard, LoopScoreDimension, LoopScoreKey, LoopSnapshot, LoopStage, LoopStageStatus, LoopStageView } from "./contracts.generated";
import { asNumber, asString, clampInt, isKnownValue, isRecordValue } from "./loopViewGuards";
import { ARTIFACT_TITLES, NOT_GENERATED, ROUND_STATUS_LABELS, SCORE_LABELS, STAGE_HINTS, STAGE_LABELS, STAGE_STATUS_LABELS, Tone, scoreKeyLabel, stageStatusTone, statusLabel, verdictLabel } from "./loopViewLabels";

export function mergeLoopUpdate(snapshot: LoopSnapshot, rawPayload: unknown): LoopSnapshot {
  if (!isRecordValue(rawPayload)) return snapshot;
  const loopId = asString(rawPayload.loop_id);
  if (loopId && loopId !== snapshot.loop_id) return snapshot;

  const payload = rawPayload;
  const status = isKnownValue(LOOP_STATUSES, payload.status) ? payload.status : snapshot.status;
  const currentRound = clampInt(
    asNumber(payload.current_round, snapshot.current_round),
    1,
    MAX_LOOP_ROUNDS
  );
  const loopVersion = Math.max(
    snapshot.loop_version,
    clampInt(asNumber(payload.loop_version, snapshot.loop_version), 1, Number.MAX_SAFE_INTEGER)
  );
  const score =
    typeof payload.score === "number" && Number.isFinite(payload.score)
      ? clampInt(payload.score, 0, 100)
      : null;
  const verdict = isKnownValue(LOOP_VERDICTS, payload.verdict) ? payload.verdict : null;
  const stage = isKnownValue(LOOP_STAGES, payload.stage) ? payload.stage : null;
  const stageStatus = isKnownValue(LOOP_STAGE_STATUSES, payload.stage_status)
    ? payload.stage_status
    : null;
  const roundStatus = isKnownValue(["running", "done", "failed"], payload.round_status)
    ? payload.round_status
    : null;

  const rounds = snapshot.rounds.map((round) => {
    if (round.ordinal !== currentRound) return round;
    const stages = round.stages.map((item): LoopStageView => {
      if (item.stage !== stage) return item;
      return stageStatus ? { ...item, status: stageStatus } : item;
    });
    return {
      ...round,
      status: roundStatus ?? round.status,
      score: score ?? round.score,
      verdict: verdict ?? round.verdict,
      stages,
    };
  });

  return {
    ...snapshot,
    status,
    current_round: currentRound,
    loop_version: loopVersion,
    rounds,
  };
}

// --------------------------------------------------------------------------- //
// 轮次 / 阶段
// --------------------------------------------------------------------------- //
/** 当前轮：优先 current_round 对应的轮次，缺失时退回最后一轮。 */
export function pickCurrentRound(snapshot: LoopSnapshot | null | undefined): LoopRoundView | null {
  if (!snapshot || snapshot.rounds.length === 0) return null;
  const matched = snapshot.rounds.find((round) => round.ordinal === snapshot.current_round);
  if (matched) return matched;
  return snapshot.rounds[snapshot.rounds.length - 1] ?? null;
}

export interface StageProgress {
  stage: LoopStage;
  index: number;
  label: string;
  hint: string;
  status: LoopStageStatus;
  statusLabel: string;
  tone: Tone;
  summary: string;
  errorCode: string | null;
}

/** 五阶段时间线：未开始的阶段补 pending 占位，保证永远是 5 个节点。 */
export function stageProgress(round: LoopRoundView | null | undefined): StageProgress[] {
  const byStage = new Map<LoopStage, LoopStageView>();
  for (const stage of round?.stages ?? []) byStage.set(stage.stage, stage);
  return LOOP_STAGES.map((stage, index) => {
    const view = byStage.get(stage);
    const status: LoopStageStatus = view?.status ?? "pending";
    return {
      stage,
      index,
      label: STAGE_LABELS[stage],
      hint: STAGE_HINTS[stage],
      status,
      statusLabel: STAGE_STATUS_LABELS[status],
      tone: stageStatusTone(status),
      summary: view?.summary ?? "",
      errorCode: view?.error_code ?? null,
    };
  });
}

export interface RoundProgress {
  done: number;
  total: number;
  failed: number;
  running: number;
  percent: number;
}

export function roundProgress(round: LoopRoundView | null | undefined): RoundProgress {
  const stages = stageProgress(round);
  const done = stages.filter((stage) => stage.status === "done").length;
  const failed = stages.filter((stage) => stage.status === "failed").length;
  const running = stages.filter((stage) => stage.status === "running").length;
  return {
    done,
    total: stages.length,
    failed,
    running,
    percent: Math.round((done / stages.length) * 100),
  };
}

export function currentStageKey(round: LoopRoundView | null | undefined): LoopStage | null {
  const running = stageProgress(round).find((stage) => stage.status === "running");
  if (running) return running.stage;
  const pending = stageProgress(round).find((stage) => stage.status === "pending");
  return pending ? pending.stage : null;
}

/** 「第 2 / 3 轮」；缺失时用 1 / 默认轮次。 */
export function formatRound(currentRound: number | null | undefined, maxRounds: number | null | undefined): string {
  const current = clampInt(asNumber(currentRound, 1), 1, MAX_LOOP_ROUNDS);
  const max = clampInt(asNumber(maxRounds, LOOP_ROUNDS_DEFAULT), MIN_LOOP_ROUNDS, MAX_LOOP_ROUNDS);
  return `第 ${current} / ${max} 轮`;
}

export function roundScoreText(round: LoopRoundView | null | undefined): string {
  if (!round || round.score === null) return NOT_GENERATED;
  return `${round.score}/100`;
}

// --------------------------------------------------------------------------- //
// 历史轮次回看与多轮对比（R4 P1-3）
// --------------------------------------------------------------------------- //

/**
 * 选中轮次：优先用户选中的 ordinal，其次快照 current_round，最后退回最后一轮。
 * 越界/已删除的 ordinal 必须回落，不能渲染空白页。
 */
export function selectRound(
  rounds: LoopRoundView[] | null | undefined,
  selectedOrdinal: number | null | undefined,
  currentRound: number | null | undefined
): LoopRoundView | null {
  if (!rounds || rounds.length === 0) return null;
  if (typeof selectedOrdinal === "number" && Number.isFinite(selectedOrdinal)) {
    const matched = rounds.find((round) => round.ordinal === selectedOrdinal);
    if (matched) return matched;
  }
  if (typeof currentRound === "number" && Number.isFinite(currentRound)) {
    const matched = rounds.find((round) => round.ordinal === currentRound);
    if (matched) return matched;
  }
  return rounds[rounds.length - 1] ?? null;
}

export interface RoundSwitcherOption {
  ordinal: number;
  label: string;
  scoreText: string;
  statusLabel: string;
  active: boolean;
}

/** 轮次切换条：每轮一个按钮（第 N 轮 · 状态 · 分数），按 ordinal 升序。 */
export function roundSwitcherOptions(
  rounds: LoopRoundView[] | null | undefined,
  selectedOrdinal: number | null | undefined
): RoundSwitcherOption[] {
  return [...(rounds ?? [])]
    .sort((a, b) => a.ordinal - b.ordinal)
    .map((round) => ({
      ordinal: round.ordinal,
      label: `第 ${round.ordinal} 轮`,
      scoreText: roundScoreText(round),
      statusLabel: ROUND_STATUS_LABELS[round.status] ?? round.status,
      active: selectedOrdinal ? round.ordinal === selectedOrdinal : false,
    }));
}

export interface RoundComparisonRow {
  key: LoopScoreKey;
  label: string;
  before: number | null;
  after: number | null;
  delta: number | null;
}

export interface RoundComparison {
  hasPrevious: boolean;
  previousOrdinal: number | null;
  currentOrdinal: number | null;
  /** 「72 → 78（+6）」；缺分显示「未生成」 */
  scoreDeltaText: string;
  scoreDelta: number | null;
  /** 「需迭代 → 通过」 */
  verdictText: string;
  verdictChanged: boolean;
  /** 产物索引差异（新增 / 缺少） */
  artifactDeltaText: string;
  dimensionRows: RoundComparisonRow[];
  summary: string;
}

function scoreOf(round: LoopRoundView | null | undefined, card: LoopScoreCard | null | undefined): number | null {
  if (card && typeof card.total === "number") return card.total;
  if (round && typeof round.score === "number") return round.score;
  return null;
}

function signedDelta(delta: number): string {
  if (delta === 0) return "±0";
  return delta > 0 ? `+${delta}` : `${delta}`;
}

/**
 * 「对比上一轮」：总分、七维分差、verdict 变化、产物索引差异。
 * 没有上一轮时 hasPrevious=false，页面不渲染对比条（不编造对比数据）。
 */
/**
 * 闭环下拉候选：当前会话的历史列表 + 已缓存快照，按 loop_id 去重、按创建时间倒序。
 *
 * 缓存（store.loops）是跨会话保留的，若不过滤会把别的会话的闭环显示成本会话历史
 * （FE-DX-02）。因此这里只接受 `session_id` 与当前会话一致的缓存条目。
 */
export function selectLoopChoices(
  history: LoopSnapshot[] | null | undefined,
  cached: Record<string, LoopSnapshot> | null | undefined,
  sessionId: string | null | undefined,
): LoopSnapshot[] {
  const map = new Map<string, LoopSnapshot>();
  for (const item of history ?? []) {
    if (!item) continue;
    if (sessionId && item.session_id !== sessionId) continue;
    map.set(item.loop_id, item);
  }
  for (const item of Object.values(cached ?? {})) {
    if (!item) continue;
    if (sessionId && item.session_id !== sessionId) continue;
    map.set(item.loop_id, item);
  }
  return [...map.values()].sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));
}


export function compareRounds(
  previous: LoopRoundView | null | undefined,
  current: LoopRoundView | null | undefined,
  previousCard?: LoopScoreCard | null,
  currentCard?: LoopScoreCard | null
): RoundComparison {
  const empty: RoundComparison = {
    hasPrevious: false,
    previousOrdinal: previous?.ordinal ?? null,
    currentOrdinal: current?.ordinal ?? null,
    scoreDeltaText: "",
    scoreDelta: null,
    verdictText: "",
    verdictChanged: false,
    artifactDeltaText: "",
    dimensionRows: [],
    summary: "",
  };
  if (!previous || !current) return empty;

  const before = scoreOf(previous, previousCard);
  const after = scoreOf(current, currentCard);
  const delta = before !== null && after !== null ? after - before : null;
  const scoreDeltaText =
    before === null && after === null
      ? "两轮均未生成评分"
      : `${before === null ? NOT_GENERATED : `${before}/100`} → ${
          after === null ? NOT_GENERATED : `${after}/100`
        }${delta === null ? "" : `（${signedDelta(delta)}）`}`;

  const beforeVerdict = verdictLabel(previous.verdict);
  const afterVerdict = verdictLabel(current.verdict);
  const verdictChanged = previous.verdict !== current.verdict;

  const beforeKinds = new Set((previous.artifacts ?? []).map((artifact) => artifact.kind));
  const afterKinds = new Set((current.artifacts ?? []).map((artifact) => artifact.kind));
  const added = LOOP_ARTIFACT_KINDS.filter((kind) => afterKinds.has(kind) && !beforeKinds.has(kind));
  const missing = LOOP_ARTIFACT_KINDS.filter((kind) => beforeKinds.has(kind) && !afterKinds.has(kind));
  const artifactDeltaText =
    beforeKinds.size === 0 && afterKinds.size === 0
      ? "两轮产物索引均为空"
      : added.length === 0 && missing.length === 0
        ? "产物索引无变化"
        : [
            added.length > 0 ? `新增：${added.map((kind) => ARTIFACT_TITLES[kind]).join("、")}` : null,
            missing.length > 0 ? `本轮缺少：${missing.map((kind) => ARTIFACT_TITLES[kind]).join("、")}` : null,
          ]
            .filter(Boolean)
            .join("；");

  const beforeRows = new Map(scoreDimensionRows(previousCard).map((row) => [row.key, row.score]));
  const afterRows = new Map(scoreDimensionRows(currentCard).map((row) => [row.key, row.score]));
  // 七维固定输出（缺失维度显示「—」），避免两轮维度集合不同时行数跳动
  const dimensionRows: RoundComparisonRow[] = LOOP_SCORE_KEYS.map((key) => {
    const beforeScore = beforeRows.get(key);
    const afterScore = afterRows.get(key);
    return {
      key,
      label: scoreKeyLabel(key),
      before: beforeScore ?? null,
      after: afterScore ?? null,
      delta:
        beforeScore !== undefined && afterScore !== undefined ? afterScore - beforeScore : null,
    };
  });

  const summary =
    delta === null
      ? `第 ${previous.ordinal} 轮 → 第 ${current.ordinal} 轮，评分不完整，无法计算分差`
      : delta > 0
        ? `第 ${previous.ordinal} 轮 → 第 ${current.ordinal} 轮，总分提升 ${signedDelta(delta)}`
        : delta < 0
          ? `第 ${previous.ordinal} 轮 → 第 ${current.ordinal} 轮，总分下降 ${Math.abs(delta)}`
          : `第 ${previous.ordinal} 轮 → 第 ${current.ordinal} 轮，总分持平`;

  return {
    hasPrevious: true,
    previousOrdinal: previous.ordinal,
    currentOrdinal: current.ordinal,
    scoreDeltaText,
    scoreDelta: delta,
    verdictText: `${beforeVerdict} → ${afterVerdict}`,
    verdictChanged,
    artifactDeltaText,
    dimensionRows,
    summary,
  };
}

/** 对比条的 tone：涨=emerald、跌=red、平=zinc */
export function comparisonTone(delta: number | null | undefined): Tone {
  if (delta === null || delta === undefined || delta === 0) return "zinc";
  return delta > 0 ? "emerald" : "red";
}

// --------------------------------------------------------------------------- //
// 评分卡
// --------------------------------------------------------------------------- //

/** 评分卡总分：有卡片显示 `78/100`，没有卡片显示「未生成」。 */
export function formatScore(card: LoopScoreCard | null | undefined): string {
  if (!card) return NOT_GENERATED;
  return `${clampInt(card.total, 0, 100)}/100`;
}

export interface ScoreDimensionRow {
  key: LoopScoreKey;
  label: string;
  score: number;
  max: number;
  percent: number;
  reason: string;
}

/** 七维评分条：按契约固定顺序输出，缺失维度直接不渲染（不补 0 分假数据）。 */
export function scoreDimensionRows(card: LoopScoreCard | null | undefined): ScoreDimensionRow[] {
  if (!card) return [];
  const byKey = new Map<LoopScoreKey, LoopScoreDimension>();
  for (const dimension of card.dimensions) {
    if (!byKey.has(dimension.key)) byKey.set(dimension.key, dimension);
  }
  const rows: ScoreDimensionRow[] = [];
  for (const key of LOOP_SCORE_KEYS) {
    const dimension = byKey.get(key);
    if (!dimension) continue;
    const max = Math.max(1, dimension.max);
    rows.push({
      key,
      label: SCORE_LABELS[key],
      score: dimension.score,
      max,
      percent: Math.min(100, Math.max(0, Math.round((dimension.score / max) * 100))),
      reason: dimension.reason,
    });
  }
  return rows;
}

export function scoreDimensionMaxTotal(): number {
  return LOOP_SCORE_KEYS.reduce((sum, key) => sum + LOOP_SCORE_MAX[key], 0);
}

// --------------------------------------------------------------------------- //
// 决策条