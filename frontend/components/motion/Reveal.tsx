"use client";

/**
 * 滚动渐显：进入视口一次即停（不来回闪），只对 opacity / transform 做过渡。
 * 减少动效时直接以静态呈现，避免「内容先隐形再出现」的可读性风险。
 */
import type { ReactNode } from "react";
import { useInViewOnce } from "@/lib/interaction";

export function Reveal({
  children,
  delay = 0,
  className = "",
  as: Tag = "div",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
  as?: "div" | "section" | "li" | "article";
}) {
  const { ref, inView } = useInViewOnce<HTMLDivElement>();
  return (
    <Tag
      ref={ref as never}
      className={`reveal ${inView ? "reveal-in" : ""} ${className}`.trim()}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </Tag>
  );
}