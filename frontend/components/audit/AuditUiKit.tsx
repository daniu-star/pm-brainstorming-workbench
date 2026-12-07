"use client";

/**
 * 审计页的样式常量与原子组件。
 *
 * 从 `app/session/[id]/audit/page.tsx` 抽出：页面只负责编排，外观细节集中在这里，
 * 避免按钮/空态/小节样式在多个视图里各写一份而逐渐漂移。原子组件的渲染结果与
 * 拆分前逐字一致（pages-render 测试依赖渲染文本）。
 */
import { NOT_GENERATED } from "@/lib/auditView";

// --------------------------------------------------------------------------- //
// 按钮 / 输入框样式常量（与拆分前的内联 className 逐字一致）
// --------------------------------------------------------------------------- //

/** 主操作：品牌色，44px（开始审计） */
export const BTN_PRIMARY =
  "min-h-[44px] rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.20)] px-4 text-sm font-medium text-[color:var(--v-teal-lit)] transition-colors hover:bg-[rgba(48,107,127,0.30)] disabled:cursor-not-allowed disabled:opacity-70";

/** 品牌色小号，36px（重新发起审计） */
export const BTN_BRAND_SM =
  "min-h-[36px] rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.20)] px-3 text-xs font-medium text-[color:var(--v-teal-lit)] transition-colors hover:bg-[rgba(48,107,127,0.30)] disabled:cursor-not-allowed disabled:opacity-70";

/** 次要操作：中性描边，40px（重试 / 提交回答 / 结束审计） */
export const BTN_SECONDARY =
  "min-h-[40px] rounded-lg border border-[color:var(--v-line-strong)] px-3 text-xs font-medium text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.04)] disabled:cursor-not-allowed disabled:opacity-70";

/** 纯描边幽灵按钮，40px（继续回答 / 放弃确认） */
export const BTN_GHOST =
  "min-h-[40px] rounded-lg border border-[color:var(--v-line)] px-3 text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]";

/** 幽灵按钮的危险态，40px（取消审计） */
export const BTN_GHOST_DANGER =
  "min-h-[40px] rounded-lg border border-[color:var(--v-line)] px-3 text-xs text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:cursor-not-allowed disabled:opacity-70";

/** 琥珀色提醒操作，36px（closing 重试） */
export const BTN_AMBER =
  "min-h-[36px] rounded-lg border border-[rgba(224,135,37,0.50)] px-3 text-xs font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(136,82,22,0.30)] disabled:cursor-not-allowed disabled:opacity-70";

/** 琥珀色确认操作，40px（确认结束并生成报告） */
export const BTN_AMBER_LG =
  "min-h-[40px] rounded-lg border border-[rgba(224,135,37,0.50)] bg-[rgba(224,135,37,0.20)] px-3 text-xs font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(224,135,37,0.30)] disabled:cursor-not-allowed disabled:opacity-70";

/** 危险操作，36px（重试生成报告 / 重试该步骤） */
export const BTN_DANGER =
  "min-h-[36px] rounded-lg border border-[rgba(196,87,74,0.50)] bg-[rgba(176,73,62,0.20)] px-3 text-xs font-medium text-[#e0a49c] hover:bg-[rgba(176,73,62,0.30)] disabled:cursor-not-allowed disabled:opacity-70";

/** 危险确认操作，40px（确认取消） */
export const BTN_DANGER_LG =
  "min-h-[40px] rounded-lg border border-[rgba(140,58,49,0.60)] bg-[rgba(196,87,74,0.1)] px-3 text-xs font-medium text-[#e0a49c] hover:bg-[rgba(196,87,74,0.12)] disabled:cursor-not-allowed disabled:opacity-70";

/** 链接式按钮，36px */
export const LINK_BTN =
  "inline-flex min-h-[36px] items-center rounded-lg border border-[color:var(--v-line-strong)] px-3 text-xs font-medium text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.04)]";

/** 链接式按钮，40px */
export const LINK_BTN_LG =
  "inline-flex min-h-[40px] items-center rounded-lg border border-[color:var(--v-line-strong)] px-3 text-xs font-medium text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.04)]";

/** 回答输入框 */
export const TEXTAREA_CLASS =
  "w-full resize-y rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-3 py-2 text-sm leading-relaxed text-[color:var(--v-t1)] placeholder:text-[color:var(--v-dim)] focus:border-[rgba(78,143,168,0.60)] focus:outline-none disabled:opacity-60";

/** 失败提示卡片（红色） */
export const CARD_ERROR =
  "space-y-2 rounded-[12px] border border-[rgba(140,58,49,0.50)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[#e0a49c]";

/** 提醒卡片（琥珀色） */
export const CARD_AMBER =
  "space-y-2 rounded-[12px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-xs text-[color:var(--v-amber)]";

// --------------------------------------------------------------------------- //
// 原子组件
// --------------------------------------------------------------------------- //

export function Chip({ text, className }: { text: string; className: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[14px] font-medium ${className}`}
    >
      {text}
    </span>
  );
}

export function Section({
  title,
  children,
  collapsible = false,
  hint,
  defaultOpen = false,
}: {
  title: string;
  children: React.ReactNode;
  collapsible?: boolean;
  hint?: string;
  defaultOpen?: boolean;
}) {
  if (collapsible) {
    return (
      <details
        open={defaultOpen}
        className="group rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card-raised)] px-4 py-3 shadow-[0_12px_28px_rgba(3,7,11,0.30)]"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-xs font-semibold tracking-wide text-[color:var(--v-t2)] [&::-webkit-details-marker]:hidden">
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate">{title}</span>
            {hint ? <span className="shrink-0 text-[11px] font-normal text-[color:var(--v-t3)]">{hint}</span> : null}
          </span>
          <span className="text-[color:var(--v-t4)] transition-transform group-open:rotate-180" aria-hidden>
            ⌄
          </span>
        </summary>
        <div className="pt-3">{children}</div>
      </details>
    );
  }
  return (
    <section className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card-raised)] p-4 shadow-[0_12px_28px_rgba(3,7,11,0.30)]">
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-[color:var(--v-t2)]">{title}</h3>
      {children}
    </section>
  );
}

/** 空态文案：统一「未生成」的灰色占位。 */
export function EmptyHint({ text = NOT_GENERATED }: { text?: string }) {
  return <div className="text-sm text-[color:var(--v-t3)]">{text}</div>;
}

/** 行内小号加载圈。 */
export function Spinner() {
  return (
    <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
  );
}

export function StringList({ items }: { items: string[] }) {
  if (items.length === 0) {
    return <EmptyHint />;
  }
  return (
    <ul className="space-y-1.5">
      {items.map((item, index) => (
        <li key={`${index}-${item.slice(0, 12)}`} className="text-sm leading-relaxed text-[color:var(--v-t2)]">
          · {item}
        </li>
      ))}
    </ul>
  );
}
