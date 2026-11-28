/**
 * 闭环工作室（Loop Studio）视图层纯函数。
 *
 * 为什么单独抽一个模块：Loop 页面的判断（阶段时间线补位、当前轮选择、决策按钮可用性、
 * 快照归一化）都是「有输入就有确定输出」的纯逻辑，放在这里可以用 node --test 直接覆盖，
 * 避免为了测试去装 jsdom/RTL。页面只负责把这里的输出渲染成 Tailwind 组件。
 *
 * 三条硬规则：
 * 1. 绝不 `as` 强转后端数据：所有外部数据先过 `normalizeXxx`，字段缺失/类型不对就退回安全默认值；
 * 2. 绝不编造内容：缺失的产物显示「未生成」，而不是空字符串或假数据；
 * 3. 不 import React / 不依赖 DOM，保证纯函数（tsconfig.test.json 会单独编译本文件）。
 */




export function isRecordValue(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

export function asNullableString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

export function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function asBoolean(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

export function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

export function clampInt(value: number, min: number, max: number): number {
  const rounded = Math.round(value);
  if (!Number.isFinite(rounded)) return min;
  return Math.min(max, Math.max(min, rounded));
}

export function isKnownValue<T extends string>(values: readonly T[], value: unknown): value is T {
  return typeof value === "string" && (values as readonly string[]).includes(value);
}

// --------------------------------------------------------------------------- //
// 产物归一化
// --------------------------------------------------------------------------- //
