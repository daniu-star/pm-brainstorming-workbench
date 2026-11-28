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


import { CHECK_RESULTS, EFFORT_SIZES, FEATURE_PRIORITIES, LOOP_ARTIFACT_KINDS, LOOP_ROUNDS_DEFAULT, LOOP_SCORE_KEYS, LOOP_SCORE_MAX, LOOP_STAGES, LOOP_STAGE_STATUSES, LOOP_STATUSES, LOOP_TARGET_SCORE_DEFAULT, LOOP_TARGET_SCORE_MAX, LOOP_TARGET_SCORE_MIN, LOOP_VERDICTS, MAX_LOOP_ROUNDS, MIN_LOOP_ROUNDS, TEST_CASE_STATUSES } from "./contracts.generated";
import type { LoopAssumption, LoopMvpSpec, LoopRoundView, LoopScoreCard, LoopScoreDimension, LoopScoreKey, LoopSnapshot, LoopStage, LoopStageView, LoopTestCase, LoopTestReport, LoopValidation, MvpFeature, PrototypeFile, PrototypeSpec, ValidationCheck } from "./contracts.generated";
import { asBoolean, asNullableString, asNumber, asString, asStringArray, clampInt, isKnownValue, isRecordValue } from "./loopViewGuards";
import { artifactTitle } from "./loopViewLabels";

function normalizeAssumption(raw: unknown): LoopAssumption | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  const statement = asString(raw.statement);
  if (!id || !statement) return null;
  return {
    id,
    statement,
    risk: asString(raw.risk),
    verification: asString(raw.verification),
  };
}

function normalizeFeature(raw: unknown): MvpFeature | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  const title = asString(raw.title);
  if (!id || !title) return null;
  return {
    id,
    title,
    description: asString(raw.description),
    acceptance: asString(raw.acceptance),
    priority: isKnownValue(FEATURE_PRIORITIES, raw.priority) ? raw.priority : "should",
    effort: isKnownValue(EFFORT_SIZES, raw.effort) ? raw.effort : "M",
  };
}

export function normalizeMvpSpec(raw: unknown): LoopMvpSpec | null {
  if (!isRecordValue(raw)) return null;
  const features = (Array.isArray(raw.features) ? raw.features : [])
    .map(normalizeFeature)
    .filter((feature): feature is MvpFeature => feature !== null);
  const assumptions = (Array.isArray(raw.assumptions) ? raw.assumptions : [])
    .map(normalizeAssumption)
    .filter((assumption): assumption is LoopAssumption => assumption !== null);
  return {
    title: asString(raw.title, "MVP 规格"),
    summary: asString(raw.summary),
    features,
    assumptions,
    not_in_scope: asStringArray(raw.not_in_scope),
  };
}

function normalizeCheck(raw: unknown): ValidationCheck | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  const question = asString(raw.question);
  if (!id || !question) return null;
  return {
    id,
    feature_id: asNullableString(raw.feature_id),
    question,
    result: isKnownValue(CHECK_RESULTS, raw.result) ? raw.result : "unknown",
    evidence_refs: asStringArray(raw.evidence_refs),
    notes: asString(raw.notes),
  };
}

export function normalizeValidation(raw: unknown): LoopValidation | null {
  if (!isRecordValue(raw)) return null;
  const checks = (Array.isArray(raw.checks) ? raw.checks : [])
    .map(normalizeCheck)
    .filter((check): check is ValidationCheck => check !== null);
  return {
    checks,
    summary: asString(raw.summary),
    unknowns: asStringArray(raw.unknowns),
  };
}

function normalizePrototypeFile(raw: unknown): PrototypeFile | null {
  if (!isRecordValue(raw)) return null;
  const path = asString(raw.path);
  if (!path) return null;
  return {
    path,
    language: asString(raw.language, "text"),
    content: asString(raw.content),
    purpose: asString(raw.purpose),
  };
}

export function normalizePrototype(raw: unknown): PrototypeSpec | null {
  if (!isRecordValue(raw)) return null;
  const files = (Array.isArray(raw.files) ? raw.files : [])
    .map(normalizePrototypeFile)
    .filter((file): file is PrototypeFile => file !== null);
  return {
    title: asString(raw.title, "原型代码"),
    summary: asString(raw.summary),
    entry_file: asString(raw.entry_file),
    run_command: asString(raw.run_command),
    files,
    limitations: asString(raw.limitations),
    requires_human_build: asBoolean(raw.requires_human_build, true),
  };
}

