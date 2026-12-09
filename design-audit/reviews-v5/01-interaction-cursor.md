# 01 · 交互与光标规范（夜间编辑部 / 审计台）

## 结论
六件效果共用一套原生原语，落点集中在 `frontend/lib/interaction/index.ts` 的三支 hook、`frontend/app/theme.css:570–597` 与两个 motion 组件。硬缺口三处：`useSpotlight`（index.ts:39–82）导出后无调用点，对象级聚光尚未接线；`useHoverIntent(900)`（index.ts:219）短于诉求的 1000ms，且 `NavButtons.tsx:154–176` 用 open 三元挂载，移开即消失、无滑出；`CursorSpotlight.tsx:74–77` 只产生全屏光斑，不照对象。本次一并收口。总闸门 `<html data-motion="full|reduced|off">`，零新依赖。

## 一、阈值总表

| 效果 | 落位（文件:行 / 元素） | 触发阈值 | 时长与幅度 | 关闭条件 |
|---|---|---|---|---|
| 悬停命名 | page.tsx:196–213 八席位 `.peer-dim`；page.tsx:276–293 poster `figure`；DiscussionRoster.tsx:43–63 compact 头像 | 进入 120ms 意图延迟，命中对象矩形 | 名字上浮 4px，距边框 8px，12px 字号 | reduced：瞬显；off：常显；hover:none：改 `:focus-within` 常显；输入框内 0ms |
| 下拉滑出 | NavButtons.tsx:137–177（wrapper + `.overlay` 155–176） | 悬停 80ms 打开；离开 1000ms 关闭；桥接带 8px | 位移 10px，淡入 180ms；收回 180ms | off：硬切换；reduced：只淡入；Esc 0ms；点击外部 0ms |
| 光标聚光 | CursorSpotlight.tsx:74–77 + theme.css:522–556；对象侧 useSpotlight | 全局光斑 240px；对象光 260px，边缘缓冲 24px | lerp 0.16（光）/ 0.42（环）；200ms 亮 | hover:none、reduced、off；输入框内隐藏光层 |
| 滚动渐显 | Reveal.tsx:21–28；page.tsx:269、299 | IO threshold 0.15，rootMargin `0 0 -10% 0` | 320ms，位移 14px（<640px 用 8px），stagger 60ms 封顶 300ms | off：不创建 IO，直接可见；reduced：位移 0、160ms |
| 倾斜卡片 | page.tsx:190 入口卡；page.tsx:276–293 poster | 最大 3.0°；中心 12% 死区 | lerp 0.10，回正 340ms | focus-within 输入框内复位停用；hover:none；off |
| 磁吸按钮 | page.tsx:154–161 `#start`；审计页主按钮各一处 | 外缘外 56px；峰值 6px | lerp 0.16，回弹 240ms | disabled 态不挂；提交主按钮不挂；reduced；hover:none |

## 二、逐条：意义 / 实现 / 反模式

**1 悬停命名。** 意义：八席位与海报墙是页面里的建筑，名字是门牌；产品承诺「结论可回溯到原话」，命名就是回溯第一跳。其余对象同步退到 0.45（theme.css:583 已有 peer-dim 机制），视线只剩一个被指认的体块，对应编辑部一页只亮一行的校对习惯。实现：`pointerenter/pointerleave` 写 `data-name`，名字走 `::after` 伪元素，不新增 DOM。反模式：已常显标题的对象一律不加（AuditUiKit.tsx:86–124 的 Section 标题），正文与表格单元格不加，一级导航不加；命中环用 `outline: 1px`，不新增 box-shadow。

**2 下拉滑出。** 意义：一级入口收敛成 5 个（决议 D7），「更多」是审计台的抽屉；按钮到菜单的斜线路径必经 6px 空隙，1000ms 是「手还没离开抽屉」的余量。实现：容器挂 `data-open` 驱动 opacity/translateY/visibility，退出先播 180ms 收回、1000ms 后卸载；桥接带用 wrapper 的 8px 透明 padding 扩命中区，替换 `top-[calc(100%+6px)]`（NavButtons.tsx:157）的硬空隙。反模式：表单选择器不用（那是 select），触屏不做悬停，破坏性确认菜单不做延迟；投影只走 `.overlay`（theme.css:236–241）。

