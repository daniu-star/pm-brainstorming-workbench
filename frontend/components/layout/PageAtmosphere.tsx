/**
 * 每页一套空气层：一张材质底板（+ 可选环境视频）+ 一处主光 + 一处副光 + 颗粒。
 * 只做背景，不参与布局与命中测试；prefers-reduced-motion 下视频不渲染、光不动。
 *
 * 底图优先级：media（视频，仅落地页）> plate（public/media/*.webp）> photo（public/img/*）。
 */
export type AtmosphereTone = "teal" | "amber" | "mixed" | "cool";

export interface PageAtmosphereProps {
  /** public/img 下的旧图，不带路径（兼容存量页面） */
  photo?: string;
  /** public/media 下的材质底板，不带路径 */
  plate?: string;
  /** 环境视频层，只有落地页用；reduced-motion 与省流时自动跳过 */
  media?: { src: string; poster?: string };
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
  plate,
  media,
  light = "left",
  tone = "mixed",
  veil = 0.62,
}: PageAtmosphereProps) {
  const [primary, secondary] = TONE_RGB[tone];
  const mainAt = light === "left" ? "14% -10%" : "88% -8%";
  const secondAt = light === "left" ? "92% 104%" : "8% 106%";
  const src = plate ? `/media/${plate}` : photo ? `/img/${photo}` : null;

  return (
    <div aria-hidden="true" className="atmo">
      {src ? (
        <div className="atmo-photo" style={{ backgroundImage: `url("${src}")` }} />
      ) : null}
      {media ? (
        <video
          className="atmo-media"
          autoPlay
          muted
          loop
          playsInline
          preload="none"
          poster={media.poster ? `/media/${media.poster}` : src ?? undefined}
          src={`/media/${media.src}`}
        />
      ) : null}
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