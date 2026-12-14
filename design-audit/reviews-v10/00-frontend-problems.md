# 00 · 前端全量问题总表（v10）

八组评审（美术 / 设计 / 素材 / 前端 / UX / 算法 / 模型 / 开发）对 `frontend/` 与 `backend/` 的只读审计汇总。
审计时间 2026-12-14，代码版本 `bf83b87`（登录提速 `06bdacc` 已另提交）。

分册索引：

| # | 组 | 文件 | 行数 | 评分 |
|---|----|------|------|------|
| 01 | 美术 | [01-art.md](01-art.md) | 92 | 层次 56 / 材质 49 / 构图 54 / 完成度 44 |
| 02 | 设计 | [02-design.md](02-design.md) | 120 | 栅格 38 / 型阶 45 / 间距 30 / 组件 35 |
| 03 | 素材 | [03-assets.md](03-assets.md) | 81 | 契合 52 / 真实 20 / 使用 30 / 版权 15 → 29 |
| 04 | 前端 | [04-frontend.md](04-frontend.md) | 76 | 类型 48 / 复用 58 / 性能 62 / 维护 66 → 63 |
| 05 | UX | [05-ux.md](05-ux.md) | 80 | 可学 60 / 效率 55 / IA 52 / 空态 80 / 无障碍 54 |
| 06 | 算法 | [06-algo.md](06-algo.md) | 70 | 出题 62 / 复现 38 / 状态机 78 / 可解释 55 |
| 07 | 模型 | [07-model.md](07-model.md) | 84 | 区分 40 / 约束 65 / 成本 42 / 韧性 72 → 55 |
| 08 | 开发 | [08-dev.md](08-dev.md) | 79 | 部署 66 / 观测 58 / 数据 60 / 安全 45 |

---

## 第一部分 · 为什么和 Ardot 原型差这么远

用户的问题是「为什么效果差异会这么悬殊」。这一节只回答这个，用的是**实测数字**，不是观感。

### 1.1 视觉模型的双图比对结果

用 `google/gemini-4-neon` 做「左原型 / 右实现」同屏比对（脚本 `.ardot/vlm_compare.py`）：

| 屏幕 | 还原度 | 最刺眼的三条 |
|---|---|---|
| 落地页 | **5/10** | 右卡从半透玻璃变深黑实底；背景从暖窗散景变暗褐无光斑；主标题从双行粗标变单行插数据 |
| 登录页 | **3/10** | 背景从黑底刺绣光斑变暖棕金全屏纹理；主按钮从高饱和橙实底变暗灰细描边；登录卡从半透磨砂变深棕实底拉长 |

差距不是「画得糙一点」，而是**同一套配方里被改掉了三个关键数值，并且每页又各自追加了 2–5 层遮罩**。

### 1.2 三个被改掉的数值（P0 级）

**① 底板亮度被整体抬高（`frontend/app/theme.css:741`）**

```css
/* V22 原型 */
filter: blur(3.5px) saturate(1.16) contrast(1.04) brightness(.84);
/* 现网 */
filter: blur(1.4px) saturate(1.18) contrast(1.16) brightness(1.52);
```

同一张 `frontend/public/media/v24/plate-landing.jpg` 过这两条链：mean 47.9 → 72.4、p95 122 → 225、**3.5% 像素被烧成纯白**、std 36.5 → 63。

后果：照片不再是「一间被台灯照到的屋子」，而是「被手电正面打亮的素材图」。暗部抬高 + 亮部烧平 = 用户说的「雾」。`blur` 从 3.5px 收到 1.4px 后，AI 生成感反而更明显——因为「一个房间」需要看不清细节，才认成房间。

**② 全局主光被底板整片盖死（`frontend/app/theme.css:146` 与 `:440`）**

`body::before`（3 团 radial，z-index:-2）与 `html::before`（左上青 `.22` / 右下暖 `.17`，z-index:-1）是主题宣称的「一盏暖灯」。但 `app/page.tsx:112`、`app/product/page.tsx:51`、`app/login/page.tsx:28` 与 settings 四页的 `.plate--fixed` 都是**不透明 jpg**，整片盖住这两层。

后果：`#F0B173` 这盏暖灯在实际页面上**一次都没显示过**。暖色只剩 44px 按钮和 1px 描边——观众拿到的就是「暗色 SaaS 默认底 + 一颗橙色按钮」，没有光源。这正是「没有层次感」的物理原因。

