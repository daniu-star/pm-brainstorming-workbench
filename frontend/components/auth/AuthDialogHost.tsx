"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { LoginForm } from "@/components/auth/LoginForm";
import { useAuth } from "@/lib/useAuth";

interface AuthRequiredDetail {
  reason?: string;
  next?: string;
}

/**
 * 全局登录弹窗：任何位置 dispatch `pm:auth-required` 都会拉起它。
 * 登录成功后 dispatch `pm:auth-resolved`，调用方可据此继续被打断的动作。
 */
export function AuthDialogHost() {
  const { refresh } = useAuth();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<string | null>(null);
  const [next, setNext] = useState<string>("/");
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const previousFocus = useRef<HTMLElement | null>(null);

  const close = useCallback(() => {
    setOpen(false);
    previousFocus.current?.focus?.();
  }, []);

  // 受保护页收到 401 时 AuthGate 会跳回 /login 并带上 next；
  // 路由一变就收起弹窗，避免登录页上又叠一层登录框（评审 D3：回登录页/重验要二选一，不能叠加）。
  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onAuthRequired = (event: Event) => {
      const detail = (event as CustomEvent<AuthRequiredDetail>).detail ?? {};
      setReason(detail.reason ?? null);
      setNext(
        detail.next ??
          (typeof window !== "undefined"
            ? `${window.location.pathname}${window.location.search}`
            : "/"),
      );
      previousFocus.current = document.activeElement as HTMLElement | null;
      setOpen(true);
    };
    window.addEventListener("pm:auth-required", onAuthRequired);
    return () => window.removeEventListener("pm:auth-required", onAuthRequired);
  }, []);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const timer = window.setTimeout(() => {
      const first = dialogRef.current?.querySelector<HTMLElement>(
        'input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), a[href]',
      );
      first?.focus();
    }, 30);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (event.key !== "Tab") return;
      // 焦点陷阱：Tab / Shift+Tab 只在弹窗内循环，不能跑到弹窗背后的页面（评审 P1-7）。
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusables = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => el.getAttribute("aria-hidden") !== "true");
      if (focusables.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement as HTMLElement | null;
      const inside = Boolean(active && dialog.contains(active));
      if (!inside) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
        return;
      }
      if (event.shiftKey) {
        if (active === first || active === dialog) {
          event.preventDefault();
          last.focus();
        }
        return;
      }
      if (active === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, close]);

  const handleSuccess = async () => {
    await refresh();
    setOpen(false);
    window.dispatchEvent(new CustomEvent("pm:auth-resolved"));
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center px-4 py-8"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div aria-hidden="true" className="absolute inset-0 bg-[rgba(4,8,12,0.72)] backdrop-blur-[2px]" />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="login-dialog-title"
        tabIndex={-1}
        className="relative z-10 w-full max-w-[440px] overflow-hidden rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] px-7 py-7 shadow-[0_40px_120px_rgba(0,0,0,0.55)]"
      >
        <button
          type="button"
          onClick={close}
          aria-label="关闭登录"
          className="absolute right-3 top-3 flex size-11 items-center justify-center rounded-[8px] text-[color:var(--v-t3)] transition-colors hover:bg-[rgba(255,255,255,0.06)] hover:text-[color:var(--v-t1)]"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
        {reason ? (
          <p className="mb-4 rounded-[8px] border border-[rgba(237,179,107,0.25)] bg-[rgba(237,179,107,0.10)] px-3 py-2 text-xs leading-5 text-[color:var(--v-amber-lit)]">
            {reason}
          </p>
        ) : null}
        <LoginForm compact next={next} onSuccess={() => void handleSuccess()} />
      </div>
    </div>
  );
}
