"use client";

/**
 * 光标光照（方案①「灯下校样」）。
 *
 * 不替换系统光标：替换会丢 I-beam、丢 grab/resize 语义、Windows 还把光标钳在 32×32。
 * 只做两层：
 *   光斑 260px，mix-blend-mode: screen，tau=90ms 指数阻尼；
 *   校样环 18px / 1.5px 描边，零阻尼（手感的锚点，滞后就显廉价）。
 *
 * 在输入控件上全部隐藏：18px 环会压住 1px caret，光斑会抬高首字亮度。
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

const TAU_MS = 90;

/** 指针是否精确（鼠标/触控板）。 */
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

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function isTextField(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof (el as HTMLElement).tagName !== "string") return false;
  const tag = (el as HTMLElement).tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  if ((el as HTMLElement).isContentEditable) return true;
  return Boolean(el.closest?.("[contenteditable='true'], [role='textbox']"));
}

function isInteractive(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof el.closest !== "function") return false;
  return Boolean(el.closest("a, button, [role='button'], summary, label, [tabindex], input, textarea"));
}

/**
 * 全局光标光照：挂在 layout 的一次性组件上。
 * 变量：--cx/--cy（光斑，阻尼）、--ring-x/--ring-y（环，直跟）、--aura-o/--ring-o/--ring-s。
 */
export function useCursorAura(enabled = true) {
  const raf = useRef(0);

  useEffect(() => {
    if (!enabled) return;
    if (typeof window === "undefined") return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    const root = document.documentElement;
    let tx = -999, ty = -999, ax = -999, ay = -999;
    let last = 0;
    let visible = false;

    const tick = (now: number) => {
      const dt = last ? Math.min(64, now - last) : 16;
      last = now;
      const k = 1 - Math.exp(-dt / TAU_MS);
      ax += (tx - ax) * k;
      ay += (ty - ay) * k;
      root.style.setProperty("--cx", `${ax.toFixed(1)}px`);
      root.style.setProperty("--cy", `${ay.toFixed(1)}px`);
      const settled = Math.abs(tx - ax) + Math.abs(ty - ay) < 0.25;
      raf.current = settled ? 0 : requestAnimationFrame(tick);
      if (settled) last = 0;
    };

    const onMove = (event: MouseEvent) => {
      if (isTextField(event.target)) {
        if (visible) {
          visible = false;
          root.style.setProperty("--aura-o", "0");
          root.style.setProperty("--ring-o", "0");
        }
        tx = event.clientX;
        ty = event.clientY;
        return;
      }
      tx = event.clientX;
      ty = event.clientY;
      if (!visible) {
        visible = true;
        root.style.setProperty("--aura-o", "1");
        root.style.setProperty("--ring-o", "1");
        ax = tx;
        ay = ty;
      }
      root.style.setProperty("--ring-x", `${tx}px`);
      root.style.setProperty("--ring-y", `${ty}px`);
      root.style.setProperty("--ring-s", isInteractive(event.target) ? "1.4444" : "1");
      if (!raf.current) raf.current = requestAnimationFrame(tick);
    };

    const onLeave = () => {
      visible = false;
      root.style.setProperty("--aura-o", "0");
      root.style.setProperty("--ring-o", "0");
    };
    const onVis = () => {
      if (document.hidden) onLeave();
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave);
      document.removeEventListener("visibilitychange", onVis);
      if (raf.current) cancelAnimationFrame(raf.current);
    };
  }, [enabled]);
}

/** 供局部组件调用：判断当前是否该显示跟随效果（精确指针 + 非减少动效）。 */
export function useCursorLite(): boolean {
  const [lite, setLite] = useState(true);
  useEffect(() => {
    const fine = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    setLite(!(fine && !prefersReducedMotion()));
  }, []);
  return lite;
}