function normalizeTestCase(raw: unknown): LoopTestCase | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  const title = asString(raw.title);
  if (!id || !title) return null;
  return {
    id,
    feature_id: asNullableString(raw.feature_id),
    title,
    steps: asStringArray(raw.steps),
    expected: asString(raw.expected),
    status: isKnownValue(TEST_CASE_STATUSES, raw.status) ? raw.status : "untested",
    evidence: asString(raw.evidence),
  };
}

export function normalizeTestReport(raw: unknown): LoopTestReport | null {
  if (!isRecordValue(raw)) return null;
  const cases = (Array.isArray(raw.cases) ? raw.cases : [])
    .map(normalizeTestCase)
    .filter((testCase): testCase is LoopTestCase => testCase !== null);
  const simulated = asBoolean(raw.simulated, true);
  if (cases.length > 0) {
    const passed = cases.filter((item) => item.status === "passed").length;
    const failed = cases.filter((item) => item.status === "failed").length;
    const skipped = cases.filter((item) => item.status === "skipped").length;
    return {
      total: cases.length,
      passed,
      failed,
      skipped,
      simulated,
      cases,
      notes: asString(raw.notes),
    };
  }
  return {
    total: Math.max(0, Math.round(asNumber(raw.total, 0))),
    passed: Math.max(0, Math.round(asNumber(raw.passed, 0))),
    failed: Math.max(0, Math.round(asNumber(raw.failed, 0))),
    skipped: Math.max(0, Math.round(asNumber(raw.skipped, 0))),
    simulated,
    cases,
    notes: asString(raw.notes),
  };
}

function normalizeScoreDimension(raw: unknown): LoopScoreDimension | null {
  if (!isRecordValue(raw)) return null;
  if (!isKnownValue(LOOP_SCORE_KEYS, raw.key)) return null;
  const key = raw.key;
  const max = clampInt(asNumber(raw.max, LOOP_SCORE_MAX[key]), 1, 100);
  return {
    key,
    score: clampInt(asNumber(raw.score, 0), 0, 100),
    max,
    reason: asString(raw.reason),
  };
}

export function normalizeScoreCard(raw: unknown): LoopScoreCard | null {
  if (!isRecordValue(raw)) return null;
  const dimensions: LoopScoreDimension[] = [];
  const seen = new Set<LoopScoreKey>();
  for (const item of Array.isArray(raw.dimensions) ? raw.dimensions : []) {
    const dimension = normalizeScoreDimension(item);
    if (!dimension || seen.has(dimension.key)) continue;
    seen.add(dimension.key);
    dimensions.push(dimension);
  }
  return {
    total: clampInt(asNumber(raw.total, 0), 0, 100),
    dimensions,
    verdict: isKnownValue(LOOP_VERDICTS, raw.verdict) ? raw.verdict : "pending",
    blockers: asStringArray(raw.blockers),
    highlights: asStringArray(raw.highlights),
    next_actions: asStringArray(raw.next_actions),
    generated_by: raw.generated_by === "harness" ? "harness" : "model",
    hard_capped: asBoolean(raw.hard_capped, false),
  };
}

function normalizeStageView(raw: unknown): LoopStageView | null {
  if (!isRecordValue(raw)) return null;
  if (!isKnownValue(LOOP_STAGES, raw.stage)) return null;
  return {
    stage: raw.stage,
    status: isKnownValue(LOOP_STAGE_STATUSES, raw.status) ? raw.status : "pending",
    summary: asString(raw.summary),
    error_code: asNullableString(raw.error_code),
    updated_at: asString(raw.updated_at),
  };
}

export function normalizeArtifactView(raw: unknown): LoopRoundView["artifacts"][number] | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  if (!id || !isKnownValue(LOOP_ARTIFACT_KINDS, raw.kind)) return null;
  return {
    id,
    kind: raw.kind,
    title: asString(raw.title, artifactTitle(raw.kind)),
    size_bytes: Math.max(0, Math.round(asNumber(raw.size_bytes, 0))),
    created_at: asString(raw.created_at),
  };
}

