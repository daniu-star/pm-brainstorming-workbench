/**
 * 闭环工作室（Loop Studio）视图层纯函数（聚合出口）。
 *
 * 第 52 批按 B 维「单文件 ≤800 行」把原 1466 行文件拆成四个纯函数模块：
 * - `./loopViewLabels`：枚举文案、色板 Tone 与各类 label/tone 映射；
 * - `./loopViewNormalize`：外部数据 → 安全默认值的 normalize（绝不 `as` 强转）；
 * - `./loopViewProgress`：阶段/回合进度、回合对比、评分卡行；
 * - `./loopViewDecisions`：决策可用性、产物标签页、启动表单校验与入口状态。
 *
 * 这里只做再导出，历史导入路径 `@/lib/loopView` 不变；本文件自身不含逻辑。
 */

export * from "./loopViewLabels";
export * from "./loopViewNormalize";
export * from "./loopViewProgress";
export * from "./loopViewDecisions";