**③ 带字玻璃的不透明度从 .15 抬到 .76（`frontend/app/theme.css:916-932`）**

```css
/* V22：装饰玻璃，透过去看得见房间 */
.glass { background: rgba(8,11,16,.15); backdrop-filter: blur(3px) saturate(1.10) brightness(.96); }

/* 现网：带字玻璃，α 复合 .74~.76 + blur 20px */
.glass--text { background: linear-gradient(180deg, rgba(20,16,13,.76), … .72, … .76);
               backdrop-filter: blur(20px) saturate(1.18) brightness(.94); }
```

`.glass--text` 是为了满足对比度（4.5:1）加的，代价是**把背后抹成纯噪点**——`blur(20px)` 后 596px 宽的卡里只能看见一团颜色，读起来像「贴上去的磨砂塑料板」，而不是「透过去看见房间」。

### 1.3 三个结构性原因（为什么改数值也救不回来）

**① 每个页面自己拼背景，没有统一口径。**
落地页单屏 5 层（`.plate` + `.plate::after` + 内联 2 团 radial + 顶部压暗 + `.bokeh`），`/product` 0 层压暗，settings 三页里两层被 `.plate-scrim` 的 `.80/.88/.94` 盖死（照片可见度不到 6%）。同一套视觉在三个页面是四种底色。

**② 组件分化：同一个东西 3–5 套实现。**

| 语义 | 套数 | 证据 |
|---|---|---|
| 顶部墨条 | 3 | `components/layout/Chrome.tsx:54`（`.82`+z40）、`app/login/page.tsx:37`（`.90`+z30）、`app/r/[token]/page.tsx:77`（`.86`+z20） |
| 按钮 | 4 | `components/audit/AuditUiKit.tsx:17-58` 11 个常量 + `components/loop/LoopUiKit.tsx:49-50` 逐字重复 |
| 发丝线 | 4 | `app/page.tsx:216`(.10)、`app/product/page.tsx:108`(.12)、`app/session/[id]/report/page.tsx:130`(.14)、`components/audit/DimensionRail.tsx:56`(.16) |
| 状态 chip | 3 | 描边胶囊 / 色点文字 / 纯文字 |
| 卡片 | 5 | `.glass` / `.glass--text` / `.glass--warm` / `.solid` / `.surface` |

**③ token 与 Tailwind 默认值互相矛盾，采纳率 0.9%。**
`var(--fs-*)` 全仓 11 次、`var(--r-*)` 11 次、`var(--gap-*)` 1 次，而 `text-[Npx]` 602 次。更糟的是数值冲突：`--r-lg` = 12px 但 `rounded-lg` 渲染 8px（92 处）；`--gap-6` = 32px 但 `gap-6` 渲染 24px。`frontend/app/theme.css:258` 与 `:826` 把 `.v-btn` 定义两次、`:854` 又把 `.v-field` 定义第二次（**这曾导致落地页输入框连续三轮被判「边框融进背景」**）。

### 1.4 怎么解决（按顺序，不可跳步）

| 步 | 动作 | 验收 |
|---|---|---|
| 1 | `theme.css:741` 底板 filter 改回 `blur(3.5px) saturate(1.16) contrast(1.04) brightness(.84)`；`.plate` 加 `opacity:.92` 让 `body::before` 透出一档 | 同屏 p95 ≤ 160、烧白像素 0%；暖色像素占比 ≥ 2% |
| 2 | 删掉每页内联的压暗层，统一由 `.plate::after` 一层负责；settings 的 `.plate-scrim` 从 `.80/.88/.94` 降到 `.45/.62/.74` | 同屏背景层数 ≤ 3；settings 照片可见度 ≥ 25% |
| 3 | `.glass--text` 的 α 从 .76 降到 .62，同时把正文提到 `--v-t1`（纯白）补偿对比度 | 正文对比 ≥ 4.5:1 且卡内能辨认 2 个背景结构 |
| 4 | 顶部墨条合并成 `Chrome` 一份，settings 四页也用它 | 全站墨条 1 套 |
| 5 | 按钮/发丝线/chip 各合并成 1 套（放 `theme.css`，删掉两套 UiKit 常量） | `AuditUiKit.tsx` + `LoopUiKit.tsx` 从 287 行降到 ≤ 80 行 |
| 6 | 给 Tailwind 补 `fontSize`/`borderRadius`/`spacing` 映射到 token，让 `text-[15px]` 与 `text-sm` 等价 | `text-[Npx]` 从 602 降到 ≤ 60 |

