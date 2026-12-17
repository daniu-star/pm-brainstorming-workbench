/**
 * 交付单（Delivery Note）生成：把闭环五类产物整理成一份可导出的 Markdown。
 *
 * 只读取闭环快照里已经存在的数据（mvp_spec / validation / prototype / test_report / scorecard），
 * 不调用后端、不臆造内容；缺失的产物会在交付单里标「未生成」，而不是用模板话术补齐。
 *
 * Round160：交付单从「只能下载的文件」变成「可预览、可复制、可打印」的交付物——
 * 同一份 Markdown 既能被剪贴板带走，也能被浏览器打印成 PDF；来源链接补上站点域名，
 * 导出后在飞书/Notion/邮件里仍然可点。
 */

import type { LoopSnapshot } from "@/lib/contracts.loop.generated";

export interface DeliveryNoteInput {
  sessionId: string;
  problemStatement: string;
  loop: LoopSnapshot;
  /** 站点根地址（如 https://www.brainstorming.top）；缺省时来源链接保持相对路径 */
  origin?: string;
}

/** 交付单的五个验收项：和闭环五类产物一一对应，只按快照里是否真的存在判定。 */
export type DeliveryChecklistId = "mvp" | "validation" | "prototype" | "test" | "scorecard";

export interface DeliveryChecklistItem {
  id: DeliveryChecklistId;
  label: string;
  ready: boolean;
}

const CHECKLIST_LABELS: Record<DeliveryChecklistId, string> = {
  mvp: "MVP 方案",
  validation: "验证结论",
  prototype: "原型",
  test: "测试报告",
  scorecard: "评分卡",
};

/** 交付验收清单：`ready=false` 表示该产物本轮没有产出，交付单里会写「未生成」。 */
export function deliveryChecklist(loop: LoopSnapshot): DeliveryChecklistItem[] {
  return [
    { id: "mvp", label: CHECKLIST_LABELS.mvp, ready: Boolean(loop.mvp_spec) },
    { id: "validation", label: CHECKLIST_LABELS.validation, ready: Boolean(loop.validation) },
    { id: "prototype", label: CHECKLIST_LABELS.prototype, ready: Boolean(loop.prototype) },
    { id: "test", label: CHECKLIST_LABELS.test, ready: Boolean(loop.test_report) },
    { id: "scorecard", label: CHECKLIST_LABELS.scorecard, ready: Boolean(loop.scorecard) },
  ];
}

export function deliveryReadiness(loop: LoopSnapshot): string {
  const items = deliveryChecklist(loop);
  const ready = items.filter((item) => item.ready).length;
  const missing = items.filter((item) => !item.ready).map((item) => item.label);
  return missing.length
    ? `${ready}/${items.length} 已生成（缺失：${missing.join("、")}）`
    : `${ready}/${items.length} 已生成`;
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

/** 来源链接：带上站点域名后，导出的文件在别处打开仍然可点。 */
function sourceLinks(input: DeliveryNoteInput): string[] {
  const base = input.sessionId ? `/session/${input.sessionId}` : "";
  const origin = (input.origin ?? "").replace(/\/+$/, "");
  const prefix = origin && base ? `${origin}${base}` : base;
  return [
    prefix ? `- 六维审计报告：${prefix}/report` : "",
    prefix ? `- 审计现场：${prefix}/audit` : "",
    prefix ? `- 闭环产物：${prefix}/loop` : "",
  ].filter((line) => line !== "");
}

export function buildDeliveryNoteMarkdown(input: DeliveryNoteInput): string {
  const { loop } = input;
  const topic = input.problemStatement.trim() || "未命名议题";
  const digest = deliveryDigest(loop);
  const verdict = loop.scorecard?.total != null ? `${loop.scorecard.total}/100` : "未评分";

  const header = [
    `# 交付单：${topic}`,
    "",
    `- 会话：${input.sessionId || "—"}`,
    `- 闭环：${loop.loop_id.slice(0, 8)}（第 ${loop.current_round}/${loop.max_rounds} 轮，状态：${loop.status}）`,
    `- 评分：${verdict}`,
    `- 交付就绪：${deliveryReadiness(loop)}`,
    `- 交付时间：${loop.updated_at || "—"}`,
    ...(digest.length ? [`- 摘要：${digest.join(" · ")}`] : []),
  ];

  const sources = sourceLinks(input);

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

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * 打印版交付单：一个独立的 HTML 文档（在新窗口打开后直接打印/另存为 PDF）。
 * 只做排版，不改内容；Markdown 原文整体放进 `<pre>`，中文换行与缩进都保留。
 */
export function buildDeliveryNotePrintHtml(title: string, markdown: string): string {
  const safeTitle = escapeHtml(title || "交付单");
  const safeBody = escapeHtml(markdown);
  return [
    "<!doctype html>",
    '<html lang="zh-CN">',
    "<head>",
    '<meta charset="utf-8">',
    "<title>" + safeTitle + "</title>",
    "<style>",
    ":root { color-scheme: light; }",
    "@page { margin: 18mm 16mm; }",
    "body { margin: 0; padding: 0; color: #1d1a16; background: #fff; font-family: 'Songti SC', 'Noto Serif CJK SC', 'Source Han Serif SC', serif; }",
    "h1 { margin: 0 0 14px; font-size: 20px; font-weight: 600; letter-spacing: .02em; }",
    "pre { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; font-family: 'SF Mono', 'Cascadia Mono', 'Consolas', monospace; font-size: 11.5px; line-height: 1.7; }",
    "footer { margin-top: 18px; padding-top: 8px; border-top: 1px solid #d8d2c8; color: #6b6459; font-size: 10.5px; }",
    "</style>",
    "</head>",
    "<body>",
    "<h1>" + safeTitle + "</h1>",
    "<pre>" + safeBody + "</pre>",
    "<footer>生成自产品共创工作台 · 交付单内容以闭环快照为准</footer>",
    "</body>",
    "</html>",
  ].join("\n");
}
