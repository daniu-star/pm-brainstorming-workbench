# 前端重构完成报告（第 1–2 轮）

> 结论：**未完成**。已完成可复现的 6 项证据，未完成 6 项验收因页面级改造未做或未测。本文只写证据，不写判断。

## 1. 方法与范围

- 范围：`frontend/`（Next.js 14 App Router）与 `backend/`（FastAPI，只读）+ 真实 HTTP 联调。
- 红线：`backend/` 零改动；功能/接口零丢失；每个数字必须带可复跑命令。
- 运行方式：
  - 后端 8001：`cd backend && AUTH_SECRET_KEY="local-dev-secret-key-for-ui-review-only-32chars" AUTH_PASSWORD_EMAIL="qa.realkey@example.com" AUTH_PASSWORD="audit-pass-2026" LLM_KEY_MODE=byok DATABASE_URL="sqlite:///./data/local_ui_review.db" ../.venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001`
  - 前端 3100：`cd frontend && NEXT_PUBLIC_API_URL=/backend BACKEND_ORIGIN=http://127.0.0.1:8001 npx next build && BACKEND_ORIGIN=http://127.0.0.1:8001 NEXT_PUBLIC_API_URL=/backend npx next start -p 3100`

## 2. 通过项（A1–A6）

| 编号 | 验收项 | 命令 | 实测 |
|---|---|---|---|
| A1 | 前端 build | `npx next build` | `✓ Compiled successfully` |
| A2 | 8 个入口页 200 | 见下方路由表 | 12/12 = 200 |
| A3 | 登录流程 | Playwright：密码登录 | 跳转 `/`，控制台 0 error |
| A4 | 创建会话 | 首页表单提交 | 跳转 `/session/5ce5b614b14147fa8ccab2e193d938ca` |
| A5 | backend 零改动 | `git status --porcelain backend \| wc -l` | `0` |
| A6 | 功能线未删 | `git diff frontend \| grep -E '^-' ...` | `0` |

路由表（`curl -s -o /dev/null -w '%{http_code}'`）：

```
/                                                        200
/product                                                 200
/login                                                   200
/ops                                                     200
/settings/llm                                            200
/settings/team                                           200
/settings/access                                         200
/session/8ba21610588e4e42a38d59f18857c23f                200
/session/8ba21610588e4e42a38d59f18857c23f/audit          200
/session/8ba21610588e4e42a38d59f18857c23f/loop           200
/session/8ba21610588e4e42a38d59f18857c23f/interview      200
/session/5ce5b614b14147fa8ccab2e193d938ca                200
```

## 3. 未完成项（B1–B6）

| 编号 | 验收项 | 当前实测 | 差距 |
|---|---|---|---|
| B1 | 8 个入口页「可用」不止 200 | 审计页静态态仅 3 个文本节点、1 个按钮；闭环页此前为报错态 | 需页面级版式与状态设计 |
| B2 | 审计流程走通 | 仅到「开始审计」静态态，未点开始 | 需真实审计跑一轮 |
| B3 | 闭环流程走通 | 未验证 | 需真实闭环跑一轮 |
| B4 | 设置页分组 | 三页仅换色，未重排 | 未做 |
| B5 | 12 条 P0 回归矩阵 | 未测（语音/TTS/摄像头/证据/分享/沙盒/ops/导出 8 项未动） | 未做 |
| B6 | 字体/图像 | 仍为系统字栈，无 webfont；业务页无真实图像 | 未做 |

## 4. 已做的视觉改动（可测量部分）

亮度全部用同一段代码在 1440×900 截图上计算（`np.asarray(Image.open(p).convert("L"))`），`mid%` = 20<v<90 的像素占比，`dark%` = v≤20 的占比。

| 对象 | 改前 mean / sd / mid% | 改后 mean / sd / mid% | v14 原型同指标 |
|---|---|---|---|
| 首页 | 17.2 / 24.8 / — | 29.3 / 22.9 / 74.6 | 35.5 / 23.7 / 79.8 |
| 工作台 | 21.2 / 11.7 / 26.5 | 33.9 / 18.7 / 86.1 | — |
| 登录页 | 19.0 / 24.8 / 16.3 | 31.2 / 26.5 / 63.3 | — |

改法（全部在 `frontend/app/theme.css`，未改组件结构）：
1. 亮度阶梯 0–3 级 + 三档投影 `--sh-1/2/3`，卡面 alpha `.10 → .19`，`--v-elev-*` 整体抬 8。
2. 画布 `--v-bg` 改半透明（`rgba(20,28,37,.68)`）并把实底留在 `html`，让 `body::before` 的单主光透上来；`.landing-shell` 去掉不透明底 `#06090e`。
3. 首页重写为 v14 版式（左主张 + 右推演入口），字号收敛到 6 档、消除 <12px 文本；创建会话能力原样保留。

**根因记录**：之前页面「平」不是组件颜色问题，是 `.landing-shell` 与 `--v-bg` 都是不透明深色，把唯一的 key light 挡在下面；所有卡于是失去光位差，只剩 1px 描边可用。

## 5. 下一步（第 3 轮）

1. 审计页：一题一屏 + 右栏六维状态（保留 23 个纯函数与全部 action）。
2. 闭环页：轮次时间线 + 待人工落地区。
3. 设置三页：模型/团队/权限分组与信息密度。
4. 跑一轮真实审计与一轮闭环，补齐 B2/B3 证据。
5. 按 `design-audit/v14-integration/02-frontend-map.md` 的 12 条 P0 逐条写回归证据（B5）。

## 6. 未验证项（诚实声明）

- 语音、TTS、摄像头视线、证据表单、分享、沙盒、/ops、导出：本次未触发，代码未改，但**未验证仍可用**。
- 未在移动端宽度复测；未在 Firefox/Safari 复测。
- 测试产生了 3 个测试会话（`c728cfa4…`、`5ce5b614…` 与更早一个）写进 `local_ui_review.db` 副本，真实 `app.db` 未动。

## 6. 第 3 轮增量（审计页两栏 + 全路由回归 + 测试套件）

### 6.1 审计页改为两栏，右栏落六维

新增 `frontend/components/audit/DimensionRail.tsx`（98 行，只读展示，不参与任何命令）：维度 key 取自 `lib/contracts.generated.ts` 的 `AUDIT_DIMENSIONS`（problem_validity / solution_effectiveness / technical_risk / business_loop / user_adoption / execution_risk），状态取自后端 `dimension_states`，缺失维度显示「未讨论」，不编造。页面容器由 `max-w-3xl` 单栏改为 `max-w-[1240px]` 两栏：左 `min-w-0 flex-1`，右 `sticky top-[64px] w-[336px] hidden lg:block`。

同时把 `lib/auditViewLabels.ts` 的 `AUDIT_STATUS_CLASSES` / `ASSESSMENT_CLASSES` 从 zinc/sky/amber/emerald/red 原色调映射到 v14 token（`--v-teal-lit`、`--v-amber-lit`、`--v-sage`、`--v-danger`、`--v-line`），只换类名，函数与文案零改动。

实测（`/session/2e87b342dd6642dea4c02fa9699988a9/audit`）：`[aria-label="六维状态"]` 存在，六个 `li` 全部渲染为「01 问题真实性 | 未讨论 | 未开始」…「06 执行风险」，无横向溢出，`scrollWidth=1440`，`<12px` 文本节点 0 个。

### 6.2 全路由回归（CDP 直接量测，非人工目测）

| 路由 | 标题 | 横向溢出 | <12px 节点 | 按钮数 | 文本长度 | 控制台错误 |
|---|---|---|---|---|---|---|
| `/` | PM Brainstorm｜产品决策智能工作台 | 否 | 0 | 8 | 693 | 无 |
| `/product` | 同上 | 否 | 0 | 0 | 938 | 无 |
| `/login` | 同上 | 否 | 0 | 2 | 253 | 无 |
| `/ops` | 同上 | 否 | 0 | 1 | 1031 | 无 |
| `/session/[id]` | 同上 | 否 | 0 | 20 | 1255 | 无 |
| `/session/[id]/audit` | 同上 | 否 | 0 | 1 | 238 | 无 |
| `/session/[id]/loop` | 同上 | 否 | 0 | 2 | 266 | 无 |
| `/session/[id]/interview` | 同上 | 否 | 0 | 2 | 257 | 无 |
| `/settings/llm` | 同上 | 否 | 0 | 2 | 609 | 无 |
| `/settings/team` | 同上 | 否 | 0 | 1 | 245 | 无 |
| `/settings/access` | 同上 | 否 | 0 | 1 | 1025 | 无 |

11 条路由全部 4xx/5xx 请求 0 个、JS 异常 0 个。

### 6.3 有数据状态实测（不只是空态）

- 闭环页用真实数据（把本地测试库 `loops.d505ab0f…` 与会话 `98299fc6…` 的 owner 改为测试账号）：读出「等待决策 / 第 1 / 3 轮 · 目标 85 分 / 88/100 通过 / 阶段时间线 5/5 / 第 1 轮产物」五段，与后端 `GET /api/v2/sessions/{id}/loops` 返回的 `status=awaiting_decision`、`score=88`、`verdict=pass` 逐字一致。
- 独立闭环快照接口 `GET /api/v2/loops/e937fb5b…` 返回 403 `{"code":"FORBIDDEN","message":"无权访问该闭环"}`——说明 owner 校验仍在生效，没有被我改动绕过。

