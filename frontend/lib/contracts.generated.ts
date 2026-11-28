/**
 * M1 手写镜像 — 字段来源 `backend/domain/contracts.py`
 *
 * 说明：
 * - M1 不做自动 codegen（见 `docs/v4-m1-interfaces.md` §6），本文件是**手写**的
 *   前端类型镜像，任何后端契约变更都必须同步修改本文件。
 * - 枚举一律使用「字符串字面量联合 + 同名 const 数组」的形式：
 *   TS 里可用作类型，数组用于运行时遍历 / 校验。
 * - 后端 `StrictModel` 会拒绝额外字段（extra="forbid"），因此这里的字段集合
 *   必须与 backend 完全一致；可选字段用 `?` / `| null` 表达。
 * - 时间：后端返回 UTC ISO 字符串（如 `2026-11-18T03:00:00Z`）；
 *   租约 / 截止时间是 epoch 秒整数。
 * - ID：32 位小写 hex（`SESSION_ID_RE`）。
 * - 「单文件 ≤800 行」拆分：按域拆到 `contracts.enums.generated.ts`、
 *   `contracts.product.generated.ts`、`contracts.loop.generated.ts`、
 *   `contracts.commands.generated.ts`、`contracts.views.generated.ts`；本文件只做
 *   `export *` barrel，导出名与历史完全一致。契约一致性测试会拼接全部
 *   `contracts*.generated.ts` 后再解析。
 */

export * from "./contracts.enums.generated";
export * from "./contracts.product.generated";
export * from "./contracts.loop.generated";
export * from "./contracts.commands.generated";
export * from "./contracts.views.generated";
