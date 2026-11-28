/**
 * 后端契约手写镜像（按域拆分）— 产品状态（ProductState）、证据、画布与审计视图。
 *
 * 从 `./contracts.generated` 拆出（「单文件 ≤800 行」）；原文件是 `export *` barrel，
 * 导出名不变。字段来源 `backend/domain/contracts.py`。
 */

import type { Assessment, AuditStatus, BriefFieldStatus, BriefStatus, ClaimKind, ClaimStatus, ConfidenceLevel, DecisionStatus, EndReason, EvidenceKind, ExperimentStatus, IssueStatus, OriginKind, RoleCode, VerificationStatus } from "./contracts.enums.generated";

export interface BriefField {
  value: string | null;
  status: BriefFieldStatus;
  source_message_ids: string[];
}

export interface ProductBrief {
  target_users: BriefField;
  usage_scenario: BriefField;
  core_problem: BriefField;
  current_alternatives: BriefField;
  product_form: BriefField;
  constraints: BriefField;
  success_criteria: BriefField;
  status: BriefStatus;
  skipped: boolean;
}

// --------------------------------------------------------------------------- //
// ProductState（§5.2）
// --------------------------------------------------------------------------- //

export interface Claim {
  id: string;
  kind: ClaimKind;
  text: string;
  source_message_ids: string[];
  evidence_refs: string[];
  origin: OriginKind;
  status: ClaimStatus;
  supersedes_id: string | null;
  created_product_version: number;
  confidence_level: ConfidenceLevel | null;
  role_code: RoleCode | null;
}

export interface OptionItem {
  id: string;
  title: string;
  summary: string | null;
  claim_ids: string[];
  tradeoffs: string[];
  risk_ids: string[];
  assumption_ids: string[];
  experiment_ids: string[];
  origin: OriginKind;
  status: ClaimStatus;
}

export interface DecisionItem {
  id: string;
  option_id: string | null;
  rationale: string;
  evidence_refs: string[];
  open_issue_ids: string[];
  status: DecisionStatus;
  needs_review: boolean;
  confirmed_by: string | null;
  confirmed_at: string | null;
  origin: OriginKind;
}

export interface ExperimentItem {
  id: string;
  hypothesis_claim_id: string | null;
  method: string;
  success_criterion: string;
  needed_data: string | null;
  status: ExperimentStatus;
  result_evidence_ids: string[];
  origin: OriginKind;
}

export const ISSUE_KINDS = ["risk", "assumption", "question", "conflict", "gap"] as const;
export type IssueKind = (typeof ISSUE_KINDS)[number];

export interface UnresolvedIssue {
  id: string;
  kind: IssueKind;
  text: string;
  related_ids: string[];
  status: IssueStatus;
  dimension: string | null;
}

export interface ProductState {
  session_id: string;
  version: number;
  schema_version: number;
  brief: ProductBrief;
  claims: Claim[];
  options: OptionItem[];
  decisions: DecisionItem[];
  experiments: ExperimentItem[];
  unresolved_issues: UnresolvedIssue[];
  source_run_id: string | null;
  created_at: string;
}

export interface Evidence {
  id: string;
  session_id: string | null;
  kind: EvidenceKind;
  source_uri: string | null;
  title: string;
  excerpt: string;
  content_hash: string;
  source_date: string | null;
  retrieved_at: string;
  verification_status: VerificationStatus;
  limitations: string | null;
  created_by: string | null;
}

// --------------------------------------------------------------------------- //
// 画布（FR-05）
// --------------------------------------------------------------------------- //

export const CANVAS_NODE_KINDS = [
  "problem",
  "user",
  "option",
  "risk",
  "assumption",
  "question",
  "experiment",
  "decision",
  "claim",
] as const;
export type CanvasNodeKind = (typeof CANVAS_NODE_KINDS)[number];

export interface CanvasNode {
  id: string;
  kind: CanvasNodeKind;
  title: string;
  detail: string;
  status: string;
  claim_ids: string[];
  option_ids: string[];
  decision_ids: string[];
  experiment_ids: string[];
  source_message_ids: string[];
  evidence_refs: string[];
  /** true = 无来源的模型推测，UI 必须显式标注 */
  model_speculation: boolean;
  /** AC-20：来源原文里找不到的数字（UI 标「数字未验证」并展示验证建议） */
  unverified_numbers?: string[];
  verification_suggestion?: string | null;
}

export interface CanvasBranch {
  key: string;
  title: string;
  nodes: CanvasNode[];
}

export interface CanvasProjection {
  session_id: string;
  product_version: number;
  schema_version: number;
  root: CanvasNode | null;
  branches: CanvasBranch[];
}

// --------------------------------------------------------------------------- //
// 审计（FR-07）
// --------------------------------------------------------------------------- //

export interface DimensionState {
  key: string;
  asked_question_ids: string[];
  answered_question_ids: string[];
  assessment: Assessment;
  rationale: string;
  evidence_refs: string[];
  open_issue_ids: string[];
}

export interface AuditQuestion {
  id: string;
  audit_id: string;
  ordinal: number;
  dimension: string;
  issue_refs: string[];
  question_text: string;
  question_message_id: string | null;
  answer_message_id: string | null;
  assessment: Assessment;
  rationale: string;
  evidence_refs: string[];
}

export interface AuditReport {
  audit_id: string;
  product_version: number;
  audit_version: number;
  end_reason: EndReason;
  question_count: number;
  dimension_states: DimensionState[];
  supported_points: string[];
  unresolved_gaps: string[];
  recommended_experiments: string[];
  limitations: string;
  /** 一段话总结（第 18 批新增；旧报告可能缺失 → 可选） */
  summary?: string | null;
  /** 报告正文里在来源中找不到的数字（第 28 批新增；旧报告缺失视为空） */
  unverified_numbers?: string[] | null;
  /** 补充数字来源的建议 */
  verification_suggestion?: string | null;
  human_revised: boolean;
  generated_by: "model" | "fallback";
}

export interface AuditSnapshot {
  id: string;
  session_id: string;
  product_version: number;
  audit_version: number;
  status: AuditStatus;
  question_count: number;
  end_reason: EndReason | null;
  active_question_id: string | null;
  pending_continuation: boolean;
  close_requested: boolean;
  closing_control_id: string | null;
  dimension_states: DimensionState[];
  /** 审计问题列表随快照一并返回，前端无需为「第 N 问/历史问答」再发一次请求（FR-07）。 */
  questions: AuditQuestion[];
  report: AuditReport | null;
  created_at: string;
  updated_at: string;
}
