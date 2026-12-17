import type { NextRequest } from "next/server";
import crypto from "node:crypto";
import tls from "node:tls";
import net from "node:net";

/**
 * 邮件投递代理（Vercel Serverless）。
 *
 * 为什么存在：Hugging Face Space 等容器平台封禁出站 25/465/587，后端无法直连 SMTP。
 * 后端 `backend/core/auth.py::_send_via_proxy` 会 POST 到这里，由本路由完成真正的 SMTP 投递。
 *
 * 鉴权：请求头 `x-api-key` 必须等于 `EMAIL_PROXY_KEY`；未配置则直接 500（fail-closed，
 * 避免成为公开的开放中继）。
 *
 * Round155（09-server P1）加固：
 * 1. SMTP 凭据优先来自代理侧环境变量（`SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD/SMTP_PORT`）；
 *    仅当代理侧**完全未配置**凭据时，才在「x-api-key 已校验 + 主机白名单 + 465 端口」的
 *    前提下受控回退到请求体里的 `smtp_*`（兼容 Vercel 未单独配置 SMTP 变量的部署，
 *    Round156 修复线上 503：Vercel 侧只有 EMAIL_PROXY_KEY，凭据实际都在 HF Space）；
 * 2. `SMTP_HOST` 必须命中白名单（`EMAIL_SMTP_ALLOWED_HOSTS`，默认 smtp.qq.com /
 *    smtp.163.com / smtp.exmail.qq.com）；`SMTP_PORT` 只允许 25/465/587，且仅支持 465；
 * 3. 每 IP 10 次/分钟 + 全局 60 次/分钟（内存滑动窗口），请求体上限 64KB；
 * 4. 主题/发件人/收件人清洗 CRLF 与控制字符，杜绝邮件头注入；
 * 5. 保持 `x-api-key` 常量时间比较。
 */

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ProxyPayload = {
  to_email?: string;
  subject?: string;
  text?: string;
  html?: string;
  /** 请求体凭据：仅当代理侧未配置 SMTP_* 时受控回退使用（主机白名单 + 465 端口）。 */
  smtp_host?: string;
  /** 仅回退路径使用；代理侧 `SMTP_PORT` 优先。 */
  smtp_port?: string | number;
  /** 仅回退路径使用；代理侧 `SMTP_USERNAME` 优先。 */
  smtp_user?: string;
  /** 仅回退路径使用；代理侧 `SMTP_PASSWORD` 优先，绝不回显。 */
  smtp_password?: string;
  smtp_from_name?: string;
};

const SMTP_TIMEOUT_MS = 20_000;

/** 请求体上限（字节）：验证码邮件正文远小于此，防止超大 body 打满内存/带宽。 */
const MAX_BODY_BYTES = 64 * 1024;

/** 限流窗口与配额（内存滑动窗口；Serverless 单实例内足够兜底，跨实例由平台/API key 兜底）。 */
const RATE_LIMIT_WINDOW_MS = 60_000;
const RATE_LIMIT_PER_IP = 10;
const RATE_LIMIT_GLOBAL = 60;
const RATE_LIMIT_MAX_TRACKED_IPS = 2048;

/** 允许的 SMTP 主机白名单默认值（仓库实际使用 smtp.163.com；另含 QQ 邮箱常用主机）。 */
const DEFAULT_ALLOWED_SMTP_HOSTS = ["smtp.qq.com", "smtp.163.com", "smtp.exmail.qq.com"];

/** 允许的 SMTP 端口：25/465/587；极简客户端仅支持 465 隐式 TLS（25/587 需 STARTTLS，下面拒绝）。 */
const ALLOWED_SMTP_PORTS = new Set([25, 465, 587]);

const ipRequestLog = new Map<string, number[]>();
let globalRequestLog: number[] = [];

