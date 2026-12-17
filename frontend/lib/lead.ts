/**
 * 线性流程导航模型（Lead）。
 *
 * 一条线走到底：输入问题 → 澄清简报 → 八席讨论 → 产品画布 → 六维审计 → 闭环迭代 → 产品落地。
 * 页面只把 store 里的 v2Phase / 闭环状态 / 产物状态传进来，所有「当前第几步、下一步去哪儿」
 * 的判断都集中在这里，避免各页各写一套（Chrome 的营销锚点、报告页的「审一个新议题」等）。
 *
 * v2 的会话阶段只有 4 个值（clarifying / brainstorming / auditing / audit_completed）：
 * - 「产品画布」由产物状态推导：brainstorming 且已产出 product_state → 画布步；
 * - 「闭环迭代 / 产品落地」由 LoopSnapshot.status 推导：audit_completed 时进入闭环步，
 *   shipped 时进入最后的「产品落地」步。
 *
 * 纯函数，不读 store，便于 node --test 覆盖。
 */

import type { SessionPhase } from "./contracts.generated";
import type { LoopStatus } from "./contracts.loop.generated";

export const LEAD_STAGES = [
  "input",
  "clarify",
  "brainstorm",
  "canvas",
  "audit",
  "loop",
  "ship",
] as const;

export type LeadStage = (typeof LEAD_STAGES)[number];

export const LEAD_LABELS: Record<LeadStage, string> = {
  input: "输入问题",
  clarify: "澄清简报",
  brainstorm: "八席讨论",
  canvas: "产品画布",
  audit: "六维审计",
  loop: "闭环迭代",
  ship: "产品落地",
};

export type LeadStepState = "done" | "current" | "todo";

export interface LeadStep {
  id: LeadStage;
  label: string;
  state: LeadStepState;
}

/**
 * 下一步按钮的意图：
 * - brief  聚焦简报卡/说明如何完成澄清（工作台内滚动，不跳页）
 * - input  聚焦输入框继续讨论（工作台内，不跳页）
 * - canvas 打开产品画布浮层（工作台内）
 * - audit  去六维审计页
 * - loop   去闭环工作台
 * - deliver 去闭环工作台看交付物
 * - loop-start 停在闭环启动页时，把「下一步」落在启动面板上（工作台内滚动）
 */
export type LeadIntent = "brief" | "input" | "canvas" | "audit" | "loop" | "deliver" | "loop-start";

export interface LeadNext {
  label: string;
  href?: string;
  intent: LeadIntent;
}

export interface Lead {
  stage: LeadStage;
  steps: LeadStep[];
  /** 当前步骤是否就是当前页面（避免「下一步」指向自己） */
  live: boolean;
  /** 下一步引导；landing 上为 null（由创建表单承担） */
  next: LeadNext | null;
  /** 闭环已交付（LoopStatus === "shipped"） */
  shipped: boolean;
  /** 已存在闭环（含已交付） */
  hasLoop: boolean;
}

export interface LeadInput {
  sessionId: string;
  v2Phase: SessionPhase | null;
  /** 当前闭环 id（sessionView.current_loop_id）；没有闭环传 null */
  currentLoopId: string | null;
  /** 当前闭环状态（store.loops / 闭环页快照）；尚未读取到时传 null */
  loopStatus: LoopStatus | null;
  /** 是否已有产品产物（claims/options/decisions/experiments/unresolved_issues 任一非空） */
  hasProduct: boolean;
  pathname: string;
  /** legacy 会话（旧四阶段）不趟这条线 */
  legacy: boolean;
  /** 当前在闭环启动页（尚未启动闭环）：下一步改为滚动到启动面板 */
  atLoopStart?: boolean;
}

function buildSteps(stage: LeadStage): LeadStep[] {
  const currentIndex = LEAD_STAGES.indexOf(stage);
  return LEAD_STAGES.map((id, index) => ({
    id,
    label: LEAD_LABELS[id],
    state: index < currentIndex ? "done" : index === currentIndex ? "current" : "todo",
  }));
}

/** 当前步骤序号（1 起）；找不到 current 时回落为最后一步。 */
export function leadStepNumber(lead: Lead): number {
  const index = lead.steps.findIndex((step) => step.state === "current");
  return index >= 0 ? index + 1 : lead.steps.length;
}

/** landing 的七步模型：停在第 1 步，没有「下一步」按钮（表单本身就是下一步）。 */
export function leadForLanding(): Lead {
  return {
    stage: "input",
    steps: buildSteps("input"),
    live: true,
    next: null,
    shipped: false,
    hasLoop: false,
  };
}

