"use client";

import { useCallback, useEffect, useState } from "react";
import { clearBootstrapCache, prefetchMe } from "@/lib/bootstrap";

export interface AuthUser {
  email: string;
}

type Status = "unknown" | "authed" | "anonymous";

let cachedStatus: Status = "unknown";
let cachedUser: AuthUser | null = null;
let inflight: Promise<void> | null = null;
// 登录态请求的代数：每次主动失效/刷新 +1，旧请求晚到也不能覆盖新结果。
let epoch = 0;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((fn) => fn());
}

function startLoad(): Promise<void> {
  const mine = ++epoch;
  const pending = (async () => {
    let nextUser: AuthUser | null = null;
    let nextStatus: Status = "anonymous";
    try {
      // 走 bootstrap 的 me 预取：AuthGate 已经打过这一发，这里直接复用结果，
      // 不再单独请求一次 /api/auth/me（跨区约 0.7 秒）。
      const data = await prefetchMe();
      nextUser = data.authenticated && data.email ? { email: data.email } : null;
      nextStatus = nextUser ? "authed" : "anonymous";
    } catch {
      nextUser = null;
      nextStatus = "anonymous";
    }
    // 已被更新的请求取代：丢弃过期结果，避免旧匿名结果覆盖刚登录的 authed，或反过来。
    if (mine !== epoch) return;
    cachedUser = nextUser;
    cachedStatus = nextStatus;
  })().finally(() => {
    if (inflight === pending) inflight = null;
    if (mine === epoch) emit();
  });
  inflight = pending;
  return pending;
}

async function load(): Promise<void> {
  if (inflight) return inflight;
  return startLoad();
}

/**
 * 清掉登录态与身份相关缓存（/me + 模型配置），并作废在途的旧请求。
 * 不触发网络请求，由调用方决定是「重新校验」还是「直接置匿名」。
 */
function resetAuthState(nextStatus: Status): void {
  cachedStatus = nextStatus;
  cachedUser = null;
  // 换账号必须丢掉上一个人的模型配置，否则闸门会拿旧结果放行（D1）。
  clearBootstrapCache();
  // 在途的旧 load 结果是上一个身份/失效前的，晚到也不能写回缓存。
  epoch += 1;
  inflight = null;
  emit();
}

/**
 * 显式失效并重新校验登录态（登录成功后、退出后重新确认等）：
 * 清掉「我是谁」与模型配置缓存，再发一次 `/api/auth/me`。
 */
export function invalidateAuth() {
  resetAuthState("unknown");
  void startLoad();
}

/**
 * 已确认登录态失效（401 / `pm:auth-required`）：
 * 清缓存并直接置为匿名，不再重复请求 `/api/auth/me`。
 * AuthGate 的 401 分支与 `pm:auth-required` 监听都走这里（D3）。
 */
export function markAuthExpired() {
  resetAuthState("anonymous");
}

/**
 * 同步读取当前登录态。
 *
 * `useAuth()` 返回的 `status` 是渲染时的快照，在「刚登录成功 → 立刻派发
 * `pm:auth-resolved`」这种同一次事件回合里会落后一拍；需要即时判断时必须读这里。
 */
export function authStatusNow(): Status {
  return cachedStatus;
}

export function useAuth() {
  const [, force] = useState(0);
  const [status, setStatus] = useState<Status>(cachedStatus);
  const [user, setUser] = useState<AuthUser | null>(cachedUser);

  useEffect(() => {
    const sync = () => {
      setStatus(cachedStatus);
      setUser(cachedUser);
      force((n) => n + 1);
    };
    listeners.add(sync);
    if (cachedStatus === "unknown") void load();
    sync();
    return () => {
      listeners.delete(sync);
    };
  }, []);

  const refresh = useCallback(async () => {
    // 登录/登出后必须丢掉旧的 me 预取与上一个人的模型配置，否则会复用到上一个身份的结果。
    resetAuthState("unknown");
    await startLoad();
  }, []);

  return { status, user, refresh, isAuthed: status === "authed" };
}
