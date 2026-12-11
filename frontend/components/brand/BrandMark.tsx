/**
 * 产品脑暴工作台 品牌标记（v11，唯一版本）
 *
 * 一块竖着的面，右上角被审掉一格 14×14；那格同尺寸，被拿到右上外侧，与缺口隔 5、再往下错 4。
 * 推回去正好补满，缺的那一格必须写进报告里。
 * 全直角、零描边、单色；24px 与 16px 下顶边贴像素网格，缺口与那格都还是方块。
 *
 * 颜色三档：深底琥珀 #E08725，浅底墨 #1A1206，单色打印纸白 #F7F6F3。
 * 与 frontend/public/logo/*.svg、frontend/app/icon.svg 必须一致；
 * 缩放只改 size，不改 path 与 rect 的比例。
 */
const INK = {
  amber: "#E08725",
  ink: "#1A1206",
  paper: "#F7F6F3",
} as const;

export type LogoInk = keyof typeof INK;

export function BrandMark({
  size = 20,
  ink = "amber",
  className,
  title,
}: {
  size?: number;
  ink?: LogoInk;
  className?: string;
  title?: string;
}) {
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      role={title ? "img" : "presentation"}
      aria-hidden={title ? undefined : true}
      aria-label={title}
      className={className}
      style={{ display: "block", flex: "none" }}
    >
      <path d="M6 8H24V22H38V52H6Z" fill={INK[ink]} />
      <rect x="43" y="12" width="14" height="14" fill={INK[ink]} />
    </svg>
  );
}