function nextFor(
  stage: LeadStage,
  base: string,
  hasLoop: boolean,
  loopStatus: LoopStatus | null,
  atLoopStart: boolean
): LeadNext | null {
  switch (stage) {
    case "input":
      return null;
    case "clarify":
      return { label: "完成澄清", intent: "brief" };
    case "brainstorm":
      return { label: "继续讨论", intent: "input" };
    case "canvas":
      return { label: "进入六维审计", href: `${base}/audit`, intent: "audit" };
    case "audit":
      return { label: "继续答题", href: `${base}/audit`, intent: "audit" };
    case "loop": {
      // 终态闭环不再劝「继续迭代」，改为回看记录。
      if (loopStatus === "failed" || loopStatus === "stopped") {
        return { label: "查看闭环记录", href: `${base}/loop`, intent: "deliver" };
      }
      if (!hasLoop && atLoopStart) {
        return { label: "启动闭环", intent: "loop-start" };
      }
      return hasLoop
        ? { label: "继续闭环迭代", href: `${base}/loop`, intent: "loop" }
        : { label: "进入闭环工作台", href: `${base}/loop`, intent: "loop" };
    }
    case "ship":
      return { label: "查看交付物", href: `${base}/loop`, intent: "deliver" };
    default:
      return null;
  }
}

/**
 * 由会话状态推导当前步骤与下一步。
 * 没有 v2Phase 或 legacy 会话时返回 null（页面不渲染进度条，避免给出假导航）。
 */
export function leadFromSession(input: LeadInput): Lead | null {
  if (input.legacy || !input.sessionId || !input.v2Phase) return null;

  const hasLoop = input.currentLoopId != null || input.loopStatus != null;
  const shipped = input.loopStatus === "shipped";
  let stage: LeadStage;

  switch (input.v2Phase) {
    case "clarifying":
      stage = "clarify";
      break;
    case "brainstorming":
      // 闭环可以在讨论过程中启动；一旦有闭环，就停在闭环步，不再假装还在讨论/画布。
      if (shipped) stage = "ship";
      else if (hasLoop) stage = "loop";
      else stage = input.hasProduct ? "canvas" : "brainstorm";
      break;
    case "auditing":
      stage = "audit";
      break;
    case "audit_completed":
      // 报告出来了：默认下一步是进入闭环；已有闭环则停在闭环步；已交付则到落地步。
      stage = shipped ? "ship" : "loop";
      break;
    default:
      stage = "brainstorm";
  }

  const base = `/session/${input.sessionId}`;
  const path = input.pathname || "";
  const onAuditPage = /\/audit\/?$/.test(path);
  const onLoopPage = /\/loop\/?$/.test(path);
  // 报告页是审计完成的落点：此时当前步已是闭环步，live=false，「下一步」正常指向闭环页。
  const live =
    (stage === "audit" && onAuditPage) || ((stage === "loop" || stage === "ship") && onLoopPage);

  return {
    stage,
    steps: buildSteps(stage),
    live,
    next: nextFor(stage, base, hasLoop, input.loopStatus, Boolean(input.atLoopStart)),
    shipped,
    hasLoop,
  };
}


/** v2 四阶段判定（历史/列表里的 phase 是 string，可能来自旧会话）。 */
const V2_PHASE_VALUES: readonly SessionPhase[] = [
  "clarifying",
  "brainstorming",
  "auditing",
  "audit_completed",
];

export function isV2Phase(value: string): value is SessionPhase {
  return (V2_PHASE_VALUES as readonly string[]).includes(value);
}

/**
 * 列表/历史抽屉里的会话（只有 phase，没有闭环/产物状态）→ 七步模型。
 * 旧四阶段（coach/brainstorm/interview/define）返回 null，由调用方显示旧徽标。
 */
export function leadForSummary(summary: { id: string; phase: string }): Lead | null {
  if (!isV2Phase(summary.phase)) return null;
  return leadFromSession({
    sessionId: summary.id,
    v2Phase: summary.phase,
    currentLoopId: null,
    loopStatus: null,
    hasProduct: false,
    pathname: "",
    legacy: false,
  });
}

/** 列表里的一句话阶段说明（旧四阶段也有可读回退）。 */
export function summaryStageText(phase: string): string {
  switch (phase) {
    case "clarifying":
      return "待确认简报";
    case "brainstorming":
      return "八席讨论";
    case "auditing":
      return "六维审计";
    case "audit_completed":
      return "闭环迭代";
    case "coach":
      return "梳理";
    case "brainstorm":
      return "脑暴";
    case "interview":
      return "面试";
    case "define":
      return "定义";
    default:
      return "会话";
  }
}
