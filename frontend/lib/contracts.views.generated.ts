/**
 * 后端契约手写镜像（按域拆分）— 事件（RunEvent）与会话/消息/Run 视图，以及终态判断函数。
 *
 * 从 `./contracts.generated` 拆出（「单文件 ≤800 行」）；原文件是 `export *` barrel，
 * 导出名不变。字段来源 `backend/domain/contracts.py`。
 */

import { TERMINAL_EVENT_TYPES, TERMINAL_RUN_STATUSES } from "./contracts.enums.generated";
import type { Action, BriefStatus, EventType, MessageStage, MessageStatus, RoleCode, RunStatus, SenderKind, SessionPhase } from "./contracts.enums.generated";

// --------------------------------------------------------------------------- //
// 事件（FR-06）
// --------------------------------------------------------------------------- //

export interface RunEvent {
  schema_version: number;
  session_id: string;
  run_id: string;
  /** 每个 run 内单调递增，从 1 开始；去重键 = run_id + event_seq */
  event_seq: number;
  type: EventType;
  occurred_at: string;
  payload: Record<string, unknown>;
}

// --------------------------------------------------------------------------- //
// 会话 / 消息 / Run 视图
// --------------------------------------------------------------------------- //

export interface SessionView {
  id: string;
  owner_email: string;
  phase: SessionPhase;
  session_version: number;
  current_product_version: number;
  current_audit_id: string | null;
  active_run_id: string | null;
  problem_statement: string;
  brief_status: BriefStatus;
  current_loop_id: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  message_count: number;
}

export interface MessageView {
  id: string;
  session_id: string;
  /** 会话内单调递增 */
  seq: number;
  sender_kind: SenderKind;
  role_code: RoleCode | null;
  stage: MessageStage;
  content: string;
  status: MessageStatus;
  run_id: string | null;
  audit_id: string | null;
  created_at: string;
}

export interface RunView {
  id: string;
  session_id: string;
  action: Action;
  status: RunStatus;
  request_id: string;
  base_session_version: number;
  base_product_version: number;
  result_product_version: number | null;
  lease_owner: string | null;
  lease_epoch: number;
  lease_expires_at: number | null;
  parent_run_id: string | null;
  audit_id: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  deadline_at: number | null;
}

// --------------------------------------------------------------------------- //
// 列表分页包装（§5.2）
// --------------------------------------------------------------------------- //

export interface SessionListPage {
  items: SessionView[];
  next_cursor: string | null;
}

export interface MessageListPage {
  items: MessageView[];
  next_before_seq: number | null;
}

export interface DeletedSession {
  session_id: string;
  deleted_at: string;
}

/** 统一错误体：AppError → {"error":{code,message,retryable,request_id,details}} */
export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    retryable: boolean;
    request_id: string | null;
    details: unknown;
  };
}

// --------------------------------------------------------------------------- //
// 便捷判断
// --------------------------------------------------------------------------- //

export function isTerminalRunStatus(status: RunStatus | string): boolean {
  return (TERMINAL_RUN_STATUSES as readonly string[]).includes(status);
}

export function isTerminalEventType(type: EventType | string): boolean {
  return (TERMINAL_EVENT_TYPES as readonly string[]).includes(type);
}

export function isTerminalRunEvent(event: RunEvent): boolean {
  return isTerminalEventType(event.type);
}