/** 指针落在元素内时把 --mx/--my 写回元素（聚光灯用）。 */
export function useSpotlight<T extends HTMLElement = HTMLDivElement>(
  damping = 0.16,
  external?: RefObject<T | null>
) {
  const ownRef = useRef<T | null>(null);
  const ref = external ?? ownRef;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let tx = 0, ty = 0, cx = 0, cy = 0, active = false;

    const onMove = (event: MouseEvent) => {
      const rect = el.getBoundingClientRect();
      tx = event.clientX - rect.left;
      ty = event.clientY - rect.top;
      if (!active) {
        active = true;
        cx = tx;
        cy = ty;
        el.style.setProperty("--spot-on", "1");
      }
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      cx += (tx - cx) * damping;
      cy += (ty - cy) * damping;
      el.style.setProperty("--mx", `${cx.toFixed(1)}px`);
      el.style.setProperty("--my", `${cy.toFixed(1)}px`);
      raf = Math.abs(cx - tx) + Math.abs(cy - ty) > 0.4 ? requestAnimationFrame(tick) : 0;
    };
    const onLeave = () => {
      active = false;
      el.style.setProperty("--spot-on", "0");
    };

    el.addEventListener("mousemove", onMove, { passive: true });
    el.addEventListener("mouseleave", onLeave);
    return () => {
      el.removeEventListener("mousemove", onMove);
      el.removeEventListener("mouseleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [damping]);
  return ref;
}

/** 3° 硬上限的微倾；回正 320ms，靠 CSS transition 完成。 */
export function useTilt<T extends HTMLElement = HTMLDivElement>(
  maxDeg = 3,
  external?: RefObject<T | null>
) {
  const ownRef = useRef<T | null>(null);
  const ref = external ?? ownRef;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let rx = 0, ry = 0, trx = 0, try_ = 0;

    const onMove = (event: MouseEvent) => {
      const rect = el.getBoundingClientRect();
      const px = (event.clientX - rect.left) / rect.width - 0.5;
      const py = (event.clientY - rect.top) / rect.height - 0.5;
      trx = -py * maxDeg * 2;
      try_ = px * maxDeg * 2;
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      rx += (trx - rx) * 0.12;
      ry += (try_ - ry) * 0.12;
      el.style.transform = `perspective(900px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      raf = Math.abs(rx - trx) + Math.abs(ry - try_) > 0.02 ? requestAnimationFrame(tick) : 0;
    };
    const onLeave = () => {
      el.style.transition = "transform 320ms cubic-bezier(0.22,0.61,0.36,1)";
      el.style.transform = "perspective(900px) rotateX(0deg) rotateY(0deg)";
      rx = 0;
      ry = 0;
      window.setTimeout(() => {
        if (el) el.style.transition = "";
      }, 340);
    };

    el.addEventListener("mousemove", onMove, { passive: true });
    el.addEventListener("mouseleave", onLeave);
    return () => {
      el.removeEventListener("mousemove", onMove);
      el.removeEventListener("mouseleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [maxDeg]);
  return ref;
}

/** 磁吸：目标 6px、上限 8px、半径 64px、lerp .18、回位 220ms。 */
export function useMagnetic<T extends HTMLElement = HTMLElement>(strength = 6, radius = 64) {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (prefersReducedMotion()) return;

    let raf = 0;
    let dx = 0, dy = 0, cdx = 0, cdy = 0;

    const onMove = (event: MouseEvent) => {
      const rect = el.getBoundingClientRect();
      const ox = event.clientX - (rect.left + rect.width / 2);
      const oy = event.clientY - (rect.top + rect.height / 2);
      const dist = Math.hypot(ox, oy);
      const reach = Math.max(rect.width, rect.height) / 2 + radius;
      if (dist < reach) {
        const pull = Math.min(1, 1 - dist / reach) * strength;
        const len = Math.max(1, dist);
        dx = (ox / len) * pull;
        dy = (oy / len) * pull;
        const cap = Math.hypot(dx, dy);
        if (cap > 8) {
          dx = (dx / cap) * 8;
          dy = (dy / cap) * 8;
        }
      } else {
        dx = 0;
        dy = 0;
      }
      if (!raf) raf = requestAnimationFrame(tick);
    };
    const tick = () => {
      cdx += (dx - cdx) * 0.18;
      cdy += (dy - cdy) * 0.18;
      el.style.transform = `translate3d(${cdx.toFixed(2)}px, ${cdy.toFixed(2)}px, 0)`;
      raf = Math.abs(cdx - dx) + Math.abs(cdy - dy) > 0.05 ? requestAnimationFrame(tick) : 0;
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [strength, radius]);
  return ref;
}

/** 进入视口一次即停的渐显。 */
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

/** 悬停意图：打开无延迟，移开 delay 毫秒后才收。 */
export function useHoverIntent(closeDelay = 500) {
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

/**
 * 滚动渐显：给页面里所有 `[data-reveal]` 元素挂一次性的进入动画。
 * 命中即 disconnect；`prefers-reduced-motion` 直接全显，不建观察器。
 */
export function useRevealOnScroll() {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const showReduced = prefersReducedMotion() || !("IntersectionObserver" in window);
    const seen = new WeakSet<HTMLElement>();

    const observer = showReduced
      ? null
      : new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              if (!entry.isIntersecting) continue;
              const node = entry.target as HTMLElement;
              node.style.setProperty(
                "--reveal-delay",
                `${Math.min(3, Number(node.dataset.revealStep ?? 0)) * 60}ms`
              );
              node.classList.add("is-in");
              observer?.unobserve(node);
            }
          },
          { threshold: 0.12, rootMargin: "0px 0px -12% 0px" }
        );

    // 页面首次渲染常常是加载态，内容晚到；每次都重新扫一遍未观察过的节点。
    const scan = () => {
      for (const node of Array.from(document.querySelectorAll<HTMLElement>("[data-reveal]"))) {
        if (seen.has(node)) continue;
        seen.add(node);
        if (showReduced) node.classList.add("is-in");
        else observer?.observe(node);
      }
    };
    scan();
    const timer = window.setInterval(scan, 400);
    const stop = window.setTimeout(() => window.clearInterval(timer), 6000);
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(stop);
      observer?.disconnect();
    };
  }, []);
}
