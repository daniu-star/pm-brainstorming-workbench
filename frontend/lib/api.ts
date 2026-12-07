/**
 * HTTP 客户端（M1）
 *
 * 两套入口并存：
 * - 旧入口 `api()` / `apiUrl()` / `statusMessage()`：迁移期旧路由（`/api/session/*`、
 *   `/api/brainstorm/*`、`/api/canvas/*`、`/api/interview/*`）仍在用，行为保持不变。
 * - v2 入口：`createSession` / `sendCommand` / `getRunSnapshot` ... 对应
 *   `docs/v4-m1-interfaces.md` §5.2 的 `/api/v2` 端点表。写请求统一携带
 *   `Idempotency-Key`（值 = body.request_id，缺省时用 `crypto.randomUUID()` 生成）。
 *
 * 错误统一为 `ApiError(code, message, status, retryable, details, requestId)`；
 * 为兼容旧调用方额外保留 `status` / `payload` 字段（login 页读 `payload.detail`、
 * AuthGate 读 `status`）。
 * - 「单文件 ≤800 行」拆分：传输层（请求/重试/超时/请求号/错误类型与错误文案）
 *   在 `./apiTransport`，请求/响应辅助类型在 `./apiTypes`。本文件保留 `API_BASE`
 *   解析与业务接口函数，并 re-export 全部历史导出，导入路径与导出名不变。
 */

import type {
  Action,
  AuditSnapshot,
  CanvasProjection,
  CommandPayloadMap,
  CommandReceipt,
  ControlReceipt,
  DeletedSession,
  Evidence,
  LoopArtifactResponse,
  LoopDecisionPayload,
  LoopListPage,
  LoopRoundView,
  LoopSnapshot,
  MessageListPage,
  MessageView,
  ProductState,
  RunReceipt,
  RunSnapshot,
  RunView,
  SessionListPage,
  SessionView,
  StartLoopPayload,
} from "./contracts.generated";

import type {
  LoopListOptions,
  QueryValue,
  RetryNotice,
  RunListPage,
  SendCommandOptions,
  V2RequestOptions,
} from "./apiTypes";
import { isApiError, newRequestId, requestLegacy, requestV2 } from "./apiTransport";

/**
 * API 基址解析（第 42 批，线上登录 100% 失败的真因）。
 *
 * 线上 Vercel 项目的环境变量把 `NEXT_PUBLIC_API_URL` 覆盖成了
 * `https://123chenjunliang-pm-brainstorm-workbench.hf.space`，构建时被内联进 bundle，
 * 于是浏览器对 hf.space 发 JSON POST → 触发 CORS 预检 → HF 平台代理的预检响应
 * 没有 `Access-Control-Allow-Credentials` → 浏览器直接拒绝（表现为
 * `TypeError: Failed to fetch` / 「网络连接失败」）。这不是网络抖动，改重试也修不好。
 *
 * 因此生产环境（页面不是 localhost）一律走同源 `/backend`（由 next.config.js 的
 * rewrites 反代到 Space），只有本地开发才允许绝对地址（127.0.0.1:8001）。
 * 需要跨域直连的极少数场景用 `NEXT_PUBLIC_ALLOW_CROSS_ORIGIN_API=1` 显式放开。
 */
function resolveApiBase(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL ?? "").trim();
  const allowCrossOrigin = process.env.NEXT_PUBLIC_ALLOW_CROSS_ORIGIN_API === "1";
  const isAbsolute = /^https?:\/\//i.test(configured);

  if (!isAbsolute) {
    // 相对路径（/backend）或空值：直接使用；空值时线上同源、本地回退到 8001。
    return configured || (typeof window === "undefined" ? "/backend" : "http://127.0.0.1:8001");
  }

  if (typeof window === "undefined") return configured;
  const host = window.location.hostname;
  const isLocalPage = host === "localhost" || host === "127.0.0.1" || host === "::1";
  if (isLocalPage || allowCrossOrigin) return configured;

  // 生产页面 + 绝对基址 = 必然跨域，预检过不去：强制同源反代。
  return "/backend";
}

export const API_BASE = resolveApiBase();

// --------------------------------------------------------------------------- //
// 传输层入口（实现见 ./apiTransport；这里只注入运行时解析出的 API_BASE）
// --------------------------------------------------------------------------- //

