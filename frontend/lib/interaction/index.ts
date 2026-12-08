"use client";

/**
 * 交互原语：全部用原生 API + rAF，不引入依赖。
 * 统一约束（来自动效评审）：
 *   - 只动 transform / opacity / filter，不动宽高与 box-shadow；
 *   - 指针精度不足（触屏）或用户要求减少动效时，一律退化为静态；
 *   - 所有跟随类效果在 rAF 内做 lerp，避免每帧写入样式抖动。
 */
import { useCallback, useEffect, useRef, useState } from "react";

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** 指针是否精确（鼠标/触控板）。触屏上所有跟随类效果都不该出现。 */
export function usePointerFine(): boolean {
  const [fine, setFine] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(hover: hover) and (pointer: fine)");
    const sync = () => setFine(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);
  return fine;
}

/** 目标值 → 当前值的指数趋近；damping 越小越「跟手」。 */
function approach(current: number, target: number, damping: number): number {
  return current + (target - current) * damping;
}

/**
 * 光标聚光灯：在容器内记录指针位置并写入 CSS 变量 --mx / --my（像素）。
 * 只在精确指针 + 非减少动效时挂监听。
 */
export function useSpotlight<T extends HTMLElement = HTMLDivElement>(damping = 0.12) {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let tx = 0, ty = 0, cx = 0, cy = 0, active = false;

    const onMove = (event: PointerEvent) => {
      const rect = el.getBoundingClientRect();
      tx = event.clientX - rect.left;
      ty = event.clientY - rect.top;
      if (!active) {
        active = true;
        cx = tx; cy = ty;
        el.style.setProperty("--spot-on", "1");
      }
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      cx = approach(cx, tx, damping);
      cy = approach(cy, ty, damping);
      el.style.setProperty("--mx", `${cx.toFixed(1)}px`);
      el.style.setProperty("--my", `${cy.toFixed(1)}px`);
      raf = Math.abs(cx - tx) + Math.abs(cy - ty) > 0.4 ? requestAnimationFrame(tick) : 0;
    };
    const onLeave = () => {
      active = false;
      el.style.setProperty("--spot-on", "0");
    };

    el.addEventListener("pointermove", onMove, { passive: true });
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [damping]);
  return ref;
}

/**
 * 微倾卡片：最大 4°、位移 ≤4px，回正 320ms。
 * 超过 6° 就会让文字边缘打架，这条线不要越。
 */
export function useTilt<T extends HTMLElement = HTMLDivElement>(maxDeg = 3.2) {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let rx = 0, ry = 0, crx = 0, cry = 0, idle = true;

    const onMove = (event: PointerEvent) => {
      const rect = el.getBoundingClientRect();
      const px = (event.clientX - rect.left) / rect.width - 0.5;
      const py = (event.clientY - rect.top) / rect.height - 0.5;
      ry = px * maxDeg * 2;
      rx = -py * maxDeg * 2;
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      crx = approach(crx, rx, 0.12);
      cry = approach(cry, ry, 0.12);
      el.style.transform = `perspective(900px) rotateX(${crx.toFixed(2)}deg) rotateY(${cry.toFixed(2)}deg)`;
      const moving = Math.abs(crx - rx) + Math.abs(cry - ry) > 0.05;
      raf = moving ? requestAnimationFrame(tick) : 0;
    };
    const onLeave = () => {
      rx = 0; ry = 0;
      if (idle) el.style.transition = "transform 320ms var(--ease-out)";
      idle = false;
      if (!raf) raf = requestAnimationFrame(tick);
      window.setTimeout(() => {
        el.style.transition = "";
        idle = true;
      }, 340);
    };

    el.addEventListener("pointermove", onMove, { passive: true });
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [maxDeg]);
  return ref;
}

/**
 * 磁吸按钮：靠近 64px 内被轻吸，最大位移 8px，回弹 220ms 不过冲。
 * 超过 12px 就会显得廉价——这是上限，不是目标。
 */
export function useMagnetic<T extends HTMLElement = HTMLElement>(strength = 8, radius = 64) {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let dx = 0, dy = 0, cdx = 0, cdy = 0;

    const onMove = (event: PointerEvent) => {
      const rect = el.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const ox = event.clientX - cx;
      const oy = event.clientY - cy;
      const dist = Math.hypot(ox, oy);
      const reach = Math.max(rect.width, rect.height) / 2 + radius;
      if (dist < reach) {
        const pull = Math.min(1, 1 - dist / reach) * strength;
        const len = Math.max(1, Math.hypot(ox, oy));
        dx = (ox / len) * pull;
        dy = (oy / len) * pull;
      } else {
        dx = 0; dy = 0;
      }
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      cdx = approach(cdx, dx, 0.18);
      cdy = approach(cdy, dy, 0.18);
      el.style.transform = `translate3d(${cdx.toFixed(2)}px, ${cdy.toFixed(2)}px, 0)`;
      const moving = Math.abs(cdx - dx) + Math.abs(cdy - dy) > 0.05;
      raf = moving ? requestAnimationFrame(tick) : 0;
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [strength, radius]);
  return ref;
}

/** 滚动渐显：进入视口一次即停，不反复。 */
export function useInViewOnce<T extends HTMLElement = HTMLDivElement>(rootMargin = "0px 0px -12% 0px") {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setInView(true);
            io.disconnect();
          }
        }
      },
      { rootMargin, threshold: 0.12 }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [rootMargin]);
  return { ref, inView };
}

/**
 * 悬停意图：用于下拉/浮层。
 * 打开不做延迟（点了就要出），关闭延迟 900ms —— 移开时不要立刻消失，
 * 否则用户从触发区移到菜单的斜线路径上会丢内容。
 */
export function useHoverIntent(closeDelay = 900) {
  const [open, setOpen] = useState(false);
  const timer = useRef<number | null>(null);
  const clear = useCallback(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);
  const show = useCallback(() => {
    clear();
    setOpen(true);
  }, [clear]);
  const hide = useCallback(() => {
    clear();
    timer.current = window.setTimeout(() => setOpen(false), closeDelay);
  }, [clear, closeDelay]);
  const toggle = useCallback(() => {
    clear();
    setOpen((prev) => !prev);
  }, [clear]);
  useEffect(() => clear, [clear]);
  return { open, show, hide, toggle, setOpen };
}