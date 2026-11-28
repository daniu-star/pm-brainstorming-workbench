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


import { errorMessage } from "./api";
import { LOOP_ROUNDS_DEFAULT, LOOP_TARGET_SCORE_DEFAULT, LOOP_TARGET_SCORE_MAX, LOOP_TARGET_SCORE_MIN, MAX_LOOP_DECISION_NOTE_CHARS, MAX_LOOP_FOCUS_CHARS, MAX_LOOP_ROUNDS, MIN_LOOP_ROUNDS } from "./contracts.generated";
import type { LoopArtifactKind, LoopRoundView, LoopScoreCard, LoopSnapshot, LoopTestReport, SessionPhase } from "./contracts.generated";
import { clampInt, isKnownValue } from "./loopViewGuards";
import { ARTIFACT_TITLES, LOOP_PHASES, VERDICT_LABELS, statusLabel, verdictLabel } from "./loopViewLabels";

// --------------------------------------------------------------------------- //

export interface DecisionOptionState {
  enabled: boolean;
  reason: string;
}

export interface DecisionAvailability {
  awaiting: boolean;
  iterate: DecisionOptionState;
  ship: DecisionOptionState;
  stop: DecisionOptionState;
}

/**
 * 三个决策按钮的可用性：
 * - 只有 `awaiting_decision` 才能决策；
 * - 会话阶段必须是 brainstorming / audit_completed（与后端
 *   backend/domain/state_machine.py:42 的 ACTION_PHASES[loop_decision] 对齐），
 *   审计进行中时按钮禁用并给出原因，避免「可点但必被 INVALID_REQUEST」；
 * - `iterate` 还要求 current_round < max_rounds（与后端 LOOP_ROUNDS_EXHAUSTED 对齐）；
 * - ship / stop 在等待决策且阶段允许时始终可点。
 */
export function decisionAvailability(
  snapshot: LoopSnapshot | null | undefined,
  phase?: SessionPhase | null
): DecisionAvailability {
  if (!snapshot) {
    const reason = "闭环尚未启动";
    return {
      awaiting: false,
      iterate: { enabled: false, reason },
      ship: { enabled: false, reason },
      stop: { enabled: false, reason },
    };
  }
  if (snapshot.status !== "awaiting_decision") {
    const reason =
      snapshot.status === "running"
        ? "当前轮仍在执行，暂不能决策"
        : "闭环已结束，无需再决策";
    return {
      awaiting: false,
      iterate: { enabled: false, reason },
      ship: { enabled: false, reason },
      stop: { enabled: false, reason },
    };
  }
  const exhausted = snapshot.current_round >= snapshot.max_rounds;
  if (phase && !(LOOP_PHASES as readonly string[]).includes(phase)) {
    const reason =
      phase === "auditing"
        ? "审计进行中，请先在审计页结束审计，再继续迭代/交付/停止"
        : "当前阶段不能决策，请回到脑暴或结束审计";
    return {
      awaiting: true,
      iterate: { enabled: false, reason },
      ship: { enabled: false, reason },
      stop: { enabled: false, reason },
    };
  }
  return {
    awaiting: true,
    iterate: exhausted
      ? {
          enabled: false,
          reason: `轮次已用尽（${snapshot.current_round}/${snapshot.max_rounds}），只能交付或停止`,
        }
      : { enabled: true, reason: "" },
    ship: { enabled: true, reason: "" },
    stop: { enabled: true, reason: "" },
  };
}

/** 决策备注：去掉首尾空白并截断到契约上限，避免超长请求。 */
export function normalizeDecisionNote(note: string | null | undefined): string {
  if (!note) return "";
  return note.trim().slice(0, MAX_LOOP_DECISION_NOTE_CHARS);
}

// --------------------------------------------------------------------------- //
// 阻塞项 / 错误文案
// --------------------------------------------------------------------------- //

export function blockerList(blockers: readonly string[] | null | undefined): string[] {
  if (!blockers) return [];
  return blockers.filter((item) => typeof item === "string" && item.trim().length > 0);
}