export function api<T>(path: string, options?: RequestInit): Promise<T> {
  const request = requestLegacy<T>(API_BASE, path, options);
  if (typeof window === "undefined" || path.startsWith("/api/auth")) return request;
  return request.catch((error: unknown) => {
    // 业务接口 401 = 登录态过期：拉起全局登录弹窗，而不是把「请先登录」当错误文本抛给用户。
    if (isApiError(error) && error.status === 401) {
      window.dispatchEvent(new CustomEvent("pm:auth-required"));
    }
    throw error;
  });
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function apiV2<T>(path: string, options: V2RequestOptions = {}): Promise<T> {
  return requestV2<T>(API_BASE, path, options);
}

// --------------------------------------------------------------------------- //
// 再导出：保持 `@/lib/api` 的导出面不变
// --------------------------------------------------------------------------- //

export {
  ApiError,
  CODE_MESSAGES,
  FIRST_ATTEMPT_TIMEOUT_MS,
  NETWORK_ERROR_MESSAGE,
  NETWORK_ERROR_UNRETRIED_MESSAGE,
  REQUEST_TIMEOUT_MS,
  TRANSIENT_ATTEMPTS,
  errorFromResponse,
  errorMessage,
  isApiError,
  isEndpointUnavailable,
  isNetworkFailure,
  isTransientFailure,
  isUnauthenticated,
  statusMessage,
  subscribeRetryNotices,
} from "./apiTransport";
export { newRequestId };

export type {
  LoopListOptions,
  QueryValue,
  RetryNotice,
  RunListPage,
  SendCommandOptions,
  V2RequestOptions,
};

/** 生成 SSE 事件流地址（相对路径，交由 `openRunEvents` 拼接 API_BASE）。 */
export function runEventsUrl(runId: string, afterSeq?: number): string {
  const base = `/api/v2/runs/${encodeURIComponent(runId)}/events`;
  return afterSeq !== undefined && afterSeq > 0 ? `${base}?after_seq=${afterSeq}` : base;
}

// ---- 会话 ---------------------------------------------------------------- //

export function createSession(
  problemStatement: string,
  options: { requestId?: string; signal?: AbortSignal } = {}
): Promise<SessionView> {
  return apiV2<SessionView>("/api/v2/sessions", {
    method: "POST",
    body: { problem_statement: problemStatement },
    requestId: options.requestId,
    signal: options.signal,
    retryTransient: true,
  });
}

export function listSessions(
  params: { cursor?: string | null; limit?: number } = {}
): Promise<SessionListPage> {
  return apiV2<SessionListPage>("/api/v2/sessions", {
    query: { cursor: params.cursor ?? undefined, limit: params.limit },
  });
}

export function getSession(sessionId: string, options: { signal?: AbortSignal } = {}): Promise<SessionView> {
  return apiV2<SessionView>(`/api/v2/sessions/${encodeURIComponent(sessionId)}`, { signal: options.signal });
}

export function deleteSession(
  sessionId: string,
  options: { expectedSessionVersion?: number | null; requestId?: string } = {}
): Promise<DeletedSession> {
  const requestId = options.requestId ?? newRequestId();
  return apiV2<DeletedSession>(`/api/v2/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    body: {
      request_id: requestId,
      expected_session_version: options.expectedSessionVersion ?? null,
    },
    requestId,
    retryTransient: true,
  });
}

export function listMessages(
  sessionId: string,
  params: { beforeSeq?: number; limit?: number; stage?: string; auditId?: string } = {}
): Promise<MessageListPage> {
  return apiV2<MessageListPage>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/messages`, {
    query: {
      before_seq: params.beforeSeq,
      limit: params.limit,
      stage: params.stage,
      audit_id: params.auditId,
    },
  });
}

export function listSessionRuns(
  sessionId: string,
  params: { status?: string; limit?: number } = {}
): Promise<RunListPage> {
  return apiV2<RunListPage>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/runs`, {
    query: { status: params.status, limit: params.limit },
  });
}

export function getMessage(messageId: string): Promise<MessageView> {
  return apiV2<MessageView>(`/api/v2/messages/${encodeURIComponent(messageId)}`);
}

export function getProductState(
  sessionId: string,
  version?: number
): Promise<ProductState> {
  return apiV2<ProductState>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/product-state`, {
    query: { version },
  });
}

