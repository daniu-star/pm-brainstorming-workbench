"use client";

/**
 * 轻量埋点（评审 F1）：
 * - 直接 `fetch` 到后端 `/api/v2/events`（允许匿名、服务端限流、写 JSONL），不引第三方 SDK；
 * - `keepalive: true`：开始议题 / 登录成功这类紧接着就跳转的动作也能把事件带出去；
 * - 失败静默：埋点永远不能阻塞或打断主流程；
 * - 只上报事件名与少量枚举/计数属性，不收集邮箱、问题正文、报告内容等可识别信息。
 */
export type AnalyticsEvent =
  | "landing_view"
  | "problem_submit"
  | "auth_success"
  | "session_created"
  | "audit_answer"
  | "report_view"
  | "report_shared";

const EVENTS_ENDPOINT = "/api/v2/events";
const MAX_PROP_KEYS = 8;
const MAX_PROP_STRING = 120;

function sanitizeProps(props: Record<string, unknown>): Record<string, string | number | boolean> {
  const clean: Record<string, string | number | boolean> = {};
  try {
    let count = 0;
    for (const [key, value] of Object.entries(props)) {
      if (count >= MAX_PROP_KEYS) break;
      if (value === undefined || value === null) continue;
      if (typeof value === "string") {
        clean[key] = value.slice(0, MAX_PROP_STRING);
        count += 1;
      } else if (typeof value === "number" && Number.isFinite(value)) {
        clean[key] = value;
        count += 1;
      } else if (typeof value === "boolean") {
        clean[key] = value;
        count += 1;
      }
    }
  } catch {
    // 属性不可序列化时只丢属性，不影响事件本身。
  }
  return clean;
}

/**
 * 上报一个产品事件。任何异常都被吞掉：网络断开、接口 4xx/5xx、隐私模式写失败都不影响用户操作。
 */
export function track(event: AnalyticsEvent, props: Record<string, unknown> = {}): void {
  if (typeof window === "undefined") return;
  try {
    const body = JSON.stringify({
      event,
      props: sanitizeProps(props),
      path: window.location.pathname,
    });
    void fetch(EVENTS_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
      credentials: "same-origin",
    }).catch(() => {});
  } catch {
    // 静默失败：埋点不是主流程的一部分。
  }
}

/**
 * 报告查看埋点（评审 F1 第 5 个关键点）：在报告页 `/session/[id]/report`、
 * 公开分享页 `/r/[token]` 挂载完成时各调用一次。
 */
export function trackReportView(source: "report" | "public", sessionId?: string): void {
  track("report_view", { source, session_id: sessionId ?? undefined });
}

/**
 * 分享埋点（评审 F1 第 6 个关键点）：在生成/复制公开链接成功时调用一次。
 */
export function trackReportShare(source: "report" | "public", sessionId?: string): void {
  track("report_shared", { source, session_id: sessionId ?? undefined });
}
