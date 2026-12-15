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

/**
 * 按钮统一走全局 `.v-btn` 家族：实心 = 唯一主操作，描边 = 其余。
 * 这里只保留尺寸与语义色调，不再各自定义圆角/字号（旧版是 8px 圆角 + 青色）。
 */
/** 主操作：一页只用一个（开始审计） */
export const BTN_PRIMARY = "v-btn v-btn-solid";

/** 次强主操作：暖金纸面（确认结束并生成报告） */
export const BTN_AMBER_LG = "v-btn v-btn-sm v-btn-paper";

/** 琥珀描边（closing 重试等提醒操作） */
export const BTN_AMBER = "v-btn v-btn-sm v-btn-line text-[color:var(--v-amber-lit)]";

/** 次要操作：中性描边（重试 / 结束审计 / 继续回答） */
export const BTN_SECONDARY = "v-btn v-btn-sm v-btn-line";

/** 幽灵按钮：比次要更淡（放弃确认） */
export const BTN_GHOST = "v-btn v-btn-sm v-btn-line text-[color:var(--v-t3)]";

/** 幽灵按钮的危险态（取消审计） */
export const BTN_GHOST_DANGER = "v-btn v-btn-sm v-btn-line text-[color:var(--v-t3)] hover:text-[#e0a49c]";

/** 危险操作（重试生成报告 / 重试该步骤） */
export const BTN_DANGER =
  "v-btn v-btn-sm v-btn-line text-[#e0a49c] shadow-[inset_0_0_0_1px_rgba(196,87,74,0.40)]";

/** 危险确认操作（确认取消） */
export const BTN_DANGER_LG =
  "v-btn v-btn-sm text-[#e0a49c] shadow-[inset_0_0_0_1px_rgba(196,87,74,0.50)] bg-[rgba(196,87,74,0.10)] hover:bg-[rgba(196,87,74,0.16)]";

/** 与 BTN_BRAND_SM 同档：审计页不再用青色，统一为描边 */
export const BTN_BRAND_SM = BTN_SECONDARY;

/** 链接式按钮 */
export const LINK_BTN = "v-btn v-btn-sm v-btn-line";
export const LINK_BTN_LG = LINK_BTN;

/** 回答输入框 */
export const TEXTAREA_CLASS =
  "w-full resize-none rounded-none border-0 border-b border-[rgba(255,255,255,0.16)] bg-transparent px-0 py-2 text-[15px] leading-[1.7] text-[color:var(--v-t1)] placeholder:text-[rgba(246,242,234,0.44)] focus:border-[var(--v-amber-2)] focus:outline-none disabled:opacity-60";

/** 失败提示卡片（红色） */
export const CARD_ERROR =
  "space-y-2 rounded-[4px] border border-[rgba(140,58,49,0.50)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[#e0a49c]";

/** 提醒卡片（琥珀色） */
export const CARD_AMBER =
  "space-y-2 rounded-[4px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-xs text-[color:var(--v-amber)]";

// --------------------------------------------------------------------------- //
// 原子组件
// --------------------------------------------------------------------------- //

export function Chip({ text, className }: { text: string; className: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-[2px] border px-2 py-1 text-[13px] leading-[1.4] ${className}`}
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
        className="group border-t border-[color:var(--v-line-soft)] pt-4"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-xs font-semibold tracking-wide text-[color:var(--v-t2)] [&::-webkit-details-marker]:hidden">
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate">{title}</span>
            {hint ? <span className="shrink-0 text-[13px] font-normal text-[color:var(--v-t3)]">{hint}</span> : null}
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
    <section className="border-t border-[color:var(--v-line-soft)] pt-4">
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