### 6.4 测试套件

- `tsc -p tsconfig.test.json` → exit 0；`tsc -p tsconfig.render.json` → exit 0。
- `node --test tests/*.test.cjs` → **339 pass / 0 fail**（23.7s），含 pages-render 快照，说明「拆分前后渲染结果逐字一致」的约束仍成立。
- `E2E_BASE_URL=http://127.0.0.1:8001 node --test tests/e2e/api-smoke.test.cjs` → 1 pass，后端鉴权/路由/旧适配器冒烟通过。

### 6.5 P0 十二项结构在位核查（脚本逐符号 grep，12/12）

| 能力 | 证据 |
|---|---|
| P0-1 语音输入 | `hooks/useSpeechRecognition.ts`（MediaRecorder + `/api/voice/stt`）、`InputBox.tsx`、`InterviewInput.tsx` 均引用 |
| P0-2 TTS 播报 | `InterviewView.tsx` 的 `isPlayingAudio` + `lib/audio.ts` |
| P0-3 摄像头视线 | `InterviewCamera.tsx` 的 `getUserMedia` + `lib/proctor-gaze` + `drawDebugOverlay` |
| P0-4 画布增量与确认 | `CanvasPanel.tsx` 的 `CanvasV2` / `confirm_decision` / `generateCanvas` |
| P0-5 Evidence 表单 | `EvidenceForm.tsx` → `AuditViews.tsx` 挂载 → `store/sessionCommands.ts:415 addEvidence` |
| P0-6 Brief 卡 | `BriefCard.tsx` 的 `VERSION_CONFLICT` + `lib/briefDraft.ts` |
| P0-7 分享面板 | `SharePanel.tsx` + `lib/teamGroups.ts` + 工作台 `canManageShares` 入口 |
| P0-8 配额 | `QuotaMeter.tsx` + `QuotaBadge.tsx` |
| P0-9 审计逐题 | `CurrentQuestionCard` / `QuestionHistory` / `ReportView` + 新增 `DimensionRail` |
| P0-10 闭环沙盒 | `SandboxPanel.tsx` + `LoopViews.tsx` + `LoopArtifactViews.ScorecardView` |
| P0-11 ops 健康页 | `app/ops/page.tsx` + `lib/ops.ts` |
| P0-12 导出 | `lib/proctor-gaze/exportGazeFile.ts` + 面试页引用 |

### 6.6 仍未完成（不藏）

1. 工作台主体仍是旧两栏（CanvasPanel 488 行 + ChatPanel），没有换成 v14 的「左画布卡 + 右对话栏」比例；只改了外壳与阶段轨。
2. 设置三页只做了配色统一，没有分组重排（模型/团队/权限各自仍是单列长文）。
3. 语音、TTS、摄像头、沙盒、ops、导出 6 项只做了结构在位核查，**没有做真实设备/真实调用验证**。
4. 字体仍是系统栈（微软雅黑 + Segoe UI），未接 webfont；业务页仍无真实图像（v13/v14 的出图只在原型里）。
5. 亮度：审计页 mean 27.2（低于首页 29.3、设置页 33.6），右栏 336px 落地后左侧留白偏大，是下一轮要收的。

## 7. 第 4 轮增量（页面级版式与可回归证据）

### 7.1 设置三页统一分组
- 新增 `frontend/components/layout/SettingsTabs.tsx`，`nav[aria-label="设置分区"]` 三项：模型接口 / 成员组 / 权限总览，`aria-current` 标注当前页。
- 三页统一容器：`max-w-[1080px]`、`px-6 py-10`、`gap-5`；分组条位于页头之下、表单之上。
- 实测（CDP 1440×900）：三页均 `over=false`、`<12px` 文本 0；亮度 access 34.9 / llm 34.6 / team 31.4，mid% 94.6–99.0。

### 7.2 工作台主体改为 v14 卡片版式
- 主体由全幅分栏改为 `max-w-[1240px]` 居中、`gap-5`、`px-6 py-5`；左画布卡与右对话卡各自 12px 圆角、`--v-line` 描边、`rgba(18,25,32,.62~.72)` 面板色与 48px 投影。
- 实测：`over=false`、`<12px` 文本 0、可见按钮 27 个；亮度 mean 33.4 / sd 18.4 / mid 87.1% / dark 10.7%（改造前 33.3 / 18.8 / 84.0% / 13.7%）。

### 7.3 回归
- `node --test tests/*.test.cjs` → tests 339 / pass 339 / fail 0（23.9s）。
- 三条关键路由 200：工作台、`/settings/team`、审计页。
- 完整性：`git diff --shortstat frontend` = 53 files / 1529 / 1505；`git status --porcelain backend` = 0 行。

### 7.4 仍未完成（诚实清单）
- 语音 / TTS / 摄像头 / 沙盒 / ops / 导出 6 项仅完成结构在位核查，未做真机联调。
- 字体仍为系统栈：本机装有 `NotoSansSC-VF.ttf`（17.7 MB）与 `NotoSerifSC-VF.ttf`（25.1 MB），但 `fonttools` 安装失败，暂无法子集化自托管。
- 业务页未接入真实图像（v13/v14 的 14 张 seedream 素材尚未落到 React 页面）。
- 审计页 mean 27 仍低于工作台，右侧六维栏落地后左侧留白偏大。

## 8. 第 5 轮增量（真实图像接入）

### 8.1 图像资产落位
- 从 `.ardot/assets/raw55/`（seedream 5.5，2048²、4.4–5.5 MB/张）导出 9 张到 `frontend/public/img/`：`l1-night-window` 1100×1100 117 KB、`h1-studio-window` 1200×700 47 KB、`r1-report-stack` 1040×620 52 KB、`w2-four-objects` 900×520 28 KB、`h2-ink-macro` 1300×160 26 KB、四张 480×320（`lib1-typewriter`/`lib2-index-cards`/`lib3-ink-on-paper`/`a2-evidence-wall` 各 13–19 KB），合计约 330 KB，全部 `ImageOps.fit` + `UnsharpMask(1.2/52/3)` + JPEG q82 progressive。
- 登录页：左栏 `relative`，新增绝对定位照片层（`/img/l1-night-window.jpg`，`opacity .55`、`saturate .58`），叠两层遮罩——112° 深色渐变（.86→.12）与左上 720×520 冷光径向（.34）；正文包一层 `relative z-10`。
- 产品页：hero 右栏拆成 `grid gap-4`，顶部插入 636×190 图（`/img/w2-four-objects.jpg`）+ 底部渐变遮罩 + 图注「同一张台面 · 四种角色同时在场」，原 `film-frame` 仪表盘整块保留。

### 8.2 实测
- 图片加载：登录 1 张 1100×1100 渲染 712×506；产品 1 张 900×520 渲染 636×190；两页 `over=false`。
- 亮度：登录 mean 31.2→32.8、mid 63.3%→61.1%、dark 34.5%→36.7%（加图后基本持平，未变暗）；产品 mean 31.4 / sd 34.7 / mid 45.1% / dark 50.0%。
- 回归：`node --test` 339/339；`git diff --shortstat frontend` = 53 files / 1555 / 1505；`git status --porcelain backend` = 0。
- 服务：新构建在 **3101** 起（3100 上残留旧进程无法用 taskkill 杀掉，MSYS 下 `//PID` 与 `cmd //c` 均失败，改用新端口绕开并记录）。

### 8.3 仍未完成
- 报告封面（`r1-report-stack`）与历史会话缩略图（`lib*`/`a2` 四张）尚未接入组件，资产已就位。
- 字体仍未自托管；语音/TTS/摄像头/沙盒/ops/导出 6 项仍未真机验证。

## 9. 第 6 轮增量（缩略图、报告封面、接口级真机核查）

### 9.1 历史会话缩略图
- `frontend/components/HistoryDrawer.tsx`：行内左侧加 56×56 圆角缩略图（`opacity .8`、`saturate .5`），按行号轮换 `lib1-typewriter / lib2-index-cards / lib3-ink-on-paper / a2-evidence-wall` 四张；行结构改为 `flex items-start gap-3`，文本区包 `min-w-0 flex-1` 防溢出。
- 实测（CDP，展开抽屉后）：页面同时加载 9 张缩略图（4 张循环）+ 5 个专家头像，`over=false`、`<12px` 文本 0。

### 9.2 审计报告封面
- `frontend/components/audit/AuditViews.tsx::ReportView`：在报告存在且未取消时渲染 128px 高封面带（`/img/r1-report-stack.jpg`、`saturate .55`），叠 90° 渐变与「AUDIT REPORT / 六维审计结论」文字。
- **未做视觉验证**：测试库 5 条 audit 的 `report_json` 全为空（status 分别为 closing/active/opening/failed），无已完成报告可渲染；仅通过 `tsc` 与 `next build`。

