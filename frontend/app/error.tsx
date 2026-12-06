"use client";

import { useEffect } from "react";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-[var(--v-bg)] bg-mesh px-6 text-center">
      <div className="flex size-14 items-center justify-center rounded-[12px] border border-[rgba(196,87,74,0.30)] bg-[rgba(196,87,74,0.10)] text-[#e0a49c]">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 9v4" />
          <path d="M12 17h.01" />
          <path d="M10.3 3.3 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.3a2 2 0 0 0-3.4 0Z" />
        </svg>
      </div>
      <h1 className="mt-6 text-2xl font-semibold text-[color:var(--v-t1)]">出错了</h1>
      <p className="mt-3 max-w-sm text-sm leading-6 text-[color:var(--v-t3)]">
        页面加载时发生异常，请重试；若持续失败请返回首页重新进入。
      </p>
      <div className="mt-8 flex items-center gap-3">
        <button type="button"
          onClick={reset}
          className="inline-flex h-11 items-center rounded-lg bg-[var(--v-teal)] px-6 text-sm font-semibold text-[var(--v-bg)] transition-opacity hover:opacity-90"
        >
          重试
        </button>
        <a
          href="/"
          className="inline-flex h-11 items-center rounded-lg border border-[color:var(--v-line)] px-6 text-sm font-medium text-[color:var(--v-t2)] transition-colors hover:border-[rgba(154,166,178,1)] hover:text-[color:var(--v-t1)]"
        >
          返回首页
        </a>
      </div>
    </main>
  );
}
