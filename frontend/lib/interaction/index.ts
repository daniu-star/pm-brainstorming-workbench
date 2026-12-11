"use client";

/**
 * 交互原语统一出口。
 * 实现集中在 ./cursor.ts —— 那里有完整的光标与动效规格说明。
 * 这个文件只做 re-export，保证 `@/lib/interaction` 的旧引用继续可用。
 */
export {
  prefersReducedMotion,
  usePointerFine,
  useCursorAura,
  useCursorAura as useCursorIntent,
  useCursorLite,
  useSpotlight,
  useTilt,
  useMagnetic,
  useInViewOnce,
  useHoverIntent,
  useRevealOnScroll,
} from "./cursor";
