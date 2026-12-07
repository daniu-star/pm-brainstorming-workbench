"use client";

import { useCallback, useEffect, useState } from "react";
import { apiUrl } from "@/lib/api";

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
      // 用裸 fetch 而不是 api()：未登录时的 401 是正常状态，不应触发全局登录弹窗。
      const res = await fetch(apiUrl("/api/auth/me"), { credentials: "include" });
      if (res.ok) {
        const data = (await res.json()) as { email?: string };
        cachedUser = data.email ? { email: data.email } : null;
        cachedStatus = cachedUser ? "authed" : "anonymous";
      } else {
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
  void load();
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
    cachedStatus = "unknown";
    await load();
  }, []);

  return { status, user, refresh, isAuthed: status === "authed" };
}
