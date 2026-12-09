"use client";

/**
 * 光标聚光灯：不替换系统光标，只在指针周围铺一层 240px 的暖光斑与 6px 细环。
 * 覆盖系统光标会顶掉输入框的 I-beam、也会遮挡 caret，所以只做「光」不做「箭头」。
 * 触屏、减少动效、焦点在输入控件内时都不渲染。
 */
import { useEffect, useRef } from "react";

export function CursorSpotlight() {
  const glowRef = useRef<HTMLDivElement | null>(null);
  const ringRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    let raf = 0;
    let tx = -999, ty = -999, gx = -999, gy = -999, rx = -999, ry = -999;
    let visible = false;

    const inField = (target: EventTarget | null): boolean => {
      const el = target as HTMLElement | null;
      if (!el || !el.tagName) return false;
      const tag = el.tagName.toLowerCase();
      return tag === "input" || tag === "textarea" || el.isContentEditable === true;
    };

    const apply = (node: HTMLDivElement | null, x: number, y: number, on: boolean) => {
      if (!node) return;
      node.style.opacity = on ? "1" : "0";
      node.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
    };

    const tick = () => {
      gx += (tx - gx) * 0.16;
      gy += (ty - gy) * 0.16;
      rx += (tx - rx) * 0.42;
      ry += (ty - ry) * 0.42;
      apply(glowRef.current, gx, gy, visible);
      apply(ringRef.current, rx, ry, visible);
      const settled = Math.abs(tx - gx) + Math.abs(ty - gy) < 0.3;
      raf = settled ? 0 : requestAnimationFrame(tick);
    };

    const interactive = (target: EventTarget | null): boolean => {
      const el = target as HTMLElement | null;
      if (!el || typeof el.closest !== "function") return false;
      return Boolean(el.closest("a, button, [role='button'], summary, label, [tabindex]"));
    };

    const onMove = (event: PointerEvent) => {
      ringRef.current?.classList.toggle("cursor-hot", interactive(event.target));
      if (inField(event.target)) {
        visible = false;
        apply(glowRef.current, gx, gy, false);
        apply(ringRef.current, rx, ry, false);
        return;
      }
      tx = event.clientX;
      ty = event.clientY;
      visible = true;
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const onLeave = () => {
      visible = false;
      apply(glowRef.current, gx, gy, false);
      apply(ringRef.current, rx, ry, false);
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, []);

  return (
    <div aria-hidden="true" className="cursor-atmos">
      <div ref={glowRef} className="cursor-glow" />
      <div ref={ringRef} className="cursor-ring" />
    </div>
  );
}