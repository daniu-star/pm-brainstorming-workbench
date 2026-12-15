import { NextRequest } from "next/server";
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
 */

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ProxyPayload = {
  to_email?: string;
  subject?: string;
  text?: string;
  html?: string;
  smtp_host?: string;
  smtp_port?: string | number;
  smtp_user?: string;
  smtp_password?: string;
  smtp_from_name?: string;
};

const SMTP_TIMEOUT_MS = 20_000;

/** 定长摘要后再比较：避免按字符提前返回带来的时序侧信道，也兼容长度不同的输入。 */
function keyMatches(provided: string, expected: string): boolean {
  const a = crypto.createHash("sha256").update(provided, "utf-8").digest();
  const b = crypto.createHash("sha256").update(expected, "utf-8").digest();
  return crypto.timingSafeEqual(a, b);
}
const EMAIL_RE = /^[^\s@,;:<>]+@[^\s@,;:<>]+\.[^\s@,;:<>]+$/;

function encodeWord(value: string): string {
  // RFC 2047：中文主题必须编码，否则多数邮件客户端会乱码。
  if (/^[\x20-\x7E]*$/.test(value)) return value;
  return `=?UTF-8?B?${Buffer.from(value, "utf-8").toString("base64")}?=`;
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

export async function POST(request: NextRequest) {
  const expected = process.env.EMAIL_PROXY_KEY || "";
  if (!expected) {
    return Response.json(
      { success: false, error: "EMAIL_PROXY_KEY 未配置，邮件代理拒绝服务" },
      { status: 500 },
    );
  }
  const provided = request.headers.get("x-api-key") || "";
  if (!keyMatches(provided, expected)) {
    return Response.json({ success: false, error: "Unauthorized" }, { status: 401 });
  }

  let payload: ProxyPayload;
  try {
    payload = (await request.json()) as ProxyPayload;
  } catch {
    return Response.json({ success: false, error: "invalid json body" }, { status: 400 });
  }

  const to = (payload.to_email || "").trim();
  // 凭据优先留在代理侧（Vercel 环境变量）：这样 SMTP 授权码不必随请求体穿过第三方。
  // 未配置代理侧凭据时，才兼容旧行为由调用方在 body 里携带。
  const envHost = (process.env.SMTP_HOST || "").trim();
  const envUser = (process.env.SMTP_USERNAME || "").trim();
  const envPassword = process.env.SMTP_PASSWORD || "";
  const useEnvCreds = Boolean(envHost && envUser && envPassword);
  const host = useEnvCreds ? envHost : (payload.smtp_host || "").trim();
  const user = useEnvCreds ? envUser : (payload.smtp_user || "").trim();
  const password = useEnvCreds ? envPassword : payload.smtp_password || "";
  const port = Number(useEnvCreds ? process.env.SMTP_PORT || 465 : payload.smtp_port || 465);
  if (!EMAIL_RE.test(to)) return Response.json({ success: false, error: `invalid to_email: ${to}` }, { status: 400 });
  if (port === 587 || port === 25) {
    // 这两个端口需要 STARTTLS 才能安全提交口令；极简客户端不支持，直接拒绝而非明文发 AUTH。
    return Response.json(
      { success: false, error: `不支持的 SMTP 端口 ${port}：请使用 465（SSL），或为 587 配置 STARTTLS` },
      { status: 400 },
    );
  }
  if (!host || !user || !password) {
    return Response.json({ success: false, error: "smtp_host/smtp_user/smtp_password 必填" }, { status: 400 });
  }

  const message = buildMessage({ ...payload, to_email: to, subject: payload.subject || "验证码" });
  const secure = port !== 25 && port !== 587;

  try {
    const result = await sendMail({
      host,
      port,
      secure,
      user,
      password,
      from: user,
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
  // 不暴露任何配置状态（是否配了 KEY / SMTP），减少攻击面探测。
  return Response.json({ ok: true });
}