**3 光标聚光。** 意义：夜间编辑部只有一盏灯，审计台的灯只照当前判定项；六维一次读六块，光斑把「正在核对的那块」从环境里拎出来。实现：对象挂 `useSpotlight(0.14)` 写 `--mx/--my/--spot-on`，`::before` 用 `radial-gradient(260px at var(--mx) var(--my), rgba(245,169,82,.10), transparent 62%)`；对象内命中时全局光斑降到 0.04，避免双光打架。反模式：不做在 textarea 与作答区（读数被光扫过会误判对比度），不做在长文正文（拖影盖字），不做在视频背景层之上。

**4 滚动渐显。** 意义：页面读起来像稿件逐页放上桌面；300px 高的海报墙进入视口时有一次呼吸，减轻长页一次砸下的突兀。实现：复用 `useInViewOnce`（index.ts:187–212）；theme.css:558–568 现为 300ms/12px，建议 320ms/14px；Reveal.tsx:13 已有 delay，三张海报依次 0/60/120。反模式：hero 首屏不做（伤 LCP），审计判定行不做（连续比对被闪入打断），位移不超 16px，threshold 不抬到 0.5。

**5 倾斜卡片。** 意义：卡片是纸，被指尖轻推 3° 是「拿起一角」的最小可读动作；3° 是上限，四条边一旦锯断笔画就掉价。实现：复用 `useTilt`（index.ts:88–134），maxDeg 3.0、中心 12% 死区、回正 340ms。反模式：入口卡内含 textarea（page.tsx:219），focus-within 必须复位停用，否则打字时纸在晃；审计表格不做，移动端不做，三栏大字海报不做。

**6 磁吸按钮。** 意义：CTA「写下你要决定的事」需要被递到手里；6px 读作手递，8px 以上读作磁铁，廉价感从这条线开始。实现：复用 `useMagnetic`（index.ts:140–184），strength 6、radius 56；同组不超过 2 个。反模式：提交主按钮与 disabled 态不挂（吸不动显得坏），相邻 <12px 的按钮组不挂，表单标签与输入框不挂，触屏不挂。

## 三、光标方案

| 维度 | A 台灯罩 | B 校对笔尖 |
|---|---|---|
| 形态 | 240px 径向暖光 + 8px 内环（1px 描边、琥珀芯） | 12×12 十字笔尖 + 180px 极淡光，按下缩至 0.88 |
| 颜色 | `#f5a952` 0.14 / `#e08725` 0.55 | `#ffd29b` 描边；落在「已核对」对象时转 `#63c2de` |
| 跟随 | 光 lerp 0.16 拖尾，环 0.42 半跟手 | 1:1 零延迟，精准 |
| 与系统光标 | 保留系统光标，光层 `pointer-events:none` | `cursor:none` 全局替换，表单区恢复 `cursor:text` |
| 输入框内 | 光层 opacity→0（CursorSpotlight.tsx:22–27 已做，扩到 `[data-no-motion]`） | 笔尖隐藏，恢复 I-beam |

**推荐 A**，理由三条：系统光标的 I-beam、选区、拖拽手柄语义不能被夺；「一盏台灯」母题直接映射一束光，A 的形态即母题本身；B 的 1:1 笔尖在 15px 正文上压字，审计页读数密度高。A 需补三项：`--v-elev-3` 以上亮面把光斑降到 0.06；`pointerdown→pointerup` 期间收光到 0；命中「已核对」对象时环转青并加 4px。

## 四、总开关

| 档位 | 行为 |
|---|---|
| `full` | 六效果全量 |
| `reduced` | 关跟随类（聚光、倾斜、磁吸、光斑）；渐显 160ms 位移 0；下拉只淡入；命名瞬显 |
| `off` | 全静态，系统光标，Reveal 不创建 IO，`html[data-motion="off"] .cursor-atmos{display:none}` |

系统 `prefers-reduced-motion: reduce` 抬升到 reduced 档；`(hover:none)` 强制关闭跟随类、渐显保留。选择存 `localStorage.pm.motion`，首帧由 `layout.tsx:50` 之前的行内脚本注入，避免闪烁。开关落位 `NavButtons.tsx:154–176` overlay 底部一段三档 segmented，设置页外观区同源。theme.css:570–577 现有的媒体查询需补属性选择器版本。

## 五、验收
六条各一张 1280×800 与 390×844 截图；reduced/off 各一遍，确认无跟随残留、文案不隐；`data-motion` 切换不触发布局位移（CLS 为 0）。
