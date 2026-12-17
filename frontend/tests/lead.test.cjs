"use strict";

/**
 * Round157 线性流程模型（lib/lead.ts）测试。
 *
 * 七步：输入问题 → 澄清简报 → 八席讨论 → 产品画布 → 六维审计 → 闭环迭代 → 产品落地。
 * v2 只有 4 个 phase，画布/闭环/落地由产物与 Loop 状态推导；这里逐条锁住
 * 「当前第几步、下一步做什么、点它去哪」，避免页面再各写一套跳转。
 */

const { test } = require("node:test");
const assert = require("node:assert/strict");

const lead = require("../node_modules/.cache/test-build/lib/lead.js");

function input(overrides = {}) {
  return {
    sessionId: "s1",
    v2Phase: "brainstorming",
    currentLoopId: null,
    loopStatus: null,
    hasProduct: false,
    pathname: "/session/s1",
    legacy: false,
    ...overrides,
  };
}

function states(result) {
  return result.steps.map((step) => step.state);
}

test("leadForLanding：停在输入问题，七步齐全，无下一步", () => {
  const result = lead.leadForLanding();
  assert.equal(result.stage, "input");
  assert.equal(result.next, null);
  assert.equal(result.live, true);
  assert.equal(result.steps.length, 7);
  assert.deepEqual(states(result), ["current", "todo", "todo", "todo", "todo", "todo", "todo"]);
  assert.equal(lead.leadStepNumber(result), 1);
  assert.deepEqual(result.steps.map((s) => s.id), [
    "input",
    "clarify",
    "brainstorm",
    "canvas",
    "audit",
    "loop",
    "ship",
  ]);
});

test("clarifying → 澄清简报；下一步聚焦简报（不跳页）", () => {
  const result = lead.leadFromSession(input({ v2Phase: "clarifying" }));
  assert.equal(result.stage, "clarify");
  assert.equal(result.live, false);
  assert.deepEqual(states(result), ["done", "current", "todo", "todo", "todo", "todo", "todo"]);
  assert.equal(result.next.label, "完成澄清");
  assert.equal(result.next.intent, "brief");
  assert.equal(result.next.href, undefined, "澄清在工作台内完成，不应跳到别的页面");
});

test("brainstorming 且尚无产物 → 八席讨论；下一步继续讨论", () => {
  const result = lead.leadFromSession(input({ v2Phase: "brainstorming", hasProduct: false }));
  assert.equal(result.stage, "brainstorm");
  assert.equal(result.next.label, "继续讨论");
  assert.equal(result.next.intent, "input");
  assert.equal(result.next.href, undefined);
});

test("brainstorming 且已有产物 → 产品画布；下一步进入审计", () => {
  const result = lead.leadFromSession(input({ v2Phase: "brainstorming", hasProduct: true }));
  assert.equal(result.stage, "canvas");
  assert.equal(lead.leadStepNumber(result), 4);
  assert.deepEqual(states(result), ["done", "done", "done", "current", "todo", "todo", "todo"]);
  assert.equal(result.next.label, "进入六维审计");
  assert.equal(result.next.href, "/session/s1/audit");
  assert.equal(result.next.intent, "audit");
});

test("auditing → 六维审计；在审计页 live；下一步继续答题", () => {
  const onAudit = lead.leadFromSession(
    input({ v2Phase: "auditing", pathname: "/session/s1/audit", hasProduct: true })
  );
  assert.equal(onAudit.stage, "audit");
  assert.equal(onAudit.live, true);
  assert.equal(onAudit.next.label, "继续答题");
  assert.equal(onAudit.next.href, "/session/s1/audit");
  const onWorkbench = lead.leadFromSession(
    input({ v2Phase: "auditing", pathname: "/session/s1", hasProduct: true })
  );
  assert.equal(onWorkbench.live, false);
});

test("audit_completed 无闭环 → 闭环迭代；下一步进入闭环工作台", () => {
  const result = lead.leadFromSession(
    input({ v2Phase: "audit_completed", pathname: "/session/s1/report", hasProduct: true })
  );
  assert.equal(result.stage, "loop");
  assert.equal(result.hasLoop, false);
  assert.equal(result.shipped, false);
  assert.equal(result.live, false, "报告页不是闭环页，下一步按钮必须可点");
  assert.deepEqual(states(result), ["done", "done", "done", "done", "done", "current", "todo"]);
  assert.equal(result.next.label, "进入闭环工作台");
  assert.equal(result.next.href, "/session/s1/loop");
  assert.equal(result.next.intent, "loop");
});

test("已有闭环且未交付 → 闭环迭代；下一步继续闭环迭代；闭环页 live", () => {
  const result = lead.leadFromSession(
    input({
      v2Phase: "audit_completed",
      currentLoopId: "loop_1",
      loopStatus: "awaiting_decision",
      pathname: "/session/s1/loop",
      hasProduct: true,
    })
  );
  assert.equal(result.stage, "loop");
  assert.equal(result.hasLoop, true);
  assert.equal(result.shipped, false);
  assert.equal(result.live, true);
  assert.equal(result.next.label, "继续闭环迭代");
  assert.equal(result.next.href, "/session/s1/loop");
});