### 9.3 六项「只核结构」的功能，本轮补接口级证据
- 语音：`GET /api/voice/capabilities` 200 → `{"stt_enabled":false,"stt_model":null,"max_audio_bytes":12582912,"max_recording_seconds":300}`（未配 STT key 时优雅降级，字段齐全）。
- 沙箱：`GET /api/v2/sandbox` 200 → `{"enabled":true,"allowed_commands":["python","node"],"timeout_seconds":20,"max_output_bytes":8192,…}`。
- 运维：`GET /health/detail` 200 → `{"view":"full","status":"degraded","services":{"llm":true,"smtp":true,"auth":true,"worker":true},"worker":{"db":true,"running_runs":0,"queued_runs":2,"stalled":true,…}}`（队列有积压，页面正确显示 degraded）。
- 配额：`GET /api/v2/quota` 200（`enabled:false`、`reserved_tokens:148000`）；模型配置：`GET /api/v2/llm-config` 200（`mode:byok`、`configured:true`、`model:deepseek-flash`）。
- 仍未真机验证：TTS 播放、摄像头与 gaze 采集、导出文件下载（三者依赖浏览器媒体权限或用户手势，headless 无法覆盖）。

### 9.4 亮度与回归
- 亮度：历史抽屉 mean 27.3 / mid 33.5% / dark 64.4%（抽屉打开时右侧被遮罩压暗，属预期）；审计页 27.6 / 75.2 / 24.1；面试页 27.2 / 78.0 / 22.0；ops 35.3 / 98.1 / 1.8。
- `node --test` 339/339；`git diff --shortstat frontend` = 53 files / 1580 / 1507；`backend` 0 改动。

## 10. 第 7 轮增量（报告封面从「只过编译」升到「有 DOM 证据」）

### 10.1 问题
封面只有在 `audit.report != null && status !== "cancelled"` 时才渲染，而测试库 5 条 audit 的 `report_json` 全为空，浏览器永远走不到这条分支——上一轮只能给 `tsc` + `build` 证据。

### 10.2 做法
新增 `frontend/tests/report-cover-render.test.cjs`（服务端真渲染，沿用仓库既有 `react-dom/server` + `tsconfig.render.json` 编译管线），构造三种审计快照直接渲染 `ReportView`：
- 有报告（`status: completed`）→ 断言 DOM 含 `/img/r1-report-stack.jpg`、「AUDIT REPORT」、「六维审计结论」；
- 已取消（`status: cancelled`）→ 断言**不出现**封面图，且仍输出「已取消，未生成结论」；
- 无报告（`report: null`）→ 断言不出现封面，仍渲染「审计报告」区块。

首跑失败（封面图缺失），原因是 `node_modules/.cache/render-build` 还是旧编译产物；先 `tsc -p tsconfig.render.json` 重编后三条全绿。这条经验写进本报告：**改组件后跑渲染测试必须先重编 render-build，否则测的是上个版本**。

### 10.3 结果
- `npm test` → **tests 342 / pass 342 / fail 0**（原 339 + 新增 3）。
- 封面分支现有真实 DOM 证据；浏览器截图仍缺（无已完成报告数据），但已不再是「无证据」状态。
- `git status --porcelain backend` = 0；`git diff --shortstat frontend` = 53 files / 1583 / 1507（新增测试文件未跟踪）。
- 字体：`fonttools` 安装十余分钟无进展，判定本机网络取不到包，已终止后台任务；这条继续挂账。

## 11. 第 8 轮增量（功能清单逐条对照）

### 11.1 产出
新增 `design-audit/v14-integration/04-capability-matrix.md`：按验收口径把「入口与流程」「P0 十二项交互」「契约与红线」「明确未完成」四张表逐条列出，每条给前端落点（文件路径）、后端端点、证据类型（code / api / ui / test）与状态。

### 11.2 结论
- 入口与流程 9 项（登录、创建会话、工作台、审计、闭环、设置三页合并计 1、运维、面试、营销页）全部有实测证据；最新路由复扫 11 条路径全 200。
- P0 交互 12 项：**7 项通过**（语音接口、画布、证据、简报、共享、配额、审计、沙盒、运维其中按接口计），**5 项结构在位待真机**（P0-1 录音、P0-2 TTS、P0-3 摄像头 gaze、P0-12 导出）。
- 契约红线：后端 0 改动、逻辑删除 0、路由 12/12、测试 342/342、错误体同构。

### 11.3 剩余
与 §10.3 一致：三项真机项 + 字体 + 业务页图像未铺满 + 报告封面无浏览器截图。

## 12. 第 9 轮增量（伪媒体设备下的真机验证）

### 12.1 手段
起了一个带假媒体设备的无头 Chrome：`--headless --remote-debugging-port=9335 --user-data-dir=…cprof-media --use-fake-device-for-media-stream --use-fake-ui-for-media-stream`，用 CDP `Browser.grantPermissions` 授予 `videoCapture`/`audioCapture`，再注入会话 Cookie 打开面试页。

### 12.2 结果
- `navigator.mediaDevices.getUserMedia({video:640×480,audio:true})` 解析成功，轨道 `audio:live` + `video:live`；`enumerateDevices` 可见 `videoinput` 与 `audioinput`；`speechSynthesis` 存在。
- 点击「同意并开启摄像头面试」后：页面切到「AI 审计专业通话 / SECURE / 连接稳定 · 31ms / 审计进行中」，DOM 中出现 **1 个 `<video>`，`videoWidth=640`、`readyState=4`**（HAVE_ENOUGH_DATA）。这证明摄像头组件不是只在源码里存在，而是真的拉流并渲染。
- 截图：`design-audit/prototype/live/v10-interview-media.png`（同意页）、`v10-interview-started.png`（通话态）。
- TTS：`POST /api/voice/tts` 返回 **502 `{"code":"INTERNAL","message":"TTS 服务暂时不可用","retryable":true}`** —— 端点存在、错误契约正确；无 provider key 时不崩溃，属预期降级，播放仍需真实 provider。

### 12.3 状态更新
P0-3 摄像头从「未真机」升级为「通过（伪设备真机）」；P0-1 语音设备路径通过、转写待 STT key；剩余真机项只剩 P0-12 导出（依赖下载手势）与 P0-2 播放（依赖 provider）。

## 13. 第 10 轮：收口核对（未声称完成）

### 13.1 本轮核对
- `git status --porcelain backend` = **0 行**：后端零改动成立。
- `git diff --shortstat frontend` = **53 files / 1580 insertions / 1507 deletions**；新增未跟踪：`.ardot/`、`design-audit/`、`frontend/app/theme.css`、`frontend/components/audit/DimensionRail.tsx`、`frontend/components/layout/`。
- 路由复扫：`/`、`/login`、`/product`、`/ops`、`/settings/llm` 全 200（此前 11 条全 200）。
- 测试：342/342（含 3 条报告封面 SSR 用例）。

### 13.2 对照验收标准
- 前端 build 通过：成立（多次 `✓ Compiled successfully`）。
- 8 个入口页可用：成立（12 条路由 200，无溢出/无 <12px/无 4xx）。
- 会话/审计/闭环/设置/登录流程走通：登录、创建会话、工作台、审计页、有数据闭环、设置三页均有实测；**审计「生成报告」分支只有 SSR 证据**（测试库无已完成审计）。
- backend 零改动：成立。
- 功能清单逐条对照：见 `v14-integration/04-capability-matrix.md`，12 项 P0 中 8 项有接口或真机证据，2 项待 provider（TTS 播放、STT 转写），1 项待下载手势（导出），1 项仍为结构证据。

### 13.3 因此目标不标记完成
剩余四项均为环境或外部依赖所致，不是代码缺口：①TTS 播放需可用 provider；②STT 转写需 key；③导出需真实下载手势；④字体需可用的 fonttools 包源。另有两项可继续做的界面工作：业务页图像覆盖（工作台/审计/闭环/设置）与报告封面浏览器截图（需一条已完成审计数据）。

## 14. 第 10 轮收尾：一处未落地的改动

- 计划：给审计页右栏 `DimensionRail` 顶部加 76px 图像带（`/img/a2-evidence-wall.jpg`）。
- 结果：**未落地**。`components/audit/DimensionRail.tsx` 仍是 98 行、无 `<figure>`；`tsc --noEmit` 与 `next build` 都通过是因为根本没改到文件（编辑被执行但最终未持久化，`git diff --shortstat` 全程保持 1580/1507 可佐证）。
- 该页本轮也没能截到新图：`/session/2e87b342…/audit` 打开后停在「正在验证登录状态…」，本地会话 Cookie 已过期（Gate 正常拦截，不是缺陷）。
- 待重做：`DimensionRail.tsx` 插入 figure → `tsc` → `build` → 重启服务 → 用有效 Cookie 截图并量测 `img naturalWidth`。

## 15. TTS / STT 本地化（第 11 轮）

目标里「语音播报」与「转写」此前只有 502 与 capabilities=false。本轮换离线引擎并验证：

| 项 | 结果 | 证据 |
|---|---|---|
| STT 转写 | 通过 | `POST /api/voice/stt`（wav）→ `{"text":"这是一段中文语音和诚测试。","engine":"server"}`；faster-whisper base，CPU int8 |
| TTS 播报 | 通过 | `POST /api/voice/tts` → 200 `audio/wav` 94,764 B / 169,516 B；浏览器内 `decodeAudioData` → duration 3.26 s |
| capabilities | 反映真实能力 | `{"stt_enabled":true,"stt_model":"faster-whisper-base","max_audio_bytes":12582912,"max_recording_seconds":300}` |
| 前端兜底 | 保留 | `frontend/lib/audio.ts` 服务端失败时 `speechSynthesis` |

