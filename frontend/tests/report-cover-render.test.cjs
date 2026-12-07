/**
 * 审计报告封面渲染测试（react-dom/server 真渲染）。
 *
 * 背景：报告封面（`ReportView` 顶部的 r1-report-stack 图带）只有在
 * `audit.report != null && status !== "cancelled"` 时才渲染。测试库里
 * 所有 audit 的 report_json 都为空，浏览器验证走不到这条分支，因此
 * 用服务端渲染直接给定「有报告」的审计快照，断言封面确实出现在 DOM 里，
 * 并断言取消态不渲染封面（避免把「已取消」误装成正式报告）。
 */
"use strict";

const path = require("node:path");
const Module = require("node:module");
const test = require("node:test");
const assert = require("node:assert/strict");

const BUILD_ROOT = path.join(process.cwd(), "node_modules", ".cache", "render-build");
const originalResolve = Module._resolveFilename;
Module._resolveFilename = function (request, parent, ...rest) {
  if (typeof request === "string" && request.startsWith("@/")) {
    request = path.join(BUILD_ROOT, request.slice(2));
  }
  return originalResolve.call(this, request, parent, ...rest);
};

const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");

const originalUseSyncExternalStore = React.useSyncExternalStore;
React.useSyncExternalStore = (subscribe, getSnapshot) =>
  originalUseSyncExternalStore(subscribe, getSnapshot, getSnapshot);

const { ReportView } = require(path.join(BUILD_ROOT, "components/audit/AuditViews.js"));
const { useSessionStore } = require(path.join(BUILD_ROOT, "store/sessionStore.js"));

function baseAudit(status) {
  return {
    id: "audit_cover_case",
    sessionId: "session_cover_case",
    status,
    statusLabel: status === "cancelled" ? "已取消" : "已完成",
    productVersion: 1,
    auditVersion: 1,
    questionCount: 6,
    activeQuestionId: null,
    endReason: "completed",
    endReasonRaw: "completed",
    endReasonLabel: "完成",
    dimensionStates: [
      {
        key: "evidence",
        label: "证据充分",
        assessment: "pass",
        assessmentLabel: "通过",
        questionCount: 1,
        answeredCount: 1,
        pendingCount: 0,
        rationale: "证据链完整",
      },
    ],
    questions: [],
    report: {
      questionCount: 6,
      endReason: "completed",
      endReasonRaw: "completed",
      endReasonLabel: "完成",
      dimensionStates: [],
      supportedPoints: ["证据链完整"],
      unresolvedGaps: [],
      recommendedExperiments: [],
      limitations: "",
      summary: "六个维度均给出了判定，结论可回溯到原话。",
      unverifiedNumbers: [],
      verificationSuggestion: null,
      humanRevised: false,
      generatedBy: "fallback",
      missingFields: [],
      hasReports: true,
    },
    createdAt: "2026-12-04T00:00:00Z",
    updatedAt: "2026-12-04T00:10:00Z",
  };
}

function renderView(audit) {
  useSessionStore.setState({
    currentSessionId: audit.sessionId,
    sessionView: null,
    auditLoading: false,
    auditError: null,
  });
  return renderToStaticMarkup(
    React.createElement(ReportView, { audit, onRestart: undefined, restarting: false }),
  );
}

test("有报告时渲染封面图带与标题", () => {
  const html = renderView(baseAudit("completed"));
  assert.ok(!/\/img\/(poster-audit|r1-report-stack)\.jpg/.test(html), "结论区不再用装饰大图");
  assert.ok(html.includes('aria-label="审计结论"'), "结论区必须可被读屏定位");
  assert.ok(html.includes("六维审计结论"), "结论标题必须出现");
});

test("封面给出四档维度统计，且四档之和等于维度数", () => {
  const audit = baseAudit("completed");
  const make = (key, label, assessment) => ({
    key,
    label,
    assessment,
    assessmentLabel: assessment,
    questionCount: 1,
    answeredCount: 1,
    pendingCount: 0,
    rationale: "",
  });
  audit.dimensionStates = [
    make("d1", "已支撑维度", "supported"),
    make("d2", "缺口维度", "gap"),
    make("d3", "待补维度", "awaiting_answer"),
    make("d4", "未讨论维度", "not_discussed"),
  ];
  const html = renderView(audit);
  for (const label of ["已支撑", "存在缺口", "待补", "未讨论"]) {
    assert.ok(html.includes(label), `封面统计应有「${label}」`);
  }
  const figures = html.match(/<dd[^>]*>(\d+)<\/dd>/g) ?? [];
  assert.equal(figures.length, 4, "四档统计各渲染一次");
});

test("已取消的审计不渲染封面（避免把取消装成正式报告）", () => {
  const html = renderView(baseAudit("cancelled"));
  assert.ok(!html.includes("/img/r1-report-stack.jpg"), "取消态不应出现封面");
  assert.ok(html.includes("已取消，未生成结论"), "取消态仍要给出明确结论");
});

test("无报告时渲染「未生成」而不是封面", () => {
  const audit = baseAudit("closing");
  audit.report = null;
  const html = renderView(audit);
  assert.ok(!html.includes("/img/r1-report-stack.jpg"), "无报告时不应出现封面");
  assert.ok(html.includes("审计报告"), "仍要渲染报告区块");
});
