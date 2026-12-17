"use strict";

/**
 * Round159 交付单（lib/deliveryNote.ts）测试。
 *
 * 交付单完全由闭环快照拼装：文件名要安全、内容覆盖五类产物、
 * 缺失产物必须明确写「未生成」而不是拿模板话术凑数。
 */

const { test } = require("node:test");
const assert = require("node:assert/strict");

const note = require("../node_modules/.cache/test-build/lib/deliveryNote.js");

function loop(overrides = {}) {
  return {
    loop_id: "d505ab0f290b4e85933b27800f38bba6",
    session_id: "98299fc66aee4fd6911fa89ccf83a9a1",
    status: "shipped",
    current_round: 1,
    max_rounds: 3,
    target_score: 80,
    updated_at: "2026-12-17T06:00:00+00:00",
    mvp_spec: {
      title: "轻量记账",
      summary: "给自由职业者的极简记账工具。",
      features: [
        { priority: "must", title: "手动记账", description: "输入金额与分类", acceptance: "3 秒内记一笔" },
        { priority: "should", title: "月度汇总", description: "按分类汇总", acceptance: "首页可见" },
      ],
      assumptions: [{ statement: "用户愿意每天记账", risk: "坚持度", verification: "7 日留存" }],
      not_in_scope: ["多币种"],
    },
    validation: {
      summary: "假设基本成立。",
      checks: [
        { question: "目标用户会每天记账吗？", result: "pass", notes: "访谈 5 人" },
        { question: "愿意为汇总付费吗？", result: "partial", notes: "" },
      ],
      unknowns: ["长期留存"],
    },
    prototype: {
      title: "记账原型",
      summary: "单页原型。",
      entry_file: "index.html",
      run_command: "open index.html",
      files: [{ path: "index.html", content: "<html/>" }],
      limitations: "未接后端",
      requires_human_build: false,
    },
    test_report: {
      total: 6,
      passed: 5,
      failed: 1,
      skipped: 0,
      simulated: false,
      cases: [
        { name: "记一笔", passed: true },
        { name: "删一笔", passed: true },
        { name: "按月汇总", passed: true },
        { name: "分类筛选", passed: true },
        { name: "空账本", passed: true },
        { name: "跨月边界", passed: false },
      ],
      notes: "一条失败为汇总边界",
    },
    scorecard: {
      total: 84,
      verdict: "go",
      hard_capped: false,
      dimensions: [{ key: "需求", score: 20, max: 25, reason: "证据充分" }],
      blockers: ["支付未验证"],
      highlights: ["场景具体"],
      next_actions: ["先做 5 人试用"],
      generated_by: "model",
    },
    ...overrides,
  };
}

test("文件名去掉路径分隔符与控制字符，日期为 YYYYMMDD", () => {
  const stamp = new Date(2026, 11, 17);
  assert.equal(note.deliveryNoteFileName("轻量记账", stamp), "交付单-轻量记账-20261217.md");
  const unsafe = note.deliveryNoteFileName('a/b\\c:d*e?f"g<h>i|j', stamp);
  assert.ok(unsafe.startsWith("交付单-"), unsafe);
  assert.ok(unsafe.endsWith("-20261217.md"), unsafe);
  assert.ok(!/[\\/:*?"<>|]/.test(unsafe), unsafe);
  assert.ok(note.deliveryNoteFileName("   ", stamp) === "交付单-未命名议题-20261217.md");
  assert.ok(note.deliveryNoteFileName("x".repeat(80), stamp).length < 60);
});

test("交付摘要按已生成产物计数，缺失的不凑数", () => {
  assert.deepEqual(note.deliveryDigest(loop()), [
    "MVP 2 项功能",
    "验证 2 条（1 通过）",
    "测试 5/6 通过",
    "评分 84/100",
  ]);
  assert.deepEqual(note.deliveryDigest(loop({ mvp_spec: null, validation: null, scorecard: null })), [
    "测试 5/6 通过",
  ]);
  assert.deepEqual(
    note.deliveryDigest(loop({ test_report: { ...loop().test_report, simulated: true } }))[2],
    "测试 5/6 通过（模拟）"
  );
});

test("交付单覆盖五类产物与来源链接", () => {
  const md = note.buildDeliveryNoteMarkdown({
    sessionId: "98299fc66aee4fd6911fa89ccf83a9a1",
    problemStatement: "自由职业者记账太麻烦",
    loop: loop(),
  });
  assert.ok(md.startsWith("# 交付单：自由职业者记账太麻烦"), md.slice(0, 60));
  assert.ok(md.includes("d505ab0f"), "闭环短 id");
  assert.ok(md.includes("第 1/3 轮"));
  assert.ok(md.includes("评分：84/100"));
  for (const heading of ["## 交付内容", "### 1. MVP 方案", "### 2. 验证结论", "### 3. 原型", "### 4. 测试报告", "### 5. 评分卡"]) {
    assert.ok(md.includes(heading), heading);
  }
  assert.ok(md.includes("手动记账"));
  assert.ok(md.includes("[must]"));
  assert.ok(md.includes("index.html"));
  assert.ok(md.includes("通过 5 / 失败 1 / 跳过 0 / 共 6"));
  assert.ok(md.includes("总分：84/100"));
  assert.ok(md.includes("先做 5 人试用"));
  assert.ok(md.includes("/session/98299fc66aee4fd6911fa89ccf83a9a1/report"));
  assert.ok(md.includes("/session/98299fc66aee4fd6911fa89ccf83a9a1/audit"));
  assert.ok(md.includes("/session/98299fc66aee4fd6911fa89ccf83a9a1/loop"));
  assert.ok(md.includes("未在真实环境验证前不要当作最终结论"));
});

test("缺失产物明确写未生成，不编造内容", () => {
  const md = note.buildDeliveryNoteMarkdown({
    sessionId: "s1",
    problemStatement: "",
    loop: loop({ mvp_spec: null, validation: null, prototype: null, test_report: null, scorecard: null }),
  });
  assert.ok(md.startsWith("# 交付单：未命名议题"));
  assert.equal((md.match(/未生成/g) || []).length, 5, md);
  assert.ok(!md.includes("MVP 方案："), "没有 mvp 时不能出现标题");
  assert.ok(md.includes("/session/s1/report"));
});

test("长清单截断并提示剩余条数", () => {
  const many = Array.from({ length: 12 }, (_, i) => `要点${i}`);
  const md = note.buildDeliveryNoteMarkdown({
    sessionId: "s1",
    problemStatement: "长清单",
    loop: loop({ validation: { ...loop().validation, unknowns: many }, mvp_spec: { ...loop().mvp_spec, assumptions: [] } }),
  });
  assert.ok(md.includes("另有 4 条"));
  assert.ok(!md.includes("要点10"));
});

test("版式：标题/小节之间有空行，原型标题与正文不粘连", () => {
  const md = note.buildDeliveryNoteMarkdown({ sessionId: "s1", problemStatement: "排版", loop: loop() });
  assert.ok(md.includes("### 3. 原型：记账原型\n\n单页原型。"), md);
  assert.ok(md.includes("### 4. 测试报告\n\n- 结果："), md);
  assert.ok(md.includes("## 交付内容\n\n### 1."), md);
  assert.ok(!/\n{3,}/.test(md.replace(/\n$/, "")), "不出现连续空行，也不丢失空行");
});
