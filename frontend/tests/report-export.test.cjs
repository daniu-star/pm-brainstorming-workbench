/**
 * 报告导出（Markdown + JSON）纯函数测试。
 *
 * 导出是「报告能被带出去」的唯一通道：格式错了等于结论丢了。
 * 这里不测 DOM，只测产物内容与边界（缺失字段、竖线转义、空列表）。
 */
const test = require("node:test");
const assert = require("node:assert/strict");

const {
  REPORT_EXPORT_SCHEMA,
  REPORT_EXPORT_VERSION,
  buildReportMarkdown,
  buildReportPayload,
  reportExportFilename,
} = require("../node_modules/.cache/test-build/lib/reportExport.js");

const NOW = new Date("2026-12-05T08:30:00Z");

function dimension(overrides = {}) {
  return {
    key: "problem_validity",
    label: "问题有效性",
    assessment: "supported",
    assessmentLabel: "已支撑",
    rationale: "用户访谈 12 位，9 位愿意试用",
    askedCount: 2,
    answeredCount: 2,
    openIssueIds: [],
    ...overrides,
  };
}

function report(overrides = {}) {
  return {
    questionCount: 9,
    endReason: "completed",
    endReasonRaw: "completed",
    endReasonLabel: "已完成",
    dimensionStates: [
      dimension(),
      dimension({ key: "business_loop", label: "商业闭环", assessment: "gap", assessmentLabel: "存在缺口", openIssueIds: ["i1"], askedCount: 2, answeredCount: 1 }),
      dimension({ key: "execution_risk", label: "执行风险", assessment: "awaiting_answer", assessmentLabel: "待回答", askedCount: 1, answeredCount: 0 }),
    ],
    supportedPoints: ["用户在 3 天内完成首次配置"],
    unresolvedGaps: ["缺少付费意愿证据", "未做竞品价格对照"],
    recommendedExperiments: ["两周内做 5 人定价测试"],
    limitations: "样本以单一人群为主",
    summary: "整体可行，商业闭环需补证据。",
    unverifiedNumbers: ["18%", "12 位"],
    verificationSuggestion: "补上调研时间与样本来源",
    humanRevised: false,
    generatedBy: "model",
    missingFields: [],
    hasReports: true,
    ...overrides,
  };
}

const AUDIT = {
  id: "0ba9aa5ca2ba498c824d7ca6c550bd55",
  sessionId: "2e87b342dd6642dea4c02fa9699988a9",
  productVersion: 3,
  auditVersion: 1,
};

