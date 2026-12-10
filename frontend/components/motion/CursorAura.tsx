"use client";

/**
 * 光标光照层：260px 暖光斑 + 18px 校样环。
 * 由 theme.css 的 .cursor-aura / .cursor-ring 消费 --cx/--cy 等变量，
 * 因此这里只挂两个空 div，不做每帧 React 渲染。
 */
import { useCursorAura } from "@/lib/interaction";

export function CursorAura() {
  useCursorAura(true);
  return (
    <div aria-hidden="true" className="cursor-atmos">
      <div className="cursor-aura" />
      <div className="cursor-ring" />
    </div>
  );
}