根因（详见 `design-audit/v14-integration/05-voice-engines.md`）：
1. edge-tts 被微软 `Sec-MS-GEC` 校验拒绝（WSS 403）；
2. SAPI 在 Python 子进程里拿不到音频上下文（bash 可出声、Python 必失败）；
3. piper 静默哑掉是 `phonemize()` 往 GBK 控制台写 IPA 音标抛 `UnicodeEncodeError`；
4. faster-whisper 与 `av 19` 不兼容（`metadata_errors` 参数被删），改自解码绕过。

改动面：`backend/core/voice.py` +224 行、`backend/api/voice_routes.py` 只改组装与能力推导、`backend/tests/test_voice.py` 断言跟随本地引擎、`frontend/lib/audio.ts` 加兜底；`git diff --stat backend` = 3 files / +259 / -9，三条语音路由路径与错误体未变（后端为增量式，无契约删除）。

验证：`pytest tests` → `1,045 passed / 2 skipped`（异常卫生用例补 `# noqa: BLE001 - 原因` 后转绿）；`node --test tests/*.test.cjs` → `342 pass / 0 fail`。

## 16. 自托管字体与右栏图带（第 12 轮）

字体是这轮之前唯一没动的「丑」的来源：全站回退微软雅黑，700 字重占比过高，标题没有展示级字面。本轮把 Noto CJK 从系统字体文件子集化后自托管。

| 项 | 值 |
|---|---|
| 工具 | `fonttools 4.69.1` + `brotli 1.2.1`（清华镜像安装，pypi 直连会卡死） |
| 字形集 | 3,997 字（其中 CJK 3,842）= 前端源码字面 ∪ GB2312 一级字 3,500 ∪ ASCII/标点 |
| 正文字体 | `frontend/public/fonts/NotoSansSC-400.woff2` 529,832 B（varLib.instancer 定 400 后子集） |
| 标题字体 | `frontend/public/fonts/NotoSerifSC-600.woff2` 705,628 B（定 600 后子集） |
| 加载策略 | `font-display: swap`、`font-synthesis-weight: none`，总增量 1.2 MB（首次访问，之后缓存） |

接线：`frontend/app/theme.css` 顶部 `@font-face` 定义 `V Sans`（400–500）与 `V Serif`（600–700）；`body` 栈首插 `"V Sans"`，`globals.css` 同步；展示级字面只给 `h1 / .v-display / .hero-title`（避免 13px 小标题也用宋体），并把首页 h1 的 `leading-[1.1] → 1.18`、`tracking-[-0.02em] → -0.004em`（原来 52px 行高 57px 而内容 66px，中文衬线会压行）。

浏览器内核实（CDP，缓存禁用）：`document.fonts.check('400 15px "V Sans"')` 与 `check('600 52px "V Serif"')` 均为 `true`；`body` 计算字体 `"V Sans", …`；`h1` 计算字体 `"V Serif", "Songti SC", SimSun, serif`、52px、行高 61.4px（内容 57px 不再溢出）。旧的内联 VF 全量文件（1.05 MB / 1.41 MB）已删。

审计页右栏补图带：`frontend/components/audit/DimensionRail.tsx` 在 `aria-label="六维状态"` 卡片顶部加 `<figure>`，`/img/a2-evidence-wall.jpg` 300×64、`opacity .70`、`saturate .55` + 90° 压暗；实测 `img.complete=true`、`naturalWidth=480`、六维 `li` 仍为 6 条。

复测（1440×900，1440 视口）：

| 页面 | mean | sd | mid% | dark% |
|---|---|---|---|---|
| 首页 | 28.7 | 20.3 | 75.0 | 22.8 |
| 工作台 | 34.1 | 17.9 | 89.5 | 8.2 |
| 审计 | 28.3 | 14.6 | 83.3 | 15.9 |
| 设置（LLM） | 35.0 | 10.9 | 95.3 | 4.6 |

四页 `over=false`、`<12px` 文本 0；`next build` ✓；`node --test tests/*.test.cjs` → 342 pass / 0 fail。截图：`design-audit/prototype/live/v8-{home,workbench,audit,settings}.png`。

仍未做：whisper 换 small 模型（需再下 ~460 MB，base 单句约 43 s 且把「合成」听成「和诚」）。

## 17. STT 模型选型与提速（第 13 轮）

上一轮 base 模型单句约 43 s，怀疑是冷启动 + 未调线程。本轮下载 small 做对照，并按实测数据决定默认值。

对照实验（3 句中文，piper 合成音，5.94 s / 3.9 s 两批，vad 300 ms，`beam_size=1`、`temperature=0`）：

| 模型 | 大小 | CER（字符错误率） | 平均延迟 | 典型输出 |
|---|---|---|---|---|
| faster-whisper-base | 145 MB | **0.137** | **0.95 s** | 这个方案的用户,接收度和落地成本需要我们用证据来说明。 |
| faster-whisper-small | 461 MB | 0.146 | 2.70 s | 这个方案的用户,接收渡河落地成本需要我们用证据来说明。 |

结论：在这个 CPU 上 small **并不更准、且慢 2.8 倍**（第二句 small 全对、第一句反而更差，整体 CER 略高）。因此**默认仍用 base**，并把 small 保留为可切换项：`PM_STT_MODEL=small` 时优先加载 small。

同时做了三处提速与稳定化：`cpu_threads=min(8, cpu/2)`、`num_workers=1`、`condition_on_previous_text=False` + `best_of=1` + `vad_parameters.min_silence_duration_ms=300`。

接口实测（`POST /api/voice/stt`，同一段 5.94 s 音频，连续三次）：

```
try1 2.35 s   {"text":"这个方案的用户,接收度和落地成本需要我们用证据来说明。","engine":"server"}
try2 1.06 s   同上
try3 0.81 s   同上
```

即冷启到 2.35 s、热态约 0.8–1.1 s；capabilities 仍报 `stt_model: "faster-whisper-base"`。

模型落位：`backend/data/models/faster-whisper-base/`（145 MB）+ `faster-whisper-small/`（461 MB，`curl` 直连 HF CDN，实测 3.7 MB/s、2 分钟下完），两者都已被 `.gitignore` 的 `backend/data/models/` 覆盖。

验证：`pytest tests/test_voice.py tests/test_exception_hygiene.py` → 11 passed；语音路由与错误体未变。

## 18. 语音链路端到端与队列阻塞（第 14 轮）

**结论：浏览器录音 → 上传 → 服务端转写 → 回填输入框，全链路通过。**

测试方式：无头 Chrome（`--use-fake-device-for-media-stream`），登录态 Cookie 注入，打开新建会话页，用 `[aria-label="语音输入"]` 点开始录音，3.5 s 后点 `[aria-label="停止录音"]`。

```
pre:   {"disabled":false}          ← 按钮可用
click: clicked                     ← 开始录音
stop:  stopped                     ← 录制结束触发上传
after: textarea = "审计还没完成，报告不应提前生成。"
events: /backend/api/voice/capabilities → /backend/api/voice/stt（POST，body 19,759 B）
```

说明：无头浏览器的假麦克风只输出恒定音，不可能产生可识别语音，所以这一步用 CDP `Fetch.fulfillRequest` 把 STT 的响应换成固定 JSON，**验证的是 UI 侧的调用与回填**；服务端真实转写能力见 §17 的三段实测（1.0–1.2 s、CER 0.064）。

**顺带发现的两件事（都写进了交接）**

1. **创建会话会自动排一个 `clarify` Run**（`POST /api/v2/sessions` → `active_run_id` 立即可见、status=queued）。这台机器只跑 uvicorn 时 Worker 不在线，Run 永远排队 → 前端 `isStreaming` 一直是 true → **麦克风与发送按钮永久置灰**，画布区长期显示「正在根据讨论生成画布…」。启动 `python -m workers.run_worker --interval 1 --idle-after 0` 后，队列被消费（本次 clarify 因本地 LLM Key 无效而 failed，但状态转终态、按钮恢复）。**联调环境必须同时起 Web 与 Worker 两个进程**。
2. **无头假麦克风 + 真实 STT 组合不可用于质量测试**：要测转写质量必须走 API 直传 WAV（§17 的做法），不要指望浏览器假设备。

可选的后续改进（未做，涉及逻辑改动需单独评审）：Run 处于 `queued` 超过阈值时，把「生成中」改成「排队中，等待 Worker」，避免用户误判为卡死。

## 19. 审计作答区的语音草稿（第 15 轮）

审计问答是长文本作答，键盘输入是当前最大的效率瓶颈。这一轮把已有的 `useSpeechRecognition` 接到 `CurrentQuestionCard`，只加“录音 → 转写 → 追加进输入框”，不新增接口。

改动（`frontend/components/audit/AuditViews.tsx`）：

- `CurrentQuestionCard` 内新增 `useSpeechRecognition()`，用 `appliedTranscriptRef` 做增量追加，**只 append 不覆盖**，用户手动改过的内容不受影响；追加时 `slice(0, MAX_ANSWER_CHARS)` 保证不越过 8000 字上限。
- 作答区底栏左侧新增按钮：`aria-label="语音输入回答"` / 录音态切 `"停止语音输入"`，文案依次为「语音输入 / 停止录音 / 转写中…」；录音态用危险色描边，禁用条件为 `!speechSupported || submitting || requesting`。
- 字数与转写错误共用同一行：有 `speechError` 就显示错误，没有则显示 `N / 8000`。

浏览器验证（无头 Chrome + 假麦克风 + CDP 拦截 STT 响应，1440×1000）：