/** 阻塞项摘要；没有阻塞项时明确说「暂无阻塞项」，不留空白。 */
export function blockerText(blockers: readonly string[] | null | undefined): string {
  const items = blockerList(blockers);
  if (items.length === 0) return "暂无阻塞项";
  return `共 ${items.length} 个阻塞项：${items.join("；")}`;
}

const LOOP_ERROR_TEXT: Record<string, string> = {
  LOOP_ACTIVE: "已有进行中的闭环，正在切换到该闭环",
  LOOP_NOT_AWAITING_DECISION: "闭环当前不在决策阶段，请刷新后重试",
  LOOP_ROUNDS_EXHAUSTED: "轮次已用尽，只能交付或停止",
  LOOP_CLAIMED: "该轮闭环已被其他任务领取，请稍后刷新",
  LOOP_VERSION_CONFLICT: "闭环状态已在别处更新，请刷新后重试",
  INVALID_REQUEST: "当前阶段不能执行该决策，请先结束审计或回到脑暴阶段",
  VERSION_CONFLICT: "内容已在别处更新，请刷新后重试",
  NOT_FOUND: "闭环不存在或已删除",
  FORBIDDEN: "没有权限查看该闭环",
  NETWORK_ERROR: "网络连接失败，请检查网络后重试",
  TIMEOUT: "请求超时，请稍后重试",
};

export function loopErrorText(code: string | null | undefined, message?: string | null): string {
  if (code && LOOP_ERROR_TEXT[code]) return LOOP_ERROR_TEXT[code];
  const trimmed = (message ?? "").trim();
  if (trimmed) return trimmed;
  return "操作失败，请稍后重试";
}

// --------------------------------------------------------------------------- //
// 产物 Tab
// --------------------------------------------------------------------------- //

export interface ArtifactTabState {
  kind: LoopArtifactKind;
  title: string;
  available: boolean;
}

/**
 * 本轮五类产物的固定顺序。
 *
 * `sandbox_run` 是第 38 批新增的「执行记录」产物，由沙箱面板单独展示，
 * 不属于闭环五阶段的结构化产物，因此不进入 Tab。
 */
const ROUND_ARTIFACT_KINDS: LoopArtifactKind[] = [
  "mvp_spec",
  "validation",
  "prototype",
  "test_report",
  "scorecard",
];

/** 五类产物 Tab 是否已有内容：看快照里的产物对象，或本轮 artifacts 列表。 */
export function artifactTabs(
  snapshot: LoopSnapshot | null | undefined,
  round?: LoopRoundView | null
): ArtifactTabState[] {
  const present = new Set<LoopArtifactKind>();
  if (snapshot) {
    if (snapshot.mvp_spec) present.add("mvp_spec");
    if (snapshot.validation) present.add("validation");
    if (snapshot.prototype) present.add("prototype");
    if (snapshot.test_report) present.add("test_report");
    if (snapshot.scorecard) present.add("scorecard");
  }
  for (const artifact of round?.artifacts ?? []) present.add(artifact.kind);
  return ROUND_ARTIFACT_KINDS.map((kind) => ({
    kind,
    title: ARTIFACT_TITLES[kind],
    available: present.has(kind),
  }));
}

export function defaultArtifactTab(
  snapshot: LoopSnapshot | null | undefined,
  round?: LoopRoundView | null
): LoopArtifactKind {
  const tabs = artifactTabs(snapshot, round);
  const firstAvailable = tabs.find((tab) => tab.available);
  return firstAvailable ? firstAvailable.kind : "mvp_spec";
}

export function hasArtifact(snapshot: LoopSnapshot | null | undefined, kind: LoopArtifactKind): boolean {
  return artifactTabs(snapshot).some((tab) => tab.kind === kind && tab.available);
}

export function formatBytes(size: number | null | undefined): string {
  const bytes = typeof size === "number" && Number.isFinite(size) ? Math.max(0, size) : 0;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** 时间戳展示：按用户本地时区格式化到分钟，避免把 UTC ISO 原文当本地时间。 */
export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
    hour12: false,
  }).format(date);
}