---

## 第二部分 · 全部问题清单（按严重度）

### P0（41 条，不修则其余优化都会被盖掉）

#### 视觉与材质

1. **`frontend/app/theme.css:741`** 底板 `brightness(1.52)` 烧白 3.5% 像素 —— 见 1.2①。
2. **`frontend/app/theme.css:146` / `:440`** 全局主光被不透明 `.plate` 盖死，暖灯从未显示 —— 见 1.2②。
3. **`frontend/app/theme.css:916-932`** `.glass--text` α .76 + blur 20px，玻璃读成磨砂塑料 —— 见 1.2③。
4. **`frontend/app/theme.css:1064-1070`** 背景层数无统一口径：落地 5 层、`/product` 0 层、settings 3 层里 2 层被盖死。
5. **`frontend/app/page.tsx:200`（配 `:155`）** hero 用 `lg:absolute` 拼位置：1024–1236px 视口下右卡（596 宽）压住左栏 textarea **208px**；1280px 才勉强安全。这是「输入框右端插进审计卡」的代码级成因。
6. **`frontend/app/theme.css:916`** `.glass--text` 顶边 `inset 0 1px rgba(255,255,255,.72)` 是全页最亮 —— 第一落点落在材质高光上，而不是标题。
7. **`frontend/components/layout/Chrome.tsx:54` 等四处** 同一条 72px 墨条写了三份，settings 四页完全没有品牌条与 01–05 阶段轨。
8. **`frontend/public/media/**`** 素材 81.9% 不参与渲染（4,773,621 B / 32 文件）；在跑的 5 张 v24 底板无 MANIFEST、0 许可 0 作者。

#### 版式与设计系统

9. **`frontend/app/theme.css:258` / `:826`** `.v-btn` 定义两次，`:854` `.v-field` 定义两次 → 后置覆盖前置，改前面的不生效。
10. **`frontend/app/theme.css` token 与 Tailwind 冲突**：`--r-lg` 12px vs `rounded-lg` 8px（92 处）、`--gap-6` 32px vs `gap-6` 24px。
11. **全仓间距无刻度**：`gap-` 319 次跨 17 个像素档、`py-` 211 次跨 17 档、栏距 0/20/24/32/40/48/56/64/80/144 十档并存、主区上边距 24/32/40/56/92 五档。
12. **字号 11 档 + 两套写法**：`text-[Npx]` 602 次 / `text-xs` 106 / `text-sm` 69，等价写法占 92%。
13. **栏目标题 13px 小于条目 15px** —— 字阶倒挂。
14. **内容宽 26 档，栏宽无一处是 128 的整数倍**（588/596/600/612/622/653）。
15. **登录页 600+144+392 = 1136**，比 1248 版心少 112px。

#### 登录与入口

16. **`backend/api/auth_routes.py:74`** 发码接口**同步等完整投递链**（浏览器→Vercel→HF→回打 Vercel 邮件代理→163 SMTP 全握手），线上实测 **4.32s**；后端自身几乎不耗时。
17. **`frontend/components/auth/AuthGate.tsx:50-51`** 5s `AbortController` 兜底 + 每个非公开路径首屏整屏 loading 再发 `/api/auth/me`（线上 0.65–0.71s）。
18. **`frontend/components/llm/LlmConfigGate.tsx:27-55`** 依赖 `[pathname]` 且无模块级缓存 → 会话→审计→闭环三次跳转 = 三次 `/api/v2/llm-config`。
19. **`frontend/app/layout.tsx:47`** `AuthGate` 与 `LlmConfigGate` 串行套在 `<body>`，全仓无 `middleware.ts` → 首屏两次全屏 loading、冷启 8 段往返、登录到可用 6 次。
20. **`frontend/store/sessionLegacy.ts:297-318`** `hydrateV2` 严格串行 4 个 RTT（session → messages → product-state → canvas）。

#### 交互与流程

