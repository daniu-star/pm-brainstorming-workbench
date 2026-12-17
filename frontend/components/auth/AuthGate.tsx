"use client";

import { useEffect, useState } from "react";
import { isGateAllowedPath } from "@/lib/llmConfig";
import { usePathname, useRouter } from "next/navigation";
import { BrainIcon } from "@/components/icons";
import { api, ApiError, errorMessage } from "@/lib/api";
import { trackReportView } from "@/lib/analytics";
import { clearBootstrapCache, prefetchLlmConfig, prefetchMe } from "@/lib/bootstrap";
import { authStatusNow, markAuthExpired } from "@/lib/useAuth";
import { toast } from "@/components/Toast";

// 公开页面：落地页 /、营销页 /product、登录页 /login 无需登录即可访问。
// 落地页公开是产品评审决议 D7/G-01：陌生访客必须先看见产品，而不是先看见登录表单。
const PUBLIC_PATHS = new Set(["/", "/login", "/product"]);

// 公开分享页 /r/<token> 也是免登录的：拿链接的人本来就没有账号。
// 用前缀匹配而不是枚举，避免每个 token 都进白名单。
/** 登录后回跳地址：保留 pathname 与 query（如 /?from=report、?tab=audit），不丢用户所在位置。 */
function loginNext(pathname: string | null): string {
  const base = pathname || "/";
  if (typeof window === "undefined") return encodeURIComponent(base);
  return encodeURIComponent(`${base}${window.location.search || ""}`);
}

function isPublicPath(pathname: string | null): boolean {
  if (!pathname) return false;
  if (PUBLIC_PATHS.has(pathname)) return true;
  return pathname === "/r" || pathname.startsWith("/r/");
}

// Module-level verification cache: once verified, route changes skip /api/auth/me.
// Cleared on 401 or explicit logout so the gate re-checks.
let authVerified = false;

export function resetAuthVerification() {
  authVerified = false;
  // 换账号必须丢掉上一个人的模型配置，否则闸门会拿旧结果放行。
  clearBootstrapCache();
}

/**
 * 登录成功后立刻把会话标记为已校验。
 *
 * 没有这一步时，登录表单跳转回受保护页面，AuthGate 会再打一次
 * `/api/auth/me`（跨区部署约 0.7s），用户看到的是「登录成功了但页面还在转」。
 */
