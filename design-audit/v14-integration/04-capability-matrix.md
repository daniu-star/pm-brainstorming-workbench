# 功能清单对照表（验收口径）

> 用途：逐条回答验收项「功能清单逐条对照无遗漏」。
> 证据类型：`code` = 源码定位；`api` = 探针返回；`ui` = CDP/Playwright 实测；`test` = 自动化测试。
> 生成时间：2026-12-04 · 基于 3101 端口构建 + 8001 后端（`local_ui_review.db` 副本）

## 一、入口与流程（验收项 1–3）

| # | 能力 | 前端落点 | 后端端点 | 证据 | 状态 |
|---|---|---|---|---|---|
| 1 | 登录（邮箱验证码 / 管理员密码双路径） | `frontend/app/login/page.tsx` | `POST /api/auth/email/code`、`/email/verify`、`/password`、`GET /me` | ui：密码登录后进入 `/` 成功；api：`/backend/api/auth/methods` 200 | 通过 |
| 2 | 落地页与创建会话 | `frontend/app/page.tsx`（`handleCreate` → `createSession` → `/session/{id}`） | `POST /api/session` | ui：新建会话 `5ce5b614b14147fa8ccab2e193d938ca` 成功跳转 | 通过 |
| 3 | 工作台（画布 + 对话 + 阶段轨） | `frontend/app/session/[id]/page.tsx`、`components/canvas/CanvasPanel.tsx`、`components/chat/ChatPanel.tsx` | `POST /api/brainstorm/message`（SSE）、`GET /api/v2/sessions/{id}` | ui：真实会话 `8ba21610588e4e42a38d59f18857c23f` 渲染，阶段轨「推演」高亮 | 通过 |
| 4 | 专家审计（提问 → 回答 → 报告） | `app/session/[id]/audit/page.tsx` + `components/audit/AuditViews.tsx` + `DimensionRail.tsx` | `POST /api/v2/audits`、`/audits/{id}/answers`、`GET /audits/{id}` | ui：审计页 200、六维栏 6 行；test：`report-cover-render` 3 例 | 通过（报告分支为 SSR 证据） |
| 5 | 闭环工作室（轮次 / 产物 / 评分卡） | `app/session/[id]/loop/page.tsx` + `components/loop/LoopViews.tsx` | `GET /api/v2/sessions/{id}/loops`、`GET /api/v2/loops/{loopId}`、`POST /loops/{id}/sandbox-runs` | ui：有数据闭环页读出「第 1/3 轮 · 88/100 通过 · 时间线 5/5」；api：越权取他人闭环返回 403 | 通过 |
| 6 | 设置三页（模型 / 团队 / 权限） | `app/settings/{llm,team,access}/page.tsx` + `SettingsTabs.tsx` | `GET/PUT /api/v2/llm-config`、`/groups`、`/access` | ui：三页 200、分区栏三项、无溢出 | 通过 |
| 7 | 运维健康页 | `app/ops/page.tsx` + `lib/ops.ts` | `GET /health/detail` | api：`view:full`、`status:degraded`（2 任务积压）；ui：ops 页 200 | 通过 |
| 8 | 面试页（摄像头 / 追问） | `app/session/[id]/interview/page.tsx` + `InterviewCamera.tsx` | `POST /api/interview/start`、`/respond` | ui：页面 200、无 JS 异常、无溢出 | 通过（媒体采集未真机） |
| 9 | 营销页 | `app/product/page.tsx` | —（静态） | ui：200、hero 图像带渲染 | 通过 |

## 二、P0 交互（`02-frontend-map.md` 12 项）

| # | 能力 | 证据 | 状态 |
|---|---|---|---|
| P0-1 | 语音输入（STT） | `hooks/useSpeechRecognition.ts` + `InputBox` + `InterviewInput`；`GET /api/voice/capabilities` 200；伪设备下 `getUserMedia` 拿到 `audio:live` 音轨 | 设备与接口通过，转写待配 STT key |
| P0-2 | TTS 播报 | `InterviewView`（`isPlayingAudio`/`speak`）+ `lib/audio.ts` | 未真机 |
| P0-3 | 摄像头与 gaze 采集 | `InterviewCamera.tsx`；伪设备（`--use-fake-device-for-media-stream`）点击「同意并开启摄像头面试」后 `<video>` 出现、`videoWidth 640 / readyState 4`，页面切到「AI 审计专业通话 · 连接稳定 31ms」 | **通过（伪设备真机）** |
| P0-4 | 画布生成与确认决策 | `CanvasPanel.tsx`（`CanvasV2`/`confirm_decision`/`generateCanvas`） | 结构通过 |
| P0-5 | 问题证据收集 | `EvidenceForm.tsx` → `AuditViews` → `sessionCommands.addEvidence` | 结构通过 |
| P0-6 | 简报版本冲突 | `BriefCard.tsx`（`VERSION_CONFLICT`）+ `lib/briefDraft.ts` | 结构通过 |
| P0-7 | 共享与成员组 | `SharePanel.tsx` + `lib/teamGroups.ts` + `canManageShares` | 结构通过 |
| P0-8 | 配额展示 | `QuotaMeter.tsx` + `QuotaBadge.tsx`；`GET /api/v2/quota` 200 | 通过 |
| P0-9 | 审计问答与报告 | `AuditViews.tsx` 三个视图 + `DimensionRail` | 通过 |
| P0-10 | 沙盒推演与评分卡 | `SandboxPanel.tsx` + `LoopViews.tsx` + `ScorecardView`；`GET /api/v2/sandbox` 200（python/node、20s） | 通过 |
| P0-11 | 运维监控 | `app/ops/page.tsx` + `lib/ops.ts` | 通过 |
| P0-12 | 导出 gaze 文件 | `lib/proctor-gaze/exportGazeFile.ts` | 未真机（依赖下载手势） |

小计：12 项中 **7 项通过**（含接口或真渲染证据）、**5 项结构在位待真机**（P0-1 录音、P0-2、P0-3、P0-12）。

## 三、契约与红线

| 项 | 结论 | 证据 |
|---|---|---|
| 后端零改动 | 成立 | `git status --porcelain backend` = 0 行 |
| 逻辑删除 = 0 | 成立 | `git diff` 中 `api<`/`fetch(`/`useSessionStore(`/`export function`/`sendCommand` 等符号删除 0 处；19 处命中全是样式行 |
| 路由可达 | 12/12 | 全量扫描：`over=false`、`small=0`、4xx/5xx 0、JS 异常 0 |
| 测试 | 342/342 | `npm test`（含 pages-render 与新增 report-cover-render） |
| 错误体一致 | 成立 | `/backend/api/health` 返回 `{"error":{"code":"UNAUTHENTICATED",…}}` 与后端同构 |

## 四、明确未完成

1. TTS 播放、摄像头与 gaze 采集、导出下载：依赖浏览器媒体权限或用户手势，headless 覆盖不到，需真机点一遍。
2. 字体未自托管：`fonttools` 取包失败，本机虽有 `NotoSansSC-VF` / `NotoSerifSC-VF`，无法子集化。
3. 业务页图像仅覆盖登录页与产品页；工作台、审计、闭环、设置仍为纯色面板。
4. 报告封面只有 SSR 级证据，浏览器截图仍缺（测试库无已完成审计数据）。
