"use client";

/**
 * Loop Studio 的视觉原子：色板映射 + 徽标/分区/空态/进度条。
 *
 * 从 `app/session/[id]/loop/page.tsx` 抽出，页面与领域视图共用；
 * Tailwind 类名必须保持字面量，content 扫描才认。
 */

import { NOT_GENERATED, type Tone } from "@/lib/loopView";


// --------------------------------------------------------------------------- //
// Tailwind 色板映射（类名必须是字面量，Tailwind content 扫描才认）
// --------------------------------------------------------------------------- //

export const TONE_TEXT: Record<Tone, string> = {
  zinc: "text-[color:var(--v-t3)]",
  brand: "text-[color:var(--v-teal-lit)]",
  emerald: "text-[color:var(--v-sage)]",
  amber: "text-[color:var(--v-amber)]",
  red: "text-[color:var(--v-danger)]",
};

export const TONE_CHIP: Record<Tone, string> = {
  zinc: "border-[color:var(--v-line-strong)] bg-[rgba(255,255,255,0.04)] text-[color:var(--v-t2)]",
  brand: "border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.15)] text-[color:var(--v-teal-lit)]",
  emerald: "border-[rgba(84,122,95,0.40)] bg-[rgba(52,80,63,0.20)] text-[color:var(--v-sage)]",
  amber: "border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] text-[color:var(--v-amber)]",
  red: "border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] text-[color:var(--v-danger)]",
};

export const TONE_DOT: Record<Tone, string> = {
  zinc: "border-[rgba(110,125,139,0.70)] bg-[var(--v-bg)] text-[color:var(--v-t3)]",
  brand: "border-[var(--v-teal)] bg-[rgba(78,143,168,0.20)] text-[color:var(--v-teal-lit)] animate-pulse",
  emerald: "border-[rgba(127,169,140,0.70)] bg-[rgba(127,169,140,0.15)] text-[color:var(--v-sage)]",
  amber: "border-[rgba(224,135,37,0.70)] bg-[rgba(224,135,37,0.15)] text-[color:var(--v-amber)]",
  red: "border-[rgba(196,87,74,0.70)] bg-[rgba(196,87,74,0.15)] text-[#e0a49c]",
};

export const TONE_BAR: Record<Tone, string> = {
  zinc: "bg-[rgba(110,125,139,1)]",
  brand: "bg-[var(--v-teal-deep)]",
  emerald: "bg-[rgba(127,169,140,1)]",
  amber: "bg-[var(--v-amber)]",
  red: "bg-[rgba(196,87,74,1)]",
};

export const BTN_PRIMARY =
  "min-h-11 rounded-[2px] bg-[#E08725] px-6 text-[15px] font-semibold text-[#1A1206] transition-colors duration-150 hover:bg-[#F2A852] disabled:cursor-not-allowed disabled:opacity-55";
export const BTN_SECONDARY =
  "min-h-11 rounded-[2px] px-4 text-[13px] font-medium text-[color:var(--v-t3)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.20)] transition-colors duration-150 hover:text-[color:var(--v-t1)] disabled:cursor-not-allowed disabled:opacity-60";
export const BTN_AMBER =
  "min-h-11 rounded-[2px] px-4 text-[13px] font-medium text-[color:var(--v-amber-lit)] shadow-[inset_0_0_0_1px_rgba(224,135,37,0.45)] transition-colors duration-150 hover:bg-[rgba(224,135,37,0.10)] disabled:cursor-not-allowed disabled:opacity-60";
export const BTN_DANGER =
  "min-h-11 rounded-[2px] px-4 text-[13px] font-medium text-[color:var(--v-danger)] shadow-[inset_0_0_0_1px_rgba(196,87,74,0.40)] transition-colors duration-150 hover:bg-[rgba(196,87,74,0.10)] disabled:cursor-not-allowed disabled:opacity-60";
export const INPUT_CLASS =
  "w-full min-h-11 rounded-[4px] border-0 bg-[rgba(8,11,16,0.74)] px-3.5 py-2.5 text-[15px] text-[color:var(--v-t1)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.22)] outline-none transition-shadow duration-150 hover:shadow-[inset_0_0_0_1px_rgba(255,255,255,0.34)] focus:shadow-[inset_0_0_0_1px_rgba(224,135,37,0.72)]";

// --------------------------------------------------------------------------- //
// 通用小组件
// --------------------------------------------------------------------------- //

export function Badge({ text, tone = "zinc" }: { text: string; tone?: Tone }) {
  return (
    <span
      className={`inline-flex items-center rounded-[2px] border px-2 py-0.5 text-[13px] font-medium ${TONE_CHIP[tone]}`}
    >
      {text}
    </span>
  );
}

export function Section({
  title,
  extra,
  children,
  sticky = false,
}: {
  title: string;
  extra?: React.ReactNode;
  children: React.ReactNode;
  /** 吸底：决策条在长页面里必须始终可见（否则用户要滚到最底部才能做决策） */
  sticky?: boolean;
}) {
  return (
    <section
      className={[
        "border-t border-[rgba(255,255,255,0.12)] pt-6",
        sticky
          ? "sticky bottom-2 z-20 border-[color:var(--v-line-strong)] bg-[rgba(12,17,22,0.95)] shadow-[0_-10px_28px_-14px_rgba(0,0,0,0.9)] backdrop-blur"
          : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className="mb-2 flex items-center gap-2">
        <h3 className="mono text-[13px] tracking-[0.10em] text-[color:var(--v-t4)]">{title}</h3>
        {extra ? <div className="ml-auto flex items-center gap-2">{extra}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function EmptyHint({ text }: { text: string }) {
  return <p className="text-[15px] text-[color:var(--v-t3)]">{text}</p>;
}

export function StringList({ items, emptyText }: { items: string[]; emptyText?: string }) {
  if (items.length === 0) return <EmptyHint text={emptyText ?? NOT_GENERATED} />;
  return (
    <ul className="space-y-1.5">
      {items.map((item, index) => (
        <li key={`${index}-${item}`} className="text-[15px] leading-relaxed text-[color:var(--v-t2)]">
          · {item}
        </li>
      ))}
    </ul>
  );
}

export function Spinner() {
  return (
    <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
  );
}

export function ProgressBar({ percent, tone = "brand" }: { percent: number; tone?: Tone }) {
  const width = Math.min(100, Math.max(0, Math.round(percent)));
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[rgba(255,255,255,0.06)]">
      <div className={`h-full rounded-full ${TONE_BAR[tone]}`} style={{ width: `${width}%` }} />
    </div>
  );
}
