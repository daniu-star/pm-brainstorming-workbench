"use client";

/**
 * LeadBar：顶部流程进度条 + 全站唯一的「下一步」主按钮。
 *
 * - 左边：第 N/7 步 + 七步进度点（完成实心 / 当前高亮 / 未开始空心）；
 * - 右边：次要入口（如「查看画布」）+「下一步：xxx →」主按钮；
 * - 手机端：点阵 + 当前步名，按钮保留（44px 触控高度）。
 *
 * 只做展示与分发：下一步的行为由页面通过 `onNext` 或 `lead.next.href` 决定，
 * 不直接操作 store，也不自己拼业务路由（路由都在 `lib/lead.ts`）。
 */

import type { ReactNode } from "react";
import Link from "next/link";
import { leadStepNumber, type Lead } from "@/lib/lead";

export interface LeadBarSecondary {
  label: string;
  href?: string;
  onClick?: () => void;
}

export interface LeadBarProps {
  lead: Lead;
  /** 自定义下一步行为；不传时若 `lead.next.href` 存在则渲染为链接 */
  onNext?: () => void;
  /** 次要入口（如「查看画布」「看报告」）；同时传 href 与 onClick 时优先 onClick */
  secondary?: LeadBarSecondary;
  /** 紧凑模式：只保留进度点（用于 landing 等不需要下一步按钮的页面） */
  quiet?: boolean;
  /** 右侧附加内容（如已交付徽标、刷新按钮） */
  extra?: ReactNode;
  className?: string;
}

const STATE_TEXT: Record<Lead["steps"][number]["state"], string> = {
  done: "已完成",
  current: "当前步骤",
  todo: "未开始",
};

const NEXT_CLASS =
  "v-btn v-btn-solid inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 px-4 text-[14px]";

const SECONDARY_CLASS =
  "inline-flex min-h-11 shrink-0 items-center rounded-lg px-2 text-[13px] text-[var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] transition-colors hover:text-[var(--v-t1)]";

export function LeadBar({
  lead,
  onNext,
  secondary,
  quiet = false,
  extra,
  className = "",
}: LeadBarProps) {
  const stepNo = leadStepNumber(lead);
  const current = lead.steps.find((step) => step.state === "current") ?? lead.steps[lead.steps.length - 1];
  const next = lead.next;
  const showNext = Boolean(next) && !quiet;
  const hasRight = Boolean(extra) || Boolean(secondary) || showNext;
  // 跨页推进（审计 / 闭环 / 交付）渲染成真实链接：可中键新开、可键盘、可被读屏当导航；
  // 当前页就是目标页（live）时是页内滚动，页内动作（完成澄清 / 继续讨论 / 查看画布）才走 onNext 按钮。
  const nextIsLink =
    Boolean(next?.href) &&
    !lead.live &&
    (next?.intent === "audit" || next?.intent === "loop" || next?.intent === "deliver");

  return (
    <nav
      aria-label="流程进度与下一步"
      data-leadbar={lead.stage}
      data-step={stepNo}
      className={`relative z-10 border-b border-[rgba(255,255,255,0.08)] bg-[rgba(6,9,13,0.72)] backdrop-blur-md ${className}`}
    >
      <div className="mx-auto flex w-full max-w-[1248px] flex-wrap items-center gap-x-4 gap-y-2 px-6 py-2.5 lg:px-0">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
          <span className="mono shrink-0 text-[12px] tracking-[0.14em] text-[var(--v-amber)]">
            {`第 ${stepNo}/7 步`}
          </span>
          <span className="text-[13px] font-medium text-[var(--v-t1)] lg:hidden">{current.label}</span>
          <ol aria-label="七步流程" className="flex min-w-0 items-center gap-1.5 lg:gap-2">
            {lead.steps.map((step) => {
              const isCurrent = step.state === "current";
              return (
                <li
                  key={step.id}
                  aria-current={isCurrent ? "step" : undefined}
                  title={`${step.label}（${STATE_TEXT[step.state]}）`}
                  className="flex min-w-0 items-center gap-1.5"
                >
                  <span
                    aria-hidden="true"
                    className={
                      isCurrent
                        ? "h-2 w-5 shrink-0 rounded-full bg-[var(--v-amber)] sm:w-6"
                        : step.state === "done"
                          ? "h-2 w-2 shrink-0 rounded-full bg-[var(--v-sage)]"
                          : "h-2 w-2 shrink-0 rounded-full border border-[rgba(255,255,255,0.30)]"
                    }
                  />
                  <span
                    aria-hidden="true"
                    className={`hidden truncate text-[12px] lg:inline ${
                      isCurrent
                        ? "text-[var(--v-t1)]"
                        : step.state === "done"
                          ? "text-[var(--v-t3)]"
                          : "text-[var(--v-t4)]"
                    }`}
                  >
                    {step.label}
                  </span>
                  <span className="sr-only">{`${step.label}（${STATE_TEXT[step.state]}）`}</span>
                </li>
              );
            })}
          </ol>
        </div>

        {hasRight ? (
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {extra}
            {secondary
              ? secondary.onClick || !secondary.href
                ? (
                    <button
                      type="button"
                      onClick={secondary.onClick}
                      className={SECONDARY_CLASS}
                    >
                      {secondary.label}
                    </button>
                  )
                : (
                    <Link href={secondary.href} className={SECONDARY_CLASS}>
                      {secondary.label}
                    </Link>
                  )
              : null}
            {showNext && next
              ? nextIsLink
                ? (
                    <Link href={next.href as string} className={NEXT_CLASS}>
                      {`下一步：${next.label}`}
                      <span aria-hidden="true">→</span>
                    </Link>
                  )
                : onNext
                  ? (
                      <button type="button" onClick={onNext} className={NEXT_CLASS}>
                        {`下一步：${next.label}`}
                        <span aria-hidden="true">→</span>
                      </button>
                    )
                  : next.href
                    ? (
                        <Link href={next.href} className={NEXT_CLASS}>
                          {`下一步：${next.label}`}
                          <span aria-hidden="true">→</span>
                        </Link>
                      )
                    : (
                        <button type="button" className={`${NEXT_CLASS} opacity-60`} disabled>
                          {`下一步：${next.label}`}
                          <span aria-hidden="true">→</span>
                        </button>
                      )
              : null}
          </div>
        ) : null}
      </div>
    </nav>
  );
}
