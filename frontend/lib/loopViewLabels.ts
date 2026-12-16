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


import type { CheckResult, EffortSize, FeaturePriority, LoopArtifactKind, LoopDecisionKind, LoopScoreKey, LoopStage, LoopStageStatus, LoopStatus, LoopVerdict } from "./contracts.generated";

export const NOT_GENERATED = "未生成";

/** 允许开启/继续闭环的会话阶段（与 backend/domain/state_machine.py 一致）。 */
export const LOOP_PHASES = ["brainstorming", "audit_completed"] as const;

// --------------------------------------------------------------------------- //
// 文案表（全部中文；未知 key 一律回退原值，绝不显示 undefined）
// --------------------------------------------------------------------------- //

/** 闭环五阶段名与全站统一为「澄清 → 提问 → 推演 → 审计 → 闭环」（旧名「创意发散/假设验证/方案开发/测试验证/评分复盘」已废弃）。 */
export const STAGE_LABELS: Record<LoopStage, string> = {
  ideate: "澄清",
  validate: "提问",
  develop: "推演",
  test: "审计",
  evaluate: "闭环",
};

export const STAGE_HINTS: Record<LoopStage, string> = {
  ideate: "澄清目标，拆出可交付的功能清单",
  validate: "围绕关键假设与风险提问、找证据",
  develop: "推演方案，产出可运行的原型代码",
  test: "按用例执行审计并记录证据",
  evaluate: "七维评分并给出下一步闭环建议",
};

export const STAGE_STATUS_LABELS: Record<LoopStageStatus, string> = {
  pending: "待开始",
  running: "进行中",
  done: "已完成",
  failed: "失败",
  skipped: "已跳过",
};

export const LOOP_STATUS_LABELS: Record<LoopStatus, string> = {
  running: "进行中",
  awaiting_decision: "等待决策",
  shipped: "已交付",
  stopped: "已停止",
  failed: "失败",
};

export const ROUND_STATUS_LABELS: Record<"running" | "done" | "failed", string> = {
  running: "进行中",
  done: "已完成",
  failed: "失败",
};

export const VERDICT_LABELS: Record<LoopVerdict, string> = {
  pending: "待评级",
  pass: "通过",
  iterate: "需迭代",
  blocked: "受阻",
};

export const SCOPE_LABELS: Record<"mvp" | "optimize", string> = {
  mvp: "MVP 闭环",
  optimize: "优化闭环",
};

export const DECISION_LABELS: Record<LoopDecisionKind, string> = {
  iterate: "继续迭代",
  ship: "交付",
  stop: "停止",
};

export const ARTIFACT_TITLES: Record<LoopArtifactKind, string> = {
  mvp_spec: "MVP 规格",
  validation: "假设检验",
  prototype: "原型代码",
  test_report: "测试报告",
  scorecard: "评分卡",
  sandbox_run: "执行记录",
};

export const SCORE_LABELS: Record<LoopScoreKey, string> = {
  functionality: "功能可用性",
  feasibility: "技术可行性",
  user_value: "用户价值",
  risk: "风险与验证",
  delivery: "交付完整度",
  testability: "可测试性",
  docs: "文档与交接",
};

export const PRIORITY_LABELS: Record<FeaturePriority, string> = {
  must: "必须",
  should: "应该",
  could: "可选",
};

export const EFFORT_LABELS: Record<EffortSize, string> = {
  S: "小",
  M: "中",
  L: "大",
};

export const CHECK_RESULT_LABELS: Record<CheckResult, string> = {
  unknown: "待验证",
  pass: "通过",
  fail: "未通过",
};

export const TEST_CASE_STATUS_LABELS: Record<"untested" | "passed" | "failed" | "skipped", string> = {
  untested: "未执行",
  passed: "通过",
  failed: "失败",
  skipped: "跳过",
};

// --------------------------------------------------------------------------- //
// 观感色板（只有语义色名，Tailwind 类名写在页面里，保证 content 扫描得到）
// --------------------------------------------------------------------------- //

export type Tone = "zinc" | "brand" | "emerald" | "amber" | "red";