// --------------------------------------------------------------------------- //
// 启动表单
// --------------------------------------------------------------------------- //

export interface StartLoopFormInput {
  scope?: string | null;
  maxRounds?: number | string | null;
  targetScore?: number | string | null;
  focus?: string | null;
}

export interface StartLoopFormResult {
  ok: boolean;
  scope: "mvp" | "optimize";
  max_rounds: number;
  target_score: number;
  focus: string;
  error: string | null;
}

function toInteger(value: number | string | null | undefined, fallback: number): number {
  if (typeof value === "number" && Number.isFinite(value)) return Math.round(value);
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return Math.round(parsed);
  }
  return fallback;
}

/** 启动表单归一化：轮次 1..5、目标分 60..100、聚焦说明 ≤2000 字。 */
export function validateStartForm(input: StartLoopFormInput): StartLoopFormResult {
  const scope = input.scope === "optimize" ? "optimize" : "mvp";
  const maxRounds = clampInt(toInteger(input.maxRounds, LOOP_ROUNDS_DEFAULT), MIN_LOOP_ROUNDS, MAX_LOOP_ROUNDS);
  const targetScore = clampInt(
    toInteger(input.targetScore, LOOP_TARGET_SCORE_DEFAULT),
    LOOP_TARGET_SCORE_MIN,
    LOOP_TARGET_SCORE_MAX
  );
  const focus = typeof input.focus === "string" ? input.focus.trim() : "";
  const tooLong = focus.length > MAX_LOOP_FOCUS_CHARS;
  return {
    ok: !tooLong,
    scope,
    max_rounds: maxRounds,
    target_score: targetScore,
    focus,
    error: tooLong ? `聚焦说明最多 ${MAX_LOOP_FOCUS_CHARS} 字` : null,
  };
}

// --------------------------------------------------------------------------- //
// 页面入口状态
// --------------------------------------------------------------------------- //

export function canStartLoopPhase(phase: string | null | undefined): boolean {
  return isKnownValue(LOOP_PHASES, phase);
}

export function shouldShowLoopEntry(input: {
  v2Phase?: string | null;
  legacyMode: boolean;
}): boolean {
  if (input.legacyMode) return false;
  return canStartLoopPhase(input.v2Phase ?? null);
}

export interface LoopEntryInput {
  sessionLoading: boolean;
  /**
   * 会话快照是否已加载（DX-02）。缺省视为 true（保持旧调用语义）；
   * 显式 false 表示「会话已读完但仍然没有快照」——这是读取失败，不是阶段不满足。
   */
  sessionLoaded?: boolean;
  /**
   * 会话读取失败：sessionSettled && !sessionView && !sessionLoading（DX-R3-03）。
   * 与 sessionLoaded 拆开，避免把「加载中」也误判成读取失败。
   */
  sessionLoadFailed?: boolean;
  sessionPhase?: string | null;
  legacyMode: boolean;
  loop: LoopSnapshot | null;
  loopLoading: boolean;
  loopError?: { message: string; notFound?: boolean } | null;
}

export interface LoopEntryState {
  showLoading: boolean;
  showGate: boolean;
  gateText: string;
  showStartPanel: boolean;
  showLoop: boolean;
  showLoadError: boolean;
  loadErrorText: string;
}

