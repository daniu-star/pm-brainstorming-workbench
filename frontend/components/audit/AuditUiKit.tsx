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
  "min-h-[44px] rounded-lg border border-brand-500/40 bg-brand-600/20 px-4 text-sm font-medium text-brand-300 transition-colors hover:bg-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 品牌色小号，36px（重新发起审计） */
export const BTN_BRAND_SM =
  "min-h-[36px] rounded-lg border border-brand-500/40 bg-brand-600/20 px-3 text-xs font-medium text-brand-300 transition-colors hover:bg-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 次要操作：中性描边，40px（重试 / 提交回答 / 结束审计） */
export const BTN_SECONDARY =
  "min-h-[40px] rounded-lg border border-zinc-600/60 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-700/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 纯描边幽灵按钮，40px（继续回答 / 放弃确认） */
export const BTN_GHOST =
  "min-h-[40px] rounded-lg border border-zinc-700/60 px-3 text-xs text-zinc-400 hover:text-zinc-200";

/** 幽灵按钮的危险态，40px（取消审计） */
export const BTN_GHOST_DANGER =
  "min-h-[40px] rounded-lg border border-zinc-700/60 px-3 text-xs text-zinc-400 hover:text-red-300 disabled:cursor-not-allowed disabled:opacity-50";

/** 琥珀色提醒操作，36px（closing 重试） */
export const BTN_AMBER =
  "min-h-[36px] rounded-lg border border-amber-600/50 px-3 text-xs font-medium text-amber-200 hover:bg-amber-800/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 琥珀色确认操作，40px（确认结束并生成报告） */
export const BTN_AMBER_LG =
  "min-h-[40px] rounded-lg border border-amber-500/50 bg-amber-600/20 px-3 text-xs font-medium text-amber-200 hover:bg-amber-600/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 危险操作，36px（重试生成报告 / 重试该步骤） */
export const BTN_DANGER =
  "min-h-[36px] rounded-lg border border-red-500/50 bg-red-600/20 px-3 text-xs font-medium text-red-200 hover:bg-red-600/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 危险确认操作，40px（确认取消） */
export const BTN_DANGER_LG =
  "min-h-[40px] rounded-lg border border-red-700/60 bg-red-900/20 px-3 text-xs font-medium text-red-300 hover:bg-red-900/30 disabled:cursor-not-allowed disabled:opacity-50";

/** 链接式按钮，36px */
export const LINK_BTN =
  "inline-flex min-h-[36px] items-center rounded-lg border border-zinc-600/60 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-700/30";

/** 链接式按钮，40px */
export const LINK_BTN_LG =
  "inline-flex min-h-[40px] items-center rounded-lg border border-zinc-600/60 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-700/30";

/** 回答输入框 */
export const TEXTAREA_CLASS =
  "w-full resize-y rounded-lg border border-zinc-700/60 bg-dark-900/60 px-3 py-2 text-sm leading-relaxed text-zinc-100 placeholder:text-zinc-600 focus:border-brand-500/60 focus:outline-none disabled:opacity-60";

/** 失败提示卡片（红色） */
export const CARD_ERROR =
  "space-y-2 rounded-xl border border-red-700/50 bg-red-900/20 px-3 py-2 text-xs text-red-300";

/** 提醒卡片（琥珀色） */
export const CARD_AMBER =
  "space-y-2 rounded-xl border border-amber-700/40 bg-amber-900/20 px-3 py-2 text-xs text-amber-300";

// --------------------------------------------------------------------------- //
// 原子组件
// --------------------------------------------------------------------------- //

export function Chip({ text, className }: { text: string; className: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${className}`}
    >
      {text}
    </span>
  );
}

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-zinc-700/40 bg-dark-800/40 p-4">
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-zinc-400">{title}</h3>
      {children}
    </section>
  );
}

/** 空态文案：统一「未生成」的灰色占位。 */
export function EmptyHint({ text = NOT_GENERATED }: { text?: string }) {
  return <div className="text-sm text-zinc-500">{text}</div>;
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
        <li key={`${index}-${item.slice(0, 12)}`} className="text-sm leading-relaxed text-zinc-300">
          · {item}
        </li>
      ))}
    </ul>
  );
}
