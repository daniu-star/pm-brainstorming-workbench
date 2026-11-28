/**
 * 后端契约手写镜像（按域拆分）— 命令、回执与运行快照（RunSnapshot）。
 *
 * 从 `./contracts.generated` 拆出（「单文件 ≤800 行」）；原文件是 `export *` barrel，
 * 导出名不变。字段来源 `backend/domain/contracts.py`。
 */

import type { Action, Assessment, AuditStatus, BriefFieldStatus, ControlStatus, EvidenceKind, RunStatus, TargetRole } from "./contracts.enums.generated";
import type { AuditSnapshot, CanvasProjection } from "./contracts.product.generated";
import type { LoopDecisionPayload, LoopSnapshot, StartLoopPayload } from "./contracts.loop.generated";

// --------------------------------------------------------------------------- //
// 命令与回执（FR-03 / §7.2）
// --------------------------------------------------------------------------- //

export interface ClarifyPayload {
  content: string;
}

export interface ConfirmBriefPayload {
  expected_product_version: number;
  fields?: Record<string, string>;
}

export interface SkipClarificationPayload {
  reason?: string | null;
}

export interface BriefFieldUpdate {
  value: string | null;
  status: BriefFieldStatus;
}

export interface ReviseBriefPayload {
  expected_product_version: number;
  fields: Record<string, BriefFieldUpdate>;
  note?: string | null;
}

export interface AddEvidencePayload {
  kind: EvidenceKind;
  title?: string;
  excerpt: string;
  source_uri?: string | null;
  source_date?: string | null;
  limitations?: string | null;
}

export interface BrainstormPayload {
  content: string;
  target?: TargetRole;
}

export interface ConfirmDecisionPayload {
  expected_product_version: number;
  decision_id: string;
  option_id?: string | null;
  rationale?: string | null;
}

export interface StartAuditPayload {
  expected_product_version?: number | null;
}

export interface AnswerAuditPayload {
  audit_id: string;
  question_id: string;
  answer: string;
}

export interface CorrectAssessmentPayload {
  audit_id: string;
  expected_audit_version: number;
  dimension?: string | null;
  question_id?: string | null;
  assessment: Assessment;
  rationale: string;
  evidence_refs?: string[];
}

export interface EndAuditPayload {
  audit_id: string;
}

export interface CancelAuditPayload {
  audit_id: string;
}

/** POST /api/v2/sessions/{sid}/commands 请求体 */
export interface CommandRequest {
  request_id: string;
  action: Action;
  expected_session_version?: number | null;
  payload?: Record<string, unknown>;
}

/** 所有 action → payload 的映射（前端构造命令时使用） */
export type CommandPayloadMap = {
  clarify: ClarifyPayload;
  confirm_brief: ConfirmBriefPayload;
  skip_clarification: SkipClarificationPayload;
  revise_brief: ReviseBriefPayload;
  add_evidence: AddEvidencePayload;
  brainstorm: BrainstormPayload;
  confirm_decision: ConfirmDecisionPayload;
  start_audit: StartAuditPayload;
  answer_audit: AnswerAuditPayload;
  correct_audit_assessment: CorrectAssessmentPayload;
  rebuild_legacy: { expected_product_version?: number | null };
  end_audit: EndAuditPayload;
  cancel_audit: CancelAuditPayload;
  start_loop: StartLoopPayload;
  loop_decision: LoopDecisionPayload;
  // 内部动作：由工作流自动排入（brainstorm → synthesis、loop 轮次 → loop_round），
  // 前端**不可提交**（backend `parse_command` 会以 UNKNOWN_ACTION 拒绝），
  // 这里声明为空 payload 只是为了让 `CommandPayloadMap` 覆盖完整的 `Action` 联合。
  synthesis: Record<string, never>;
  loop_round: Record<string, never>;
};

export interface RunReceipt {
  run_id: string;
  session_id: string;
  action: Action;
  status: RunStatus;
  session_version: number;
  base_product_version: number;
  events_url: string;
  reused: boolean;
  audit_id: string | null;
  /** 闭环轮次 Run 才有值；普通命令为 null。 */
  loop_id: string | null;
}

export interface ControlReceipt {
  control_id: string;
  audit_id: string;
  status: ControlStatus;
  session_version: number;
  related_run_id: string | null;
  reused: boolean;
  action: Action | null;
}

/** 已有 opening/active/closing 审计时的 200 恢复回执 */
export interface StartAuditRecovery {
  audit_id: string;
  reused: true;
  status: AuditStatus;
  current_run_id: string | null;
  latest_run_id: string | null;
  session_version: number;
}

/** 命令 202 的联合返回类型 */
export type CommandReceipt = RunReceipt | ControlReceipt | StartAuditRecovery;

export interface RunSnapshot {
  run_id: string;
  session_id: string;
  action: Action;
  status: RunStatus;
  base_session_version: number;
  base_product_version: number;
  result_product_version: number | null;
  steps: Array<Record<string, unknown>>;
  messages: Array<Record<string, unknown>>;
  session_version: number;
  product_version: number;
  canvas: CanvasProjection | null;
  audit: AuditSnapshot | null;
  /** run.loop_id 存在时后端同事务填快照，前端据此刷新 Loop 工作室。 */
  loop: LoopSnapshot | null;
  loop_id: string | null;
  snapshot_event_seq: number;
  latest_event_seq: number;
}
