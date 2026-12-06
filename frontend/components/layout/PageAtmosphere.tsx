/**
 * 每页一套空气层：一张照片底板 + 一处主光 + 一处副光 + 缓慢漂移。
 * 只做背景，不参与布局与命中测试；prefers-reduced-motion 下自动静止。
 */
export type AtmosphereTone = "teal" | "amber" | "mixed" | "cool";

export interface PageAtmosphereProps {
  /** public/img 下的文件名，不带路径 */
  photo: string;
  /** 主光来自哪一侧 */
  light?: "left" | "right";
  tone?: AtmosphereTone;
  /** 压暗强度，0–1，越大越暗 */
  veil?: number;
}

const TONE_RGB: Record<AtmosphereTone, [string, string]> = {
  teal: ["99, 194, 222", "70, 130, 150"],
  amber: ["245, 169, 82", "170, 110, 60"],
  mixed: ["99, 194, 222", "245, 169, 82"],
  cool: ["126, 156, 200", "70, 110, 150"],
};

export function PageAtmosphere({
  photo,
  light = "left",
  tone = "mixed",
  veil = 0.62,
}: PageAtmosphereProps) {
  const [primary, secondary] = TONE_RGB[tone];
  const mainAt = light === "left" ? "14% -10%" : "88% -8%";
  const secondAt = light === "left" ? "92% 104%" : "8% 106%";

  return (
    <div aria-hidden="true" className="atmo">
      <div
        className="atmo-photo"
        style={{ backgroundImage: `url("/img/${photo}")` }}
      />
      <div
        className="atmo-light"
        style={{
          backgroundImage: `radial-gradient(1200px 760px at ${mainAt}, rgba(${primary}, 0.40), transparent 66%)`,
        }}
      />
      <div
        className="atmo-light atmo-light-2"
        style={{
          backgroundImage: `radial-gradient(980px 640px at ${secondAt}, rgba(${secondary}, 0.26), transparent 66%)`,
        }}
      />
      <div
        className="atmo-veil"
        style={{
          backgroundImage: `linear-gradient(180deg, rgba(8,12,17,${(veil * 0.30).toFixed(
            2
          )}) 0%, rgba(8,12,17,${(veil * 0.58).toFixed(
            2
          )}) 52%, rgba(6,9,13,${Math.min(1, veil * 1.18).toFixed(2)}) 100%)`,
        }}
      />
      <div className="atmo-grain" />
    </div>
  );
}
