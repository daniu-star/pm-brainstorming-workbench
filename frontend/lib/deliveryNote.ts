/**
 * 交付单（Delivery Note）生成：把闭环五类产物整理成一份可导出的 Markdown。
 *
 * 只读取闭环快照里已经存在的数据（mvp_spec / validation / prototype / test_report / scorecard），
 * 不调用后端、不臆造内容；缺失的产物会在交付单里标「未生成」，而不是用模板话术补齐。
 */

import type { LoopSnapshot } from "@/lib/contracts.loop.generated";

export interface DeliveryNoteInput {
  sessionId: string;
  problemStatement: string;
  loop: LoopSnapshot;
}

/** 文件名里不能出现路径分隔符、控制字符与 Windows 保留字符。 */
function sanitizeNamePart(value: string, maxLength = 28): string {
  return value
    .replace(/[\u0000-\u001f\u007f]/g, "")
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLength)
    .trim();
}

export function deliveryNoteFileName(problemStatement: string, generatedAt: Date = new Date()): string {
  const date = [
    generatedAt.getFullYear(),
    String(generatedAt.getMonth() + 1).padStart(2, "0"),
    String(generatedAt.getDate()).padStart(2, "0"),
  ].join("");
  const topic = sanitizeNamePart(problemStatement) || "未命名议题";
  return `交付单-${topic}-${date}.md`;
}

/** 卡片上的一行交付摘要：条数、测试通过率、评分。 */
export function deliveryDigest(loop: LoopSnapshot): string[] {
  const digest: string[] = [];
  const spec = loop.mvp_spec;
  if (spec) digest.push(`MVP ${spec.features.length} 项功能`);
  const validation = loop.validation;
  if (validation) {
    const passed = validation.checks.filter((check) => check.result === "pass").length;
    digest.push(`验证 ${validation.checks.length} 条（${passed} 通过）`);
  }
  const report = loop.test_report;
  if (report) {
    const total = report.cases.length || report.total;
    digest.push(`测试 ${report.passed}/${total} 通过${report.simulated ? "（模拟）" : ""}`);
  }
  if (loop.scorecard) digest.push(`评分 ${loop.scorecard.total}/100`);
  return digest;
}

const MAX_LIST = 8;

function list<T>(items: T[] | undefined, format: (item: T) => string): string {
  const rows = (items ?? []).slice(0, MAX_LIST).map((item) => `- ${format(item)}`);
  if (!rows.length) return "- （本轮未生成）";
  const overflow = (items?.length ?? 0) - MAX_LIST;
  if (overflow > 0) rows.push(`- …另有 ${overflow} 条，见闭环产物面板`);
  return rows.join("\n");
}

function sectionMvp(loop: LoopSnapshot): string {
  const spec = loop.mvp_spec;
  if (!spec) return "### 1. MVP 方案\n\n未生成（本轮没有产出 mvp_spec）。";
  return [
    `### 1. MVP 方案：${spec.title || "未命名"}`,
    "",
    spec.summary || "（无摘要）",
    "",
    "功能清单：",
    list(spec.features, (feature) => `[${feature.priority}] ${feature.title} — ${feature.description}（验收：${feature.acceptance}）`),
    "",
    "关键假设：",
    list(spec.assumptions, (item) => `${item.statement}（风险：${item.risk}；验证：${item.verification}）`),
    "",
    "不在范围：",
    list(spec.not_in_scope, (item) => item),
  ].join("\n");
}

function sectionValidation(loop: LoopSnapshot): string {
  const validation = loop.validation;
  if (!validation) return "### 2. 验证结论\n\n未生成（本轮没有产出 validation）。";
  return [
    "### 2. 验证结论",
    "",
    validation.summary || "（无摘要）",
    "",
    "检查项：",
    list(validation.checks, (check) => `${check.question} → ${check.result}${check.notes ? `（${check.notes}）` : ""}`),
    "",
    "仍未验证：",
    list(validation.unknowns, (item) => item),
  ].join("\n");
}

