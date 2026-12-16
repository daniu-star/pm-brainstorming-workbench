"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRightIcon, BrainIcon, ShieldIcon } from "@/components/icons";
import { api, ApiError } from "@/lib/api";
import { markAuthVerified } from "@/components/auth/AuthGate";
import { invalidateAuth } from "@/lib/useAuth";
import { track } from "@/lib/analytics";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const COOLDOWN_KEY = "pm_cooldown_until";

type LoginMode = "email" | "password";

interface AuthMethods {
  email_code: boolean;
  password: boolean;
  password_emails: string[];
  smtp_configured: boolean;
  email_delivery: "email" | "logs" | "unavailable";
  log_fallback: boolean;
}

interface LoginFormProps {
  /** 登录成功后的同源回跳地址；不传则由调用方通过 onSuccess 处理。 */
  next?: string;
  onSuccess?: () => void;
  /** 弹窗内使用时更紧凑：隐藏品牌头与脚注。 */
  compact?: boolean;
}

function readPersistedCooldown(): number {
  try {
    const until = Number(window.sessionStorage.getItem(COOLDOWN_KEY) || 0);
    if (!Number.isFinite(until) || until <= Date.now()) return 0;
    return Math.ceil((until - Date.now()) / 1000);
  } catch {
    return 0;
  }
}

function persistCooldown(seconds: number) {
  try {
    if (seconds > 0) {
      window.sessionStorage.setItem(COOLDOWN_KEY, String(Date.now() + seconds * 1000));
    } else {
      window.sessionStorage.removeItem(COOLDOWN_KEY);
    }
  } catch {
    // sessionStorage unavailable — cooldown just won't persist
  }
}

function readRetryAfter(requestError: unknown): number {
  if (!(requestError instanceof ApiError)) return 0;
  const detail = requestError.payload?.detail as Record<string, unknown> | undefined;
  const retryAfter = Number(detail?.retry_after ?? requestError.payload?.retry_after);
  return Number.isFinite(retryAfter) && retryAfter > 0 ? Math.ceil(retryAfter) : 0;
}

function maskEmail(value: string): string {
  const [name, domain] = value.split("@");
  if (!name || !domain) return value;
  return `${name.slice(0, 1)}${"*".repeat(Math.max(1, Math.min(4, name.length - 1)))}@${domain}`;
}

function safeNext(raw?: string): string {
  if (!raw) return "/";
  return raw.startsWith("/") && !raw.startsWith("//") && !raw.startsWith("/\\") ? raw : "/";
}