test("shipped → 产品落地（最后一步）；下一步查看交付物", () => {
  const result = lead.leadFromSession(
    input({
      v2Phase: "audit_completed",
      currentLoopId: "loop_1",
      loopStatus: "shipped",
      pathname: "/session/s1/loop",
      hasProduct: true,
    })
  );
  assert.equal(result.stage, "ship");
  assert.equal(result.shipped, true);
  assert.equal(result.live, true);
  assert.deepEqual(states(result), ["done", "done", "done", "done", "done", "done", "current"]);
  assert.equal(result.next.label, "查看交付物");
  assert.equal(result.next.intent, "deliver");
  assert.equal(result.next.href, "/session/s1/loop");
});

test("闭环启动页（无闭环）→ 下一步启动闭环：页内滚动，不给空跳转", () => {
  const result = lead.leadFromSession(
    input({
      v2Phase: "audit_completed",
      pathname: "/session/s1/loop",
      hasProduct: true,
      atLoopStart: true,
    })
  );
  assert.equal(result.stage, "loop");
  assert.equal(result.next.label, "启动闭环");
  assert.equal(result.next.intent, "loop-start");
  assert.equal(result.next.href, undefined);
});

test("闭环终态（failed/stopped）→ 回看记录，不再劝继续迭代", () => {
  const stopped = lead.leadFromSession(
    input({
      v2Phase: "audit_completed",
      currentLoopId: "loop_1",
      loopStatus: "stopped",
      pathname: "/session/s1",
      hasProduct: true,
    })
  );
  assert.equal(stopped.next.label, "查看闭环记录");
  assert.equal(stopped.next.intent, "deliver");
  assert.equal(stopped.next.href, "/session/s1/loop");
});

test("legacy 会话 / 缺 phase / 缺 sessionId → 不渲染进度条（null），不给假导航", () => {
  assert.equal(lead.leadFromSession(input({ legacy: true })), null);
  assert.equal(lead.leadFromSession(input({ v2Phase: null })), null);
  assert.equal(lead.leadFromSession(input({ sessionId: "" })), null);
});

test("audit_completed 但还没读到 loopStatus：仍算闭环步，不误报已交付", () => {
  const result = lead.leadFromSession(
    input({ v2Phase: "audit_completed", currentLoopId: "loop_1", loopStatus: null, hasProduct: true })
  );
  assert.equal(result.stage, "loop");
  assert.equal(result.shipped, false);
  assert.equal(result.hasLoop, true);
});

test("leadForSummary：v2 阶段可推导下一步；旧四阶段不给假进度", () => {
  assert.equal(lead.leadForSummary({ id: "s1", phase: "clarifying" }).next.label, "完成澄清");
  assert.equal(lead.leadForSummary({ id: "s1", phase: "brainstorming" }).stage, "brainstorm");
  assert.equal(lead.leadForSummary({ id: "s1", phase: "auditing" }).next.href, "/session/s1/audit");
  assert.equal(lead.leadForSummary({ id: "s1", phase: "audit_completed" }).next.label, "进入闭环工作台");
  assert.equal(lead.leadForSummary({ id: "s1", phase: "coach" }), null);
  assert.equal(lead.leadForSummary({ id: "s1", phase: "define" }), null);
});

test("summaryStageText：四阶段与旧阶段都有中文，未知值兜底「会话」", () => {
  assert.equal(lead.summaryStageText("clarifying"), "待确认简报");
  assert.equal(lead.summaryStageText("brainstorming"), "八席讨论");
  assert.equal(lead.summaryStageText("auditing"), "六维审计");
  assert.equal(lead.summaryStageText("audit_completed"), "闭环迭代");
  assert.equal(lead.summaryStageText("coach"), "梳理");
  assert.equal(lead.summaryStageText("whatever"), "会话");
});

test("isV2Phase：只认四个 v2 阶段值", () => {
  for (const phase of ["clarifying", "brainstorming", "auditing", "audit_completed"]) {
    assert.equal(lead.isV2Phase(phase), true, phase);
  }
  for (const phase of ["coach", "brainstorm", "interview", "define", ""]) {
    assert.equal(lead.isV2Phase(phase), false, phase);
  }
});

test("LEAD_LABELS 与 LEAD_STAGES 一一对应，七个阶段名固定", () => {
  assert.equal(lead.LEAD_STAGES.length, 7);
  for (const stage of lead.LEAD_STAGES) {
    assert.ok(lead.LEAD_LABELS[stage], `缺少 ${stage} 的中文名`);
  }
  assert.deepEqual(lead.LEAD_STAGES.map((s) => lead.LEAD_LABELS[s]), [
    "输入问题",
    "澄清简报",
    "八席讨论",
    "产品画布",
    "六维审计",
    "闭环迭代",
    "产品落地",
  ]);
});

test("存在闭环但仍是 brainstorming：停在闭环步，不假装在讨论", () => {
  const running = lead.leadFromSession(
    input({
      v2Phase: "brainstorming",
      currentLoopId: "loop_1",
      loopStatus: "awaiting_decision",
      pathname: "/session/s1",
      hasProduct: true,
    })
  );
  assert.equal(running.stage, "loop");
  assert.equal(running.next.label, "继续闭环迭代");
  assert.equal(running.next.href, "/session/s1/loop");

  const shipped = lead.leadFromSession(
    input({
      v2Phase: "brainstorming",
      currentLoopId: "loop_1",
      loopStatus: "shipped",
      pathname: "/session/s1/loop",
      hasProduct: true,
    })
  );
  assert.equal(shipped.stage, "ship");
  assert.equal(shipped.next.label, "查看交付物");
});
