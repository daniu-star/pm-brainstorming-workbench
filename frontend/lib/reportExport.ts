/**
 * 审计报告导出（Markdown + JSON）。
 *
 * 产品原先只有监考数据可导出，报告只能看不能交（B041 之外的缺口）。
 * 这里只做纯函数 + 一次 downloadBlob，不碰后端、不改报告内容口径：
 * 导出的是界面上已经展示的同一份 NormalizedReport，缺失字段原样标注。
 */
import type { NormalizedAudit, NormalizedReport } from "./auditViewNormalize";
import { downloadBlob } from "./proctor-gaze/exportGazeFile";

export const REPORT_EXPORT_SCHEMA = "pm-brainstorm.audit-report";
export const REPORT_EXPORT_VERSION = 1;

export type ReportExportFormat = "md" | "json";

function isoNow(now: Date): string {
  return now.toISOString().replace(/\.\d{3}Z$/, "Z");
}

function stamp(now: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}${p(now.getMonth() + 1)}${p(now.getDate())}-${p(now.getHours())}${p(now.getMinutes())}`;
}

function cell(value: string): string {
  // Markdown 表格里竖线与换行必须转义，否则导出后表格会错位
  return value.replace(/\|/g, "\\|").replace(/\r?\n/g, " ");
}

/** 内部主键是 32 位十六进制；导出物面向外部转发，不允许带完整内部 ID。 */
const INTERNAL_ID_RE = /\b[0-9a-fA-F]{32}\b/g;

function scrubInternalIds(value: string): string {
  return value.replace(INTERNAL_ID_RE, "[内部标识已省略]");
}

function scrubList(items: readonly string[]): string[] {
  return items.map(scrubInternalIds);
}

/** 导出编号：与文件名一致，只保留前 8 位；不用完整 audit.id/sessionId。 */
export function exportRef(id: string): string {
  return id.replace(/[^a-zA-Z0-9]/g, "").slice(0, 8) || "audit";
}

function list(items: readonly string[], empty: string): string {
  if (items.length === 0) return `- ${empty}`;
  return items.map((item) => `- ${scrubInternalIds(item)}`).join("\n");
}

export function buildReportMarkdown(
  report: NormalizedReport,
  audit: Pick<NormalizedAudit, "id" | "sessionId" | "productVersion" | "auditVersion">,
  now: Date = new Date(),
): string {
  const dimensions = report.dimensionStates
    .map((state) =>
      `| ${[
        cell(state.label),
        cell(state.assessmentLabel),
        String(state.askedCount),
        String(state.answeredCount),
        String(state.openIssueIds.length),
        cell(scrubInternalIds(state.rationale || "—")),
      ].join(" | ")} |`,
    )
    .join("\n");

  const unanswered = report.dimensionStates.reduce(
    (sum, state) => sum + Math.max(0, state.askedCount - state.answeredCount),
    0,
  );

  return [
    "# 审计报告",
    "",
    `> 由产品脑暴工作台导出 · ${isoNow(now)}`,
    "",
    "## 元信息",
    "",
    "| 项 | 值 |",
    "| --- | --- |",
    `| 审计编号 | ${cell(exportRef(audit.id))} |`,
    `| 产品版本 | v${audit.productVersion} |`,
    `| 审计版本 | ${audit.auditVersion} |`,
    `| 问题数 | ${report.questionCount} |`,
    `| 结束原因 | ${cell(report.endReasonLabel)}${report.endReasonRaw && report.endReasonRaw !== report.endReason ? `（原始值 ${cell(report.endReasonRaw)}）` : ""} |`,
    `| 生成方式 | ${cell(report.generatedBy ?? "未知")}${report.humanRevised ? " · 人工修订过" : ""} |`,
    `| 待答问题 | ${unanswered} 条 |`,
    "",
    "## 摘要",
    "",
    scrubInternalIds(report.summary) || "_报告未提供摘要_",
    "",
    "## 六维状态",
    "",
    "| 维度 | 结论 | 已问 | 已答 | 待补项 | 理由 |",
    "| --- | --- | --- | --- | --- | --- |",
    dimensions || "| — | — | 0 | 0 | 0 | — |",
    "",
    "## 已支撑结论",
    "",
    list(report.supportedPoints, "无"),
    "",
    "## 未解决缺口",
    "",
    list(report.unresolvedGaps, "无"),
    "",
    "## 建议实验",
    "",
    list(report.recommendedExperiments, "无"),
    "",
    "## 局限",
    "",
    scrubInternalIds(report.limitations) || "无",
    "",
    "## 未验证数字",
    "",
    list(
      report.unverifiedNumbers,
      "无（报告未标注来源存疑的数字）",
    ),
    ...(report.verificationSuggestion
      ? ["", "## 数字来源建议", "", scrubInternalIds(report.verificationSuggestion)]
      : []),
    ...(report.missingFields.length > 0
      ? ["", "## 缺失字段", "", list(report.missingFields, "无")]
      : []),
    "",
    "---",
    "",
    `本文件由界面同一份报告数据生成（schema ${REPORT_EXPORT_SCHEMA} v${REPORT_EXPORT_VERSION}），未做二次改写。`,
    "",
  ].join("\n");
}

export function buildReportPayload(
  report: NormalizedReport,
  audit: Pick<NormalizedAudit, "id" | "sessionId" | "productVersion" | "auditVersion">,
  now: Date = new Date(),
): Record<string, unknown> {
  return {
    schema: REPORT_EXPORT_SCHEMA,
    version: REPORT_EXPORT_VERSION,
    exportedAt: isoNow(now),
    audit: {
      ref: exportRef(audit.id),
      productVersion: audit.productVersion,
      auditVersion: audit.auditVersion,
      questionCount: report.questionCount,
      endReason: report.endReason,
      endReasonRaw: report.endReasonRaw,
    },
    report: {
      summary: scrubInternalIds(report.summary),
      dimensions: report.dimensionStates.map((state) => ({
        key: state.key,
        label: state.label,
        assessment: state.assessment,
        assessmentLabel: state.assessmentLabel,
        askedCount: state.askedCount,
        answeredCount: state.answeredCount,
        openIssueIds: state.openIssueIds,
        rationale: scrubInternalIds(state.rationale),
      })),
      supportedPoints: scrubList(report.supportedPoints),
      unresolvedGaps: scrubList(report.unresolvedGaps),
      recommendedExperiments: scrubList(report.recommendedExperiments),
      limitations: scrubInternalIds(report.limitations),
      unverifiedNumbers: report.unverifiedNumbers,
      verificationSuggestion: report.verificationSuggestion
        ? scrubInternalIds(report.verificationSuggestion)
        : report.verificationSuggestion,
      humanRevised: report.humanRevised,
      generatedBy: report.generatedBy,
      missingFields: scrubList(report.missingFields),
    },
  };
}

export function reportExportFilename(
  audit: Pick<NormalizedAudit, "id">,
  format: ReportExportFormat,
  now: Date = new Date(),
): string {
  return `audit-report_${exportRef(audit.id)}_${stamp(now)}.${format}`;
}

/** 浏览器下载；返回文件名便于界面提示与测试断言。 */
export function downloadAuditReport(
  report: NormalizedReport,
  audit: Pick<NormalizedAudit, "id" | "sessionId" | "productVersion" | "auditVersion">,
  format: ReportExportFormat,
  now: Date = new Date(),
): string {
  const filename = reportExportFilename(audit, format, now);
  if (format === "json") {
    const blob = new Blob([JSON.stringify(buildReportPayload(report, audit, now), null, 2)], {
      type: "application/json;charset=utf-8",
    });
    downloadBlob(blob, filename);
  } else {
    const blob = new Blob([buildReportMarkdown(report, audit, now)], {
      type: "text/markdown;charset=utf-8",
    });
    downloadBlob(blob, filename);
  }
  return filename;
}