export function markAuthVerified() {
  authVerified = true;
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [authorized, setAuthorized] = useState(isPublicPath(pathname) || authVerified);

  useEffect(() => {
    // 任何请求收到 401 都会派发 `pm:auth-required`（apiTransport）。
    // 旧实现没有监听：受保护页面继续拿旧状态渲染，模型配置缓存也留在旧账号上（评审 D1–D3）。
    // 这里统一失效缓存：公开页交给 AuthDialogHost 弹登录框，受保护页回到登录页并带上回跳地址。
    const onAuthRequired = () => {
      authVerified = false;
      markAuthExpired();
      if (isPublicPath(pathname)) return;
      setAuthorized(false);
      const next = loginNext(pathname);
      router.replace(`/login?next=${next}`);
    };
    window.addEventListener("pm:auth-required", onAuthRequired);
    return () => window.removeEventListener("pm:auth-required", onAuthRequired);
  }, [pathname, router]);

  useEffect(() => {
    // 弹窗/整页登录成功后，AuthDialogHost 会派发 `pm:auth-resolved`；
    // 此时登录态已刷新为 authed，直接把会话标记为已校验，避免下一次进入受保护页再等一次 /api/auth/me。
    const onAuthResolved = () => {
      if (authStatusNow() === "authed") authVerified = true;
    };
    window.addEventListener("pm:auth-resolved", onAuthResolved);
    return () => window.removeEventListener("pm:auth-resolved", onAuthResolved);
  }, []);

  useEffect(() => {
    if (isPublicPath(pathname)) {
      setAuthorized(true);
      return;
    }

    if (authVerified) {
      setAuthorized(true);
      return;
    }

    let cancelled = false;
    // 5s 兜底先放行后，prefetchMe() 仍可能在后台返回 401；此时用户很可能已经进了工作台
    // 甚至开始输入，不能再 router.replace 把整页踢去 /login（评审 P1-4）。
    let released = false;
    setAuthorized(false);
    // 与登录态校验**并行**预取模型配置：闸门挂载时直接复用，首屏少一段串行等待。
    if (!isGateAllowedPath(pathname)) void prefetchLlmConfig().catch(() => {});
    // 第 42 批：旧实现走无超时的 legacy GET，Space 唤醒时最坏要转 43s；
    // 5s 拿不到结果就先放行（页面自己的请求会再校验），避免冷启动白屏。
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new DOMException("auth check timed out", "AbortError")), 5_000);
    });
    // 复用 bootstrap 的 me 预取：重复调用同一个 Promise，不会打出第二发请求。
    // 5 秒兜底改为与预取赛跑（预取本身不带 signal，不会因超时被取消，结果会留给后续调用复用）。
    const mePromise = prefetchMe();
    Promise.race([mePromise, timeout])
      .then(() => {
        authVerified = true;
        if (!cancelled) setAuthorized(true);
      })
      .catch((err) => {
        if (cancelled) return;
        const status = err instanceof ApiError ? err.status : 0;
        if (status === 401) {
          authVerified = false;
          // 401 已确认失效：清掉登录态与模型配置缓存，避免下一个账号复用旧结果（D3）。
          markAuthExpired();
          toast.error("登录已过期，请重新登录");
          if (released) {
            // 已经超时放行：只失效登录态并提示，不整页替换；页面自己的请求若再 401
            // 会走 pm:auth-required 统一处理，用户已输入的内容不会因这次迟到响应丢失。
            return;
          }
          const next = loginNext(pathname);
          router.replace(`/login?next=${next}`);
        } else {
          // 网络/服务端问题：先放行，让页面自己的请求暴露真实错误；
          // 但要给用户一条明确提示，否则他们不知道「为什么一进页面就报错」。
          released = true;
          setAuthorized(true);
          toast.error(
            err instanceof Error && err.name === "AbortError"
              ? "登录状态校验超时（网络不稳），已先按已登录继续；若提示未登录请重新登录。"
              : `登录状态暂时无法校验：${errorMessage(err)}`
          );
        }
      })
      .finally(() => clearTimeout(timer));

    // Promise.race 在 5s 超时后已经定格，迟到的拒绝不会进入上面的 catch。
    // 单独接住预取结果：若此时已经放行且后台才返回 401，只失效登录态并提示，
    // 不做整页替换（用户可能正在输入）；明确 401（未放行）仍由上面的 catch 跳转。
    void mePromise.catch((err: unknown) => {
      if (cancelled || !released) return;
      if (err instanceof ApiError && err.status === 401) {
        authVerified = false;
        markAuthExpired();
        toast.error("登录已过期，请重新登录");
      }
    });

    return () => {
      cancelled = true;
    };
  }, [pathname, router]);

  // F1 报告查看埋点：报告页 `/session/[id]/report` 与公开分享页 `/r/[token]` 都由 AuthGate 包着，
  // 统一在这里按路由打点；等 `authorized` 为真再记，避免未登录被拦到登录页也算一次查看。
  useEffect(() => {
    if (!authorized || !pathname) return;
    if (pathname.startsWith("/r/")) {
      trackReportView("public");
      return;
    }
    const match = /^\/session\/([^/]+)\/report$/.exec(pathname);
    if (!match) return;
    let sessionId = match[1];
    try {
      sessionId = decodeURIComponent(sessionId);
    } catch {
      // pathname 已是解码后的形态或含非法转义，原样使用即可。
    }
    trackReportView("report", sessionId);
  }, [authorized, pathname]);

  if (!authorized) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[var(--v-bg)]">
        <div className="text-center">
          <BrainIcon size={42} className="mx-auto animate-pulse text-[color:var(--v-teal-lit)]" />
          <p className="mt-4 text-sm text-[color:var(--v-t3)]">正在验证登录状态…</p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
