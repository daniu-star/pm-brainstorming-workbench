"use client";

/**
 * 首屏引导：把「登录态」与「模型配置」两条校验并行发出。
 *
 * 旧实现是 AuthGate → LlmConfigGate 的嵌套顺序：AuthGate 先打
 * `/api/auth/me` 并整屏转圈，拿到结果后才挂载 LlmConfigGate，后者再打
 * `/api/v2/llm-config` 又整屏转圈一次。跨区部署下每次约 0.7s，用户看到的是
 * 两段首尾相接的 loading（评审 W3：登录到可用 6 次往返）。
 *
 * 这里把 llm-config 的请求提到 AuthGate 挂载时并行发起，LlmConfigGate 挂载后
 * 直接复用同一个 Promise：网络往返仍是两次，但**不再串行**。
 */
import { getLlmConfig, type LlmConfigView } from "@/lib/llmConfig";
import { api } from "@/lib/api";

/** 当前登录账号（一次往返，AuthGate / 会话页 / 分享面板共用同一份）。 */
export interface MeView {
  authenticated: boolean;
  email?: string;
}

function fetchMe(signal?: AbortSignal): Promise<MeView> {
  return api<MeView>("/api/auth/me", { signal });
}

let inflight: Promise<LlmConfigView> | null = null;
let meInflight: Promise<MeView> | null = null;
// 配置缓存版本号：清缓存时 +1，订阅者（LlmConfigGate）据此重新拉取。
// 没有它的话，缓存一旦写入就再也不会被订阅者感知：新账号首登、保存配置、
// 401 失效后页面仍拿着上一份结果渲染（评审 D1/D2）。
let revision = 0;
const listeners = new Set<() => void>();

/** 订阅模型配置缓存失效；返回取消订阅函数。 */
export function subscribeBootstrapCache(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** 当前缓存版本号（供 React 初始化 / 对账用）。 */
export function bootstrapRevision(): number {
  return revision;
}

/** 预取模型配置。重复调用复用同一个请求，不会放大流量。 */
export function prefetchLlmConfig(): Promise<LlmConfigView> {
  if (!inflight) {
    inflight = getLlmConfig().catch((err) => {
      // 失败不缓存：闸门要能自己重试，重试时必须重新发请求。
      inflight = null;
      throw err;
    });
  }
  return inflight;
}

/**
 * 取模型配置：有预取就复用，没有就现取。
 */
export function loadLlmConfig(signal?: AbortSignal): Promise<LlmConfigView> {
  const pending = prefetchLlmConfig();
  if (!signal) return pending;
  return new Promise<LlmConfigView>((resolve, reject) => {
    const onAbort = (): void => reject(new DOMException("Aborted", "AbortError"));
    if (signal.aborted) {
      onAbort();
      return;
    }
    signal.addEventListener("abort", onAbort, { once: true });
    pending.then(
      (value) => {
        signal.removeEventListener("abort", onAbort);
        resolve(value);
      },
      (err) => {
        signal.removeEventListener("abort", onAbort);
        reject(err);
      }
    );
  });
}

/** 退出登录 / 切换账号 / 保存配置 / 401 失效时清掉缓存，避免下一个用户读到上一个人的配置；并通知订阅者重新拉取。 */
export function clearBootstrapCache(): void {
  inflight = null;
  meInflight = null;
  revision += 1;
  listeners.forEach((fn) => fn());
}

/**
 * 只清「我是谁」的缓存。
 *
 * 登录成功后必须清一次：匿名访问时 `prefetchMe()` 已把
 * `{authenticated:false}` 永久缓存下来，`useAuth().refresh()` 若直接 `load()`
 * 会复用到这份旧结果，于是登录态永远停在 anonymous，落地页的「登录后自动继续」
 * 就会反复弹回登录框（死循环）。
 */
export function clearMeCache(): void {
  meInflight = null;
}

/**
 * 取当前登录账号：AuthGate 已校验成功后，页面里再问一次「我是谁」不该再走一次网络。
 * 失败不缓存（401 要能被下一次真实调用重新判定）。
 */
export function prefetchMe(): Promise<MeView> {
  if (!meInflight) {
    meInflight = fetchMe().catch((err) => {
      meInflight = null;
      throw err;
    });
  }
  return meInflight;
}

export function loadMe(): Promise<MeView> {
  return prefetchMe();
}