export function LoginForm({ next, onSuccess, compact = false }: LoginFormProps) {
  const router = useRouter();
  const [mode, setMode] = useState<LoginMode>("email");
  const [methods, setMethods] = useState<AuthMethods | null>(null);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [accountEmail, setAccountEmail] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [sendingCode, setSendingCode] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    const remaining = readPersistedCooldown();
    if (remaining > 0) setCooldown(remaining);
  }, []);

  useEffect(() => {
    persistCooldown(cooldown);
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => setCooldown((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  // 先问后端「哪种登录方式可用」。邮件通道不可用时默认切到管理员密码登录，
  // 避免用户先收一封永远收不到的邮件。
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const result = await api<AuthMethods>("/api/auth/methods");
        if (cancelled) return;
        setMethods(result);
        if (result.password && result.email_delivery !== "email") {
          setMode("password");
        }
      } catch {
        if (!cancelled) setMethods(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const emailUnavailable = methods !== null && methods.email_delivery !== "email";
  const passwordAvailable = Boolean(methods?.password);

  const finish = () => {
    // 登录已经成功，先让 AuthGate 知道「已校验」；否则目标页会再打一次
    // /api/auth/me（线上跨区约 0.7 秒），用户看到的是「登录成功但页面还在转」。
    markAuthVerified();
    // F1 埋点：无密码注册即登录，「注册成功」统一记为 auth_success；只记方式与入口形态，不记邮箱。
    track("auth_success", { method: mode, entry: compact ? "modal" : "page" });
    if (onSuccess) {
      onSuccess();
      return;
    }
    // 整页 /login 没有 AuthDialogHost 帮忙刷新：不丢掉 useAuth 的旧缓存，
    // 回到落地页时仍是「匿名」，1.6 秒后又会弹一次登录框（实测复现）。
    invalidateAuth();
    router.replace(safeNext(next));
  };

  const sendCode = async () => {
    if (!email.trim() || sendingCode || verifying || cooldown > 0) return;
    if (!EMAIL_RE.test(email.trim())) {
      setError("请输入有效的邮箱地址");
      return;
    }
    setSendingCode(true);
    setError(null);
    // 发码要经过后端 → 邮件代理 → SMTP，正常要 4–6 秒。先给即时反馈，
    // 否则用户会以为按钮没反应而重复点击。
    setNotice("正在发送验证码…");
    // 后端的验证码是「先落库再发信」，所以可以立刻切到输码步骤：
    // 用户敲 6 位数字的时间里请求正好跑完，感知上不再是干等 4 秒。
    setStep("code");
    try {
      const result = await api<{
        retry_after: number;
        delivery?: string;
        message?: string;
        hint?: string;
      }>("/api/auth/email/code", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
      });
      setCooldown(result.retry_after);
      if (result.delivery === "logs") {
        setNotice(
          result.message ||
            "本站没有可用的邮件通道，验证码已写入服务日志（仅平台所有者可见）。",
        );
      } else if (result.delivery === "email" || result.delivery === "proxy") {
        // email = 后端直连 SMTP；proxy = 经由 Vercel 邮件代理投递。两者都真的发出了信。
        setNotice(`验证码已发送到 ${maskEmail(email.trim())}，10 分钟内有效。未收到请查看垃圾邮件。`);
      } else if (result.delivery === "queued") {
        // queued = 后端已写下验证码，邮件在后台线程投递。这一步不再等 SMTP 往返。
        setNotice(
          result.message ||
            `验证码已发出，10 分钟内有效。没收到就等几秒，或点「重新发送」。`,
        );
      } else {
        setNotice(`验证码已发出，10 分钟内有效。`);
      }
    } catch (requestError) {
      // 发信失败要退回邮箱步骤，并清掉刚才的乐观提示。
      setStep("email");
      setNotice(null);
      const retryAfter = readRetryAfter(requestError);
      if (retryAfter > 0) setCooldown(retryAfter);
      const status = requestError instanceof ApiError ? requestError.status : 0;
      if (passwordAvailable && (status === 503 || status === 502 || status === 504)) {
        setError("邮件通道暂不可用，可改用管理员密码登录（下方一键切换）。");
      } else {
        setError(requestError instanceof Error ? requestError.message : "验证码发送失败");
      }
    } finally {
      setSendingCode(false);
    }
  };

  const submitPassword = async () => {
    if (!password || verifying) return;
    setVerifying(true);
    setError(null);
    setNotice(null);
    try {
      await api<{ authenticated: boolean }>("/api/auth/password", {
        method: "POST",
        body: JSON.stringify({
          password,
          ...(accountEmail.trim() ? { email: accountEmail.trim() } : {}),
        }),
      });
      finish();
    } catch (requestError) {
      const retryAfter = readRetryAfter(requestError);
      if (retryAfter > 0) {
        setError(`密码尝试过于频繁，请 ${retryAfter} 秒后再试。`);
      } else {
        setError(requestError instanceof Error ? requestError.message : "密码登录失败");
      }
    } finally {
      setVerifying(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (mode === "password") {
      await submitPassword();
      return;
    }
    if (step === "email") {
      await sendCode();
      return;
    }
    if (code.length !== 6 || sendingCode || verifying) return;
    setVerifying(true);
    setError(null);
    setNotice(null);
    try {
      await api<{ authenticated: boolean }>("/api/auth/email/verify", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), code }),
      });
      finish();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "登录失败");
    } finally {
      setVerifying(false);
    }
  };

  const busy = sendingCode || verifying;
  const switchMode = (nextMode: LoginMode) => {
    setMode(nextMode);
    setError(null);
    setNotice(null);
    setCode("");
    setPassword("");
    setStep("email");
  };

  const inputClass =
    "h-12 w-full rounded-[4px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-sm text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]";

  return (
    <div className={compact ? "" : "px-7"}>
      {!compact && (
        <div className="border-b border-white/10 px-7 py-6">
          <div className="flex size-11 items-center justify-center rounded-[4px] border border-[rgba(84,217,234,0.30)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
            <BrainIcon size={21} />
          </div>
          <p className="mt-6 text-[15px] font-semibold uppercase tracking-[0.06em] text-[color:var(--v-teal-lit)]">
            产品脑暴工作台 · 登录
          </p>
          <h2 className="mt-2 text-2xl font-semibold text-[color:var(--v-t1)]">
            {mode === "password" ? "使用管理员密码登录" : "登录决策台"}
          </h2>
          <p className="mt-2 text-sm leading-6 text-[color:var(--v-t3)]">
            {mode === "password"
              ? "这条登录路径完全不依赖邮件通道。"
              : "无需密码，我们会向你的邮箱发送一次性验证码。"}
          </p>
        </div>
      )}

      {compact && (
        <div className="mb-5">
          <h2 id="login-dialog-title" className="text-xl font-semibold text-[color:var(--v-t1)]">
            登录后继续
          </h2>
          <p className="mt-2 text-sm leading-6 text-[color:var(--v-t3)]">
            会话、审计与报告都绑定在你的账号上。邮箱验证码或管理员密码均可进入。
          </p>
        </div>
      )}

      {emailUnavailable && passwordAvailable && mode === "email" && (
        <div className="mb-5 rounded-lg border border-[rgba(237,179,107,0.25)] bg-[rgba(237,179,107,0.5)] px-3 py-2.5 text-xs leading-5 text-[color:var(--v-amber-lit)]">
          当前部署没有可用的邮件通道（验证码只会写进服务日志）。建议改用
          <button
            type="button"
            onClick={() => switchMode("password")}
            className="mx-1 underline decoration-[rgba(237,179,107,0.40)] underline-offset-2 hover:text-[color:var(--v-amber-lit)]"
          >
            管理员密码登录
          </button>
          。
        </div>
      )}

      <form onSubmit={submit}>
        {mode === "email" ? (
          <>
            <label htmlFor="login-email" className="mb-2 block text-xs font-medium text-[color:var(--v-t2)]">
              邮箱地址
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              disabled={step === "code"}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="name@example.com"
              aria-invalid={Boolean(error)}
              className={`${inputClass} disabled:text-[color:var(--v-t3)]`}
            />

            {step === "code" && (
              <div className="mt-5">
                <div className="mb-2 flex items-center justify-between">
                  <label htmlFor="login-code" className="text-xs font-medium text-[color:var(--v-t2)]">
                    六位验证码
                  </label>
                  <button
                    type="button"
                    disabled={cooldown > 0 || sendingCode}
                    onClick={() => void sendCode()}
                    className="text-[15px] text-[color:var(--v-teal-lit)] transition-colors disabled:text-[color:var(--v-t3)]"
                  >
                    {cooldown > 0 ? `${cooldown} 秒后重发` : sendingCode ? "发送中..." : "重新发送"}
                  </button>
                </div>
                <input
                  id="login-code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  required
                  maxLength={6}
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="000000"
                  autoFocus
                  className="h-14 w-full rounded-[4px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-center font-mono text-xl tracking-[0.06em] text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]"
                />
              </div>
            )}
          </>
        ) : (
          <>
            <label htmlFor="login-account" className="mb-2 block text-xs font-medium text-[color:var(--v-t2)]">
              登录邮箱
              <span className="ml-1 font-normal text-[color:var(--v-dim)]">（留空则使用默认账号）</span>
            </label>
            <input
              id="login-account"
              type="email"
              inputMode="email"
              autoComplete="username"
              value={accountEmail}
              onChange={(event) => setAccountEmail(event.target.value)}
              placeholder="name@example.com"
              className={`${inputClass} mb-4`}
            />
            <label htmlFor="login-password" className="mb-2 block text-xs font-medium text-[color:var(--v-t2)]">
              管理员密码
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="请输入管理员密码"
              autoFocus
              aria-invalid={Boolean(error)}
              className={inputClass}
            />
            {methods?.password_emails?.length ? (
              <p className="mt-3 text-[15px] leading-5 text-[color:var(--v-t3)]">
                已开通密码登录的账号：{methods.password_emails.map(maskEmail).join("、")}
              </p>
            ) : null}
          </>
        )}

        {notice && (
          <p
            role="status"
            className="mt-4 rounded-lg border border-[rgba(237,179,107,0.25)] bg-[rgba(237,179,107,0.5)] px-3 py-2.5 text-xs leading-5 text-[color:var(--v-amber-lit)]"
          >
            {notice}
          </p>
        )}

        {error && (
          <p
            role="alert"
            className="mt-4 rounded-lg border border-[rgba(196,87,74,0.20)] bg-[rgba(196,87,74,0.5)] px-3 py-2.5 text-xs leading-5 text-[#e0a49c]"
          >
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy || (mode === "password" ? !password : !email.trim() || (step === "code" && code.length !== 6))}
          className="mt-6 flex h-12 w-full items-center justify-center gap-2 rounded-[8px] bg-[var(--v-amber-2)] text-[15px] font-semibold text-[#1a1206] transition-colors hover:bg-[#f2a852] disabled:cursor-not-allowed disabled:bg-[rgba(255,255,255,0.08)] disabled:text-[rgba(246,242,234,0.62)] disabled:shadow-[inset_0_0_0_1px_rgba(255,255,255,0.22)]"
        >
          {busy ? (
            <span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
          ) : mode === "password" ? (
            <>进入工作台 <ArrowRightIcon size={16} /></>
          ) : step === "email" ? (
            <>发送登录验证码 <ArrowRightIcon size={16} /></>
          ) : (
            <>验证并进入工作台 <ArrowRightIcon size={16} /></>
          )}
        </button>

        {mode === "email" && step === "code" && (
          <button
            type="button"
            onClick={() => {
              setStep("email");
              setCode("");
              setError(null);
              setNotice(null);
            }}
            className="mt-3 h-10 w-full text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
          >
            更换邮箱
          </button>
        )}

        {(passwordAvailable || (methods?.password && mode === "password")) && (
          <button
            type="button"
            onClick={() => switchMode(mode === "password" ? "email" : "password")}
            className="mt-3 h-10 w-full text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
          >
            {mode === "password" ? "改用邮箱验证码登录" : "改用管理员密码登录"}
          </button>
        )}

        {compact && (
          <p className="mt-5 text-center text-xs text-[color:var(--v-t3)]">
            也可以
            <Link
              href={next ? `/login?next=${encodeURIComponent(safeNext(next))}` : "/login"}
              className="mx-1 underline underline-offset-2 hover:text-[color:var(--v-t2)]"
            >
              打开完整登录页
            </Link>
          </p>
        )}
      </form>

      {!compact && (
        <div className="mt-2 flex items-center justify-center gap-2 border-t border-white/10 bg-black/15 px-6 py-4 text-[15px] text-[color:var(--v-t3)]">
          <ShieldIcon size={12} className="text-[color:var(--v-sage)]" />
          {mode === "password" ? "密码只做服务端哈希校验，不写入浏览器" : "验证码仅用于登录，不会向第三方公开邮箱"}
        </div>
      )}
    </div>
  );
}
