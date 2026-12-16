"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

/**
 * 全局错误页：给出错误码/时间与「复制错误信息」，让用户能把现场交给管理员。
 * 复制走 navigator.clipboard；非安全上下文退回隐藏 textarea + execCommand；
 * 两者都失败时提示手动复制下方「查看错误信息」里的文本。
 */
export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const [occurredAt, setOccurredAt] = useState("");
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    console.error(error);
  }, [error]);

  // 时间只在客户端生成，避免服务端/客户端渲染出不同的时间字符串（hydration 不一致）。
  useEffect(() => {
    setOccurredAt(new Date().toLocaleString("zh-CN", { hour12: false }));
  }, []);

  const errorCode = error.digest || "无错误码";
  const detail = useMemo(
    () =>
      [
        `页面：${typeof window === "undefined" ? "" : window.location.href}`,
        `错误码：${errorCode}`,
        `时间：${occurredAt || "未知"}`,
        `错误信息：${error.name}: ${error.message}`,
      ].join("\n"),
    [error, errorCode, occurredAt],
  );

  const copyDetail = useCallback(async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(detail);
      } else {
        // 非安全上下文（http 或旧浏览器）没有 clipboard API，退回可执行的复制命令。
        const textarea = document.createElement("textarea");
        textarea.value = detail;
        textarea.setAttribute("readonly", "");
        textarea.style.position = "fixed";
        textarea.style.top = "0";
        textarea.style.left = "0";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(textarea);
        if (!ok) throw new Error("copy failed");
      }
      setCopyState("copied");
      window.setTimeout(() => setCopyState("idle"), 2000);
    } catch {
      setCopyState("failed");
    }
  }, [detail]);

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-[#070a0e] px-6 py-12 text-center">
      <div className="flex size-14 items-center justify-center rounded-[4px] border border-[rgba(196,87,74,0.30)] bg-[rgba(196,87,74,0.10)] text-[#e0a49c]">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 9v4" />
          <path d="M12 17h.01" />
          <path d="M10.3 3.3 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.3a2 2 0 0 0-3.4 0Z" />
        </svg>
      </div>
      <h1 className="mt-6 text-2xl font-semibold text-[color:var(--v-t1)]">出错了</h1>
      <p className="mt-3 max-w-sm text-sm leading-6 text-[color:var(--v-t3)]">
        页面加载时发生异常。先点「重试」；仍失败就点「返回首页」重新进入，或把下面的错误信息复制给管理员。
      </p>

      <dl className="mt-6 grid max-w-[420px] grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-[4px] border border-[rgba(255,255,255,0.10)] bg-[rgba(255,255,255,0.03)] px-4 py-3 text-left text-[13px] leading-[1.7]">
        <dt className="text-[color:var(--v-t4)]">错误码</dt>
        <dd className="mono break-all text-[color:var(--v-t2)]">{errorCode}</dd>
        <dt className="text-[color:var(--v-t4)]">时间</dt>
        <dd className="tabular-nums text-[color:var(--v-t2)]">{occurredAt || "—"}</dd>
      </dl>

      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <button type="button"
          onClick={reset}
          className="inline-flex h-11 items-center rounded-lg bg-[var(--v-teal)] px-6 text-sm font-semibold text-[var(--v-bg)] transition-opacity hover:opacity-90"
        >
          重试
        </button>
        <button
          type="button"
          onClick={() => void copyDetail()}
          className="inline-flex h-11 items-center rounded-lg border border-[color:var(--v-line)] px-6 text-sm font-medium text-[color:var(--v-t2)] transition-colors hover:border-[rgba(154,166,178,1)] hover:text-[color:var(--v-t1)]"
        >
          {copyState === "copied" ? "已复制" : "复制错误信息"}
        </button>
        <a
          href="/"
          className="inline-flex h-11 items-center rounded-lg border border-[color:var(--v-line)] px-6 text-sm font-medium text-[color:var(--v-t2)] transition-colors hover:border-[rgba(154,166,178,1)] hover:text-[color:var(--v-t1)]"
        >
          返回首页
        </a>
      </div>
      <p role="status" aria-live="polite" className="mt-3 min-h-[20px] text-[13px] text-[color:var(--v-t3)]">
        {copyState === "copied"
          ? "错误信息已复制，可直接发给管理员。"
          : copyState === "failed"
            ? "浏览器未能自动复制，展开下方「查看错误信息」后手动选中复制。"
            : ""}
      </p>

      <details className="mt-4 w-full max-w-[560px] text-left text-[13px] text-[color:var(--v-t3)]">
        <summary className="cursor-pointer select-none text-center text-[color:var(--v-t4)] hover:text-[color:var(--v-t2)]">
          查看错误信息
        </summary>
        <pre className="mt-2 select-all overflow-x-auto whitespace-pre-wrap break-all rounded-[4px] border border-[rgba(255,255,255,0.10)] bg-[rgba(255,255,255,0.03)] px-4 py-3 font-mono text-[12px] leading-[1.7] text-[color:var(--v-t3)]">
          {detail}
        </pre>
      </details>
    </main>
  );
}