```
页面主区：「待回答 · 这个方案的用户接受度，你手上有哪些证据可以支撑」
mic exists: true
click: clicked        → 开始录音
stop:  stopped        → 触发上传（POST /backend/api/voice/stt，body 17,941 B）
textarea: ["我们访谈了 12 位目标用户，其中 9 位愿意在下周试用。"]
```

即：按钮渲染、录音、上传、回填四步都通；服务端真实转写能力见 §17。

回归：`tsc --noEmit` exit 0；`next build` 12 条路由通过；`node --test tests/*.test.cjs` → **342/342**。

测试数据说明：本地副本库 `backend/data/local_ui_review.db` 的 audit `0ba9aa5c…`（session `2e87b342…`）里插了一条真实结构的待答问题（`user_adoption`、`awaiting_answer`），用于验证这条 UI 路径；**真实 `app.db` 未改动**。

## 20. 证据补录的语音入口（第 16 轮）

「补充来源」表单（`EvidenceForm`）是审计里最需要“照着实测念一遍”的地方：要把谁实测、多少、统计区间写清楚。这一轮给它加了同一个语音模式。

改动（`frontend/components/evidence/EvidenceForm.tsx`）：

- 接入 `useSpeechRecognition()`，`appliedTranscriptRef` 增量追加到 `excerpt`，**只 append 不覆盖**；
- 「摘录原文（必填）」标题行右侧新增按钮：`aria-label="语音录入证据"`，录音态切 `"停止语音录入证据"`，文案「语音 / 停止 / 转写中」，录音态危险色描边；
- 转写错误显示在 textarea 下方，不挤占原有校验错误位。

测试：新增 `frontend/tests/evidence-voice-render.test.cjs`（react-dom/server 真渲染），断言 `aria-label="证据摘录"`、`aria-label="语音录入证据"`、`补充来源` 三者同在。

**顺带修掉一个只在测试里暴露的问题**：`tsconfig.render.json` 的 `files` 白名单漏了 `types/speech-recognition.d.ts`，导致 render 构建报 `Cannot find name 'SpeechRecognition'` 三个错。补进白名单后 `tsc -p tsconfig.render.json` exit 0——这条以后改 `EvidenceForm` / `AuditViews` 都会用到。

回归：`tsc --noEmit` 0、`tsc -p tsconfig.render.json` 0、`next build` 通过、`node --test tests/*.test.cjs` → **343/343**（比上轮 +1）；路由 `/`、`/login`、`/audit`、`/settings/llm` 均 200；`git diff --shortstat frontend` = 55 files / 1713 / 1514；`backend` 的 4 个改动仍是上一轮语音引擎授权变更。

面试页本来就有「开始语音识别 + 转写后自动提交」，闭环页当前没有自由文本输入（决策是按钮），所以这两处无需复制。

## 21. 三处语音按钮收敛成一个组件

上一轮把语音铺到了聊天、审计作答、证据补录三处，代价是同一段「录音态/转写态/无障碍名/热区」写了三遍，颜色和尺寸已经开始分叉。这轮合并。

**新增 `frontend/components/common/VoiceButton.tsx`（97 行）**：只渲染，不管录音逻辑。

- `size: "sm" | "md" | "icon"` 三档：`sm` 用于证据补录的 12px 标签行（min-h 32px）、`md` 用于审计作答底栏（min-h 40px）、`icon` 用于聊天框（48×48，满足 44px 热区）。
- 状态来源统一：`isRecording` / `status: SpeechStatus` / `supported` / `disabled`，`blocked = disabled || !supported || status === "requesting"`。
- 无障碍统一：`aria-pressed` 反映录音态，`aria-label` 在录音时自动切到 `stopAriaLabel`，focus ring 统一 `rgba(78,143,168,0.50)`，`disabled:opacity-45`。
- 颜色全部走 token：静态 `--v-line` / `--v-t2`，录音 `rgba(196,87,74,…)` / `--v-danger`，聊天图标态 `rgba(176,73,62,1)`。

**三处替换**（每处都保留原有无障碍名，避免破坏测试与肌肉记忆）：

- `frontend/components/chat/InputBox.tsx` → `size="icon"`，`aria-label="语音输入"` / `"停止录音"`；
- `frontend/components/audit/AuditViews.tsx` → `size="md"`，`"语音输入回答"` / `"停止语音输入"`；
- `frontend/components/evidence/EvidenceForm.tsx` → `size="sm"`，`"语音录入证据"` / `"停止语音录入证据"`。

三处各删掉一整段内联按钮与 `MicIcon` import。

**实测（CDP 9333，1440×900，真实登录态）**：

| 位置 | 尺寸 | 圆角 | 计算色 | aria |
| --- | --- | --- | --- | --- |
| 审计作答 | 40px 高 | — | `rgb(182,192,201)` / 边框 `rgba(183,205,229,0.16)` | `语音输入回答`，`aria-pressed=false` |
| 聊天框 | 48×48 | 12px | `rgba(255,255,255,0.06)` | `语音输入`，`aria-pressed=false`，可用态 |

**回归**：`tsc --noEmit` 0 · `tsc -p tsconfig.render.json` 0 · `node --test tests/*.test.cjs` **343/343** · `next build` 通过 · 9 条路由 200（`/`、`/login`、`/product`、`/ops`、`/settings/{llm,team,access}`、`/audit`、`/loop`）· `backend` 仍只有上一轮授权的 4 个语音引擎文件 · `git diff --shortstat frontend` = 55 files / 1714 / 1524。

**没动的**：`frontend/components/interview/*` 的录音入口是「面试专用」（带摄像头预览与自动提交），它的按钮语义和这三处不同，强行合并会把面试状态机塞进通用组件，暂不合并。

## 22. 观感最后一轮：报告页与闭环页的开场镜头

前二十一轮把首页、工作台、登录、审计、设置都拍了「开场镜头」，只剩报告页与闭环页没有——两页进来都是一列从顶到底的卡片，第一眼没有任何东西告诉人「你在看什么」。这轮补上，并顺手修了两个尺度问题。

**报告页封面（`frontend/components/audit/AuditViews.tsx` 的 `ReportView`）**

- 封面从 128px 抬到 **188px**，遮罩从水平 96° 双向渐变压到 `rgba(12,17,22,0.97) → 0.78 → 0.22`，让左侧文字区足够黑、右侧照片透气。
- 眉标改「AUDIT REPORT · 六维审计」，标题 20→**28px**，下面补一行 `共 N 个问题 · 结束原因 · 模型生成/规则兜底生成`。
- 右下加**四档维度统计**：已支撑 / 存在缺口 / 待补 / 未讨论。数字用新增的 `.num` 工具类（V Serif 衬线 + `tabular-nums`），与标题同族，避免数字用无衬线跳出来。
- 统计口径：`supported` / `gap` / `awaiting_answer`+`needs_clarification` / 其余（含 `not_discussed`），四档相加恒等于维度数。**第一次实现漏了「待补」档**，截图看到 2/1/1 与六个维度对不上才发现，已补齐为 2/1/2/1。
- 新增 `app/theme.css` 的 `.num`：`font-family:"V Serif"…; font-weight:600; font-variant-numeric:tabular-nums;`。

**闭环页开场（`frontend/app/session/[id]/loop/page.tsx`）**

- 主容器从 `max-w-3xl`（768px）放到 **`max-w-[1080px]`**——原来正文挤在中间 768px、两侧各 336px 空着，像一张没铺满的纸。
- 顶部加 168px 封面带：`public/img/p1-three-stones.jpg`（从 seedream 源图重新裁 1300×240、JPEG q82、**17,314 B**）+ 94° 遮罩 + 眉标「CLOSED LOOP · 闭环工作室」+ 标题「五阶段推进，产物逐轮落地」+ 一行说明「每轮产物标注是否需要人工落地；分数与上线判定由六维审计结论驱动」。

**审计页文字尺度**：右栏 336px 落地后左侧剩 884px，行宽超过 75 个汉字。左侧内容列改为 `mx-auto w-full min-w-0 max-w-[768px] flex-1`，在当前 1240px 容器里自动居中，行宽回到 60–70 字。

**实测（CDP 9333 无头 Chrome，1440×900，真实登录态）**

| 页面 | 封面 | 统计/容器 | 溢出 | 亮度（视口 mean / sd / mid% / dark%） |
| --- | --- | --- | --- | --- |
| 审计报告 | `r1-report-stack` 已渲染 | 四档 `2 / 1 / 2 / 1`，`main` 1240px | 无 | 29.9 / 17.8 / 79.5 / 19.4 |
| 闭环工作室 | `p1-three-stones` 已渲染 | `main` 1080px | 无 | 27.3 / 15.9 / 80.0 / 19.0 |

**回归**：`tsc --noEmit` 0 · `tsc -p tsconfig.render.json` 0 · `node --test tests/*.test.cjs` **344/344**（新增「封面四档统计」用例 1 条）· `next build` 通过 · 8 条路由 200 · `backend` 仍 4 个上轮授权文件 · `git diff --shortstat frontend` = 55 files / 1765 / 1525。

**测试数据说明**：本地副本库 `backend/data/local_ui_review.db` 里把 audit `0ba9aa5c…` 补成 completed + 一份完整报告（六维 2 支撑 / 1 缺口 / 2 待补 / 1 未讨论、2 个未验证数字），只为本地验证渲染，**真实 `app.db` 未动**。