export function normalizeRound(raw: unknown): LoopRoundView | null {
  if (!isRecordValue(raw)) return null;
  const id = asString(raw.id);
  const ordinal = Math.round(asNumber(raw.ordinal, 0));
  if (!id || ordinal < 1) return null;
  const stageMap = new Map<LoopStage, LoopStageView>();
  for (const item of Array.isArray(raw.stages) ? raw.stages : []) {
    const stage = normalizeStageView(item);
    if (stage) stageMap.set(stage.stage, stage);
  }
  const stages: LoopStageView[] = LOOP_STAGES.filter((stage) => stageMap.has(stage)).map(
    (stage) => stageMap.get(stage) as LoopStageView
  );
  const artifacts: LoopRoundView["artifacts"] = [];
  for (const item of Array.isArray(raw.artifacts) ? raw.artifacts : []) {
    const artifact = normalizeArtifactView(item);
    if (artifact) artifacts.push(artifact);
  }
  const score = typeof raw.score === "number" && Number.isFinite(raw.score) ? clampInt(raw.score, 0, 100) : null;
  return {
    id,
    ordinal,
    status: isKnownValue(["running", "done", "failed"], raw.status) ? raw.status : "running",
    score,
    verdict: isKnownValue(LOOP_VERDICTS, raw.verdict) ? raw.verdict : "pending",
    stages,
    artifacts,
    started_at: asString(raw.started_at),
    finished_at: asNullableString(raw.finished_at),
  };
}

/**
 * 把后端 LoopSnapshot 归一化成页面可直接消费的结构。
 * 返回 null 表示「没有闭环」（未启动 / 404），页面据此渲染 StartLoopBar。
 */
export function normalizeLoopSnapshot(raw: unknown): LoopSnapshot | null {
  if (!isRecordValue(raw)) return null;
  const loopId = asString(raw.loop_id);
  if (!loopId) return null;
  const rounds: LoopRoundView[] = [];
  const seenOrdinals = new Set<number>();
  for (const item of Array.isArray(raw.rounds) ? raw.rounds : []) {
    const round = normalizeRound(item);
    if (!round || seenOrdinals.has(round.ordinal)) continue;
    seenOrdinals.add(round.ordinal);
    rounds.push(round);
  }
  rounds.sort((left, right) => left.ordinal - right.ordinal);
  return {
    loop_id: loopId,
    session_id: asString(raw.session_id),
    owner_email: asString(raw.owner_email),
    status: isKnownValue(LOOP_STATUSES, raw.status) ? raw.status : "running",
    scope: isKnownValue(["mvp", "optimize"], raw.scope) ? raw.scope : "mvp",
    current_round: clampInt(asNumber(raw.current_round, 1), 1, MAX_LOOP_ROUNDS),
    max_rounds: clampInt(asNumber(raw.max_rounds, LOOP_ROUNDS_DEFAULT), MIN_LOOP_ROUNDS, MAX_LOOP_ROUNDS),
    target_score: clampInt(
      asNumber(raw.target_score, LOOP_TARGET_SCORE_DEFAULT),
      LOOP_TARGET_SCORE_MIN,
      LOOP_TARGET_SCORE_MAX
    ),
    loop_version: clampInt(asNumber(raw.loop_version, 1), 1, Number.MAX_SAFE_INTEGER),
    focus: asString(raw.focus),
    rounds,
    mvp_spec: normalizeMvpSpec(raw.mvp_spec),
    validation: normalizeValidation(raw.validation),
    prototype: normalizePrototype(raw.prototype),
    test_report: normalizeTestReport(raw.test_report),
    scorecard: normalizeScoreCard(raw.scorecard),
    latest_run_id: asNullableString(raw.latest_run_id),
    created_at: asString(raw.created_at),
    updated_at: asString(raw.updated_at),
  };
}

/**
 * 合并 `loop.updated` 局部事件到已有快照。
 *
 * 事件 payload 是「局部更新」（可能只有 status / current_round / stage_status），
 * 因此只覆盖它明确带上的字段；loop_id 不一致时原样返回，绝不串会话。
 * `loop_version` 单调递增，避免乱序事件把版本回退。
 */