export function getCanvas(sessionId: string, productVersion?: number): Promise<CanvasProjection> {
  return apiV2<CanvasProjection>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/canvas`, {
    query: { product_version: productVersion },
  });
}

export function getEvidence(evidenceId: string): Promise<Evidence> {
  return apiV2<Evidence>(`/api/v2/evidence/${encodeURIComponent(evidenceId)}`);
}

// ---- 命令 ---------------------------------------------------------------- //

export function sendCommand<A extends Action>(
  sessionId: string,
  action: A,
  payload?: CommandPayloadMap[A],
  options: SendCommandOptions = {}
): Promise<CommandReceipt> {
  const requestId = options.requestId ?? newRequestId();
  return apiV2<CommandReceipt>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/commands`, {
    method: "POST",
    body: {
      request_id: requestId,
      action,
      expected_session_version: options.expectedSessionVersion ?? null,
      payload: options.rawPayload ?? (payload ?? {}),
    },
    requestId,
    // 命令都带 Idempotency-Key，后端按 request_id 去重，重放安全。
    retryTransient: true,
  });
}

// ---- Run ---------------------------------------------------------------- //

export function getRun(runId: string, options: { signal?: AbortSignal } = {}): Promise<RunView> {
  return apiV2<RunView>(`/api/v2/runs/${encodeURIComponent(runId)}`, { signal: options.signal });
}

export function getRunSnapshot(runId: string, options: { signal?: AbortSignal } = {}): Promise<RunSnapshot> {
  return apiV2<RunSnapshot>(`/api/v2/runs/${encodeURIComponent(runId)}/snapshot`, { signal: options.signal });
}

export function cancelRun(runId: string, options: { requestId?: string } = {}): Promise<RunView> {
  return apiV2<RunView>(`/api/v2/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
    body: { request_id: options.requestId ?? newRequestId() },
    requestId: options.requestId,
    retryTransient: true,
  });
}

export function retryFailed(
  runId: string,
  options: { expectedSessionVersion?: number | null; requestId?: string } = {}
): Promise<RunReceipt> {
  const requestId = options.requestId ?? newRequestId();
  return apiV2<RunReceipt>(`/api/v2/runs/${encodeURIComponent(runId)}/retry-failed`, {
    method: "POST",
    body: {
      request_id: requestId,
      expected_session_version: options.expectedSessionVersion ?? null,
    },
    requestId,
    retryTransient: true,
  });
}

// ---- 审计 / 控制 ---------------------------------------------------------- //

export function getAudit(auditId: string): Promise<AuditSnapshot> {
  return apiV2<AuditSnapshot>(`/api/v2/audits/${encodeURIComponent(auditId)}`);
}

export function getControl(controlId: string): Promise<ControlReceipt> {
  return apiV2<ControlReceipt>(`/api/v2/controls/${encodeURIComponent(controlId)}`);
}

// ---- 闭环工作室 Loop Studio（契约 §6） ------------------------------------ //

export function listLoops(sessionId: string, options: LoopListOptions = {}): Promise<LoopListPage> {
  return apiV2<LoopListPage>(`/api/v2/sessions/${encodeURIComponent(sessionId)}/loops`, {
    query: { limit: options.limit },
    signal: options.signal,
  });
}

export function getLoop(loopId: string, options: { signal?: AbortSignal } = {}): Promise<LoopSnapshot> {
  return apiV2<LoopSnapshot>(`/api/v2/loops/${encodeURIComponent(loopId)}`, {
    signal: options.signal,
  });
}

export function getLoopRound(
  loopId: string,
  ordinal: number,
  options: { signal?: AbortSignal } = {}
): Promise<LoopRoundView> {
  return apiV2<LoopRoundView>(
    `/api/v2/loops/${encodeURIComponent(loopId)}/rounds/${encodeURIComponent(String(ordinal))}`,
    { signal: options.signal }
  );
}

export function getLoopArtifact(
  loopId: string,
  artifactId: string,
  options: { signal?: AbortSignal } = {}
): Promise<LoopArtifactResponse> {
  return apiV2<LoopArtifactResponse>(
    `/api/v2/loops/${encodeURIComponent(loopId)}/artifacts/${encodeURIComponent(artifactId)}`,
    { signal: options.signal }
  );
}

/** `start_loop`：创建闭环并异步启动第 1 轮；已有活跃闭环时后端返回 409 LOOP_ACTIVE。 */
export function startLoop(
  sessionId: string,
  payload: StartLoopPayload,
  options: SendCommandOptions = {}
): Promise<CommandReceipt> {
  return sendCommand(sessionId, "start_loop", payload, options);
}

/** `loop_decision`：iterate / ship / stop；返回 RunReceipt（含 run_id 与 loop_id）。 */
export function decideLoop(
  sessionId: string,
  payload: LoopDecisionPayload,
  options: SendCommandOptions = {}
): Promise<CommandReceipt> {
  return sendCommand(sessionId, "loop_decision", payload, options);
}
