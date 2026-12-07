/**
 * 后端契约手写镜像（按域拆分）— 枚举、状态常量与基础常量（含 SCHEMA_VERSION 与产品定义字段）。
 *
 * 从 `./contracts.generated` 拆出（「单文件 ≤800 行」）；原文件是 `export *` barrel，
 * 导出名不变。字段来源 `backend/domain/contracts.py`。
 */

/** backend/domain/contracts.py: SCHEMA_VERSION */
export const SCHEMA_VERSION = 1;

// --------------------------------------------------------------------------- //
// 枚举（PRD §5.4）
// --------------------------------------------------------------------------- //

export const SESSION_PHASES = ["clarifying", "brainstorming", "auditing", "audit_completed"] as const;
export type SessionPhase = (typeof SESSION_PHASES)[number];

export const RUN_STATUSES = [
  "queued",
  "running",
  "interrupted",
  "cancel_requested",
  "succeeded",
  "partial_succeeded",
  "failed",
  "cancelled",
] as const;
export type RunStatus = (typeof RUN_STATUSES)[number];
export const TERMINAL_RUN_STATUSES: readonly RunStatus[] = [
  "succeeded",
  "partial_succeeded",
  "failed",
  "cancelled",
];
export const ACTIVE_RUN_STATUSES: readonly RunStatus[] = [
  "queued",
  "running",
  "interrupted",
  "cancel_requested",
];

export const STEP_STATUSES = [
  "pending",
  "running",
  "interrupted",
  "succeeded",
  "failed",
  "cancelled",
  "skipped",
] as const;
export type StepStatus = (typeof STEP_STATUSES)[number];

export const MESSAGE_STATUSES = ["draft", "completed", "interrupted", "cancelled"] as const;
export type MessageStatus = (typeof MESSAGE_STATUSES)[number];

export const SENDER_KINDS = ["human", "agent", "system"] as const;
export type SenderKind = (typeof SENDER_KINDS)[number];

export const ROLE_CODES = ["coach", "cto", "designer", "ops", "target_user", "art", "client_dev", "algo", "qa", "moderator", "interviewer"] as const;
export type RoleCode = (typeof ROLE_CODES)[number];

export const MESSAGE_STAGES = ["clarify", "brainstorm", "audit", "system"] as const;
export type MessageStage = (typeof MESSAGE_STAGES)[number];

export const CLAIM_KINDS = ["fact", "hypothesis", "feature", "risk", "question", "insight"] as const;
export type ClaimKind = (typeof CLAIM_KINDS)[number];

export const CLAIM_STATUSES = ["proposed", "accepted", "rejected", "superseded"] as const;
export type ClaimStatus = (typeof CLAIM_STATUSES)[number];

export const EVIDENCE_KINDS = [
  "methodology",
  "benchmark",
  "user_statement",
  "user_research",
  "market_source",
  "experiment_result",
] as const;
export type EvidenceKind = (typeof EVIDENCE_KINDS)[number];

export const VERIFICATION_STATUSES = ["unverified", "source_checked", "user_confirmed"] as const;
export type VerificationStatus = (typeof VERIFICATION_STATUSES)[number];

export const DECISION_STATUSES = ["proposed", "confirmed", "rejected", "superseded"] as const;
export type DecisionStatus = (typeof DECISION_STATUSES)[number];

export const EXPERIMENT_STATUSES = ["proposed", "planned", "completed"] as const;
export type ExperimentStatus = (typeof EXPERIMENT_STATUSES)[number];

export const ISSUE_STATUSES = ["open", "resolved"] as const;
export type IssueStatus = (typeof ISSUE_STATUSES)[number];

export const BRIEF_FIELD_STATUSES = ["unknown", "proposed", "confirmed"] as const;
export type BriefFieldStatus = (typeof BRIEF_FIELD_STATUSES)[number];

export const BRIEF_STATUSES = ["draft", "ready", "confirmed", "skipped"] as const;
export type BriefStatus = (typeof BRIEF_STATUSES)[number];

export const AUDIT_STATUSES = [
  "created",
  "opening",
  "active",
  "closing",
  "completed",
  "failed",
  "cancelled",
] as const;
export type AuditStatus = (typeof AUDIT_STATUSES)[number];

export const ASSESSMENTS = [
  "not_discussed",
  "awaiting_answer",
  "needs_clarification",
  "supported",
  "gap",
  "not_applicable",
] as const;
export type Assessment = (typeof ASSESSMENTS)[number];

export const END_REASONS = ["completed", "user_ended", "cancelled", "failed", "legacy_unstructured"] as const;
export type EndReason = (typeof END_REASONS)[number];

export const TARGET_ROLES = ["auto", "all", "cto", "designer", "ops", "target_user", "art", "client_dev", "algo", "qa"] as const;
export type TargetRole = (typeof TARGET_ROLES)[number];