export function loopStatusTone(status: LoopStatus): Tone {
  switch (status) {
    case "running":
      return "brand";
    case "awaiting_decision":
      return "amber";
    case "shipped":
      return "emerald";
    case "stopped":
      return "zinc";
    case "failed":
      return "red";
    default:
      return "zinc";
  }
}

export function stageStatusTone(status: LoopStageStatus): Tone {
  switch (status) {
    case "running":
      return "brand";
    case "done":
      return "emerald";
    case "failed":
      return "red";
    case "skipped":
      return "zinc";
    case "pending":
    default:
      return "zinc";
  }
}

export function verdictTone(verdict: LoopVerdict): Tone {
  switch (verdict) {
    case "pass":
      return "emerald";
    case "iterate":
      return "amber";
    case "blocked":
      return "red";
    case "pending":
    default:
      return "zinc";
  }
}

export function checkResultTone(result: CheckResult): Tone {
  switch (result) {
    case "pass":
      return "emerald";
    case "fail":
      return "red";
    case "unknown":
    default:
      return "zinc";
  }
}

export function testCaseStatusTone(status: string): Tone {
  switch (status) {
    case "passed":
      return "emerald";
    case "failed":
      return "red";
    case "skipped":
      return "zinc";
    case "untested":
    default:
      return "zinc";
  }
}

// --------------------------------------------------------------------------- //
// 标签函数
// --------------------------------------------------------------------------- //

export function stageLabel(stage: string | null | undefined): string {
  if (!stage) return "未知阶段";
  return (STAGE_LABELS as Record<string, string>)[stage] ?? stage;
}

export function stageHint(stage: string | null | undefined): string {
  if (!stage) return "";
  return (STAGE_HINTS as Record<string, string>)[stage] ?? "";
}

export function stageStatusLabel(status: string | null | undefined): string {
  if (!status) return STAGE_STATUS_LABELS.pending;
  return (STAGE_STATUS_LABELS as Record<string, string>)[status] ?? status;
}

export function statusLabel(status: string | null | undefined): string {
  if (!status) return "未知状态";
  return (LOOP_STATUS_LABELS as Record<string, string>)[status] ?? status;
}

export function roundStatusLabel(status: string | null | undefined): string {
  if (!status) return ROUND_STATUS_LABELS.running;
  return (ROUND_STATUS_LABELS as Record<string, string>)[status] ?? status;
}

export function verdictLabel(verdict: string | null | undefined): string {
  if (!verdict) return VERDICT_LABELS.pending;
  return (VERDICT_LABELS as Record<string, string>)[verdict] ?? verdict;
}

export function scopeLabel(scope: string | null | undefined): string {
  if (!scope) return SCOPE_LABELS.mvp;
  return (SCOPE_LABELS as Record<string, string>)[scope] ?? scope;
}

export function decisionLabel(decision: string | null | undefined): string {
  if (!decision) return "";
  return (DECISION_LABELS as Record<string, string>)[decision] ?? decision;
}

export function artifactTitle(kind: string | null | undefined): string {
  if (!kind) return "产物";
  return (ARTIFACT_TITLES as Record<string, string>)[kind] ?? kind;
}

export function scoreKeyLabel(key: string | null | undefined): string {
  if (!key) return "未知维度";
  return (SCORE_LABELS as Record<string, string>)[key] ?? key;
}

export function priorityLabel(priority: string | null | undefined): string {
  if (!priority) return PRIORITY_LABELS.should;
  return (PRIORITY_LABELS as Record<string, string>)[priority] ?? priority;
}

export function effortLabel(effort: string | null | undefined): string {
  if (!effort) return "M";
  const label = (EFFORT_LABELS as Record<string, string>)[effort];
  return label ? `${effort}（${label}）` : effort;
}

export function checkResultLabel(result: string | null | undefined): string {
  if (!result) return CHECK_RESULT_LABELS.unknown;
  return (CHECK_RESULT_LABELS as Record<string, string>)[result] ?? result;
}

export function testCaseStatusLabel(status: string | null | undefined): string {
  if (!status) return TEST_CASE_STATUS_LABELS.untested;
  return (TEST_CASE_STATUS_LABELS as Record<string, string>)[status] ?? status;
}

// --------------------------------------------------------------------------- //
// 防御性归一化工具
// --------------------------------------------------------------------------- //
