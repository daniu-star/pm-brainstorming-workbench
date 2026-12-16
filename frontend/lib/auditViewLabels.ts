/**
 * M3 审计页的中文文案与色板映射（纯常量/纯函数）。
 *
 * 从 `lib/auditView.ts`（第 53 批按「单文件 ≤800 行」拆分）抽出：
 * 维度/评估/审计状态/控制回执的中文标签与徽标类名，以及问题序号文案。
 * Tailwind 类名必须是字面量，content 扫描才认。
 */
import { AUDIT_DIMENSION_LABELS, AUDIT_DIMENSIONS } from "./contracts.generated";
import type { Assessment, AuditDimension, AuditStatus, ControlStatus, EndReason } from "./contracts.generated";

// 与后端 backend/domain/contracts/constants.py 的 AUDIT_QUESTION_HARD_LIMIT 对齐（12）。
// 旧值 18 是早期草稿的硬上限，会导致「第 N / 18 问」与实际最多 12 问不一致。
export const AUDIT_QUESTION_HARD_LIMIT = 12;
/** 后端常量 MAX_USER_INPUT_CHARS：单条回答上限 */
export const MAX_ANSWER_CHARS = 8000;
/** 报告缺字段时的统一占位文案（字段级：该字段确实缺失） */
export const NOT_GENERATED = "未生成";
/** 报告尚未产出的区块占位：不是「没写」，而是「本轮还没走到」 */
export const NOT_INCLUDED_TEXT = "本轮未涉及，补充审计后出现";

// --------------------------------------------------------------------------- //
// 中文标签
// --------------------------------------------------------------------------- //

export const ASSESSMENT_LABELS: Record<Assessment, string> = {
  not_discussed: "未讨论",
  awaiting_answer: "待回答",
  needs_clarification: "需澄清",
  supported: "已支撑",
  gap: "存在缺口",
  not_applicable: "不适用",
};

export const AUDIT_STATUS_LABELS: Record<AuditStatus, string> = {
  created: "已创建",
  opening: "准备中",
  active: "进行中",
  closing: "收尾中",
  completed: "已完成",
  failed: "已失败",
  cancelled: "已取消",
};

export const END_REASON_LABELS: Record<EndReason, string> = {
  completed: "正常结束",
  user_ended: "用户主动结束",
  cancelled: "用户取消",
  failed: "执行失败",
  legacy_unstructured: "旧流程迁移",
};

export const CONTROL_STATUS_LABELS: Record<ControlStatus, string> = {
  accepted: "已受理",
  scheduled: "排队中",
  applied: "已生效",
  failed: "处理失败",
};

export const AUDIT_STATUS_CLASSES: Record<AuditStatus, string> = {
  created: "text-[color:var(--v-t3)] border-[color:var(--v-line-strong)] bg-[rgba(255,255,255,0.03)]",
  opening: "text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.36)] bg-[rgba(48,107,127,0.14)]",
  active: "text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.44)] bg-[rgba(48,107,127,0.18)]",
  closing: "text-[color:var(--v-amber-lit)] border-[rgba(224,135,37,0.42)] bg-[rgba(224,135,37,0.12)]",
  completed: "text-[color:var(--v-sage)] border-[rgba(127,169,140,0.42)] bg-[rgba(84,122,95,0.16)]",
  failed: "text-[#e0a49c] border-[rgba(196,87,74,0.44)] bg-[rgba(196,87,74,0.12)]",
  cancelled: "text-[color:var(--v-t4)] border-[color:var(--v-line)] bg-[rgba(255,255,255,0.02)]",
};

export const ASSESSMENT_CLASSES: Record<Assessment, string> = {
  not_discussed: "text-[color:var(--v-t3)] border-[color:var(--v-line-soft)]",
  awaiting_answer: "text-[color:var(--v-t3)] border-[color:var(--v-line-soft)] bg-transparent",
  needs_clarification: "text-[color:var(--v-amber-lit)] border-[rgba(224,135,37,0.40)] bg-[rgba(224,135,37,0.10)]",
  supported: "text-[color:var(--v-sage)] border-[rgba(127,169,140,0.42)] bg-[rgba(84,122,95,0.16)]",
  gap: "text-[#e0a49c] border-[rgba(196,87,74,0.44)] bg-[rgba(196,87,74,0.12)]",
  not_applicable: "text-[color:var(--v-t4)] border-[color:var(--v-line-soft)]",
};

/** 六维 key → 中文（未知 key 回退原样，绝不显示 "undefined"） */
export function dimensionLabel(key: string | null | undefined): string {
  if (!key) return "未知维度";
  const labels = AUDIT_DIMENSION_LABELS as Record<string, string>;
  return labels[key] ?? key;
}

export function isAuditDimension(value: string): value is AuditDimension {
  return (AUDIT_DIMENSIONS as readonly string[]).includes(value);
}

export function assessmentLabel(value: string | null | undefined): string {
  if (!value) return ASSESSMENT_LABELS.not_discussed;
  const labels = ASSESSMENT_LABELS as Record<string, string>;
  return labels[value] ?? value;
}

export function assessmentClass(value: string | null | undefined): string {
  if (!value) return ASSESSMENT_CLASSES.not_discussed;
  const classes = ASSESSMENT_CLASSES as Record<string, string>;
  return classes[value] ?? ASSESSMENT_CLASSES.not_discussed;
}

export function auditStatusLabel(value: string | null | undefined): string {
  if (!value) return AUDIT_STATUS_LABELS.created;
  const labels = AUDIT_STATUS_LABELS as Record<string, string>;
  return labels[value] ?? value;
}

export function auditStatusClass(value: string | null | undefined): string {
  if (!value) return AUDIT_STATUS_CLASSES.created;
  const classes = AUDIT_STATUS_CLASSES as Record<string, string>;
  return classes[value] ?? AUDIT_STATUS_CLASSES.created;
}

export function endReasonLabel(value: string | null | undefined): string {
  if (!value) return NOT_GENERATED;
  const labels = END_REASON_LABELS as Record<string, string>;
  return labels[value] ?? value;
}

export function controlStatusLabel(value: string | null | undefined): string {
  if (!value) return CONTROL_STATUS_LABELS.accepted;
  const labels = CONTROL_STATUS_LABELS as Record<string, string>;
  return labels[value] ?? value;
}

/** `第 N / 12 问`（硬上限）；ordinal 非法（<1）时不假装有进度 */
export function questionOrdinalText(ordinal: number, total?: number): string {
  const hardLimit = total && total > 0 ? total : AUDIT_QUESTION_HARD_LIMIT;
  if (!Number.isFinite(ordinal) || ordinal < 1) return `第 — / ${hardLimit} 问`;
  return `第 ${ordinal} / ${hardLimit} 问`;
}

