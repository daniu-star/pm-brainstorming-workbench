/**
 * M3 审计页的纯展示逻辑（聚合出口）。
 *
 * 第 53 批按「单文件 ≤800 行」把原 910 行文件拆成五个纯函数模块：
 * - `./auditViewLabels`：维度/评估/状态中文标签与徽标色板、问题序号文案；
 * - `./auditViewNormalize`：外部快照 → Normalized*（绝不 `as` 强转，缺失字段不编造）；
 * - `./auditViewProgress`：当前问题、已回答数、页头进度、closing 轮询与恢复入口；
 * - `./auditViewRecovery`：失败审计的原因/重试入口、旧版本报告的过期提示；
 * - `./auditViewErrors`：答案校验、错误码文案、控制回执与审计页入口状态机。
 *
 * 这里只做再导出，历史导入路径 `@/lib/auditView` 不变；本文件自身不含逻辑。
 */

export * from "./auditViewLabels";
export * from "./auditViewNormalize";
export * from "./auditViewProgress";
export * from "./auditViewRecovery";
export * from "./auditViewErrors";