/** 定长摘要后再比较：避免按字符提前返回带来的时序侧信道，也兼容长度不同的输入。 */
function keyMatches(provided: string, expected: string): boolean {
  const a = crypto.createHash("sha256").update(provided, "utf-8").digest();
  const b = crypto.createHash("sha256").update(expected, "utf-8").digest();
  return crypto.timingSafeEqual(a, b);
}
const EMAIL_RE = /^[^\s@,;:<>]+@[^\s@,;:<>]+\.[^\s@,;:<>]+$/;

/** 折叠 CR/LF 与控制字符：这是邮件头注入（伪造 Bcc/额外收件人）的载体。 */
function sanitizeHeaderValue(value: string): string {
  return value.replace(/[\r\n\x00-\x1f\x7f]+/g, " ").trim();
}

function readString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function allowedSmtpHosts(): Set<string> {
  const configured = (process.env.EMAIL_SMTP_ALLOWED_HOSTS || "").trim();
  const source = configured ? configured.split(",") : DEFAULT_ALLOWED_SMTP_HOSTS;
  return new Set(
    source
      .map((host) => host.trim().toLowerCase().replace(/\.$/, ""))
      .filter((host) => host.length > 0 && host !== "*"),
  );
}

function isAllowedSmtpHost(host: string): boolean {
  const normalized = host.trim().toLowerCase().replace(/\.$/, "");
  return normalized.length > 0 && allowedSmtpHosts().has(normalized);
}

/** 代理侧真实客户端 IP：优先 `x-real-ip`（平台写入），其次 `x-forwarded-for` 首项。 */
function clientIp(request: NextRequest): string {
  const realIp = (request.headers.get("x-real-ip") || "").trim();
  if (realIp) return realIp.slice(0, 64);
  const forwarded = (request.headers.get("x-forwarded-for") || "").split(",")[0]?.trim() || "";
  return (forwarded || "unknown").slice(0, 64);
}

function pruneTimestamps(log: number[], now: number): number[] {
  const cutoff = now - RATE_LIMIT_WINDOW_MS;
  let index = 0;
  while (index < log.length && log[index] <= cutoff) index += 1;
  return index > 0 ? log.slice(index) : log;
}

function retryAfterSecondsFor(log: number[], now: number): number {
  if (log.length === 0) return 1;
  return Math.max(1, Math.ceil((log[0] + RATE_LIMIT_WINDOW_MS - now) / 1000));
}

function pruneTrackedIps(now: number): void {
  if (ipRequestLog.size <= RATE_LIMIT_MAX_TRACKED_IPS) return;
  for (const [key, log] of ipRequestLog) {
    const kept = pruneTimestamps(log, now);
    if (kept.length === 0) ipRequestLog.delete(key);
    else ipRequestLog.set(key, kept);
  }
}

/** 每 IP 滑动窗口；放在鉴权之前，顺带限制 API key 的暴力尝试。 */
function takeIpRateLimit(ip: string, now = Date.now()): { ok: boolean; retryAfterSeconds: number } {
  pruneTrackedIps(now);
  const log = pruneTimestamps(ipRequestLog.get(ip) || [], now);
  if (log.length >= RATE_LIMIT_PER_IP) {
    ipRequestLog.set(ip, log);
    return { ok: false, retryAfterSeconds: retryAfterSecondsFor(log, now) };
  }
  log.push(now);
  ipRequestLog.set(ip, log);
  return { ok: true, retryAfterSeconds: 0 };
}

/** 全局限流；只统计已通过鉴权的请求，未授权流量无法打满全局额度误伤正常用户。 */
function takeGlobalRateLimit(now = Date.now()): { ok: boolean; retryAfterSeconds: number } {
  globalRequestLog = pruneTimestamps(globalRequestLog, now);
  if (globalRequestLog.length >= RATE_LIMIT_GLOBAL) {
    return { ok: false, retryAfterSeconds: retryAfterSecondsFor(globalRequestLog, now) };
  }
  globalRequestLog.push(now);
  return { ok: true, retryAfterSeconds: 0 };
}

