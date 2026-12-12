/**
 * 审计快照的防御性归一化（外部 unknown → Normalized*，绝不 `as` 强转）。
 *
 * 从 `lib/auditView.ts` 抽出：后端在 AuditSnapshot 之外额外返回 `questions`，
 * 报告字段也可能缺失；缺失必须能显示「未生成」，不能编造内容（PRD FR-07）。
 */
import { ASSESSMENTS, AUDIT_STATUSES, END_REASONS } from "./contracts.generated";
import type { Assessment, AuditStatus, EndReason } from "./contracts.generated";
import {
  assessmentLabel,
  auditStatusLabel,
  dimensionLabel,
  endReasonLabel,
  questionOrdinalText,
} from "./auditViewLabels";

// --------------------------------------------------------------------------- //
// 防御性归一化
// --------------------------------------------------------------------------- //

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNullableString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asBoolean(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function asKnown<T extends string>(values: readonly T[], value: unknown, fallback: T): T {
  return typeof value === "string" && (values as readonly string[]).includes(value)
    ? (value as T)
    : fallback;
}

/**
 * 与 asKnown 相同，但未知值返回 null 而不是折叠成某个「正常」值。
 * 用于 end_reason：失败码（如 MODEL_OUTPUT_INVALID）绝不能被显示成 completed。
 */
function asKnownOrNull<T extends string>(values: readonly T[], value: unknown): T | null {
  return typeof value === "string" && (values as readonly string[]).includes(value)
    ? (value as T)
    : null;
}

export interface NormalizedDimensionState {
  key: string;
  label: string;
  assessment: Assessment;
  assessmentLabel: string;
  rationale: string;
  askedCount: number;
  answeredCount: number;
  openIssueIds: string[];
}

export interface NormalizedQuestion {
  id: string;
  ordinal: number;
  ordinalText: string;
  dimension: string;
  dimensionLabel: string;
  questionText: string;
  /** 后端可能还没把问题文本落库（question_text 为空），此时用占位文案 */
  hasText: boolean;
  assessment: Assessment;
  assessmentLabel: string;
  rationale: string;
  questionMessageId: string | null;
  answerMessageId: string | null;
}

export interface NormalizedReport {
  questionCount: number;
  endReason: EndReason;
  /** 原始 end_reason（可能是后端错误码）；失败码不能折叠成 completed */
  endReasonRaw: string | null;
  endReasonLabel: string;
  dimensionStates: NormalizedDimensionState[];
  supportedPoints: string[];
  unresolvedGaps: string[];
  recommendedExperiments: string[];
  limitations: string;
  /** 报告摘要（模型路径来自模型，兜底路径由结构化记录拼出） */
  summary: string;
  /** 报告里在来源找不到的数字（服务端标注；旧报告为空数组） */
  unverifiedNumbers: string[];
  /** 补充数字来源的建议 */
  verificationSuggestion: string | null;
  humanRevised: boolean;
  generatedBy: string | null;
  /** 缺失的字段名（中文），用于「未生成提示」；空数组 = 报告完整 */
  missingFields: string[];
  hasReports: boolean;
}

export interface NormalizedAudit {
  id: string;
  sessionId: string;
  status: AuditStatus;
  statusLabel: string;
  productVersion: number;
  auditVersion: number;
  questionCount: number;
  activeQuestionId: string | null;
  /** 已识别的结束原因；未知/失败码为 null（原始值见 endReasonRaw） */
  endReason: EndReason | null;
  /** 后端原始 end_reason：失败码（如 MODEL_OUTPUT_INVALID）必须保留可展示 */
  endReasonRaw: string | null;
  closeRequested: boolean;
  /** 上一问处理失败、后端要求继续（AuditSnapshot.pending_continuation） */
  pendingContinuation: boolean;
  dimensionStates: NormalizedDimensionState[];
  questions: NormalizedQuestion[];
  report: NormalizedReport | null;
  createdAt: string;
  updatedAt: string;
}

export function normalizeDimensionState(raw: unknown): NormalizedDimensionState {
  const record = isRecord(raw) ? raw : {};
  const key = asString(record.key);
  return {
    key,
    label: dimensionLabel(key),
    assessment: asKnown(ASSESSMENTS, record.assessment, "not_discussed"),
    assessmentLabel: assessmentLabel(asString(record.assessment) || null),
    rationale: asString(record.rationale),
    askedCount: Array.isArray(record.asked_question_ids) ? record.asked_question_ids.length : 0,
    answeredCount: Array.isArray(record.answered_question_ids)
      ? record.answered_question_ids.length
      : 0,
    openIssueIds: asStringArray(record.open_issue_ids),
  };
}

export function normalizeQuestion(raw: unknown): NormalizedQuestion | null {
  if (!isRecord(raw)) return null;
  const id = asString(raw.id);
  if (!id) return null;
  const ordinal = asNumber(raw.ordinal, 0);
  const questionText = asString(raw.question_text);
  return {
    id,
    ordinal,
    ordinalText: questionOrdinalText(ordinal),
    dimension: asString(raw.dimension),
    dimensionLabel: dimensionLabel(asString(raw.dimension)),
    questionText,
    hasText: questionText.trim().length > 0,
    assessment: asKnown(ASSESSMENTS, raw.assessment, "awaiting_answer"),
    assessmentLabel: assessmentLabel(asString(raw.assessment) || null),
    rationale: asString(raw.rationale),
    questionMessageId: asNullableString(raw.question_message_id),
    answerMessageId: asNullableString(raw.answer_message_id),
  };
}

/**
 * 报告归一化：**只做格式整理，不补内容**。
 * 缺失字段记入 missingFields，页面显示「未生成」。
 */
export function normalizeReport(raw: unknown): NormalizedReport | null {
  if (!isRecord(raw)) return null;
  const supportedPoints = asStringArray(raw.supported_points);
  const unresolvedGaps = asStringArray(raw.unresolved_gaps);
  const recommendedExperiments = asStringArray(raw.recommended_experiments);
  const limitations = asString(raw.limitations).trim();
  // 摘要是可选增强字段：旧报告没有它就不算「缺字段」，页面显示「未生成」即可。
  const summary = asString(raw.summary).trim();
  const unverifiedNumbers = asStringArray(raw.unverified_numbers);
  const verificationSuggestion = asNullableString(raw.verification_suggestion);
  const dimensionStates = Array.isArray(raw.dimension_states)
    ? raw.dimension_states.map(normalizeDimensionState)
    : [];

  const missingFields: string[] = [];
  if (supportedPoints.length === 0) missingFields.push("支持论据");
  if (unresolvedGaps.length === 0) missingFields.push("未解决缺口");
  if (recommendedExperiments.length === 0) missingFields.push("建议实验");
  if (limitations.trim().length === 0) missingFields.push("局限性说明");
  if (dimensionStates.length === 0) missingFields.push("维度评估");

  const rawEndReason = asNullableString(raw.end_reason);
  const endReason = asKnown(END_REASONS, rawEndReason, "completed");

  return {
    questionCount: asNumber(raw.question_count, 0),
    endReason,
    endReasonRaw: rawEndReason,
    // 未知值（失败码）原样展示，不折叠成「正常结束」
    endReasonLabel: endReasonLabel(rawEndReason ?? endReason),
    dimensionStates,
    supportedPoints,
    unresolvedGaps,
    recommendedExperiments,
    limitations,
    summary,
    unverifiedNumbers,
    verificationSuggestion,
    humanRevised: asBoolean(raw.human_revised),
    generatedBy: asNullableString(raw.generated_by),
    missingFields,
    hasReports:
      supportedPoints.length > 0 ||
      unresolvedGaps.length > 0 ||
      recommendedExperiments.length > 0 ||
      limitations.trim().length > 0 ||
      dimensionStates.length > 0,
  };
}

/** 归一化审计快照；不是对象 / 没有 id → null（页面据此显示「无法读取审计」） */
export function normalizeAudit(raw: unknown): NormalizedAudit | null {
  if (!isRecord(raw)) return null;
  const id = asString(raw.id);
  if (!id) return null;

  const status = asKnown(AUDIT_STATUSES, raw.status, "created");
  const questions = Array.isArray(raw.questions)
    ? raw.questions
        .map(normalizeQuestion)
        .filter((item): item is NormalizedQuestion => item !== null)
        .sort((a, b) => a.ordinal - b.ordinal)
    : [];
  const report = normalizeReport(raw.report);
  // 报告一旦生成，六维结论只落在报告里；快照上的 dimension_states 可能是空数组。
  // 空数组时回退到报告，避免右栏显示「0/6 未讨论」与左侧结论冲突。
  const snapshotDimensionStates = Array.isArray(raw.dimension_states)
    ? raw.dimension_states.map(normalizeDimensionState)
    : [];
  const dimensionStates =
    snapshotDimensionStates.length > 0
      ? snapshotDimensionStates
      : report?.dimensionStates ?? [];

  const rawEndReason = asNullableString(raw.end_reason);

  return {
    id,
    sessionId: asString(raw.session_id),
    status,
    statusLabel: auditStatusLabel(status),
    productVersion: asNumber(raw.product_version, 0),
    auditVersion: asNumber(raw.audit_version, 1),
    questionCount: asNumber(raw.question_count, 0),
    activeQuestionId: asNullableString(raw.active_question_id),
    endReason: rawEndReason ? asKnownOrNull(END_REASONS, rawEndReason) : null,
    endReasonRaw: rawEndReason,
    closeRequested: asBoolean(raw.close_requested),
    pendingContinuation: asBoolean(raw.pending_continuation),
    dimensionStates,
    questions,
    report,
    createdAt: asString(raw.created_at),
    updatedAt: asString(raw.updated_at),
  };
}

