# 设计团队决议 · V22 落地与六种交互（D1–D10）

参与者：美术组（art-director）、UIUX（ux-lead）、动效（motion-director）、光标（cursor-designer）、材质（glass-smith）、版面（layout-architect）、前端（fe-lead）、产品（pm-lead）、建构用户（user-voice）。

本决议是对 `01-cursor.md`、`02-motion.md`、`03-material.md`、`04-layout.md` 的收敛与裁决，凡冲突处以下方裁决为准。

## D1 唯一几何真源

Ardot V22 五帧（`224:1`→`239:1` 落地 / `224:2`→`240:1` 工作台 / `224:3`→`241:1` 审计 / `224:4`→`242:1` 报告 / `224:5`→`243:1` 登录）。

- 内容宽 `1248px`、左右留白 `96px`（1200–1439 视口按 `calc(100vw - 192px)` 收窄，右栏同比例）。
- 垂直锚点照抄：落地 `hero y=176 / 表单 y=520 / 页脚 y=806`；工作台 `标题 y=96 / 席位轨与对话 y=232 / 简报 y=196`；审计 `题干 y=104 / 选项 y=306 / 书写面 y=700 / 底栏 y=812 / 右轨 y=206`；报告 `页眉 y=112 / 六维 y=268 / 页脚 y=806`。
- 已确认的四处偏离（之后的所有改动只承认这四条）：h1 用 7 字「先审清楚，再动手」；光斑降为 3 个且移出版心；按钮补禁用态但必须常态可见；报告页底图用均匀纹理而非宽幅带。

## D2 材质只有三档

| 面 | 参数 | 允许放文字 |
| --- | --- | --- |
| `.glass`（装饰玻璃） | `rgba(8,11,16,.15)` + `blur(3px) saturate(1.10) brightness(.96)` + 六层 inset | **否**（α ≤ .34，包围盒内零文本） |
| `.glass--text`（带字玻璃） | `linear-gradient(180deg, rgba(7,10,14,.74), .70 58%, .74)` + `blur(20px)` + `padding-top ≥32px` | 是（214 底 t1 9.66 / t3 6.80 / t4 4.66） |
| `.solid` | `rgba(7,10,14,.965)` | 是（t1 17.71） |

同屏 `backdrop-filter` ≤ 2 处、单处 ≤ 612×520；滚动容器内禁用；不支持 backdrop-filter 时统一 `.92` 实底。

## D3 型阶与节奏

7 档：`12 / 13 / 15 / 20 / 24 / 34 / 52`（另有 17 仅用于正文 1.78 行高场景）。行高 1.6（13/15）、1.5（17/20）、1.24（24）、1.14（34/52）。字距 ≤ .06em，中文不用 .12em 以上。每屏一个 52/34 的主标题，其余不得同级。

## D4 六种交互落位表（每项都必须有，且只在下列位置）

| 交互 | 落位 | 参数 | 反模式 |
| --- | --- | --- | --- |
| ① 悬停反馈（名字浮出、其余隐退） | 工作台八席轨、落地页审计卡三行、报告页六维六行、审计页六维右轨 | 位移 2px；同组退隐 `.45`；名字 `12/13px`、`--v-t3`；`--m-1` 退隐、`--m-2` 浮出 | 常显名字、整卡放大、用 hover 当唯一入口 |
| ② 下拉菜单（滑出、移开 0.5s 收起） | 顶栏「产品全景」 | 6px 滑入 `--m-3`；`useHoverIntent(500)`；Esc/外点关闭；`role=menu` + `aria-expanded` | 0 延迟消失、纯 hover 无键盘入口 |
| ③ 光标聚光灯 | 落地页审计卡、登录页表单卡、简报卡、审计题干卡 | 260px、opacity ≤ .14、lerp .16；只压卡外缘 | 压正文、压输入框、跟手指 |
| ④ 滚动渐显 | 落地页流程段与页脚、登录页左栏要点、报告页正文、审计页选项 | 12px + `--m-4`、阶梯 60ms 封顶 4 级、命中即 disconnect | 放进 MessageList（与贴底自动滚打架） |
| ⑤ 倾斜卡片 | 落地页审计卡、登录页表单卡、简报卡 | 上限 3°、`perspective(900px)`、lerp .12、离开 320ms 回正 | 超过 6°、给 44px 按钮、给整栏 |
| ⑥ 磁吸按钮 | 落地页主 CTA、空态「写下问题」、审计主提交 | 6px 目标 / 8px 上限 / 64px 半径、lerp .18 | 位移 >12px、过冲、与 hover 同时生效 |

光标：方案①「灯下校样」——保留系统光标，260px 暖光斑（screen 混合、`tau=90ms`）+ 18px 校样环（1.5px 琥珀 .42），热态（a/button/[role=button]/summary/label/[tabindex]）环 `scale(1.4444)`；输入控件内隐藏；`prefers-reduced-motion` 静止。