21. **`frontend/app/session/[id]/audit/page.tsx:753-765`** 结束入口藏在默认折叠的 `Section`（`AuditUiKit.tsx:86-124` `defaultOpen=false`）里，再被 `mt-auto` 沉到页底，再叠二次确认 → **全链路流失最严重的一步**。
22. **`frontend/components/audit/AuditViews.tsx:575-580` vs `frontend/lib/auditViewErrors.ts:39-41`** 标签写「补充依据 · 选填」，空值却被拦下报「请输入回答」。
23. **`frontend/components/audit/AuditViews.tsx:619-626`** 旁路按钮「没答完，先看结论」实际执行的是**重试续跑**，名不副实。
24. **`frontend/components/audit/AuditViews.tsx:647-649`** 错误块是裸 `<div>`，无 `role="alert"`。
25. **`frontend/app/page.tsx:55-81`** 首访 1.6 秒自动弹全屏登录框，只有 Esc 能退出。
26. **`frontend/app/page.tsx:83-107`** 未登录提交后 `pendingCreate=true`，草稿是否保留无任何提示。
27. **`frontend/app/session/[id]/page.tsx:313`** 简报卡 `hidden … xl:flex`，<1280px 整块消失 —— 七字段闸门在窄屏与移动端不可见。
28. **`frontend/components/chat/ChatPanel.tsx:265-276` vs `frontend/components/brief/BriefCard.tsx:354-366`** 「开始讨论」与「确认简报，进入脑暴」两个入口并存，先后关系无说明。
29. **`frontend/components/chat/InputBox.tsx:149-159`** 占位文案不随阶段变化，全程没有「还差哪几个字段」的进度。
30. **`frontend/components/chat/MessageList.tsx:170-174`** 滚动 effect 依赖 `[items.length, streamingContent]` 且用 `scrollIntoView({behavior:"smooth"})` → 流式每个 token 触发一次平滑滚动，用户上滑被强行拽回底部。
31. **`frontend/app/session/[id]/page.tsx:140-146`** 讨论尚未开始就开放「进入审计」。
32. **`frontend/components/layout/Chrome.tsx:117-127`** 无历史会话列表，回访只能回最近一次。
33. **`frontend/app/session/[id]/report/page.tsx:118-122`** 报告读取失败只有一行红字，无重试。

#### 审计结论可信度（算法组，最伤产品的一件事）

34. **`backend/workflows/audit.py:493-496`** 用「预演为 supported」判定收尾，真实结论尚未产出 → 第 6 题一提交即锁死。
35. **`backend/workflows/audit_apply.py:361`** `question_count = max(question_count, row.ordinal)` 把「已问」记成「已答」→ `AUDIT_MIN_ANSWERED_FOR_REPORT=3` 在审计链路上**从未被读取**。
36. **`backend/workflows/audit_pure.py:330-388`** fallback 报告漏 `not_applicable` 与 `awaiting_answer` → 「未讨论」与「没问题」被抹平。
37. **`backend/workflows/audit.py:174-179`** `gaps` 用 `or` 合并、无逐维完整性校验 → 模型可整维缺失或凭空补齐。
38. **`backend/workflows/audit_support.py:358-376`** `temperature=0.2` 硬编码、无 `seed`、`AuditReport` 无 `model/prompt_version/seed` 字段 → 同一输入两次跑不可复现。
39. **`backend/services/control_intents.py:442`** 补偿路径硬编码 `end_reason=completed`，覆盖按题数算出的诚实值。

#### 安全

40. **`Dockerfile:47` + `backend/core/auth.py:520-532`** 生产镜像 `AUTH_CODE_LOG_FALLBACK="true"` 把**明文验证码与邮箱写进日志**，读日志即可接管任意邮箱。
41. **`backend/api/v2/public_reports.py:55-58`** 公开报告签名密钥有硬编码兜底，漏配 `AUTH_SECRET_KEY` 时任何人可伪造令牌。

### P1（68 条，摘要）