export const ACTIONS = [
  "clarify",
  "confirm_brief",
  "skip_clarification",
  "revise_brief",
  "add_evidence",
  "brainstorm",
  // 内部动作：brainstorm 成功后由工作流自动排入 synthesis 子 Run，
  // 用户不可提交，但 `RunView.action` 会返回该值，故必须纳入联合类型。
  "synthesis",
  "confirm_decision",
  "start_audit",
  "answer_audit",
  "correct_audit_assessment",
  "rebuild_legacy",
  "end_audit",
  "cancel_audit",
  "start_loop",
  "loop_decision",
  // 内部动作：loop 轮次由 loop_round 驱动，同样不可由用户提交。
  "loop_round",
] as const;
export type Action = (typeof ACTIONS)[number];
/** backend: NORMAL_ACTIONS（返回 RunReceipt 202） */
export const NORMAL_ACTIONS: readonly Action[] = [
  "clarify",
  "confirm_brief",
  "skip_clarification",
  "revise_brief",
  "add_evidence",
  "brainstorm",
  "confirm_decision",
  "start_audit",
  "answer_audit",
  "correct_audit_assessment",
  "rebuild_legacy",
  "start_loop",
  "loop_decision",
];
/** backend: CONTROL_ACTIONS（返回 ControlReceipt 202） */
export const CONTROL_ACTIONS: readonly Action[] = ["end_audit", "cancel_audit"];

export const CONTROL_STATUSES = ["accepted", "scheduled", "applied", "failed"] as const;
export type ControlStatus = (typeof CONTROL_STATUSES)[number];

export const EVENT_TYPES = [
  "run.queued",
  "run.started",
  "step.started",
  "role.output.updated",
  "role.completed",
  "product_state.updated",
  "audit.updated",
  "loop.updated",
  "run.recovered",
  "run.completed",
  "run.failed",
  "run.cancelled",
] as const;
export type EventType = (typeof EVENT_TYPES)[number];
export const TERMINAL_EVENT_TYPES: readonly EventType[] = ["run.completed", "run.failed", "run.cancelled"];

export const TASK_KINDS = [
  "clarify",
  "brainstorm",
  "synthesis",
  "peer_review",
  "audit_open",
  "audit_answer",
  "audit_report",
  "rebuild_legacy",
  "loop_round",
] as const;
export type TaskKind = (typeof TASK_KINDS)[number];

export const CONTEXT_SECTIONS = [
  "role_protocol",
  "product_definition",
  "product_state",
  "evidence",
  "audit_question",
  "conversation",
  "current_input",
] as const;
export type ContextSection = (typeof CONTEXT_SECTIONS)[number];

export const ORIGIN_KINDS = ["model", "human", "system", "legacy"] as const;
export type OriginKind = (typeof ORIGIN_KINDS)[number];

export const CONFIDENCE_LEVELS = ["low", "medium", "high"] as const;
export type ConfidenceLevel = (typeof CONFIDENCE_LEVELS)[number];

export const AUDIT_DIMENSIONS = [
  "problem_validity",
  "solution_effectiveness",
  "technical_risk",
  "business_loop",
  "user_adoption",
  "execution_risk",
] as const;
export type AuditDimension = (typeof AUDIT_DIMENSIONS)[number];
export const AUDIT_DIMENSION_LABELS: Record<AuditDimension, string> = {
  problem_validity: "问题真实性",
  solution_effectiveness: "方案有效性",
  technical_risk: "技术风险",
  business_loop: "商业闭环",
  user_adoption: "用户采用",
  execution_risk: "执行风险",
};

export const EXPERT_ROLES: readonly RoleCode[] = ["cto", "designer", "ops", "target_user", "art", "client_dev", "algo", "qa"];
export const ALL_ROLE_CODES: readonly RoleCode[] = [
  "coach",
  "cto",
  "designer",
  "ops",
  "target_user",
  "art",
  "client_dev",
  "algo",
  "qa",
  "moderator",
  "interviewer",
];

// --------------------------------------------------------------------------- //
// 产品定义（FR-01）
// --------------------------------------------------------------------------- //

export const BRIEF_FIELDS = [
  "target_users",
  "usage_scenario",
  "core_problem",
  "current_alternatives",
  "product_form",
  "constraints",
  "success_criteria",
] as const;
export type BriefFieldName = (typeof BRIEF_FIELDS)[number];

/** 缺少这些字段时不可展示「确认定义」卡片（FR-01） */
export const BRIEF_REQUIRED_FIELDS: readonly BriefFieldName[] = [
  "target_users",
  "usage_scenario",
  "core_problem",
  "success_criteria",
];

export const BRIEF_FIELD_LABELS: Record<BriefFieldName, string> = {
  target_users: "目标用户",
  usage_scenario: "使用场景",
  core_problem: "核心问题",
  current_alternatives: "现有替代方案",
  product_form: "产品形态",
  constraints: "约束条件",
  success_criteria: "成功标准",
};