function sectionPrototype(loop: LoopSnapshot): string {
  const prototype = loop.prototype;
  if (!prototype) return "### 3. 原型\n\n未生成（本轮没有产出 prototype）。";
  return [
    `### 3. 原型：${prototype.title || "未命名"}`,
    "",
    prototype.summary || "（无摘要）",
    "",
    `- 入口文件：\`${prototype.entry_file || "—"}\``,
    `- 运行命令：\`${prototype.run_command || "—"}\``,
    `- 文件：${prototype.files.length} 个${prototype.requires_human_build ? "（需要人工搭建）" : ""}`,
    prototype.limitations ? `- 限制：${prototype.limitations}` : "",
  ]
    .filter((line): line is string => line !== null && line !== undefined)
    .join("\n");
}

function sectionTestReport(loop: LoopSnapshot): string {
  const report = loop.test_report;
  if (!report) return "### 4. 测试报告\n\n未生成（本轮没有产出 test_report）。";
  return [
    "### 4. 测试报告",
    "",
    `- 结果：通过 ${report.passed} / 失败 ${report.failed} / 跳过 ${report.skipped} / 共 ${report.cases.length || report.total}`,
    `- 口径：${report.simulated ? "模拟执行（未在真实环境跑过）" : "真实执行"}`,
    report.notes ? `- 备注：${report.notes}` : "",
  ]
    .filter((line): line is string => line !== null && line !== undefined)
    .join("\n");
}

function sectionScorecard(loop: LoopSnapshot): string {
  const card = loop.scorecard;
  if (!card) return "### 5. 评分卡\n\n未生成（本轮没有产出 scorecard）。";
  return [
    "### 5. 评分卡",
    "",
    `- 总分：${card.total}/100（结论：${card.verdict}${card.hard_capped ? "，已触发硬性上限" : ""}）`,
    "",
    "七维得分：",
    list(card.dimensions, (dimension) => `${dimension.key} ${dimension.score}/${dimension.max} — ${dimension.reason}`),
    "",
    "阻塞项：",
    list(card.blockers, (item) => item),
    "",
    "亮点：",
    list(card.highlights, (item) => item),
    "",
    "下一步：",
    list(card.next_actions, (item) => item),
  ].join("\n");
}

export function buildDeliveryNoteMarkdown(input: DeliveryNoteInput): string {
  const { loop } = input;
  const base = input.sessionId ? `/session/${input.sessionId}` : "";
  const topic = input.problemStatement.trim() || "未命名议题";
  const digest = deliveryDigest(loop);
  const verdict = loop.scorecard?.total != null ? `${loop.scorecard.total}/100` : "未评分";

  const header = [
    `# 交付单：${topic}`,
    "",
    `- 会话：${input.sessionId || "—"}`,
    `- 闭环：${loop.loop_id.slice(0, 8)}（第 ${loop.current_round}/${loop.max_rounds} 轮，状态：${loop.status}）`,
    `- 评分：${verdict}`,
    `- 交付时间：${loop.updated_at || "—"}`,
    ...(digest.length ? [`- 摘要：${digest.join(" · ")}`] : []),
  ];

  const sources = [
    base ? `- 六维审计报告：${base}/report` : "",
    base ? `- 审计现场：${base}/audit` : "",
    base ? `- 闭环产物：${base}/loop` : "",
  ].filter((line) => line !== "");

  const parts: string[] = [
    header.join("\n"),
    "> 这份交付单由闭环快照生成；产物内容由模型产出，未在真实环境验证前不要当作最终结论。",
    "## 交付内容",
    sectionMvp(loop),
    sectionValidation(loop),
    sectionPrototype(loop),
    sectionTestReport(loop),
    sectionScorecard(loop),
    "## 附件与来源",
    sources.length ? sources.join("\n") : "- （未找到来源链接）",
  ];

  return `${parts.join("\n\n")}\n`;
}