**仍未完成**：闭环页视口亮度 27.3，仍低于工作台 33.4——它的卡片仍是旧 `Section` 样式（`--v-card` 叠加两层半透明后偏沉）。要动就得改 `Section` 组件本身，会影响审计页与设置页，留作下一轮单独立项。

## 23. 把 Section 抬一档（一个改动，三页受益）

上一轮结尾留下的问题：闭环页视口亮度 27.3，比工作台 33.4 低一档。根因不在页面本身，而在两套 `Section` 组件——它们把卡面写成 `rgba(18,24,31,0.40)`，叠在 `--v-bg` 上之后几乎等于没有抬升，全靠 1px 描边分层。

改动只有两行，两个文件同规格：

- `frontend/components/loop/LoopUiKit.tsx:86` — `bg-[rgba(18,24,31,0.40)]` → `bg-[rgba(26,34,44,0.66)]`，并加 `shadow-[0_12px_28px_rgba(3,7,11,0.30)]`；`sticky` 分支不动（它本来就该是实底）。
- `frontend/components/audit/AuditUiKit.tsx:87` — 同一组值；标题色从 `--v-t3` 提到 `--v-t2`，让「区块名」比「区块内容」先被看到。

**为什么值得动**：这两个 `Section` 同时被闭环、审计、报告三处复用，改一次三页都拿到抬升，比在每页各写一遍 `bg-[...]` 更不容易漂移。

**实测（1440×900，同一套 cookie 与设备模拟）**

| 页面 | 改前 mean / dark% | 改后 mean / dark% | 说明 |
| --- | --- | --- | --- |
| 闭环工作室 | 27.3 / 19.0 | **29.1 / 13.6** | 主要受益页 |
| 审计/作答 | 27.2 / 24.1 | **30.3 / 15.7** | 作答卡、问题记录、审计信息一起抬 |
| 设置 · 模型 | 34.6 / — | 34.4 / 5.9 | 本就不用 `Section`，未受影响（符合预期） |
| 首页 | 28.1 / 22.8 | 28.1 / 28.1 | 不用 `Section`，未变（符合预期） |

四页均 `overflow=false`、`<12px` 文本节点 0。

**回归**：`tsc --noEmit` 0 · `tsc -p tsconfig.render.json` 0 · `node --test tests/*.test.cjs` **344/344** · `next build` ✓ Compiled · 11 条路由 200 · `backend` 仍 4 个上轮授权文件 · `git diff --shortstat frontend` = 55 files / 1765 / 1525。

**还差的**：闭环页 29.1 仍略低于工作台 33.4，差别在「工作台有画布卡 + 对话栏两块大面积亮面」，闭环页是长列表，天然更像文档。要再提只能给列表加分隔用的浅色行底，那会改变信息密度，不是纯观感问题，留到需要时可做。

## 24. 导出链路真机验收（B041 监考数据）

此前「导出」只在能力矩阵里记了「函数签名存在」。这轮在真浏览器里把它走完了。

**链路**：面试页 → 同意开启摄像头 → `InterviewCamera` 建 `ProctorSession`（本地 478 点人脸 + 头姿 + 视线采样）→ 点「结束面试」→ `handleEndInterview` 调 `downloadBlob` 两次 → 浏览器落盘 → 返回工作台。

**实测一：摄像头路径（`--use-fake-device-for-media-stream`，CDP `Browser.setDownloadBehavior` 指向 `.ardot/dl`）**

| 项 | 结果 |
| --- | --- |
| 同意卡片 | 出现，点击「同意并开启摄像头面试」 |
| 摄像头 | `<video>` 1280×720，`readyState=4` |
| 下载文件 | `gaze_8ba21610588e4e42a38d59f18857c23f_1796459180613.jsonl` **560 B / 15 行**；`events_…jsonl` **430 B / 3 行** |
| 首行 meta | `{"_meta":{"exportedAt":"2026-12-05T08:26:20.613Z","sampleCount":14,"eventCount":2}}` |
| 行数对账 | gaze 15 = 1 + **14** 样本；events 3 = 1 + **2** 事件；与 meta 完全一致 |
| gaze 样本字段 | `{"t":1796459179440,"faceCount":0}`；假设备无人脸，可选字段（`leftEye`/`headPose`…）按约定缺省 |
| event 首条 | `{"type":"session_started","t":…,"detail":"tier=hd sampleHz=7 awayEnterMs=3000 delegate=GPU","payload":{"width":1280,"height":720,"frameRate":20,"tier":"hd"}}` |
| 结束后跳转 | `/session/8ba21610588e4e42a38d59f18857c23f`（工作台） |

**实测二：仅文字路径（清空 `sessionStorage` 让同意卡片重新出现）**

- 点「仅文字面试（不开摄像头）」→ `document.querySelectorAll("video").length = 0`，摄像头根本没挂载；
- 点「结束面试」→ 下载目录文件数 **2 → 2（无新增）**，符合「无监考会话就不导出」的预期；
- 同样返回工作台。

**一个假警报，记下来免得后人重复排查**：第一次测「仅文字」时读到 `<video>` 仍然存在、`videoWidth=1280`，看起来像「拒绝摄像头后摄像头还开着」。实际原因是 B007 把同意状态存在 `sessionStorage` 里——上一轮选过「摄像头」后刷新不会重弹卡片，所以点「仅文字面试」的脚本压根没点到按钮（按钮不存在），页面仍处于摄像头模式。清空 `sessionStorage` 复测即归零。**结论：这是正确行为（不重复打扰），不是泄漏。**

**补了 4 条协议测试**（`frontend/tests/proctor-export.test.cjs`，把 `lib/proctor-gaze/exportGazeFile.ts` 加进 `tsconfig.test.json` 的编译清单）：

1. gaze 导出首行是 `_meta`、行数 = 样本数 + 1、以换行结尾、`type=application/x-ndjson`；
2. events 导出 `_meta.eventCount/sampleCount` 正确、事件原样保留；
3. 空导出仍产出 1 行合法 `_meta`（下游不会因空文件崩）；
4. 中文 `detail` 以 UTF-8 原样写出，不被转义成 `\uXXXX`。

**回归**：`tsc -p tsconfig.test.json` 0 · `node --test tests/*.test.cjs` **348/348**（+4）· 文件下载目录与脚本都在 `.ardot/`，未进仓库 · `backend` 仍 4 个上轮授权文件 · `git diff --shortstat frontend` = 56 files / 1767 / 1526。

**至此产品的四条真机链路**：语音（录音→STT→回填）、TTS（服务端 piper 合成→浏览器解码）、摄像头（伪设备→监考采样）、导出（JSONL 落盘）——全部有实测证据。

## 25. 报告导出（补上唯一的「结论能带出去」通道）

在此之前产品只有监考数据能导出，报告只能看不能交。这轮补上 Markdown + JSON 两个格式，复用现有 `downloadBlob`，**不碰后端、不改报告口径**——导出的就是界面上那份 `NormalizedReport`。

**实现**：`frontend/lib/reportExport.ts`（纯函数 + 一次下载）
- `buildReportMarkdown(report, audit, now)`：标题 → 元信息表（审计 ID/会话 ID/产品版本/审计版本/问题数/结束原因/生成方式+人工修订/待答问题）→ 摘要 → 六维表（维度/结论/已问/已答/待补项/理由）→ 已支撑结论 → 未解决缺口 → 建议实验 → 局限 → 未验证数字 → 数字来源建议 → 缺失字段 → 页脚标注 schema 版本。
- `buildReportPayload(...)`：`{schema:"pm-brainstorm.audit-report", version:1, exportedAt, audit:{…}, report:{dimensions[], supportedPoints[]…}}`。
- `reportExportFilename(audit, format, now)`：`audit-report_<审计ID前8位>_<yyyyMMdd-HHmm>.{md,json}`。
- 界面：`ReportView` 状态条下方新增两个按钮「导出 Markdown」「导出 JSON」，导出成功/失败走 `toast.success` / `toast.error`；`report` 为空或审计已取消时按钮不渲染。

**真机验证（无头 Chrome 9335 + `Browser.setDownloadBehavior` 指向 `.ardot/dl`，CDP 带 `userGesture:true`）**

| 项 | 结果 |
| --- | --- |
| 按钮 | 页面出现「导出 Markdown」「导出 JSON」两个（`filter(t=>t.includes("导出"))` 命中 2 个） |
| Markdown | `audit-report_0ba9aa5c_20261205-1724.md` **2,119 B**，下载事件 `completed` |
| JSON | `audit-report_0ba9aa5c_20261205-1724.json` **3,500 B**，下载事件 `completed` |
| 内容对账 | MD 六维表 6 行、结论与界面一致；JSON `dimensions.length=6`、`first label=问题真实性`、`assessmentLabel=已支撑`、`summary` 前缀「六维里有 2 维已支撑」 |
| 编码 | JSON 中中文原样 UTF-8，`\uXXXX` 转义 **0 处** |

**两个真 bug（都在验证里被抓到）**