function rateLimited(scope: "ip" | "global", retryAfterSeconds: number): Response {
  const detail =
    scope === "ip"
      ? `请求过于频繁：每个 IP 每分钟最多 ${RATE_LIMIT_PER_IP} 次，请 ${retryAfterSeconds} 秒后再试`
      : `邮件代理繁忙：全局每分钟最多 ${RATE_LIMIT_GLOBAL} 次，请 ${retryAfterSeconds} 秒后再试`;
  return Response.json(
    { success: false, error: detail },
    { status: 429, headers: { "Retry-After": String(retryAfterSeconds) } },
  );
}

function encodeWord(value: string): string {
  // RFC 2047：中文主题必须编码，否则多数邮件客户端会乱码。
  // 先折叠 CR/LF/控制字符，保证可打印 ASCII 分支永远不会把换行带进邮件头。
  const safe = sanitizeHeaderValue(value);
  if (/^[\x20-\x7E]*$/.test(safe)) return safe;
  return `=?UTF-8?B?${Buffer.from(safe, "utf-8").toString("base64")}?=`;
}

function dotStuff(body: string): string {
  return body.replace(/\r?\n/g, "\r\n").replace(/^\./gm, "..");
}

function buildMessage(payload: Required<Pick<ProxyPayload, "to_email" | "subject">> & ProxyPayload): string {
  const boundary = `pmb-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  const fromName = encodeWord(payload.smtp_from_name || "PM Brainstorm");
  const from = `${fromName} <${payload.smtp_user}>`;
  const text = payload.text || "";
  const html = payload.html || "";

  const headers = [
    `From: ${from}`,
    `To: <${payload.to_email}>`,
    `Subject: ${encodeWord(payload.subject)}`,
    `Date: ${new Date().toUTCString()}`,
    `Message-ID: <${Date.now()}.${Math.random().toString(36).slice(2)}@brainstorming.top>`,
    "MIME-Version: 1.0",
  ];

  if (html) {
    headers.push(`Content-Type: multipart/alternative; boundary="${boundary}"`);
    const body = [
      "",
      `--${boundary}`,
      'Content-Type: text/plain; charset="UTF-8"',
      "Content-Transfer-Encoding: base64",
      "",
      Buffer.from(text || "", "utf-8").toString("base64").replace(/(.{76})/g, "$1\r\n"),
      `--${boundary}`,
      'Content-Type: text/html; charset="UTF-8"',
      "Content-Transfer-Encoding: base64",
      "",
      Buffer.from(html, "utf-8").toString("base64").replace(/(.{76})/g, "$1\r\n"),
      `--${boundary}--`,
      "",
    ].join("\r\n");
    return `${headers.join("\r\n")}\r\n${body}`;
  }

  headers.push('Content-Type: text/plain; charset="UTF-8"');
  headers.push("Content-Transfer-Encoding: base64");
  const body = `\r\n${Buffer.from(text, "utf-8").toString("base64").replace(/(.{76})/g, "$1\r\n")}\r\n`;
  return `${headers.join("\r\n")}${body}`;
}

type SmtpResult = { ok: boolean; code: number; last: string };

/** 极简 SMTP 客户端：EHLO → AUTH LOGIN → MAIL/RCPT/DATA → QUIT。 */
function sendMail(options: {
  host: string;
  port: number;
  secure: boolean;
  user: string;
  password: string;
  from: string;
  to: string;
  message: string;
}): Promise<SmtpResult> {
  return new Promise((resolve, reject) => {
    const socket = options.secure
      ? tls.connect({ host: options.host, port: options.port, servername: options.host })
      : net.connect({ host: options.host, port: options.port });

    let buffer = "";
    let step = 0;
    let last = "";
    let settled = false;
    let awaitingDataEnd = false;

    const finish = (result: SmtpResult | Error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try {
        socket.destroy();
      } catch {
        /* already closed */
      }
      if (result instanceof Error) reject(result);
      else resolve(result);
    };

    const timer = setTimeout(() => finish(new Error(`smtp timeout after ${SMTP_TIMEOUT_MS}ms`)), SMTP_TIMEOUT_MS);

    const write = (line: string) => {
      socket.write(`${line}\r\n`);
    };

    const replies: Record<number, (code: number, text: string) => void> = {
      0: (code) => {
        if (code !== 220) return finish(new Error(`greeting ${code}: ${last}`));
        write("EHLO localhost");
        step = 1;
      },
      1: (code) => {
        if (code !== 250) return finish(new Error(`ehlo ${code}: ${last}`));
        write("AUTH LOGIN");
        step = 2;
      },
      2: (code) => {
        if (code !== 334) return finish(new Error(`auth login ${code}: ${last}`));
        write(Buffer.from(options.user, "utf-8").toString("base64"));
        step = 3;
      },
      3: (code) => {
        if (code !== 334) return finish(new Error(`auth user ${code}: ${last}`));
        write(Buffer.from(options.password, "utf-8").toString("base64"));
        step = 4;
      },
      4: (code) => {
        if (code !== 235) return finish(new Error(`auth failed ${code}: ${last}`));
        write(`MAIL FROM:<${options.from}>`);
        step = 5;
      },
      5: (code) => {
        if (code !== 250) return finish(new Error(`mail from ${code}: ${last}`));
        write(`RCPT TO:<${options.to}>`);
        step = 6;
      },
      6: (code) => {
        if (code !== 250 && code !== 251) return finish(new Error(`rcpt ${code}: ${last}`));
        write("DATA");
        step = 7;
      },
      7: (code) => {
        if (code !== 354) return finish(new Error(`data ${code}: ${last}`));
        awaitingDataEnd = true;
        socket.write(`${dotStuff(options.message)}\r\n.\r\n`);
        step = 8;
      },
      8: (code) => {
        if (code !== 250) return finish(new Error(`message rejected ${code}: ${last}`));
        finish({ ok: true, code, last });
        try {
          write("QUIT");
        } catch {
          /* ignore */
        }
      },
    };

    socket.setEncoding("utf-8");
    socket.on("data", (chunk: string) => {
      buffer += chunk;
      // 逐条应答解析：以 "NNN " 结束多行响应
      for (;;) {
        const match = /^([0-9]{3})[ -]([^\r\n]*)\r?\n/.exec(buffer);
        if (!match) return;
        buffer = buffer.slice(match[0].length);
        const code = Number(match[1]);
        last = `${match[1]} ${match[2]}`;
        if (match[0][3] === "-") continue; // 多行应答，继续读
        if (awaitingDataEnd && code !== 250 && code < 300) continue;
        const handler = replies[step];
        if (!handler) return finish(new Error(`unexpected state ${step}: ${last}`));
        handler(code, match[2]);
        if (settled) return;
      }
    });
    socket.on("error", (error: Error) => finish(error));
    socket.on("close", () => finish(new Error(`socket closed before completion (last: ${last || "none"})`)));
  });
}

type SmtpCredentials = {
  source: "env" | "payload";
  host: string;
  port: number;
  user: string;
  password: string;
};

type CredentialResolution = {
  ok: boolean;
  creds?: SmtpCredentials;
  status?: number;
  error?: string;
};

/**
 * 解析 SMTP 凭据：代理侧环境变量优先；完全未配置时才受控回退请求体。
 *
 * 为什么保留回退：生产 Vercel 侧只配了 `EMAIL_PROXY_KEY`，SMTP 凭据都在 HF Space
 * 的 `SMTP_*` 里（Round155 改成「无代理侧凭据即 503」后验证码全量失败，日志见
 * `event=auth.email_proxy_http_error status=503`）。回退路径仍要求：
 * 调用方通过 x-api-key 校验、主机命中白名单、端口只能是 465（隐式 TLS）；
 * 凭据不进入响应/日志。
 */
function resolveSmtpCredentials(payload: ProxyPayload): CredentialResolution {
  const envHost = (process.env.SMTP_HOST || "").trim();
  const envUser = (process.env.SMTP_USERNAME || "").trim();
  const envPassword = process.env.SMTP_PASSWORD || "";
  if (envHost || envUser || envPassword) {
    if (!envHost || !envUser || !envPassword) {
      return {
        ok: false,
        status: 503,
        error: "邮件代理 SMTP 凭据配置不完整（SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD）",
      };
    }
    if (!isAllowedSmtpHost(envHost)) {
      return { ok: false, status: 503, error: `SMTP_HOST ${envHost} 不在允许的主机白名单内` };
    }
    if (/[\r\n\x00-\x1f\x7f<>]/.test(envUser)) {
      return { ok: false, status: 503, error: "SMTP_USERNAME 配置非法" };
    }
    const port = Number((process.env.SMTP_PORT || "465").trim());
    if (!Number.isInteger(port) || !ALLOWED_SMTP_PORTS.has(port)) {
      return { ok: false, status: 503, error: "SMTP_PORT 不在允许的端口白名单（25/465/587）内" };
    }
    if (port !== 465) {
      // 25/587 需要 STARTTLS 才能安全提交口令；极简客户端不支持，直接拒绝而非明文发 AUTH。
      return { ok: false, status: 400, error: `不支持的 SMTP 端口 ${port}：请使用 465（SSL），或为 587 配置 STARTTLS` };
    }
    return { ok: true, creds: { source: "env", host: envHost, port, user: envUser, password: envPassword } };
  }

  // 受控回退：仅当代理侧完全未配置 SMTP_* 时使用请求体凭据（主机白名单 + 465）。
  const host = readString(payload.smtp_host).trim().toLowerCase().replace(/\.$/, "");
  const user = readString(payload.smtp_user).trim();
  const password = readString(payload.smtp_password);
  if (!host || !user || !password) {
    return {
      ok: false,
      status: 400,
      error: "代理未配置 SMTP 凭据，且请求体缺少 smtp_host/smtp_user/smtp_password",
    };
  }
  if (!isAllowedSmtpHost(host)) {
    return { ok: false, status: 400, error: `smtp_host ${host} 不在允许的主机白名单内` };
  }
  if (/[\r\n\x00-\x1f\x7f<>]/.test(user)) {
    return { ok: false, status: 400, error: "smtp_user 配置非法" };
  }
  if (password.length > 512 || /[\r\n\x00-\x1f\x7f]/.test(password)) {
    return { ok: false, status: 400, error: "smtp_password 配置非法" };
  }
  const port = Number(String(payload.smtp_port ?? "465").trim() || "465");
  if (!Number.isInteger(port) || !ALLOWED_SMTP_PORTS.has(port)) {
    return { ok: false, status: 400, error: "smtp_port 不在允许的端口白名单（25/465/587）内" };
  }
  if (port !== 465) {
    return { ok: false, status: 400, error: `不支持的 SMTP 端口 ${port}：请使用 465（SSL），或为 587 配置 STARTTLS` };
  }
  return { ok: true, creds: { source: "payload", host, port, user, password } };
}

export async function POST(request: NextRequest) {
  const expected = process.env.EMAIL_PROXY_KEY || "";
  if (!expected) {
    return Response.json(
      { success: false, error: "EMAIL_PROXY_KEY 未配置，邮件代理拒绝服务" },
      { status: 500 },
    );
  }

  // 先按 IP 限流（鉴权之前）：限制 API key 暴力尝试与单 IP 刷量。
  const ipLimit = takeIpRateLimit(clientIp(request));
  if (!ipLimit.ok) return rateLimited("ip", ipLimit.retryAfterSeconds);

  const provided = request.headers.get("x-api-key") || "";
  if (!keyMatches(provided, expected)) {
    return Response.json({ success: false, error: "Unauthorized" }, { status: 401 });
  }

  // 全局桶只统计已通过鉴权的请求：未授权流量不能把全局额度打满、误伤正常发信。
  const globalLimit = takeGlobalRateLimit();
  if (!globalLimit.ok) return rateLimited("global", globalLimit.retryAfterSeconds);

  // body 上限 64KB：先看 Content-Length 快速拒绝，再按实际读到的字节数兜底（chunked/伪造头）。
  const declared = Number(request.headers.get("content-length") || "0");
  if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) {
    return Response.json(
      { success: false, error: `请求体过大（上限 ${MAX_BODY_BYTES} 字节）` },
      { status: 413 },
    );
  }
  let raw: string;
  try {
    raw = await request.text();
  } catch {
    return Response.json({ success: false, error: "invalid request body" }, { status: 400 });
  }
  if (Buffer.byteLength(raw, "utf-8") > MAX_BODY_BYTES) {
    return Response.json(
      { success: false, error: `请求体过大（上限 ${MAX_BODY_BYTES} 字节）` },
      { status: 413 },
    );
  }

  let payload: ProxyPayload;
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return Response.json({ success: false, error: "invalid json body" }, { status: 400 });
    }
    payload = parsed as ProxyPayload;
  } catch {
    return Response.json({ success: false, error: "invalid json body" }, { status: 400 });
  }

  // 凭据：代理侧环境变量优先；完全未配置时受控回退请求体（白名单主机 + 465）。
  const resolved = resolveSmtpCredentials(payload);
  if (!resolved.ok || !resolved.creds) {
    return Response.json(
      { success: false, error: resolved.error || "SMTP 凭据不可用" },
      { status: resolved.status ?? 503 },
    );
  }
  const creds = resolved.creds;

  // 收件人/主题/发件人清洗：拒绝含 CR/LF 的收件人（先于 trim 检查，尾随换行也拒绝），
  // 主题与显示名折叠换行（防头注入）。
  const rawToInput = readString(payload.to_email);
  if (/[\r\n\x00-\x1f\x7f]/.test(rawToInput)) {
    return Response.json(
      { success: false, error: `invalid to_email: ${sanitizeHeaderValue(rawToInput).slice(0, 120)}` },
      { status: 400 },
    );
  }
  const to = rawToInput.trim();
  if (!EMAIL_RE.test(to)) {
    return Response.json(
      { success: false, error: `invalid to_email: ${sanitizeHeaderValue(rawToInput).slice(0, 120)}` },
      { status: 400 },
    );
  }
  const subject = sanitizeHeaderValue(readString(payload.subject)) || "验证码";
  const fromName = sanitizeHeaderValue(readString(payload.smtp_from_name)) || "PM Brainstorm";
  const text = readString(payload.text);
  const html = readString(payload.html);

  const message = buildMessage({
    to_email: to,
    subject,
    smtp_user: creds.user,
    smtp_from_name: fromName,
    text,
    html,
  });

  try {
    const result = await sendMail({
      host: creds.host,
      port: creds.port,
      secure: creds.port === 465,
      user: creds.user,
      password: creds.password,
      from: creds.user,
      to,
      message,
    });
    return Response.json({ success: result.ok, code: result.code });
  } catch (error) {
    const message_ = error instanceof Error ? error.message : String(error);
    return Response.json({ success: false, error: message_.slice(0, 300) }, { status: 502 });
  }
}

export async function GET() {
  // 不暴露任何配置状态（是否配了 KEY / SMTP），减少攻击面探测；只返回无敏感的版本标记，
  // 便于部署后确认线上路由已切到带受控回退的版本。
  return Response.json({ ok: true, revision: "r156-email-fallback" });
}