## D5 功能完整性红线（用户明确要求「不得僵死」）

1. 任何按钮点击后必须有可见结果：成功、失败文案、或跳转；不得只 `disabled` 而无原因。
2. `disabled` 只允许出现在「缺必填」且同屏有说明文字的情形；`.v-btn:disabled` 保持形态（opacity ≥ .55）。
3. 浮层（下拉、对话框、抽屉）必须支持 Esc 与点击外部关闭；`aria-expanded` / `aria-modal` 必填。
4. 破坏性动作（结束审计、删除会话、退出登录）必须有确认或明确后果说明。
5. 所有交互在 `prefers-reduced-motion: reduce` 与 `(hover: none)` 下有等价可用路径。
6. 键盘可达：Tab 顺序沿阅读顺序，`:focus-visible` 2px `--v-teal-lit`，不得移除。
7. 44×44 最小热区（触屏 48）。

## D6 联调清单（每项都要有一次真实请求验证）

| 路由 | 必须验证 |
| --- | --- |
| `/` | 提交问题 → `POST /api/v2/sessions` 成功并跳转会话 |
| `/login` | 密码/验证码登录 → 401 分支有文案 → 成功后 `/api/auth/me` 200 |
| `/session/[id]` | 载入会话、消息、runs；发送消息触发 run；分享开关；进入审计；闭环入口；画布浮层开合 |
| `/session/[id]/audit` | 载入当前题、提交回答、结束审计（门槛提示）、重试失败 run、失败原因展示 |
| `/session/[id]/report` | 载入报告、生成公开链接、复制链接、导出 Markdown/JSON |
| `/settings/{llm,team,access,accounts}` | 读配置、保存、成员分组、额度展示 |
| `/ops` | 概览计数与运行列表 |
| `/r/[token]` | 无登录可读，无效 token 有错误态 |
| `/product` | 纯展示，无死链 |

## D7 工程

不引新依赖；`npx tsc --noEmit` 0、`npm test` 358 全绿、`next build` 成功；交互原语只走 `frontend/lib/interaction`；样式只走 `theme.css` token 与 `.glass/.solid/.v-btn/.v-field`。

## D8 验收门禁

- A1 五屏 DOM 量测：左缘 96±2、内容宽 1248±2、页脚 y=806±2。
- A2 字阶：每屏 ≤7 档且出现对应主标题档（落地 52 / 工作台 34 / 审计 34 / 报告 34 / 登录 34）。
- A3 材质：每屏 `.glass` ≤2、带字面全是 `.glass--text` 或 `.solid`。
- A4 六交互：CDP 逐项读出 `--spot-on`、`matrix3d`、`matrix(...,≤8)`、`--ring-s`、`is-in`、菜单 500ms 关闭。
- A5 光标：输入框内 `--ring-o=0`。
- A6 功能：D6 清单逐项 200/可见结果，无「点了没反应」。
- A7 降级：`reduce` 下动画数 0、`.reveal` 全显、磁吸与倾斜关闭。
- A8 线上：CSS 哈希与本地一致，`/logo/mark.svg`、`/media/v24/*.jpg` 200。

## D9 验收记录（2026-12-11 实测）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 悬停反馈 | 通过 | 工作台八席悬停时名字 `opacity=1`、同组其余 `.45` |
| 下拉菜单 | 通过 | 悬停展开 → 200ms 仍开 → 1100ms 关闭（500ms 停顿生效） |
| 光标聚光灯 | 通过 | `.spot-card` 的 `--spot-on=1`、`--mx=298px` |
| 滚动渐显 | 通过 | 报告页 `[data-reveal]` 2/2 进视口并 `is-in` |
| 倾斜卡片 | 通过 | 落地卡 `rotateX 0.88deg / rotateY 1.17deg`；登录卡 `0.62 / 0.83`（≤3°） |
| 磁吸按钮 | 通过 | 主 CTA `translate(3.2px, 1.93px)`（≤8px） |
| 光标 | 通过 | 热态 `--ring-s=1.4444`、环 26px；指针在 textarea 上 `opacity=0`、在卡上 `1` |
| 功能·落地提交 | 通过 | 输入后点提交 → `POST /api/v2/sessions` → 跳 `/session/37876bf5bed6479fb9e65509a507ab3f` |
| 功能·画布开合 | 通过 | 点「画布」→ 浮层出现 |
| 功能·公开链接 | 通过 | `POST report-link` 201 → 公共 API 200 → `/r/{token}` 200 |
| 接口冒烟 | 通过 | `auth/me`、`sessions`、`session`、`messages`、`runs`、`product-state`、`canvas`、`llm-config`、`quota` 全 200 |
| 质量门 | 通过 | `tsc` 0 error、`npm test` 358/358、`next build` 成功 |
