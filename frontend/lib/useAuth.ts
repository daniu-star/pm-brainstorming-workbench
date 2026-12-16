"use client";

import { useCallback, useEffect, useState } from "react";
import { clearMeCache, prefetchMe } from "@/lib/bootstrap";

export interface AuthUser {
  email: string;
}

type Status = "unknown" | "authed" | "anonymous";

let cachedStatus: Status = "unknown";
let cachedUser: AuthUser | null = null;
let inflight: Promise<void> | null = null;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((fn) => fn());
}

async function load(): Promise<void> {
  if (inflight) return inflight;
  inflight = (async () => {
    try {
      // 走 bootstrap 的 me 预取：AuthGate 已经打过这一发，这里直接复用结果，
      // 不再单独请求一次 /api/auth/me（跨区约 0.7 秒）。
      try {
        const data = await prefetchMe();
        cachedUser = data.authenticated && data.email ? { email: data.email } : null;
        cachedStatus = cachedUser ? "authed" : "anonymous";
      } catch {
        cachedUser = null;
        cachedStatus = "anonymous";
      }
    } catch {
      cachedStatus = cachedStatus === "authed" ? "authed" : "anonymous";
    } finally {
      inflight = null;
      emit();
    }
  })();
  return inflight;
}

export function invalidateAuth() {
  cachedStatus = "unknown";
  cachedUser = null;
  clearMeCache();
  void load();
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
    // 登录/登出后必须丢掉旧的 me 预取，否则会复用到上一个身份的结果。
    clearMeCache();
    cachedStatus = "unknown";
    await load();
  }, []);

  return { status, user, refresh, isAuthed: status === "authed" };
}