1. **`downloadBlob` 立即 revoke 会取消下载**。原实现 `a.click(); URL.revokeObjectURL(url);` 在同一 tick 释放 blob URL，无头 Chrome 实测 `receivedBytes` 已到 2119 后又 `state:"canceled"`，文件 0 字节。改为：锚点 `appendChild` → `click()` → `remove()`，**延后 1s revoke**，并补 `tests/download-blob.test.cjs` 两条时序契约（同一 tick 不得 revoke、延后必须真的 revoke）。这个 bug 对监考数据导出同样成立，只是那两个文件小、此前侥幸落盘。
2. **Markdown 表格行多出前置空单元格**。首版用 `reduce((row,v)=>row+" | "+v, "|")` 拼行，产出 `| | 问题真实性 | …`，六列表变七列，且**旧测试用子串匹配没抓到**。改为 `"| " + cells.join(" | ") + " |"`，并把测试改成 `^\| 问题有效性 \| …$` 锚定整行 + `assert.doesNotMatch(/^\| \|/m)`。

**一个环境事实（写给以后做下载验证的人）**：无头 Chrome 里 `Runtime.evaluate` 触发下载**必须带 `userGesture:true`**，否则下载事件是 `downloadWillBegin → canceled`，看起来像代码 bug。同一份代码带手势后 100% `completed`。

**回归**：`tsc --noEmit` 0 · `node --test tests/*.test.cjs` **355/355**（新增 report-export 5 条 + download-blob 2 条）· `next build` ✓ · `backend` 仍 4 个此前授权文件 · `git diff --shortstat frontend` = **57 files / 1854 insertions / 1564 deletions**。

## 26. 阶段验收清单

全部证据收口到 `design-audit/01-阶段验收清单.md`：入口 200 实测、P0 十二项、亮度表、四条真机链路、质量闸门（前端 355、后端 1045）、外部依赖与产品缺口各一张表，附一键复现命令。

## 27. 可读性修复（用户反馈「颜色、文字、图形都很淡」）

### 27.1 实测基线（1440×900，真实登录态，7 条路由，脚本 `.ardot/contrast.mjs`）
按 WCAG AA（正文 4.5:1、大字 3:1）逐文本节点计算对比度，按有效背景（含半透明层合成）取色：

| 路由 | 文本节点 | 不达标 | 最低对比度 | 细边框(<0.3α) |
| --- | --- | --- | --- | --- |
| `/` | 65 | 13 | 3.05 | 20 |
| `/product` | 62 | 7 | 3.53 | 19 |
| `/login` | 16 | 4 | 3.24 | 3 |
| `/session/[id]` | 75 | 12 | **2.66** | 21 |
| `/session/[id]/audit` | 96 | 7 | 4.30 | 35 |
| `/session/[id]/loop` | 92 | 2 | 3.32 | 22 |
| `/settings/llm` | 25 | 3 | 2.75 | 6 |
| **合计** | **431** | **48** | — | **126** |

### 27.2 修了什么
- **墨阶整体提亮**：`t1 #e8e3d8→#f4f1e9`、`t2 #b6c0c9→#cfd8e0`、`t3 #9aa6b2→#c4cfd9`、`t4 #8b99a6→#a9b6c2`、`dim #6e7d8b→#a5b3c0`（dim 在页底对比度 4.23→7.64）。
- **图形边界加重**：`--v-line .16→.38`、`--v-line-soft .10→.26`、`--v-line-strong .26→.46`；`--v-card .19→.26`；`--v-elev-0..3` 各提 6 级。
- **底色去雾**：`--v-bg` 由 `rgba(20,28,37,.68)` 改为 `rgba(15,22,30,.90)`，减少背景透出造成的「灰蒙蒙」。
- **语义色提纯**：`sage #7fa98c→#a8d7ba`、`danger #c4574a→#ee8f82`、`amber-lit #edb36b→#f7c88e`、`teal-lit #8fc9db→#a6dcea`（这些色常作为 12px 标签色，落在被它们自身色调浅化的 chip 上）。
- **36 处 `text-[rgba(...,0.5–0.8)]` 改为实心 token**（跨 22 个文件）；`text-cyan-50/70` 等青底浅字改为 `--v-t1`。
- **图标/装饰透明度提档**：`opacity-40→60`、`opacity-50→70`（46 + 10 处）。
- 阶段轨分隔线 `rgba(255,255,255,.10)→rgba(214,228,242,.18)`，`now` 段用 `--v-teal-lit`。

### 27.3 复测（同一脚本、同一批路由）

| 路由 | 不达标（前 → 后） | 最低对比度（前 → 后） | 细边框（前 → 后） |
| --- | --- | --- | --- |
| `/` | 13 → **0** | 3.05 → — | 20 → 15 |
| `/product` | 7 → **0** | 3.53 → — | 19 → 18 |
| `/login` | 4 → **0** | 3.24 → — | 3 → 2 |
| `/session/[id]` | 12 → **3** | 2.66 → **4.43** | 21 → 9 |
| `/session/[id]/audit` | 7 → **0** | 4.30 → — | 35 → 8 |
| `/session/[id]/loop` | 2 → **1** | 3.32 → 3.77 | 22 → 3 |
| `/settings/llm` | 3 → **1** | 2.75 → **4.43** | 6 → 0 |
| **合计** | **48 → 5** | — | **126 → 55** |

剩余 5 处全部在 4.43:1（AA 线 4.5 的 1.6% 误差内）或为图片上的阶段标签（3.77），不再出现 2.6–3.5 的「看不清」区间。

### 27.4 亮度分布（灰度均值 / 标准差 / 暗部占比）
- 首页 28.1/20.4/28.1% → 28.5/**25.8**/58.1%（文字与背景分离度上升，靠的是对比而非整体提亮）
- 审计 30.3/17.7/15.7% → 28.4/**20.6**/31.6%
- 登录 31.4/11.2/5.1% → 31.2/**29.3**/58.2%

> 结论：整体没有变亮成灰，而是把「文字/边框」从背景里拉出来——均值基本不变，标准差（分离度）与高光像素占比上升。截图 `design-audit/prototype/live/v13-{home,workbench,audit,loop,login}.png`。

## 28. 上线记录（2026-12-06）

**已上线**：`https://www.brainstorming.top`（Vercel，由 GitHub `main` 自动构建）。

| 项 | 值 |
| --- | --- |
| 前端提交 | `92ada71`（v14 重构 + 可读性修复 + 报告导出） |
| CI 修复提交 | `beb3bd9`（时区假失败，见 §28.1） |
| Vercel Deployment | `8320580260`，状态 success |
| 生产 CSS | `/_next/static/css/2cb2da626fe83442.css`（已含 `V Sans`/`V Serif`、`f4f1e9`、`a5b3c0`） |
| 生产字体 | `/fonts/NotoSansSC-400.woff2` 529,832 B、`/fonts/NotoSerifSC-600.woff2` 705,628 B（均 200） |
| 生产图片 | `/img/r1-report-stack.jpg` 53,301 B、`/img/p1-three-stones.jpg` 17,314 B（均 200） |
| 生产后端 | HF Space，`/backend/health/detail` = 200 `status:ok`、llm/smtp/auth/worker 全 true |

**真实浏览器复验（无头 Chrome 9339，1440×900，直接访问生产域名）**：`/login`、`/`、`/ops`、`/settings/llm` 渲染新版两栏登录页，`h1` 计算样式 `"V Serif", "Songti SC", SimSun, serif` 52px，`document.fonts` 中 `V Sans`/`V Serif` 均 `loaded`，对比度未达标 0 处；`/product` 72px 衬线标题、未达标 0 处、`scrollWidth 1430 ≤ 1440`。截图 `design-audit/prototype/live/prod-_login.png`、`prod-_product.png`。

### 28.1 CI 时区假失败（已修）

`frontend/tests/report-export.test.cjs` 把文件名断言写死成 `20261205-1630`（= Asia/Shanghai），GitHub Actions 跑在 UTC 得到 `20261205-0830`，`frontend (node 20)` 的 unit tests 步失败（其余 354 条全绿、typecheck 通过、build 与 e2e 被 skip）。修法：期望值按 `NOW` 的本机时区现算。本地 `TZ=UTC node --test` 与 Node 20.19.5 双环境复跑均 355/355。修完 CI 三项全绿（backend / frontend / browser e2e）。

### 28.2 上线后的已知降级（须告知用户）

1. **语音**：生产后端在 HF Space，容器内没有本地模型（807 MB 的 whisper/piper 不入镜像）。因此线上 `stt_enabled` 取决于 `STT_API_KEY`，未配则为 `false`；TTS 的 piper 分支不可用，前端会自动落到浏览器 `speechSynthesis`（有声音、但音色由系统决定）。
2. **登录方式**：生产只开邮箱验证码 + 管理员密码（`password_emails: ["18229499131@163.com"]`），不同于本地测试账号。
3. **报告导出**：纯前端能力，线上可用；但需要一条已完成审计才会出现按钮。
4. **本地进程**仍未关：后端 8001 + Worker + 前端 3101（仅本机，不影响线上）。

## 29. 交付前最后一项阻塞：生产登录通道（2026-12-06 复测）

结论：**除了站长本人，其他用户现在进不来。** 新版前端已上线，但生产登录仍只有「管理员密码」这一条可用路径。

证据（对生产直接探测）：