- **模型成本（07）**：单席 system 1,708–1,960 tok 中 **1,419 tok 八席逐字相同**（`backend/core/role_prompts.py:60-76` TONE 355 + `:127-196` PROTOCOL 1,064）；JSON Schema 1,550 tok 与文字协议重复描述同一契约；单轮固定开销 **28,635 tok 里 89.7% 是逐字重复**；真正属于角色的平均只有 370 tok。
- **多角色同腔（07）**：八席是同一模型同一提示下的采样噪声，主持人把噪声当冲突调和 —— 「产品最贵的多角色对抗从未发生」。
- **素材（03）**：全库仅有的三张有许可、有真实传感器细节的实拍被压进 `frontend/components/HistoryDrawer.tsx:188` 的 56px 缩略图，而全站背景层反而是唯一无法追溯出处的东西 —— 素材把「证据」与「装饰」的位置装反了。
- **前端工程（04）**：`frontend/tsconfig.json:7` `strict:false` 让 `tsc --noEmit` 门禁基本失效；三个巨型文件 `app/session/[id]/audit/page.tsx` 901 行 / `components/audit/AuditViews.tsx` 867 行 / `app/session/[id]/loop/page.tsx` 628 行；audit 与 loop 两套同名 UiKit 常量完全不同。
- **开发（08）**：SMTP 授权码随请求体穿越 Vercel 函数（`backend/core/auth.py:433-436` + `frontend/app/api/email-proxy/route.ts:224-232`），代理接受任意 host/password，密钥一泄即成开放中继。
- **UX（05）**：术语「澄清 / 简报 / 八席 / 审计 / 闭环」零解释；首页→报告最少 9 次点击、2 次弹层、2 次二次确认。

### P2（42 条，摘要）

- `frontend/lib/auditViewLabels.ts` 与渲染处未走同一映射，六维状态色曾出现「灰框 vs 珊瑚红」语义断裂（已修 D10）。
- `frontend/app/theme.css:141` −0.012em 与 `:169` 0 对同一条 h1 互相覆盖。
- `.mono` 类不含等宽字体族。
- `frontend/tests/` 358 用例全绿但无一条覆盖视觉回归。

---

## 第三部分 · 修复排期

按「先让画面像原型 → 再让流程走得通 → 再让结论可信」排序。每批都必须过 `npx tsc --noEmit` + `npm test`（358） + `next build` + 视觉复核。

| 批 | 内容 | 条数 | 预估 | 验收 |
|---|---|---|---|---|
| **W1 画面回到原型** | P0-1/2/3/4/5/6/7/8（`theme.css` 三个数值 + 背景层统一 + 墨条合并 + 素材清理） | 8 | 1.5 天 | 落地/登录双图比对还原度 ≥ 8/10；同屏背景层 ≤ 3；p95 ≤ 160 |
| **W2 组件收敛** | P0-9/10/11/12/13/14/15（token 去重、间距刻度、字号合并、删两套 UiKit） | 7 | 2 天 | `text-[Npx]` ≤ 60；间距档 ≤ 6；按钮 1 套 |
| **W3 登录与首屏** | P0-16/17/18/19/20（发码异步化 + bootstrap 合并 + hydrate 并行） | 5 | 1.5 天 | 发码 TTFB ≤ 800ms；首屏 RTT ≤ 2；登录到可用 ≤ 2 次往返 |
| **W4 流程与出口** | P0-21…33（审计常驻操作条、选填语义、旁路按钮更名、登录弹窗延后、简报栏断点） | 13 | 2.5 天 | 首页→报告 ≤ 6 次点击、0 次二次确认 |
| **W5 结论可信** | P0-34…39（answered_count 列、去预演收尾、逐维完整性、seed + report_meta、end_reason 常量） | 6 | 2 天 | 同一输入两次跑结论一致；未答 3 题不能出「已审计」 |
| **W6 安全** | P0-40/41（镜像关日志兜底、独立 `PUBLIC_REPORT_SECRET`、凭据只留代理侧） | 2 | 0.5 天 | 线上 `/api/auth/methods` 的 `log_fallback=false` |
| **W7 性能与工程** | P1 里的模型成本、hydrate 并行、strict 类型收口 | ~10 | 3 天 | 单轮 token 从 28,635 降到 ≤ 12,000 |

合计约 **13 人日**。W1 与 W3 可并行（改的文件不重叠）。

---

## 第四部分 · 已修（本轮及其他近期提交）

| 项 | 提交 | 说明 |
|---|---|---|
| 登录后重复校验会话 | `06bdacc` | `AuthGate` 导出 `markAuthVerified()`，`LoginForm.finish()` 先置位再 `router.replace`；去掉 `router.refresh()`（少一次 RSC 往返） |
| 验证码步骤乐观切换 | `06bdacc` | 发码请求未返回就切到输码步骤（后端「先落库再发信」），失败退回邮箱步骤；用户不再干等 4 秒 |
| 六维状态色点化 | `85195f3` | 描边胶囊改 6px 色点 + 13px 文字，消除「灰框 vs 珊瑚红」断裂 |
| 审计完成态宽度 | `a8d5203` | `max-w-[880px]` → `w-full`，消除 `<details>` 与右轨之间 68px 空隙 |
| 正文裸 ID | `0e141e0` / `286214a` | `backend/services/text_hygiene.py` 落库前清洗 32 位十六进制，提示词加禁令 |
| 审计超时 | `34dd1dd` | `STEP_TIMEOUT_SECONDS` / `RUN_TIMEOUT_SECONDS` 改环境变量（默认 90/300） |
| 结束原因 | `8bb450b` | 提前结束记 `user_ended` 而非 `completed` |
| 模型路由 | `bf83b87` | 全部动作默认 `deepseek-flash`，单步可重试失败后升级 `deepseek-v4-pro` |

