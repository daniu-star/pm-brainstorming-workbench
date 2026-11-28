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
  zinc: "text-zinc-400",
  brand: "text-brand-300",
  emerald: "text-emerald-300",
  amber: "text-amber-300",
  red: "text-red-400",
};

export const TONE_CHIP: Record<Tone, string> = {
  zinc: "border-zinc-600/60 bg-zinc-800/40 text-zinc-300",
  brand: "border-brand-500/40 bg-brand-600/15 text-brand-300",
  emerald: "border-emerald-700/40 bg-emerald-900/20 text-emerald-300",
  amber: "border-amber-700/40 bg-amber-900/20 text-amber-300",
  red: "border-red-800/40 bg-red-900/20 text-red-400",
};

export const TONE_DOT: Record<Tone, string> = {
  zinc: "border-zinc-600/70 bg-dark-900 text-zinc-500",
  brand: "border-brand-400 bg-brand-500/20 text-brand-200 animate-pulse",
  emerald: "border-emerald-500/70 bg-emerald-500/15 text-emerald-300",
  amber: "border-amber-500/70 bg-amber-500/15 text-amber-300",
  red: "border-red-500/70 bg-red-500/15 text-red-300",
};

export const TONE_BAR: Record<Tone, string> = {
  zinc: "bg-zinc-600",
  brand: "bg-brand-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  red: "bg-red-500",
};

export const BTN_PRIMARY =
  "min-h-[44px] rounded-lg border border-brand-500/40 bg-brand-600/20 px-4 text-sm font-medium text-brand-300 transition-colors hover:bg-brand-600/30 disabled:cursor-not-allowed disabled:opacity-50";
export const BTN_SECONDARY =
  "min-h-[40px] rounded-lg border border-zinc-600/60 px-3 text-xs font-medium text-zinc-200 transition-colors hover:bg-zinc-700/30 disabled:cursor-not-allowed disabled:opacity-50";
export const BTN_AMBER =
  "min-h-[40px] rounded-lg border border-amber-600/50 px-3 text-xs font-medium text-amber-200 transition-colors hover:bg-amber-800/30 disabled:cursor-not-allowed disabled:opacity-50";
export const BTN_DANGER =
  "min-h-[40px] rounded-lg border border-red-700/60 bg-red-900/20 px-3 text-xs font-medium text-red-300 transition-colors hover:bg-red-900/30 disabled:cursor-not-allowed disabled:opacity-50";
export const INPUT_CLASS =
  "w-full rounded-lg border border-zinc-700/60 bg-dark-900/60 px-2.5 py-2 text-xs text-zinc-200 outline-none transition-colors focus:border-brand-500/60";

// --------------------------------------------------------------------------- //
// 通用小组件
// --------------------------------------------------------------------------- //

export function Badge({ text, tone = "zinc" }: { text: string; tone?: Tone }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${TONE_CHIP[tone]}`}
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
        "rounded-xl border border-zinc-700/40 bg-dark-800/40 p-4",
        sticky
          ? "sticky bottom-2 z-20 border-zinc-600/60 bg-dark-900/95 shadow-[0_-10px_28px_-14px_rgba(0,0,0,0.9)] backdrop-blur"
          : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <div className="mb-2 flex items-center gap-2">
        <h3 className="text-xs font-semibold tracking-wide text-zinc-400">{title}</h3>
        {extra ? <div className="ml-auto flex items-center gap-2">{extra}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function EmptyHint({ text }: { text: string }) {
  return <p className="text-[11px] text-zinc-500">{text}</p>;
}

export function StringList({ items, emptyText }: { items: string[]; emptyText?: string }) {
  if (items.length === 0) return <EmptyHint text={emptyText ?? NOT_GENERATED} />;
  return (
    <ul className="space-y-1.5">
      {items.map((item, index) => (
        <li key={`${index}-${item}`} className="text-[11px] leading-relaxed text-zinc-300">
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
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
      <div className={`h-full rounded-full ${TONE_BAR[tone]}`} style={{ width: `${width}%` }} />
    </div>
  );
}