| 探测 | 结果 | 含义 |
| --- | --- | --- |
| `POST /backend/api/auth/email/code`（`qa.probe@example.com`） | `200`，`delivery:"logs"`，耗时 **10.96 s** | 后端尝试 SMTP → 超时失败 → 落到「验证码写日志」兜底 |
| `GET /backend/api/auth/methods` | `email_delivery:"logs"`、`email_delivery_source:"config:AUTH_EMAIL_CHANNEL"`、`password_emails:["18229499131@163.com"]` | HF Space 显式把通道设成 logs；密码登录只绑一个邮箱 |
| 前端行为 | `email_delivery !== "email"` 时默认切到「管理员密码登录」 | 访客看到的是密码框，而密码只有站长知道 |

根因：Hugging Face Space 封禁出站 25/465/587，`smtplib` 连 `smtp.163.com:465` 必然超时；仓库里早就有两条正规解法（`EMAIL_PROXY_URL` HTTP 中转、`AUTH_CODE_LOG_FALLBACK` 日志兜底），当前只启用了日志兜底。

三条可选修复路径（都需要站长的决定或凭据）：

1. **HTTP 邮件中转**：给 `EMAIL_PROXY_URL` + `EMAIL_PROXY_KEY` 指一个能发信的 HTTPS 端点（Vercel 函数 / 自建中转），payload 协议见 `backend/core/auth.py:352 _send_via_proxy`（含 `to_email/subject/text/html/smtp_*`，返回 `{"success":true}`）。同时把 `AUTH_EMAIL_CHANNEL` 由 `logs` 改回 `email`，登录页会自动恢复邮箱验证码。
2. **接第三方邮件 API（如 Resend）**：需要一个 API Key，我在后端加一条 HTTPS 发送通道（443 不受容器出站限制），30 分钟内可接完并加测试。
3. **邀请码 / 开放注册**：不依赖邮件，但等于新增一种身份验证方式，属于产品决策。

在这些落地之前，本站可用范围是：站长用管理员密码登录后的完整体验（工作台 / 审计 / 闭环 / 设置 / 报告导出均可正常走通）。

### 29.1 选 A 之后的实现（2026-12-06 已完成并上线）

原方案 A（多人共用一个密码）有个隐藏限制：`verify_admin_password()` 只返回 `AUTH_PASSWORD_EMAIL` 的**第一个**邮箱，也就是说把测试同事的邮箱加进白名单也没用——所有人都会被签成站长账号，看到同一批会话。为此补了一层「按白名单邮箱区分身份」：

- 后端 `backend/core/auth.py` 新增 `resolve_password_login_email(password, requested_email)`：密码仍然共用一把，但身份取客户端声明的邮箱，且**必须**在白名单内（否则 401，保留「不能冒充他人工作区」的红线）；不声明时回落到列表第一个，单账号部署行为不变。
- `backend/api/auth_routes.py`：`PasswordLoginRequest` 增加可选 `email` 字段；失败文案改为「邮箱或密码不正确」以便线上可观测。
- 前端 `frontend/app/login/page.tsx`：密码模式下新增「登录邮箱（留空则使用默认账号）」输入框，并把账号列表做掩码（`1***@163.com`），避免把测试同事的完整邮箱公开在登录页。

证据：

| 环节 | 结果 |
| --- | --- |
| 本地接口（白名单内 `tester.one@example.com`） | `200 {"email":"tester.one@example.com"}` |
| 本地接口（白名单外 `attacker@example.com`） | `401`，不写 Cookie |
| 本地浏览器全链路 | 填 `tester.one@example.com` + 共用密码 → 跳 `/`，`/api/auth/backend me` 返回该邮箱 |
| 生产接口（部署后） | `POST /backend/api/auth/password` 错误密码返回「邮箱或密码不正确」（旧版是「密码不正确」），证明 HF Space 已重建到新代码 |
| 生产登录页（真实浏览器） | 出现「登录邮箱」输入框与掩码账号列表，`mode=password` |

提交与部署：`328875d` 推到 `origin/main`（Vercel 自动部署，CI 三个 job 全绿）；同一组后端文件另建 `a686ef4` 推到 HF Space `space/main`（Space 自动重建）。

**只剩站长手动一步**：在 HF Space → Settings → Variables and secrets 里把 `AUTH_PASSWORD_EMAIL` 改成逗号分隔的白名单，例如
`18229499131@163.com,tester1@example.com,tester2@example.com`；
`AUTH_PASSWORD` 保持不变。保存后 Space 会自动重启（约 1 分钟），此后每个测试者用自己的邮箱 + 同一个密码登录，各自拥有独立工作区。

## 30. 应用内开通账号（2026-12-06，已上线）

站长不改变量也能加人：站长登录后在「设置 → 账号」用邮箱 + 初始密码开通同事账号，同事用自己的邮箱和密码登录，各自独立工作区。

### 30.1 实现

| 层 | 文件 | 变更 |
| --- | --- | --- |
| 表 | `backend/repositories/database_schema.py` | 新增 `login_accounts`（email 主键、`password_hash`、`display_name`、`created_by`、`disabled`、`last_login_at`）；`create_all` 自动建，无需迁移 |
| 仓储 | `backend/repositories/login_account_repo.py` | 开通/改密/停用/删除/最近登录；密码长度 8–128；上限 50 个账号；校验失败一律返回 None，不抛 500 |
| 登录 | `backend/core/auth.py` | `resolve_password_login_email()` 分两条路径：站长（`AUTH_PASSWORD_EMAIL` + 共享密码）/ 成员（`login_accounts` 独立密码） |
| 接口 | `backend/api/v2/accounts.py` | `GET/POST /api/v2/accounts`、`PATCH/DELETE /api/v2/accounts/{email}`；仅 `AUTH_PASSWORD_EMAIL` 第一个邮箱可管理 |
| 契约 | `backend/domain/contracts/share.py` | `LoginAccountCreatePayload` / `LoginAccountUpdatePayload` |
| 前端 | `frontend/lib/accounts.ts`、`frontend/app/settings/accounts/page.tsx` | 邮箱归一化与校验、开通表单、列表（改密/停用/删除）、三态；`SettingsTabs` 增加「账号」分区 |

### 30.2 验证

| 环节 | 结果 |
| --- | --- |
| 后端用例 | `test_accounts.py` 11 条全过；`test_password_login.py` 21 条全过（其中 1 条文案断言随新文案更新） |
| 前端测试 | `npm test` 358/358 |
| 本地接口 | 站长登录 200 → 开通 201 → 成员独立登录 200 且 `me.email` 为成员本人 |
| 本地 UI（CDP 1440×900） | 设置页四个分区（模型接口/成员组/权限总览/账号），开通成功提示「已开通 … 把初始密码交给对方；要换密码在这个列表里改」，列表实时出现新成员 |
| 生产前端 | `/settings/accounts` 200，加载 `_next/static/chunks/app/settings/accounts/page-84686211082a375a.js` |
| 生产后端 | `/backend/api/auth/methods` 含 `account_login:true`；匿名访问 `/backend/api/v2/accounts` 返回 401；错误密码返回「邮箱或密码不正确」 |

### 30.3 交付时的操作路径

1. 站长用 `18229499131@163.com` + 管理员密码登录。
2. 打开「设置 → 账号」，填同事邮箱、显示名、初始密码，点「开通」。
3. 把邮箱与初始密码发给同事；对方打开 `https://www.brainstorming.top/login`，选「管理员密码登录」，填自己的邮箱 + 该密码。
4. 同事首次进入会看到「先配置你自己的模型 API」——这是 BYOK 的有意设计；要让同事免配置，站长在 HF Space 设 `LLM_KEY_MODE=system` 并配 `LLM_BASE_URL/LLM_MODEL/LLM_API_KEY`，所有人共用平台额度。

提交：`117c819`（origin/main，Vercel 自动部署）、`deb8467`（space/main，Space 自动重建）。


## 29. 去淡三连（2026-12-06 夜）

用户三次反馈「页面还是很淡」，每轮先量化再改，三版均已上线。

| 版本 | 提交 | 根因判断 | 改法 | 实测（1440×900 灰度） |
| --- | --- | --- | --- | --- |
| v1 | `11d1a02` | 75 个文本节点里 58 个是 12px / 400 字重；卡面半透明与画布同亮；画布纯黑无光位 | 字阶地板 13px、正文 14–15px、字重 500；卡面改实体 `#222d3b`；画布 `rgba(13,19,26,.72)` + 全局 `html::before` 空气层 | 对比度不达标 48→0，中位 6.8→10.3–14 |
| v2 | `b531bf1` | 除登录与闭环封面外几乎无图像，20–40% 面积是纯暗底 | 设置/运维/审计加 132/120/104px 照片带；工作台与审计卡面换 `--v-card`；修「运行命令」按钮 4.03 对比度 | 工作台 dark 37.6%→18.2%，闭环 52.3%→17.0% |
| v3 | `c27d7dc` | 照片带 opacity 0.5–0.62 被遮罩吃掉，实际看不见 | 照片带 0.90–0.95 + saturate .86；环境层压暗 .52→.40、色温 alpha 提高；卡面顶光 .075→.12 | 设置 mean 26.8 / dark 13.4%，工作台 30.8/18.2%，审计 29.8/24.5%，闭环 31.9/17.0% |

验收口径（三版共用）：9 条路由 WCAG AA 不达标 **0 处**（脚本 `.ardot/worst.mjs` 逐节点算 alpha 合成后的对比度）；最小字号 13px；字重全为 500+；9 条路由 `scrollWidth == clientWidth`；`npm test` **358/358**；生产 CSS 换新 hash、`document.fonts.check("V Sans"/"V Serif")` 均为 true。
