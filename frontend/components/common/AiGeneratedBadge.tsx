"use client";

/**
 * 「AI 生成」统一标识。
 *
 * 合规要求：凡是模型产出的、会影响用户判断的文本（角色发言、审计报告、
 * 闭环产物、画布节点），界面上都要能一眼看出「这是模型生成的、需要人工核对」，
 * 不能只靠用户记得「这系统本来就是 AI 的」。这里做成一个可复用小组件，
 * 避免各页面各写一套文案、样式漂移。
 */
export function AiGeneratedBadge({
  label = "AI 生成",
  title = "该内容由模型生成，请结合事实与数据核对后再使用",
  className = "",
}: {
  label?: string;
  title?: string;
  className?: string;
}) {
  return (
    <span
      title={title}
      aria-label={`${label}，需人工核对`}
      className={`inline-flex items-center rounded border border-[rgba(224,135,37,0.30)] bg-[rgba(224,135,37,0.10)] px-1.5 py-0.5 text-[15px] leading-none text-[rgba(237,179,107,0.90)] ${className}`.trim()}
    >
      {label}
    </span>
  );
}