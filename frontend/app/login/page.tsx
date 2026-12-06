"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { ArrowRightIcon, BrainIcon, ShieldIcon } from "@/components/icons";
import { api, ApiError } from "@/lib/api";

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

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [mode, setMode] = useState<LoginMode>("email");
  const [methods, setMethods] = useState<AuthMethods | null>(null);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");  // 多人共用密码时的身份选择：留空则落到 AUTH_PASSWORD_EMAIL 的第一个账号。
  const [accountEmail, setAccountEmail] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [sendingCode, setSendingCode] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);

  // Restore cooldown from sessionStorage (survives remounts within the tab)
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

  // 第 67 批：先问后端「哪种登录方式可用」。容器平台封掉 SMTP 时邮件验证码只能落日志，
  // 这里直接把默认方式切成管理员密码登录，避免用户先收一封永远收不到的邮件。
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

  const destination = (() => {
    const next = searchParams.get("next");
    if (!next) return "/";
    // Only same-origin absolute paths; reject protocol-relative and backslash tricks
    return next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\")
      ? next
      : "/";
  })();

  const emailUnavailable = methods !== null && methods.email_delivery !== "email";
  const passwordAvailable = Boolean(methods?.password);

  const sendCode = async () => {
    if (!email.trim() || sendingCode || verifying || cooldown > 0) return;
    if (!EMAIL_RE.test(email.trim())) {
      setError("请输入有效的邮箱地址");
      return;
    }
    setSendingCode(true);
    setError(null);
    setNotice(null);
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
      setStep("code");
      setCooldown(result.retry_after);
      if (result.delivery === "logs") {
        // 邮件通道不可用：后端把验证码写进服务日志，并提示改用密码登录。
        setNotice(
          result.message ||
            "本站没有可用的邮件通道，验证码已写入服务日志（仅平台所有者可见）。",
        );
        if (result.hint === "password_login_available") {
          setError(null);
        }
      }
    } catch (requestError) {
      // 429 限流：读取后端 retry_after 启动冷却倒计时（B120）。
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
      router.replace(destination);
      router.refresh();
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
    try {
      await api<{ authenticated: boolean }>("/api/auth/email/verify", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), code }),
      });
      router.replace(destination);
      router.refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "登录失败");
    } finally {
      setVerifying(false);
    }
  };

  const busy = sendingCode || verifying;
  const switchMode = (next: LoginMode) => {
    setMode(next);
    setError(null);
    setNotice(null);
    setCode("");
    setPassword("");
    setStep("email");
  };

  return (
    <main className="relative flex min-h-dvh overflow-hidden bg-transparent text-[color:var(--v-t1)]">
      <PageAtmosphere photo="bg-silk-drape.jpg" light="left" tone="teal" veil={0.44} />
      <div className="landing-grid" aria-hidden="true" />
      <div className="landing-vignette" aria-hidden="true" />

      <div className="relative z-10 mx-auto grid w-full max-w-[1180px] items-center gap-16 px-8 py-16 lg:grid-cols-[1.05fr_420px]">
        <div className="relative hidden lg:block">
          <div aria-hidden="true" className="pointer-events-none absolute -inset-x-10 -inset-y-8 overflow-hidden rounded-[18px]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/img/poster-altitude.jpg"
              alt=""
              className="h-full w-full object-cover opacity-[0.88] saturate-[0.78]"
            />
            <div className="absolute inset-0 bg-[linear-gradient(104deg,rgba(10,15,21,0.90)_0%,rgba(10,15,21,0.74)_38%,rgba(10,15,21,0.28)_70%,rgba(10,15,21,0.04)_100%)]" />
            <div className="absolute inset-0 bg-[radial-gradient(720px_520px_at_8%_-10%,rgba(190,216,240,0.34),transparent_66%)]" />
          </div>
          <div className="relative z-10">
          <p className="label">PM BRAINSTORM</p>
          <h1 className="mt-5 text-[52px] font-bold leading-[1.16]">
            先过审，
            <br />
            再上线。
          </h1>
          <p className="lead mt-6 max-w-[440px]">
            四种角色同一张台面，六维审计逐题追问，结论可回溯到原话。
          </p>
          <dl className="mt-12 grid max-w-[420px] gap-5">
            <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
              <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">04</dt>
              <dd className="meta">常驻席位：CTO、产品设计、商业运营、目标用户</dd>
            </div>
            <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
              <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">06</dt>
              <dd className="meta">审计维度：证据、用户接受、落地成本逐项判定</dd>
            </div>
            <div className="grid grid-cols-[92px_1fr] items-baseline gap-4">
              <dt className="text-[24px] font-bold tabular-nums text-[color:var(--v-t1)]">05</dt>
              <dd className="meta">闭环阶段：从澄清到上线判定，每轮产物标注落地状态</dd>
            </div>
          </dl>
          </div>
        </div>

        <section className="relative w-full max-w-[420px] overflow-hidden rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)]">
        <div className="border-b border-white/10 px-7 py-6">
          <div className="flex size-11 items-center justify-center rounded-[12px] border border-[rgba(84,217,234,0.30)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
            <BrainIcon size={21} />
          </div>
          <p className="mt-6 text-[14px] font-semibold uppercase tracking-[0.18em] text-[color:var(--v-teal-lit)]">
            PM Brainstorm · Secure Access
          </p>
          <h1 className="mt-2 text-2xl font-semibold text-[color:var(--v-t1)]">
            {mode === "password" ? "使用管理员密码登录" : "使用邮箱登录工作台"}
          </h1>
          <p className="mt-2 text-sm leading-6 text-[color:var(--v-t3)]">
            {mode === "password"
              ? "这条登录路径完全不依赖邮件通道，适合容器平台封掉 SMTP 的部署。"
              : "无需密码，我们会向你的邮箱发送一次性验证码。"}
          </p>
        </div>

        {emailUnavailable && passwordAvailable && mode === "email" && (
          <div className="mx-7 mt-5 rounded-lg border border-[rgba(237,179,107,0.25)] bg-[rgba(237,179,107,0.5)] px-3 py-2.5 text-xs leading-5 text-[color:var(--v-amber-lit)]">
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

        <form onSubmit={submit} className="px-7 py-7">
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
                className="h-12 w-full rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-sm text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)] disabled:text-[color:var(--v-t3)]"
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
                      className="text-[14px] text-[color:var(--v-teal-lit)] transition-colors hover:text-[color:var(--v-teal-lit)] disabled:text-[color:var(--v-t3)]"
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
                    className="h-14 w-full rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-center font-mono text-xl tracking-[0.45em] text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]"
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
                className="mb-4 h-12 w-full rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-sm text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]"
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
                className="h-12 w-full rounded-[12px] border border-white/10 bg-[rgba(0,0,0,0.2)] px-4 text-sm text-[color:var(--v-t1)] outline-none transition-colors placeholder:text-[color:var(--v-t3)] focus:border-[rgba(84,217,234,0.45)] focus:ring-2 focus:ring-[rgba(84,217,234,0.10)]"
              />
              {methods?.password_emails?.length ? (
                <p className="mt-3 text-[14px] leading-5 text-[color:var(--v-t3)]">
                  已开通密码登录的账号：
                  {methods.password_emails.map(maskEmail).join("、")}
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
            disabled={
              busy ||
              (mode === "password" ? !password : !email.trim() || (step === "code" && code.length !== 6))
            }
            className="mt-6 flex h-12 w-full items-center justify-center gap-2 rounded-[12px] bg-[var(--v-teal)] text-sm font-semibold text-[#031014] transition-colors hover:bg-[rgba(143,201,219,1)] disabled:cursor-not-allowed disabled:bg-[rgba(255,255,255,0.06)] disabled:text-[color:var(--v-t3)]"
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
        </form>

        <div className="flex items-center justify-center gap-2 border-t border-white/10 bg-black/15 px-6 py-4 text-[14px] text-[color:var(--v-t3)]">
          <ShieldIcon size={12} className="text-[color:var(--v-sage)]" />
          {mode === "password"
            ? "密码只做本地哈希校验，不会写入浏览器存储"
            : "验证码仅用于登录，不会向第三方公开邮箱"}
        </div>
        </section>
      </div>
    </main>
  );
}

function maskEmail(value: string): string {
  const [name, domain] = value.split("@");
  if (!name || !domain) return value;
  const head = name.slice(0, 1);
  return `${head}${"*".repeat(Math.max(1, Math.min(4, name.length - 1)))}@${domain}`;
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-dvh bg-[var(--v-bg)]" />}>
      <LoginForm />
    </Suspense>
  );
}