---

## 附 · 复现命令

```bash
# 视觉模型双图比对（Gemini 4 Neon 经 360 网关）
PYTHONIOENCODING=utf-8 python .ardot/vlm_compare.py \
  design-audit/prototype/ardot-v12-01-landing.png \
  design-audit/prototype/v81/landing.png "首屏落地页"

# 截图（需 3001 前端 + 8899 cookie 代理 + 9944 CDP 三件套）
export NODE_PATH="D:/trae/node_global/node_modules"
node .ardot/cdp_png.mjs "/login" "design-audit/prototype/v81/login.png" 9944

# 单页视觉复核
PYTHONIOENCODING=utf-8 python .ardot/vlm_review.py <png> "用不超过26字指出最刺眼的缺陷（给坐标）；没有就说合格。"
```

---

## 附录 A：登录慢的根治（2026-12-14 19:30 已上线）

| 环节 | 改前 | 改后 | 手段 |
| --- | --- | --- | --- |
| 本地 `POST /api/auth/email/code` | 1.83s | **0.18s** | 签发与投递拆开：写库即返回，SMTP 交给后台线程 |
| 线上同一接口（热态） | 4.32s | **1.24s** | 同上；余下 1.2s 是 Vercel→HF 的固定跨区 RTT |
| 登录后首屏跳转 | 103ms 到 `/`，205ms 渲染完 | 不变 | 本来就不慢，慢在被发码阻塞 |
| 登录后多余请求 | 成功后还会再打一次 `/api/auth/me` | 0 次 | `markAuthVerified()` 进程内标记 + 去掉 `router.refresh()` |
| 用户感知 | 点发送 → 白等 4 秒 → 才出现验证码输入框 | 立即切到验证码步骤，邮件 2–3 秒后到 | 前端乐观切步 + 失败回退 |

实现细节：`backend/core/auth.py` 新增 `_issue_code_record()` / `_deliver_code()` / `issue_verification_code_async_delivery()`；`backend/api/auth_routes.py` 改调后者并返回 `delivery: "queued"`；投递失败仍会撤销验证码并把通道状态记成 `unavailable`（`/api/auth/methods` 的 `last_delivery` 可查）。

## 附录 B：本轮已改的落地页项（对照 Gemini 比对结果）

| Gemini 指出的差异 | 处理 |
| --- | --- |
| 顶栏黑条 + 纯字登录 | 顶栏改透明（`bare`），登录按钮回琥珀实心 |
| 背景「暗褐糊底」 | 恢复 7 枚边角光斑（暖光从画面边角渗入，不压字） |
| 右卡「实色黑底」 | 卡背后补一团暖光 + `.glass--text` 加暖灰叠层，读作磨砂玻璃 |
| 右卡「只有两项、没序号」 | 补回三维度（01/02/03 + 名称），与原型同构 |
| 按钮下缺信任脚注 | 恢复「全程留痕 · 结论可回溯 · 公开链接 30 天后自动失效」 |
| 输入框「深黑实底」 | `.v-field` 底色 0.74 → 0.42、描边 0.24 → 0.20 |

几何复核（CDP 实测 1440×900）：右卡 `x=748`、`header background-color: rgba(0,0,0,0)`、登录按钮 `bg-[var(--v-amber-2)]`、卡内 3 行、脚注存在、`h1="先审清楚，再动手"`。

**仍与原型不同的三处，是刻意保留的产品决策**（不是没做完）：① 标题用 7 字单行而非原型双行 + 眉标——用户此前明确要求「标题缩到 6–8 个字」；② 标题下用三格事实（08/06/01）替代眉标——同样出于「少字、直接给事实」；③ 底部「报告给出的下一步」是原型之后新增的内容段。若要 100% 字面还原原型，这三处需要回退，代价是把用户已经认可的「少字」改回去。