test("markdown 含标题、元信息、六维表与三个结论段", () => {
  const md = buildReportMarkdown(report(), AUDIT, NOW);
  assert.match(md, /^# 审计报告\n/);
  assert.match(md, /导出于|导出 · 2026-12-05T08:30:00Z/);
  assert.match(md, /\| 审计编号 \| 0ba9aa5c \|/);
  assert.ok(!md.includes("0ba9aa5ca2ba498c824d7ca6c550bd55"), "导出不应带完整审计 ID");
  assert.ok(!md.includes("2e87b342dd6642dea4c02fa9699988a9"), "导出不应带会话 ID");
  assert.ok(!md.includes("审计 ID"), "不再输出内部 ID 行");
  assert.match(md, /\| 产品版本 \| v3 \|/);
  assert.match(md, /\| 问题数 \| 9 \|/);
  assert.match(md, /\| 待答问题 \| 2 条 \|/); // (2-2)+(2-1)+(1-0)=2 → 校验口径
  assert.match(md, /^\| 问题有效性 \| 已支撑 \| 2 \| 2 \| 0 \| [^|]* \|$/m);
  assert.doesNotMatch(md, /^\| \|/m, "表格行不能有前置空单元格");
  assert.match(md, /## 已支撑结论\n\n- 用户在 3 天内完成首次配置/);
  assert.match(md, /## 未解决缺口\n\n- 缺少付费意愿证据\n- 未做竞品价格对照/);
  assert.match(md, /## 建议实验\n\n- 两周内做 5 人定价测试/);
  assert.match(md, /## 未验证数字\n\n- 18%\n- 12 位/);
  assert.match(md, /## 数字来源建议\n\n补上调研时间与样本来源/);
  assert.match(md, new RegExp(`schema ${REPORT_EXPORT_SCHEMA} v${REPORT_EXPORT_VERSION}`));
  assert.ok(md.endsWith("\n"));
});

test("markdown 转义竖线、压平换行，避免表格错位", () => {
  const md = buildReportMarkdown(
    report({
      dimensionStates: [dimension({ rationale: "证据 A | 证据 B\n第二行" })],
    }),
    AUDIT,
    NOW,
  );
  assert.match(md, /证据 A \\\| 证据 B 第二行/);
  assert.ok(!/\n第二行/.test(md));
});

test("空列表与缺失字段有明确占位，不抛错", () => {
  const md = buildReportMarkdown(
    report({
      supportedPoints: [],
      unresolvedGaps: [],
      recommendedExperiments: [],
      limitations: "",
      unverifiedNumbers: [],
      verificationSuggestion: null,
      missingFields: ["建议实验", "局限"],
      summary: "",
    }),
    AUDIT,
    NOW,
  );
  assert.match(md, /## 已支撑结论\n\n- 无/);
  assert.match(md, /## 摘要\n\n_报告未提供摘要_/);
  assert.match(md, /## 缺失字段\n\n- 建议实验\n- 局限/);
  assert.match(md, /无（报告未标注来源存疑的数字）/);
  assert.ok(!md.includes("## 数字来源建议"));
});

test("json payload 结构与字段一一对上", () => {
  const payload = buildReportPayload(report(), AUDIT, NOW);
  assert.equal(payload.schema, REPORT_EXPORT_SCHEMA);
  assert.equal(payload.version, REPORT_EXPORT_VERSION);
  assert.equal(payload.exportedAt, "2026-12-05T08:30:00Z");
  assert.equal(payload.audit.ref, "0ba9aa5c");
  assert.equal(payload.audit.id, undefined, "payload 不带完整审计 ID");
  assert.equal(payload.audit.sessionId, undefined, "payload 不带会话 ID");
  assert.equal(payload.audit.endReason, "completed");
  assert.equal(payload.report.dimensions.length, 3);
  assert.equal(payload.report.dimensions[1].openIssueIds[0], "i1");
  assert.deepEqual(payload.report.unverifiedNumbers, ["18%", "12 位"]);
  // JSON 必须能往返，且中文不被转义
  const round = JSON.parse(JSON.stringify(payload));
  assert.equal(round.report.summary, "整体可行，商业闭环需补证据。");
  assert.ok(JSON.stringify(payload).includes("商业闭环需补证据"));
});

test("正文里混入的 32 位内部 ID 会被脱敏，不随导出泄露", () => {
  const leak = "0ba9aa5ca2ba498c824d7ca6c550bd55";
  const md = buildReportMarkdown(
    report({
      summary: `关联记录 ${leak} 仍待补证`,
      supportedPoints: [`来源会话 ${leak}`],
      unresolvedGaps: [],
      recommendedExperiments: [],
      dimensionStates: [dimension({ rationale: `核验记录 ${leak}` })],
    }),
    AUDIT,
    NOW,
  );
  assert.ok(!md.includes(leak), "markdown 不得包含完整内部 ID");
  assert.ok(md.includes("[内部标识已省略]"));

  const payload = buildReportPayload(
    report({ summary: `关联记录 ${leak} 仍待补证` }),
    AUDIT,
    NOW,
  );
  const serialized = JSON.stringify(payload);
  assert.ok(!serialized.includes(leak), "JSON 导出不得包含完整内部 ID");
  assert.ok(serialized.includes("[内部标识已省略]"));
});

test("文件名可预测且区分格式", () => {
  // 文件名用本地时间戳（用户看到的是自己的钟点），因此这里按本机时区算期望值，
  // 不能写死 +08:00 的结果——CI 跑在 UTC 上会误报失败。
  const pad = (n) => String(n).padStart(2, "0");
  const localStamp =
    `${NOW.getFullYear()}${pad(NOW.getMonth() + 1)}${pad(NOW.getDate())}` +
    `-${pad(NOW.getHours())}${pad(NOW.getMinutes())}`;
  assert.equal(reportExportFilename(AUDIT, "md", NOW), `audit-report_0ba9aa5c_${localStamp}.md`);
  assert.equal(reportExportFilename(AUDIT, "json", NOW), `audit-report_0ba9aa5c_${localStamp}.json`);
  assert.equal(reportExportFilename({ id: "" }, "md", NOW), `audit-report_audit_${localStamp}.md`);
});