/** 决定 Loop 页面首屏渲染哪一块：加载中 / 阶段不允许 / 加载失败 / 启动表单 / 闭环主体。 */
export function resolveLoopEntryState(input: LoopEntryInput): LoopEntryState {
  const loading = {
    showLoading: true,
    showGate: false,
    gateText: "",
    showStartPanel: false,
    showLoop: false,
    showLoadError: false,
    loadErrorText: "",
  };
  if (input.legacyMode) {
    return {
      ...loading,
      showLoading: false,
      showGate: true,
      gateText: "旧版会话不支持闭环工作室",
    };
  }
  if (input.loop) {
    return { ...loading, showLoading: false, showLoop: true };
  }
  if (input.loopLoading) return loading;
  // 会话尚未加载时 phase 一定是 null，不能据此判定「阶段不允许」；
  // 否则首屏会先闪一块「暂不可用」，文案却还是「正在加载会话…」。
  if (input.sessionLoading) return loading;
  // 会话数据缺失 ≠ 阶段不满足：读取失败时必须给「重试」入口，否则用户永远无法恢复（DX-02）
  // DX-R3-03：优先用显式的 sessionLoadFailed；旧调用仍兼容 sessionLoaded === false
  if (input.sessionLoadFailed ?? input.sessionLoaded === false) {
    return {
      ...loading,
      showLoading: false,
      showLoadError: true,
      loadErrorText: "会话状态读取失败，请重试",
    };
  }
  if (!canStartLoopPhase(input.sessionPhase ?? null)) {
    return {
      ...loading,
      showLoading: false,
      showGate: true,
      gateText: "需要先完成头脑风暴或审计，才能开启闭环工作室",
    };
  }
  if (input.loopError) {
    if (input.loopError.notFound) {
      return {
        ...loading,
        showLoading: false,
        showStartPanel: true,
        loadErrorText: "闭环不存在或已删除，可重新启动",
      };
    }
    return {
      ...loading,
      showLoading: false,
      showLoadError: true,
      loadErrorText: errorMessage(input.loopError),
    };
  }
  return { ...loading, showLoading: false, showStartPanel: true };
}

/** 顶部状态条文案。 */
export function loopStatusText(snapshot: LoopSnapshot | null | undefined): string {
  if (!snapshot) return "未启动";
  return statusLabel(snapshot.status);
}

/**
 * 轮次失败后是否可重试本轮（PRD-07）。
 * 后端 retry_run 只接受 loop.status ∈ {running, failed} 且 loop.latest_run_id 指向失败 Run
 * （backend/services/command_service.py retry_run），因此这里必须同时满足两个条件。
 */
export function canRetryLoopRound(snapshot: LoopSnapshot | null | undefined): boolean {
  if (!snapshot) return false;
  if (snapshot.status !== "failed") return false;
  return Boolean(snapshot.latest_run_id);
}

/** 评分卡 verdict 展示文案；没有评分卡时明确「未评级」。 */
/**
 * 硬性封顶的解释文案：只有「硬性封顶」徽标而没有原因，用户无法判断该修什么（P2）。
 * 返回空串表示没有封顶或没有评分卡。
 */
export function scoreCapNotice(card: LoopScoreCard | null | undefined): string {
  if (!card || !card.hard_capped) return "";
  const blockers = (card.blockers ?? []).filter((item) => String(item ?? "").trim().length > 0);
  const verdict = String(card.verdict ?? "");
  if (blockers.length > 0) {
    return `因存在 ${blockers.length} 条阻塞项，总分按规则封顶（未达目标分不代表可交付）`;
  }
  if (verdict === "blocked" || verdict === "fail") {
    return "因存在未解决的阻塞项 / 致命问题，总分按规则封顶";
  }
  return "评分命中硬性规则（阻塞项或 P0 问题），总分被封顶";
}

export function scoreVerdictText(snapshot: LoopSnapshot | null | undefined): string {
  if (!snapshot || !snapshot.scorecard) return VERDICT_LABELS.pending;
  return verdictLabel(snapshot.scorecard.verdict);
}

export interface TestReportStats {
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  passRate: number;
}

export function testReportStats(report: LoopTestReport | null | undefined): TestReportStats {
  if (!report) return { total: 0, passed: 0, failed: 0, skipped: 0, passRate: 0 };
  const total = Math.max(0, report.total);
  return {
    total,
    passed: report.passed,
    failed: report.failed,
    skipped: report.skipped,
    passRate: total > 0 ? Math.round((report.passed / total) * 100) : 0,
  };
}
