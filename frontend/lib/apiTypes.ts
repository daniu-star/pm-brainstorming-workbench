/**
 * HTTP 客户端类型：「单文件 ≤800 行」拆分时从 `./api` 抽出的请求/响应辅助类型。
 *
 * 只含类型，无运行时代码；`./api` 继续 re-export，`@/lib/api` 的历史导入不变。
 */

import type { RunView } from "./contracts.generated";

/** 重试进度：让页面能显示「正在重试 2/4」而不是白屏等 20 秒。 */
export type RetryNotice = {
  /** 请求路径，例如 /api/v2/llm-config */
  path: string;
  /** 即将进行的第几次重试（1 表示第一次重试，不是第一次尝试） */
  attempt: number;
  /** 总共最多尝试几次（含首次） */
  attempts: number;
  /** 面向用户的简短原因 */
  reason: string;
};
export type QueryValue = string | number | boolean | null | undefined;
export interface V2RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE" | "PATCH";
  body?: unknown;
  query?: Record<string, QueryValue>;
  /** 幂等请求 ID；写请求缺省自动生成 */
  requestId?: string;
  signal?: AbortSignal;
  /** 单请求超时覆盖（毫秒）；沙箱执行这类长任务需要 > 默认 15s */
  timeoutMs?: number;
  headers?: Record<string, string>;
  /**
   * 瞬时故障（fetch 失败 / 超时 / 502-504）是否自动重试。
   *
   * 默认 GET 开启、写请求关闭；携带 `Idempotency-Key` 的写请求（命令、建会话、
   * 取消、重试）可以显式打开——后端按 request_id 去重，重放不会产生副作用。
   */
  retryTransient?: boolean;
}
export interface RunListPage {
  items: RunView[];
  next_cursor: string | null;
}
export interface SendCommandOptions {
  expectedSessionVersion?: number | null;
  requestId?: string;
  /** 直接给出完整 payload 时使用（默认由 action 泛型推导） */
  rawPayload?: Record<string, unknown>;
}
export interface LoopListOptions {
  limit?: number;
  signal?: AbortSignal;
}
