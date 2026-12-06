# 02 · 前端功能地图（frontend/ 只读审计）

> 审计对象：`frontend/`（Next.js 14 App Router + React 18 + zustand 5 + Tailwind 3）。
> 审计方式：逐文件只读通读 + 导出/副作用定点核对，全部结论带 `文件:行号`；未读到实现的地方显式标注「未逐行核对」。
> 本文件不含任务问答，只描述现状。

## 0. 代码规模与阅读口径

| 目录 | 文件数 | 行数 | 说明 |
| --- | --- | --- | --- |
| `frontend/app/` | 15 个 `.tsx` + 2 个 `.css` | 4296（tsx） | 路由页 + layout/error/loading/not-found |
| `frontend/components/` | 38 个 `.tsx` | 7121 | 其中 `icons/index.tsx` 为图标库 |
| `frontend/lib/` | 43 个 `.ts` | 8665 | 传输层、纯函数视图层、proctor-gaze 子包 |
| `frontend/store/` | 8 个 `.ts` | 3014 | 单一 zustand store + 7 个抽出的工厂模块 |
| `frontend/hooks/` | 1 个 `.ts` | — | `useSpeechRecognition.ts` |
| CSS | `app/globals.css` 353 行、`app/theme.css` 331 行 | 684 | `globals.css:1` `@import "./theme.css"` |

- Tailwind 主题色：`frontend/tailwind.config.ts:4-33`（`dark-900/800/700/600`、`brand-300..900`、`accent-cto/designer/ops/user/interviewer`）；`content` 只扫描 `./app/**` 与 `./components/**`（:5-8），`lib/store` 内的类名不会被打包（当前 lib 不产生类名，属于潜在坑）。
- 设计 token 双轨：`frontend/app/globals.css:5-12` 定义 `--bg-primary/--bg-secondary/--bg-tertiary/--text-primary/--text-secondary/--border-color`；`frontend/app/theme.css:15-32` 另定义 `--v-line/--v-t1/--v-dim/--v-teal-lit/--v-sage` 等。**新组件（审计页 / Loop / 面试）全部用 `--v-*`，旧组件（Landing / Chat / Canvas legacy）用 `--bg-*` 与 Tailwind 色**，这是重构时最先要合并的东西。
- 全局动画与工具类：`globals.css:22-28` `@font-face Inter`、:48 `.bg-mesh`、:55 `.bg-grid`、:62 `.bg-dots`、:68 `.landing-shell`、:94 `.command-panel`、:112 `.command-scan`、:124 `.hero-reveal`、:133 `.product-cinema`、:139 `.film-frame`、:173 `.audit-stage`、:193 `.audit-avatar-ring`、:197 `.audit-wave-bar`、:221 `.streaming-cursor`、:237 `.msg-enter`、:252 `.typing-dot`、:304-328 滚动条、:310-315 `@media (hover:none) .touch-reveal`、:330-339 `prefers-reduced-motion` 兜底。

## 1. 路由表

Guard 语义（先读这两处，表中「受保护 / 受拦截」都指此）：

- `frontend/components/auth/AuthGate.tsx:10` `PUBLIC_PATHS = new Set(["/login","/product"])`；:14 模块级 `authVerified` 缓存；:40-42 `GET /api/auth/me` 5s 超时；:50-54 401 → toast「登录已过期，请重新登录」+ `router.replace('/login?next=…')`；:55-64 网络/服务端错误先放行；:73-82 未授权时渲染「正在验证登录状态…」。
- `frontend/lib/llmConfig.ts:69` `GATE_ALLOWED_PATHS = ["/login","/product","/settings/llm"]`；:83-92 `gateState()`：白名单 → `bypass`；读取失败 `failed` → `bypass`（:89，避免一次抖动锁死应用）；配置未拿到 → `loading`；`requires_config` → `blocked`。
- `frontend/app/layout.tsx:16-34` 装配顺序：`ToastProvider` → `ConnectionBanner` → `AuthGate` → `LlmConfigGate` → 页面。

| 路由 | 文件 | 行数 | AuthGate | LlmConfigGate | 页面职责 | 依赖组件 |
| --- | --- | --- | --- | --- | --- | --- |
| `/login` | `frontend/app/login/page.tsx` | 408 | 公开（`AuthGate.tsx:10`） | 白名单绕过（`llmConfig.ts:69`） | 邮箱验证码 / 密码双模式登录，支持 `?next=` 回跳 | 无业务组件；`Suspense` 包裹（:402-408，因 `useSearchParams`） |
| `/product` | `frontend/app/product/page.tsx` | 280 | 公开 | 白名单绕过 | 纯营销长页（服务端组件，零请求） | 无；自绘 `film-frame` 假仪表盘（:123-183） |
| `/` | `frontend/app/page.tsx` | 302 | 受保护 | 受拦截 | 落地页 + 创建会话入口 | `HistoryDrawer`（`dynamic(...,{ssr:false})` :23-26、渲染 :104）、`NavButtons`(:99)、`icons`；**本页不引用 `Header`**（:19 只 import `NavButtons`） |
| `/session/[id]` | `frontend/app/session/[id]/page.tsx` | 294 | 受保护 | 受拦截 | 三栏工作台：画布 + 简报 + 群聊；审计/Loop 入口条 | `Header`(:142)、`HistoryDrawer`(:143)、`SharePanel`(:162-169)、`CanvasPanel`(:263-269)、`BriefCard`(:273)、`ChatPanel`(:275) |
| `/session/[id]/audit` | `frontend/app/session/[id]/audit/page.tsx` | 769 | 受保护 | 受拦截 | 六维审计：发起 / 逐题作答 / 结束·取消 / 报告 / 失败恢复 | `AuditViews` 8 个子视图（:46-55）、`AuditUiKit`（:36-45）、`ShieldIcon`(:35) |
| `/session/[id]/interview` | `frontend/app/session/[id]/interview/page.tsx` | 245 | 受保护 | 受拦截 | 语音面试频道 + 摄像头监考 + 结束导出 | `InterviewView`(:220-226)、`InterviewCamera`（经 `InterviewView` :204-206）、`HistoryDrawer`(:228) |
| `/session/[id]/loop` | `frontend/app/session/[id]/loop/page.tsx` | 632 | 受保护 | 受拦截 | 五阶段闭环工作室：启动 / 轮次回看 / 决策 / 沙盒 | `StartLoopBar`、`DecisionBar`、`LoopSummary`、`RoundSwitcher`、`StageTimeline`、`ArtifactPanel`、`RoundComparisonBar`、`SandboxPanel`（:22、:60-71） |
| `/settings/llm` | `frontend/app/settings/llm/page.tsx` | 48 | 受保护 | **白名单绕过** | BYO 模型 Key 配置 + 额度仪表 | `LlmConfigForm`(:30)、`QuotaMeter`(:33) |
| `/settings/access` | `frontend/app/settings/access/page.tsx` | 272 | 受保护 | 受拦截 | 我创建的 / 共享给我的 / 我的成员组；唯一写动作「退出共享」 | 内部 `OwnedCard` 等（:236-272） |
| `/settings/team` | `frontend/app/settings/team/page.tsx` | 311 | 受保护 | 受拦截 | 成员组 CRUD（建组 / 加人 / 改角色 / 移除 / 删组） | 内部组件 |
| `/ops` | `frontend/app/ops/page.tsx` | 267 | 受保护 | 受拦截 | 运维健康页：只读聚合 `/health/detail` | `lib/ops.ts` 纯函数 + 本地 `Badge/Card/RowTable`（:49-93） |
| 全局 | `frontend/app/error.tsx` 45、`loading.tsx` 15、`not-found.tsx` 22 | — | — | — | 异常 / 加载 / 404 兜底 | 无 |

> 事实性提醒：`/ops`、`/settings/access`、`/settings/team` 不在 `GATE_ALLOWED_PATHS` 里，**未配置模型 Key 的账号看不到运维页与权限页**（`llmConfig.ts:69,88-91`）。这是当前行为，不是猜测。

---

## 2. 组件契约

约定：`props` 后括号内为该组件的 `文件:行号`；「副作用」只列实际存在的请求 / 定时器 / SSE / 媒体采集。

### 2.1 `components/` 根级（全局壳层）

| 组件 | 签名 | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `Header()`（`components/Header.tsx:22`） | 无 props | store `phase/v2Phase/sessionId/toggleHistory`（:23） | 无；logo 链接 `aria-label="PM Brainstorm 首页"`（:35） |
| `HistoryDrawer({isOpen,onClose})`（:36；接口 :9-11） | `isOpen: boolean; onClose: () => void` | store `historySessions/historyLoading/historyError/fetchHistory`（:38） | `Escape` 关闭（:72-78）、打开后 `requestAnimationFrame` 聚焦抽屉（:70）、删除会话（错误条 `role="alert"` :121、按钮 `aria-label="删除会话：…"` :214）、跳 `/`(:165) 与 `/session/{id}`(:187)、「重新读取」→ `fetchHistory()`(:153) |
| `NavButtons({currentPage,sessionId,onToggleHistory})`（:17；接口 :11-15） | `currentPage: "landing"\|…; sessionId: string\|null; onToggleHistory?: () => void` | store `isStreaming`(:19)、`v2Phase`(:20) | 6 个入口：历史(:47-49)、新对话(:56-58)、专家审计(:66-69，受 `auditBlocked`)、模型设置(:88)、团队工作区(:97)、权限总览(:106)、退出登录(:114-116) |
| `Toast`（`components/Toast.tsx`） | 导出 `ToastKind`(:14)、`ToastApi`(:22)、`toast`(:34，`success/error`)、`useToast()`(:39)、`ToastProvider({children})`(:45) | 无 | 全局 `role="status"`(:77) 提示条 |

### 2.2 `components/auth/`

| 组件 | 签名 | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `AuthGate({children})`（:20） | `children: React.ReactNode` | `api('/api/auth/me')`、`toast`、`router` | 见 §1 Guard；另有 `resetAuthVerification()`(:16) 供登出后清缓存 |
| `LlmConfigGate({children})`（:16） | 同上 | `getLlmConfig()`、`gateState()` | 读配置；`bypass` 渲染黄色横幅 + 「重试读取」(:84-105)、`loading` 渲染「正在检查模型配置…」(:107-116)、`blocked` 渲染「先配置你自己的模型 API」+ `/settings/llm` 链接(:118-145)；401 静默(:37-41) |

### 2.3 `components/llm/`

| 组件 | 签名 | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `LlmConfigForm({onSaved})`（:22；`onSaved?: (view: LlmConfigView) => void` :19） | 见左 | `lib/llmConfig.ts:44-66`（`getLlmConfig/saveLlmConfig/deleteLlmConfig/testLlmConfig`） | 挂载读配置(:40)、读失败「重试」(:164)；4 个字段：接口地址 `aria-label="模型接口地址"`(:182，placeholder 取 `defaults.base_url` :186)、模型名(:194-198)、API Key（已配置时 placeholder「已保存 sk-…，如需更换请重新粘贴」:208-213)、`aria-label="关闭推理模型的思考过程"`(:221)；「清除」(:241) |

### 2.4 `components/canvas/`（画布：v2 投影 + legacy 增量）

| 组件 | 签名 | 依赖 store/lib | 副作用 |
| --- | --- | --- | --- |
| `CanvasPanel()`（:485，无 props） | — | store `legacyMode` → `CanvasV2` / `CanvasLegacy`（:485-488） | 无请求；`refreshCanvas()` 由子组件触发 |
| `CanvasV2()`（内部，:306-409） | — | store `canvas/canvasLoading/productVersion/isStreaming/refreshCanvas/stateWarnings/clearStateWarnings`（:307-315）、`AiGeneratedBadge`、`errorMessage/isApiError`、`decisionActionGate` | 「重试」→ `refreshCanvas(version)`（:335-359）；`stateWarnings` 黄条可关闭（:361-373）；空态三分支（:377-393） |
| `DecisionNodeAction({node})`（内部，:94-209） | `node: CanvasNode` | `productState.decisions`、`sendCommand("confirm_decision")`、`reloadSession()` | **画布上确认决策的唯一入口**：`decisionActionGate` 控可见/可用（:113-118）；多方案 `<select>`（:171-188）；按钮「确认决策 / 复核并确认」（:189-205）；`VERSION_CONFLICT` → toast + `reloadSession()`（:129-156） |
| `CanvasNodeCard({node,root?})`（内部，:211-278） | `node: CanvasNode; root?: boolean` | `NODE_KIND_META/NODE_STATUS_LABELS`（:37-74）、`sourceCount`（:76-85） | 无；`speculative` 判定 `model_speculation===true \|\| sourceCount===0`（:220） |
| `CanvasLegacy()`（内部，:415-483） | — | `CanvasToolbar`、`PipelineView`、`generateCanvas()` | 「生成画布」按钮（:448-462）；有树时渲染 `PipelineView`（:477-482） |
| `CanvasToolbar()`（:5，无 props） | — | store `canvasTree/generateCanvas/isStreaming/isGeneratingCanvas`（:6） | 「重新生成」`aria-label="重新生成画布"`(:35-49)；仅 legacy 使用 |
| `PipelineView({tree})`（:12） | `tree: FeatureTree` | `PipelineCard`、`PipelineArrow` | 无；仅 legacy |
| `PipelineCard({branch})`（:15） | `branch: CanvasBranch`；**声明了 index/total 但函数签名只解构 `branch`**（:15） | 头像 + 类型配置 | 无；`MAX_VISIBLE_LEAVES=5`(:7)，溢出「+N 条更多」(:55-57) |
| `PipelineArrow()`（:1，无 props） | — | — | 无；纯内联 SVG |

### 2.5 `components/brief/`

| 组件 | 签名 | 依赖 store/lib | 副作用 |
| --- | --- | --- | --- |
| `BriefCard()`（:56，无 props） | — | store `productState/productVersion/sessionView/legacyMode/sendCommand/reloadSession`；`lib/briefDraft.ts`（:5-13）；`contracts BRIEF_FIELDS/BRIEF_FIELD_LABELS/BRIEF_REQUIRED_FIELDS`（:14-18） | 版本变化时保留本地草稿并提示（:88-97）；三个命令 `confirm_brief / skip_clarification / revise_brief`（:164-243）；`VERSION_CONFLICT` → toast + `reloadSession()`；UI 见 §4.2 |

### 2.6 `components/chat/`

| 组件 | 签名 | 依赖 store/lib | 副作用 |
| --- | --- | --- | --- |
| `ChatPanel()`（:12，无 props） | — | store 多字段（:28）；`lib/chatNotices.ts`（`latestChatFailure/latestPartialBrainstormRun/displayChatError/queuedRunHint`） | **`setInterval(5000)`** 刷新排队计时（:95）；错误条 `role="alert"`(:159) + 关闭(:174-175) + 「重试脑暴」(:166)；失败重发(:191) / 放弃 `aria-label="放弃重试"`(:197-198)；部分失败条 `role="status"`(:209) + 「重试失败专家」(:221) + 关闭(:228-229)；「开始讨论」(:242) |
| `MessageList()`（:63，无 props） | — | store `messages/messagesBySession/messagePages/earlierLoading/loadEarlierMessages/currentSessionId/isStreaming/streamingContent/streamingRole/streamingMessageId`（:64-75） | 自动滚底 `scrollIntoView({behavior:"smooth"})`(:137-139)；v2/legacy 双源（:82-114，v2 过滤 `sender_kind==="system"` :99）；流式占位「同 id 替换而非追加」（:116-119）；「加载更早」(:196) |
| `MessageBubble({message,isStreaming})`（:14；`Props` :9-13） | 见左 | — | 无（单条消息渲染） |
| `InputBox()`（:11，无 props） | — | store（:27）；`useSpeechRecognition` | Enter 发送（:45、:173）；`skipCoach`(:80)；`generateCanvas`(:93)；跳审计(:101)；恢复全员(:128-130)；错误条(:142)；麦克风(:182-184)、发送(:194) |
| `RoleSelector()`（:7，无 props） | — | store `isStreaming/targetRole/setTargetRole`(:8) | 选角色(:24,:34)、全员(:49,:57，`aria-label` 标注当前定向) |
| `InterviewBanner()`（:7，无 props） | — | store `phase/v2Phase/startInterview/isStreaming`(:8) | 「开始面试」按钮(:26) |
| `VoiceToggle({mode,onChange})`（:8；`VoiceToggleProps` :3） | `mode: "text"\|"voice"; onChange: (m) => void` | — | 文字(:12-18) / 语音(:24-30) 两个 tab |

### 2.7 `components/interview/`（P0：语音 + TTS + 摄像头）

| 组件 | 签名 | 依赖 store/lib | 副作用 |
| --- | --- | --- | --- |
| `InterviewView({showCamera=false,onSkipCamera,onProctorSession,onEndInterview})`（:33） | 见左（:34-47 附近） | store `messages/interviewMode/isStreaming/setPlayingAudio/isPlayingAudio/coveredDimensions`（:48-49）；`playTTS`(lib/audio.ts:5)；`apiUrl` | **每 30s `fetch("/api/voice/capabilities")` 测 RTT**（:82-111，>300ms 网络较差 / ≥100ms 连接一般 / 非 ok 连接中断）；**TTS 生命周期**（:119-151）：voice 模式取最后一条 assistant 消息、前 100 字去重、`setPlayingAudio(true)` → `playTTS` → cleanup，失败 `setTtsNotice("语音播放失败，请阅读文字")` |
| `InterviewHeader({onEndInterview})`（:9） | `onEndInterview: () => void` | store `sessionId/interviewMode/setInterviewMode/toggleHistory`（:15） | 返回工作台链接、`VoiceToggle`(:42)、「结束面试」`aria-label="结束面试并返回工作台"`、`NavButtons`(:42-56) |
| `InterviewInput({isPlayingAudio=false})`（:8） | `isPlayingAudio?: boolean`（:11-12） | store `answerInterview/interviewMode/isStreaming`(:15)；`useSpeechRecognition()`(:16-28) | 文字 textarea `aria-label="回答审计官问题"` + Enter 发送（:49-63）+ 发送按钮(:64-72)；语音：转写卡（engine「AI 高精度转写」/「浏览器实时识别」）、麦克风按钮（`disabled={!isSupported\|\|status==="requesting"\|\|isPlayingAudio}` :120-133）、剩余 ≤10s 倒计时(:113-117)、发送转写(:135-145) |
| `InterviewCamera({onSkipCamera,onSessionReady})`（:63；props :66-71） | `onSkipCamera?: () => void; onSessionReady?: (s: ProctorSession\|null) => void` | `import("@/lib/proctor-gaze")`（:198）；`createProctorSession`(:201-212)、`syncOverlayCanvas/drawDebugOverlay`(:142-149) | **`getUserMedia` 全链路**（:182 能力检查、:201-244 启动、:215 `session.start()`、:228-238 轨道 ended 监听）；rAF 叠加层循环（:134-170）；校准计时（:152-164，`CALIBRATION_SECONDS=3`）；错误映射（:40-61）；重试(:327-334)；降级「继续仅文字面试」(:336-344)；放大/还原(:284-290)；状态徽标(:350-357)、校准提示(:360-364)、采集参数/CPU 回退提示(:372-381) |

### 2.8 `components/audit/`

`AuditUiKit.tsx`（120 行）：`BTN_PRIMARY`(:17)、`BTN_BRAND_SM`(:21)、`BTN_SECONDARY`(:25)、`BTN_GHOST`(:29)、`BTN_GHOST_DANGER`(:33)、`BTN_AMBER`(:37)、`BTN_AMBER_LG`(:41)、`BTN_DANGER`(:45)、`BTN_DANGER_LG`(:49)、`LINK_BTN`(:53)、`LINK_BTN_LG`(:57)、`TEXTAREA_CLASS`(:61)、`CARD_ERROR`(:65)、`CARD_AMBER`(:69)、`Chip({text,className})`(:76)、`Section({title,children})`(:86)、`EmptyHint({text=NOT_GENERATED})`(:96)、`Spinner()`(:101)、`StringList({items})`(:107)。

| 组件 | 签名（props 逐项行号） | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `ReportView`（:56） | `audit: NormalizedAudit`(:61)、`onRestart?: () => void`(:62)、`restarting?: boolean`(:63) | store `addEvidence/hydrateAuditById`(:67-68)；`EvidenceForm`；`toast` | 无自动请求；「补充来源」展开 `EvidenceForm`（:137-169），提交后 `addEvidence` → `hydrateAuditById` → toast（:149-167）；「重新审计」(:97-109) |
| `QuestionHistory`（:225） | `audit: NormalizedAudit`(:229)、`messages: readonly {id;content}[]`(:230) | — | 无；逐题与回执列表 |
| `ContinuationNotice`（:270） | `busy: boolean`(:275)、`onRetry`(:276)、`onEnd`(:277) | — | 无；「重试继续 / 结束审计」 |
| `CurrentQuestionCard`（:306） | `audit`(:313)、`submitting: boolean`(:314)、`onSubmit: (value) => Promise<void>`(:315)、`onRetry`(:316)、`onEnd`(:317) | `validateAnswerInput/resolveAnswerText`(lib/auditViewErrors.ts:26,51) | 无；textarea `placeholder="用你自己的话回答这个问题（1–8000 字）"`(:378) |
| `AuditEntrySection`（:412） | 13 个 props（:426-437）：`entryState/auditId/sessionId/hasSessionView/sessionLoading/expectedProductVersion/auditLoading/starting/onReloadAudit/onReload/onStart/onReloadSession` | `AuditEntryState`(lib/auditViewErrors.ts:197-221) | 无；含「重新加载审计」(:449)、返回工作台(:468)、「重新读取」(:471)、「开始审计」(:492)、「重新加载会话」(:504) |
| `AuditFailureCard`（:527） | `auditFailure`(:533)、`sessionId`(:534)、`onRetry`(:535)、`disabled`(:536) | `AuditFailureRecoveryState` | 无；失败原因 + 重试(:545) + 返回工作台(:548) |
| `AuditStepFailureCard`（:557） | `stepFailure`(:563)、`sessionId`(:564)、`onRetry`(:565)、`disabled`(:566) | `AuditStepFailureState` | 无；同上（:575,:578） |
| `ClosingRecoveryCard`（:587） | `visible`(:595)、`closingRecovery`(:596)、`failureText: string\|null`(:597)、`sessionId`(:598)、`onRetry`(:599)、`disabled`(:600) | `ClosingRecoveryState` | 无；收尾超时/失败的重试入口(:613) |

### 2.9 `components/loop/`

`LoopUiKit.tsx`：`TONE_TEXT`(:17)、`TONE_CHIP`(:25)、`TONE_DOT`(:33)、`TONE_BAR`(:41)、`BTN_PRIMARY`(:49)、`BTN_SECONDARY`(:51)、`BTN_AMBER`(:53)、`BTN_DANGER`(:55)、`INPUT_CLASS`(:57)、`Badge({text,tone})`(:64)、`Section({…})`(:74)、`EmptyHint({text})`(:106)、`StringList({items,emptyText})`(:110)、`Spinner()`(:123)、`ProgressBar({percent,tone})`(:129)。

`LoopArtifactViews.tsx`（产物视图，P0）：`FeatureTable({features})`(:47)、`MvpSpecView({spec})`(:86)、`ChecksTable({checks})`(:131)、`ValidationView({validation})`(:162)、`PrototypeView({prototype})`(:180)、`TestReportView({report})`(:240)、`ScorecardView({card})`(:307)。

| 组件 | 签名（行号） | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `StartLoopBar`（`LoopBars.tsx:39`） | `busy`(:44)、`error: string\|null`(:45)、`onSubmit: (values: StartLoopFormValues) => void`(:46)；表单值 `scope: "mvp"\|"optimize"`、`maxRounds`、`targetScore`、`focus`（:32-37） | `contracts.loop` 的 `MIN/MAX_LOOP_ROUNDS`、`LOOP_TARGET_SCORE_*`、`MAX_LOOP_FOCUS_CHARS`（:79-86） | 无；focus `placeholder="这一轮想重点解决什么？…"`(:117)、提交(:127) |
| `DecisionBar`（`LoopBars.tsx:152`） | `snapshot`(:163)、`phase`(:165)、`sessionId`(:166)、`busy: LoopDecisionKind\|null`(:167)、`abortBusy`(:168)、`note`(:169)、`onNoteChange`(:170)、`onDecide`(:171)、`onAbort`(:172) | `decisionAvailability/blockerText/loopErrorText`(lib/loopViewDecisions.ts:44,111,131) | 无；备注 `placeholder="例如：补齐登录态用例后再交付"`(:208)；三个决策 `iterate`(:218)/`ship`(:226)/`stop`(:234)；中止(:263) |
| `LoopSummary({snapshot,round,isCurrent})`（`LoopViews.tsx:86`；props :91-93） | 见左 | `contracts.loop`、`loopView` 标签 | 无 |
| `RoundSwitcher({options,onSelect})`（:159；props :163-164） | `options: RoundSwitcherOption[]; onSelect: (ordinal) => void` | `roundSwitcherOptions` | 无；切轮次(:177) |
| `RoundComparisonBar({comparison})`（:196） | `comparison: RoundComparison` | `compareRounds` | 无 |
| `StageTimeline({round})`（:254） | `round: LoopRoundView\|null` | `LOOP_STAGES`/`LOOP_STAGE_STATUSES` | 无 |
| `HistoricalArtifactView({kind,payload})`（:313；props :317-318） | 见左 | `LoopArtifactViews` | 无；历史轮回看只读 |
| `ArtifactPanel({snapshot,round,loopId,isCurrent})`（:327；props :333-336） | 见左 | `getLoopRound/getLoopArtifact`(lib/api.ts:315,326)、`artifactTabs/defaultArtifactTab`(lib/loopViewDecisions.ts:163,183) | **按需请求产物**（:367-400）：`isLiveRound = isCurrent && round.ordinal === snapshot.current_round`(:340)；历史轮先 `getLoopRound` 再 `getLoopArtifact`(:379-381)；失败显示错误 + 「重试读取」(:447-455)；tab 重置逻辑(:350-361) |
| `SandboxPanel({loopId,readOnly})`（`components/loop/SandboxPanel.tsx:62`） | `loopId: string; readOnly?: boolean`（:62） | `lib/loopSandbox.ts`：`getSandboxStatus`(:185)、`listSandboxRuns`(:189，limit 20)、`runSandbox`(:200)、`parseCommandLine`(:69)、`checkCommand`(:124)、`sandboxBlockedHint`(:144)、`allowedCommandsText`(:180)、`tailText`(:173) | 挂载拉状态(:84-101) 与最近 20 条运行记录(:103-120)；「运行命令」→ `runSandbox` + 就地插入 receipt(:130-156)；UI：开关/白名单 Badge(:163-172)、**安全声明「进程级隔离，不是安全边界」**(:174-178)、blockedHint(:186-190)、历史只读提示(:192-196)、命令/超时/按钮(:198-231)、将执行预览(:233-238)、运行记录 + stdout/stderr(:251-289) |

### 2.10 `components/share/`、`components/evidence/`、`components/quota/`、`common/`、`system/`、`icons/`

| 组件 | 签名 | 依赖 | 副作用 |
| --- | --- | --- | --- |
| `SharePanel({sessionId,myEmail,onClose})`（:40） | 见左（:41-46） | `lib/shares`（`listShares/addShare/removeShare/withoutSelf/normalizeShareEmail/SHARE_ROLE_LABELS/SHARE_ROLE_HINTS`）、`lib/teamGroups`（`listTeamGroups/applyGroupToSession/applyGroupHint`） | 挂载拉共享列表(:71-73) 与成员组(:75-92，默认选中第一个)；加人(:112-132)、移除(:134-145)、「应用到这个会话」(:94-110)；`aria-label`：会话共享(:148-150)、共享对象邮箱(:165)、共享角色(:167)、关闭共享面板(:152-163) |
| `EvidenceForm({numbers,suggestion,busy,onCancel,onSubmit})`（:32；`EvidenceFormValues` :6-11、`EvidenceFormProps` :13-21） | `numbers: string[]; suggestion?: string\|null; busy?: boolean; onCancel; onSubmit:(values)=>void\|Promise<void>` | — | 无请求（父级提交）；摘录 <8 字报错(:41-47)；四字段(标题/摘录/统计日期/来源链接)（:64-107）；「保存证据 / 保存中…」(:113-129) |
| `QuotaBadge()`（:10，无 props） | — | `getQuota`(lib/quota.ts) | 挂载拉额度(:13-27)，`!view.enabled` 直接 `return null`(:29)——**只有设了上限才出现**；`data-quota-kind`(:47) |
| `QuotaMeter()`（:11，无 props） | — | `getQuota`、`lib/quota` 格式化 | 挂载拉额度(:15-29)、失败文案(:59-61)、两条进度（token / 调用次数(:71-86)）、重置时间(:88)、预占说明(:89-93)、超限说明(:95-100)、不限说明(:101-103) |
| `AiGeneratedBadge({label,title,className})`（:11-19） | `label="AI 生成"`、`title="该内容由模型生成…"`、`className=""` | — | 无；`aria-label="{label}，需人工核对"`(:20-28) |
| `ConnectionBanner()`（`system/ConnectionBanner.tsx:14`） | 无 props | `subscribeRetryNotices`(lib/api.ts:130) | 订阅重试通知(:20)，恢复后延迟 1.5s 收起(:32)，`role="status"`(:47)，文案「连接不稳定（reason），正在自动重试 n/m…」(:53) |
| `icons/index.tsx` | `IconProps`(:?)、20 个图标函数 `:32-122`、`getRoleIcon(role,size)`(:122)、`getRoleAvatar(roleName)`(:140) | `public/avatars/*.svg` | 无 |

---

## 3. 状态与数据层

### 3.1 `store/sessionStore.ts`（582 行，唯一 zustand store）

兼容策略（文件头注释 :1-15）：旧扁平字段 `messages/phase/canvasTree/isStreaming` 保留；v2 数据放按 session/run id 索引的缓存；v2 端点 404/501/网络失败时降级 legacy 并置 `legacyMode=true`。

**state（:308-359，逐字段）**

- legacy：`sessionId`、`phase`(默认 `"define"`)、`messages`、`canvasTree`、`isStreaming`、`streamingRole`、`streamingContent`、`error`、`historySessions`、`historyLoading`、`historyError`、`isHistoryOpen`、`interviewMode`(默认 `"text"`)、`isPlayingAudio`、`targetRole`(默认 `"all"`)、`coveredDimensions`、`lastFailedSend`、`coachTriggeredFor`、`isGeneratingCanvas`
- v2：`currentSessionId`、`generation`、`sessionLoading`、`sessionView`、`v2Phase`、`legacyMode`、`messagesBySession`、`messagePages`、`earlierLoading`、`runs`、`runSnapshots`、`audits`、`productStates`、`productState`、`productVersion`、`canvas`、`canvasLoading`、`canvases`、`errors`、`auditErrors`、`stateWarnings`、`lastEventSeq`、`subscribingRunId`、`activeRunId`、`lastFailedRunId`、`streamingMessageId`、`loops`、`loopId`、`loopLoading`、`loopErrors`

**actions（行号）**

| action | 行号 | 行为 |
| --- | --- | --- |
| `loadSession(id)` | :362（实现 `store/sessionLegacy.ts:345`） | 加载会话；上游 v2→legacy 降级 |
| `sendMessage/sendToCoach/skipCoach/startInterview/answerInterview/sendCommand/cancelRun/retryFailedRun/addEvidence` | :363-371 | 全部来自 `createSessionCommands`（命令层） |
| `abortStream()` | :372 | 只取消本地订阅/流，不调后端 cancel |
| `generateCanvas()` | :374-398 | legacy：`POST /api/canvas/generate` + toast「画布已更新」；v2：仅 `refreshCanvas()` + toast「画布已刷新」 |
| `setPhase/clearError/clearLastFailedSend` | :400-402 | — |
| `fetchHistory()` | :404-415 | `GET /api/session` |
| `toggleHistory()` | :417 | 抽屉开合 |
| `setInterviewMode/setPlayingAudio/setTargetRole/setCoachTriggered` | :419-422 | — |
| `reloadSession()` | :424-428 | 冲突后重载 |
| `loadEarlierMessages()` | :430-471 | `listMessages(beforeSeq, limit 100)`；`hasEarlier` 依据 `next_before_seq != null && earliest > 1` |
| `subscribeRun(runId)` | :473-483 | 同 run 去重；先静默取消旧流 |
| `unsubscribe()` | :485-494 | 取消 SSE |
| `resumeRunSubscription()` | :496-503 | 取 `sessionView.active_run_id ?? activeRunId`——审计页跳转后靠它续订（`audit/page.tsx:113-120`） |
| `refreshCanvas()` | :505-507 | — |
| `hydrateAuditById()` | :509-511 | — |
| `hydrateLoop/hydrateLoopById/startLoop/decideLoop` | :514-517 | — |
| `clearStateWarnings()` | :519 | — |
| `reset()` | :521-580 | `generation+1` 并清空全部缓存（防跨会话串数据） |

**轮询兜底**：`RUN_POLL_INTERVAL_MS = 2_500`、`RUN_POLL_MAX_TICKS = 240`（10 分钟）（:81-82）；`startRunPolling`(:97-132) 置 `isStreaming:false, subscribingRunId:null` 并 `pushWarning("实时连接中断，已切换为轮询同步进度（任务仍在后台执行）")`；超限 `setError("任务仍在后台执行，请稍后刷新页面查看结果")`。去重 `seenEvents: Map<runId,Set<key>>`(:134)、`reconnectAttempts`(:136)、`pushWarning` 只留 5 条（`sessionModel.ts:34`）。

### 3.2 `store/*.ts` 各模块职责

| 模块 | 行数 | 职责 | 关键导出 / 行号 |
| --- | --- | --- | --- |
| `sessionModel.ts` | 362 | 常量、类型、纯映射函数（无状态） | `MAX_WARNINGS`(:34)、`VALID_PHASES`(:36)、`INTERRUPT_MARK`(:37)、`RETRYABLE_ERROR_RE`(:38)、`LOCAL_MESSAGE_PREFIX`(:39)；`mapV2Phase`(:280-292，clarifying→coach / brainstorming→brainstorm / auditing\|audit_completed→interview)、`phaseToStage`(:294-298)、`ROLE_CODE_LABELS`(:300-308)、`mapTargetRole`(:310-325)、`toLegacyMessage`(:327)、`isRunReceipt/isControlReceipt/isStartAuditRecovery`(:336-350) |
| `sessionMessages.ts` | 220 | 消息缓存：分页合并、乐观消息与失败回滚 | `createSessionMessages`(:27)；`syncLegacyMessages`(:45)、`mergeMessages`(:50)、`dropConfirmedLocalMessages`(:64)、`settlePendingOptimistic`(:101)、`rollbackOptimisticMessage`(:130)、`bindOptimisticRun`(:144)、`appendOptimisticUserMessage`(:174，localId = `local-{uuid}`) |
| `sessionCommands.ts` | 443 | 命令派发与回执落库 | `createSessionCommands`(:86)；`applyReceipt`(:91-168，三类回执：StartAuditRecovery / ControlReceipt / RunReceipt)、`dispatchCommand`(:170+，`expected_session_version` 缺省取 `sessionView.session_version`，失败回滚乐观消息 + `isStreaming:false`) |
| `sessionHydration.ts` | 329 | 加载簇：产品状态 / 画布 / 消息分页 / 审计 / 闭环快照 | `createSessionHydration`(:41)；`refreshCanvas`(:56)、`hydrateProductAndCanvas`(:161)、`hydrateProductStateOnly`(:199)、`hydrateMessages`(:219)、`hydrateAudit`(:252)、`fetchLoop`(:277)、`refreshMessage`(:310) |
| `runStream.ts` | 513 | Run 事件流（SSE）→ 状态、快照收尾、重连、轮询兜底 | `createRunStream`(:68)；`updateRunState`(:97)、`statusForEvent`(:112)、`handleRunEvent`(:131)、`parseSnapshotMessages`(:307)、`finalizeRun`(:335)、`reconnectRun`(:422)、`openRunStream`(:464) |
| `sessionLegacy.ts` | 433 | 旧流式通道（SSE 事件、增量画布、旧会话加载与降级） | `createSessionLegacy`(:51)；`joinedStreamingContent`(:59)、`handleSSEEvent`(:92)、`handleDone`(:208)、`handleError`(:231)、`startLegacyStream`(:239)、`hydrateFailedRun`(:262)、`hydrateV2`(:296)、`hydrateLegacy`(:321)、`loadSession`(:345)、`resetStreams`(:410)、`abortStream`(:418) |
| `sessionLoop.ts` | 134 | 闭环动作簇：快照落库、按 id 拉取、启动、决策 | `createSessionLoop`(:46) |

### 3.3 请求封装：`lib/api.ts` + `lib/apiTransport.ts`

- **baseURL**：`resolveApiBase()`（`lib/api.ts:67-84`）。`NEXT_PUBLIC_API_URL` 非绝对路径 → 原样返回（空值时 SSR 用 `/backend`、浏览器用 `http://127.0.0.1:8001`）；绝对地址仅在本地页（localhost/127.0.0.1/::1）或 `NEXT_PUBLIC_ALLOW_CROSS_ORIGIN_API=1` 时采用，**线上强制 `/backend` 同源反代**（注释：线上 CORS 预检缺 `Access-Control-Allow-Credentials` 曾导致 100% 登录失败）。反代规则在 `next.config.js:13-32`（`BACKEND_ORIGIN` 默认 HF Space 域名，`/backend/:path*` → `${BACKEND_ORIGIN}/:path*`）。
- **双通道**：`api()` = `requestLegacy`(:92-94，仅 GET/HEAD 重试，3 次，600/1400ms + 抖动 :312-349)；`apiV2()` = `requestV2`(:100-102)。
- **cookie**：两条通道都 `credentials: "include"`（`apiTransport.ts:378-420` 的 `apiOnce`、:553-640 的 `apiV2Once`），`cache: "no-store"`。
- **超时 / 重试**：`REQUEST_TIMEOUT_MS=15_000`(:429)、`TRANSIENT_ATTEMPTS=4`(:443)、`FIRST_ATTEMPT_TIMEOUT_MS=12_000`(:445)、`TRANSIENT_BACKOFF_MS=[800,1600,3000]`+抖动 250(:446-447)、`RETRY_TIMEOUT_MS=[8000,8000,8000]`(:449)；`isTransientFailure` 认 `NETWORK_ERROR/TIMEOUT/502/503/504`(:457-461)；**写请求默认不自动重试**（:505-551 `retry = options.retryTransient ?? !isWrite`）。
- **幂等**：`newRequestId()` UUIDv4(:276-294)；每条写请求 headers 带 `Idempotency-Key`(:553-640)；`createSession/sendCommand/deleteSession/cancelRun/retryFailed` 都带 `request_id`（`api.ts:145,234,170,265,274`）。
- **错误模型**：`ApiError`(:59-92，`code/status/retryable/details/requestId/payload`)；`errorFromResponse` 优先解析 v2 `{error:{code,message,retryable,details,request_id}}`、其次旧 `{detail}`/`{message}`，`detail` 截断 200 字(:227-269)；`CODE_MESSAGES` 中文错误码表(:19-57)；`errorMessage()`(:168-193)；`statusMessage`(:99-105)；`NETWORK_ERROR_MESSAGE`(:108-109)、`NETWORK_ERROR_UNRETRIED_MESSAGE`(:117-118)；`isEndpointUnavailable` **只认 404/405/501**(:203-212，注释：502/503/504 是网关抖动，绝不能被当成端点不存在而触发 legacy 降级)；`isUnauthenticated`(401 或 `UNAUTHENTICATED`，:468-471)；`subscribeRetryNotices`(:130-145) 供 `ConnectionBanner` 使用。
- **SSE 入口**：`runEventsUrl(runId, afterSeq?)` → `/api/v2/runs/{id}/events[?after_seq=N]`（`api.ts:138-141`）；事件流实现在 `lib/sse.ts`，订阅逻辑在 `store/runStream.ts:464`。
- **业务接口清单**（`api.ts`）：`createSession`(:145)、`listSessions`(:158)、`getSession`(:166)、`deleteSession`(:170)、`listMessages`(:186)、`listSessionRuns`(:200)、`getMessage`(:209)、`getProductState`(:213)、`getCanvas`(:222)、`getEvidence`(:228)、`sendCommand`(:234)、`getRun`(:257)、`getRunSnapshot`(:261)、`cancelRun`(:265)、`retryFailed`(:274)、`getAudit`(:292)、`getControl`(:296)、`listLoops`(:302)、`getLoop`(:309)、`getLoopRound`(:315)、`getLoopArtifact`(:326)、`startLoop`(:338)、`decideLoop`(:347)。

### 3.4 `lib/sse.ts` 事件协议（535 行）

- `parseSSEChunk(buffer, chunk) → {events, rest}`（:57-124，纯函数）：支持 LF/CRLF、多行 `data:`、`id`/`event`/`retry`、注释心跳、UTF-8 跨块；不完整帧整帧留在 `rest`。
- `ParsedSSEEvent{id?, event?, data}`（:21-28）。
- `RunStreamCloseReason = "terminal"|"eof"|"abort"|"idle"`（:130）；`DEFAULT_IDLE_TIMEOUT_MS = 45_000`（:136，看门狗）。
- `openRunEvents(url, opts) : cancel`（:190-441）：连接重试 3 次、退避 `[1200,3000]`、连接超时 10s、可重试状态 `[502,503,504]`（:247-252）；请求头 `Accept: text/event-stream` + **`Last-Event-ID`**（:240-243）；`credentials:"include"`、`cache:"no-store"`（:271-277）；非 2xx 动态 `import` `errorFromResponse` 抛出（:302-318）；主循环按 `event_seq` 去重（:380-406）、收到终态事件 `reader.cancel()` 并 `close("terminal")`；空闲超时 `close("idle")`（:414-422）；返回的取消函数静默退出（不触发 `onClose`，:433-440）。
- 旧通道 `createSSEConnection(...)`（:465-535，POST JSON、逐帧解析、`type==="done"` 收尾），注释明确「迁移期兼容，勿在新代码使用」（:444）。

### 3.5 `lib/stateGuards.ts`（195 行，纯函数）与 `lib/phaseRouter.ts`（146 行）

`stateGuards.ts`

- `SessionGuard{sessionId, generation}`（:12-15）、`isGuardCurrent(current, expected)`（:18-20）——所有异步回写前必须过这道闸，防切会话后旧响应污染。
- `mergeMessagesById(existing, incoming) → {items, added, replaced}`（:41-74）：同 id 替换、新 id 追加、全有 `seq` 时按 seq 稳定升序；`upsertMessageById`（:76-82）。
- `acceptProductVersion(current, incoming) → {accepted, version, stale, warning}`（:104-125）：`incoming < 1` 非法丢弃；`incoming < current` 丢弃并 warning「丢弃旧版本 product_version=X（当前 Y）」；相等幂等接受。
- `acceptLoopVersion`（:134-155）同语义，但要求 `current > 0` 才判旧。
- `shouldRefetchCanvas(currentCanvasVersion, incomingProductVersion)`（:158-165）。
- `eventDedupeKey(runId, eventSeq)`（:171-173）、`isNewEvent(seen, runId, eventSeq)`（:176-181）、`createOnceGuard()`（:188-195）。

`phaseRouter.ts`

- `isAuditAnswerPhase(phase)`：仅 `"auditing"`（:19-21）。
- `messageActionForPhase(phase)`：`clarifying → "clarify"`，否则 `"brainstorm"`（:24-26）。
- `canStartAuditPhase`：`brainstorming | audit_completed`（:29-31，对齐 `backend/domain/state_machine.py:43`）；`canConfirmDecisionPhase` 同集合（:41-43）。
- `decisionActionGate({status,needsReview,phase,productVersion}) → {visible, enabled, reason}`（:71-104）：不可复核 → 不可见；缺 phase → 「会话阶段尚未加载，请稍后重试」；阶段不符 → 「当前阶段不能确认决策，请先进入脑暴或结束审计」；`productVersion<1` → 「产品状态尚未加载，请稍后重试」。
- `hasBrainstormMessages`（:121-127，`sender_kind==="agent" && stage==="brainstorm"`）；`shouldShowStartDiscussion`（:139-146）。

### 3.6 其余 lib 模块职责

| 模块 | 职责 | 关键行号 |
| --- | --- | --- |
| `auditView.ts` | 审计页纯逻辑聚合出口（第 53 批从 910 行拆 5 个模块） | 注释 :1-12 |
| `auditViewLabels.ts` | 维度/评估/状态中文标签、徽标色板、问题序号 | `AUDIT_QUESTION_HARD_LIMIT=18`(:11)、`MAX_ANSWER_CHARS=8000`(:13)、`NOT_GENERATED`(:15)、`questionOrdinalText`(:122) |
| `auditViewNormalize.ts` | 外部快照 → `NormalizedAudit`（绝不 `as` 强转） | `normalizeDimensionState`(:136)、`normalizeQuestion`(:153)、`normalizeReport`(:179)、`normalizeAudit`(:230) |
| `auditViewProgress.ts` | 当前问题 / 已回答数 / 页头进度 / closing 轮询与恢复 | `pickCurrentQuestion`(:25)、`answeredCount`(:35)、`auditProgressLabel`(:47)、`canSubmitAnswer`(:59)、`isAuditFinished`(:66)、`CLOSING_NOTICE_TEXT`(:75)、`CLOSING_POLL_DELAYS_MS=[1000,2000,4000,8000,16000,29000]`(:93)、`CLOSING_TIMEOUT_TEXT`(:96)、`resolveClosingRecoveryState`(:118)、`resolveClosingRetryTarget`(:134) |
| `auditViewRecovery.ts` | 失败原因/重试入口、旧版本报告过期提示 | `resolveAuditFailureRecoveryState`(:35)、`resolveAuditStepFailureState`(:94)、`AUDIT_STALE_PREFIX`(:133)、`resolveAuditStaleness`(:140) |
| `auditViewErrors.ts` | 答案校验、错误码文案、控制回执、入口状态机 | `validateAnswerInput`(:26)、`resolveAnswerText`(:51)、`auditErrorText`(:94)、`controlStatusHint`(:111)、`canControlAudit`(:141)、`canEndAudit`(:151)、`AUDIT_LOAD_ERROR_TEXT`(:157)、`shouldResyncAuditAfterError`(:172)、`resolveAuditEntryState`(:221) |
| `loopView.ts` | 闭环视图纯函数聚合出口（第 52 批从 1466 行拆 4 模块） | 注释 :1-11 |
| `loopViewLabels/Normalize/Progress/Decisions` | 文案色板 / normalize / 阶段与回合进度 / 决策可用性与启动表单校验 | `decisionAvailability`(:44)、`blockerText`(:111)、`loopErrorText`(:131)、`artifactTabs`(:163)、`formatBytes`(:196)、`formatTimestamp`(:204)、`validateStartForm`(:245)、`canStartLoopPhase`(:269)、`shouldShowLoopEntry`(:273)、`resolveLoopEntryState`(:311)、`loopStatusText`(:374)、`canRetryLoopRound`(:384)、`scoreVerdictText`(:408) |
| `proctor-gaze/`（10 个文件） | 本地摄像头 + MediaPipe FaceLandmarker 视线/头部姿态采样与监考 | `index.ts:21-63` 导出 `createProctorSession/downloadBlob/buildSample/exportGazeFile/exportEvents/evaluateGazeRules/drawDebugOverlay/extractEyes/estimateGaze/openCameraStream` 等；`createProctorSession.ts:167,284` rAF 主循环；`sampling.ts:111-125` `getUserMedia` 约束 |
| `ops.ts` | `/ops` 数据层：`/health/detail` → 表格行/文案/色调 | 注释 :3-9；`storageRows`(:133)、`queueRows`(:146)、`workerSummary`(:171)、`sandboxSummary`(:204)、`llmSummary`(:227)、`budgetSummary`(:239)、`visibilityNote`(:259)、`persistenceSummary`(:265) |
| `shares.ts` | 会话共享 HTTP + 角色语义 | 注释 :3-10（owner/editor/viewer）；`canManageShares`(:47)、`withoutSelf`(:53)、`getCurrentEmail`(:60)、`listShares`(:70)、`addShare`(:74) |
| `teamGroups.ts` | 成员组（只存名单、不授权） | 注释 :1-10；`normalizeGroupName`(:43)、`groupSummary`(:51)、`applyGroupHint`(:63)、`groupErrorHint`(:76)、`applyGroupToSession`(:122) |
| `quota.ts` | 账户模型额度（滚动 24h） | 注释 :3-9；`formatTokens`(:47)、`resetInText`(:108) |
| `briefDraft.ts` | 简报草稿与服务端版本冲突判定 | 注释 :1-8；`BRIEF_ACTION_PHASE="clarifying"`(:20)、`briefActionsVisible`(:40)、`briefReviseAllowed`(:45)、`briefPhaseNotice`(:55)、`BRIEF_STALE_NOTICE`(:71)、`briefFieldsAwaitingConfirm`(:82)、`decideBriefDraftOnServerVersion`(:114)、`missingRequiredBriefFields`(:130) |
| `chatNotices.ts` | 聊天区失败提示纯逻辑（CHAT-03/AC-14） | 注释 :1-8；`latestChatFailure`(:21)、`latestPartialBrainstormRun`(:46)、`displayChatError`(:64)、`queuedRunHint`(:83) |
| `audio.ts` | TTS 播放 | `playTTS(text) => Promise<() => void>`（:5，返回停止函数） |
| `loopSandbox.ts` | 执行沙箱客户端 + 前端预校验 | 注释 :3-11；`MAX_COMMAND_ARGS=12`(:43)、`MAX_COMMAND_ARG_LEN=200`(:44)、`MAX_TIMEOUT_SECONDS=60`(:45)、`parseCommandLine`(:69)、`checkCommand`(:124)、`runSandbox`(:200) |
| `access.ts` | 权限总览数据层 | `ACCESS_ROLE_LABELS`(:68)、`phaseLabel`(:86)、`accessTotalsText`(:101)、`sharesSummary`(:113)、`formatUpdated`(:125)、`accessErrorHint`(:137)、`getAccessOverview`(:146)、`leaveSharedSession`(:151) |
| `llmConfig.ts` | BYO Key 配置 + 闸门状态机 | `getLlmConfig`(:44)、`saveLlmConfig`(:48)、`deleteLlmConfig`(:57)、`testLlmConfig`(:64)、`GATE_ALLOWED_PATHS`(:69)、`gateState`(:83) |
| `contracts.*.generated.ts`（6 个） | 后端契约生成物（类型 + 枚举常量） | `contracts.views.generated.ts:15-126`（RunEvent/SessionView/MessageView/RunView + `isTerminal*`）、`contracts.product.generated.ts:10-223`、`contracts.loop.generated.ts:12-281`、`contracts.commands.generated.ts:16-177`、`contracts.enums.generated.ts:185-278`、`contracts.generated.ts` |
| `apiTypes.ts` / `types.ts` | 传输层与 UI 通用类型 | `V2RequestOptions`(:21)、`SendCommandOptions`(:43)、`LoopListOptions`(:49) |
| `loopViewGuards.ts` | normalize 用的类型守卫 | `isRecordValue`(:17)、`asString`(:21)、`asNullableString`(:25) |

### 3.7 `hooks/useSpeechRecognition.ts`（语音输入，P0）

- 状态机：`SpeechStatus = "idle"|"requesting"|"listening"|"processing"|"error"`（:6）、`SpeechEngine = "server"|"browser"`（:7）、`useSpeechRecognition()`（:85，返回 `isRecording/transcript/interim/remainingSeconds/start/stop/reset/isSupported/status/error/engine`）。
- 能力探测：挂载后 3s 超时 `fetch(apiUrl("/api/voice/capabilities"))`（:52-55），决定走服务端 STT 还是浏览器识别。
- 服务端 STT：`MediaRecorder`（:72-79 选 mime）→ `fetch(apiUrl("/api/voice/stt"))`（:142）；`navigator.mediaDevices.getUserMedia`（:329）；**录音上限 `DEFAULT_MAX_RECORDING_SECONDS = 180`**（:83，服务端可覆盖 :213），倒计时 `setInterval`（:217-224）。
- 浏览器识别：`window.SpeechRecognition || webkitSpeechRecognition`（:236-289），`end` 后 250ms 自动重启（:289）。
- 支持判定：浏览器识别 或 MediaRecorder（:105-110）；两者都无 → `isSupported=false`（UI 提示换 Chrome/Edge，`InterviewInput.tsx:106-110`）。
- 卸载清理：`:396` 起。

---

## 4. 页面交互清单

> 只列「用户能做的事」及其实现坐标；纯展示文案不列。

### 4.1 `/`（`app/page.tsx`）

| 交互 | 位置 |
| --- | --- |
| 输入议题（textarea） | :203 |
| `Enter` 提交、`Shift+Enter` 换行 | :203-208 |
| 3 条「快速开始」预置问题，点击填充输入框 | :29-33（常量）、:212-221（按钮） |
| 点击「召集专家团队」创建会话并跳 `/session/{id}` | :57-72（`createSession`）、:230-247（按钮，`disabled=!problem.trim()\|\|isCreating`） |
| 打开历史会话抽屉 | :23-26（`dynamic` 懒加载）、:99（`NavButtons` 传入 `onToggleHistory`） |
| 看到创建失败错误（`role="alert"`） | :224-228 |
| 跳「产品全景」页 | :99（`NavButtons`）、`/product` |
| 阅读营销说明区 / footer | :253-295、:297-299 |

### 4.2 `/session/[id]`（`app/session/[id]/page.tsx`）

| 交互 | 位置 |
| --- | --- |
| 进入即加载会话（首问澄清 Run 由后端启动，前端不再发） | :40-59（注释引用 `backend/api/v2/common.py:397-429`） |
| 读取当前登录邮箱（决定是否显示共享面板） | :61-69、`lib/shares.ts:60` |
| 离开页面只取消本地订阅，不取消服务端 Run | :71-78 |
| 加载中骨架（专家头像 + 60% 进度条） | :80-109（内联 style :94-97、:104） |
| 加载失败 →「重试」/「返回首页」 | :118-133 |
| 打开历史抽屉 | :143 |
| 所有者视角：展开/收起共享面板、邀请只读或可操作同事 | :146-170（按钮 `aria-expanded` :152-161）、`SharePanel`(:162-169) |
| 进入审计（审计未开始 / 进行中 / 已完成三种文案） | :172-203（Link :195-200） |
| 进入 Loop 工作室（审计完成后） | :205-227（`shouldShowLoopEntry`）、Link → `/session/{id}/loop` |
| 移动端切换「画布 / 聊天」标签页 | :229-259（`role="tab"`） |
| 画布区操作 | `CanvasPanel`：重试刷新画布（`CanvasPanel.tsx:335-359`）、画布内确认决策（`DecisionNodeAction` :189-205）、legacy 重新生成（`CanvasToolbar.tsx:35-49`） |
| 简报区操作 | `BriefCard`：编辑/收起编辑（:247-265）、确认简报 / 带假设进入脑暴 / 保存修订 / 跳过澄清 / 确认字段修订 / 覆盖或丢弃本地草稿（:382-441、:203-243、:328-350） |
| 群聊区操作 | `ChatPanel` + `InputBox`：发消息(`InputBox.tsx:194`)、`Enter` 发送(:173)、定向某角色或全员(`RoleSelector.tsx:24,49`)、语音输入(`InputBox.tsx:182-184`)、跳过产品教练(`:80`)、手动生成画布(`:93`)、跳审计(`:101`)、关闭错误(`ChatPanel.tsx:174-175`)、重试脑暴(:166)、重发失败消息(:191)/放弃(:197-198)、重试失败专家(:221)、开始讨论(:242) |
| 加载更早消息 | `MessageList.tsx:196` |

### 4.3 `/session/[id]/audit`（`app/session/[id]/audit/page.tsx`）

| 交互 | 位置 |
| --- | --- |
| 进入即续订进行中的 Run（工作台卸载过流） | :113-120（`resumeRunSubscription`，注释 UX-D1） |
| 刷新审计快照 | :279-290、页头「刷新」按钮 :526-542 |
| 发起审计（含 `expected_product_version`） | :174-210（按钮在 `AuditViews.tsx:492`） |
| 回答当前问题（1–8000 字） | :212-242（`answer_audit`；提交后主动 hydrate，不依赖 SSE :228）；输入卡 `AuditViews.tsx:306-410` |
| 结束审计并生成报告（二次确认） | :670-738、`handleControl("end_audit")` :244-276 |
| 取消审计（二次确认，不生成结论） | :670-738、`handleControl("cancel_audit")` :244-276 |
| 重试失败的上一问 / 结束审计（continuation） | :292-356；`AuditViews.tsx:270-304` |
| 重试失败的本轮审计步骤 | :430-452；`AuditViews.tsx:557-585` |
| 重新生成报告（closing 超时/失败） | :376-389（`resolveClosingRetryTarget`）、`AuditViews.tsx:587-623` |
| 报告生成中退避轮询（1s→29s，≤60s） | :397-426（`CLOSING_POLL_DELAYS_MS`） |
| 报告页「重新审计」 | `AuditViews.tsx:97-109` → `handleStartAudit` |
| **未验证数字 → 补充证据**（表单提交后重算报告） | `AuditViews.tsx:124-169`（`EvidenceForm`）；`handleAnswer` 之外的唯一写入路径 |
| 查看逐题记录与回执 | `AuditViews.tsx:225-268`（`QuestionHistory`），页面 :666-668 |
| 旧版本报告过期提示 → 重新审计 | :556-578（`resolveAuditStaleness`） |
| `VERSION_CONFLICT` 自动重同步（notice + reloadSession + hydrate） | :497-503 |
| 返回工作台 / 进入 Loop 工作室 | :508-513、:518-525 |

### 4.4 `/session/[id]/loop`（`app/session/[id]/loop/page.tsx`）

| 交互 | 位置 |
| --- | --- |
| 启动闭环（范围 mvp/optimize、轮数 1–5、目标分 60–100、focus ≤2000 字） | :258-294（`startLoop`）；表单 `LoopBars.tsx:39-150`、校验 `loopViewDecisions.ts:245` |
| 提交决策：继续迭代 / 交付 / 停止 | :322-365（`decideLoop`）；`LoopBars.tsx:218/226/234` |
| 中止本轮（`window.confirm`，产物保留） | :376-399（`cancelRun`） |
| 重试失败轮次 | :401-421（`retryFailedRun`） |
| 切换历史闭环（只读回看） | :296-320；下拉 `:524-548`；`selectLoopChoices` 防跨会话（:167-171） |
| 切换轮次 / 查看与上一轮对比 | `LoopViews.tsx:159-195`、:196-252 |
| 查看五阶段时间线 | `LoopViews.tsx:254-311` |
| 按 tab 查看产物（mvp_spec / validation / prototype / test_report / scorecard），历史轮标注只读并可按 artifact 拉取 | `LoopViews.tsx:327-466`（判断 :340、拉取 :367-400、只读 Badge :407、内容分支 :433-466） |
| 执行沙箱命令（argv + 超时 1–60s，查看 stdout/stderr 与运行记录） | `SandboxPanel.tsx:130-156`（提交）、:198-231（表单）、:251-289（记录） |
| 刷新会话与闭环 | :246-256、页头「刷新」:424-460 |
| 关闭状态告警 | :462-485（`aria-label="关闭告警"`） |
| 开启新闭环（闭环已结束） | :599-618 |

### 4.5 `/session/[id]/interview`（`app/session/[id]/interview/page.tsx`）

| 交互 | 位置 |
| --- | --- |
| 监考知情同意：开启摄像头 / 仅文字 | :165-218（同意写 sessionStorage :17-34；按钮 :199-212） |
| 摄像头失败降级为仅文字 | :52、:85-87；降级按钮 `InterviewCamera.tsx:336-344` |
| 重开摄像头 | `InterviewCamera.tsx:327-334` |
| 放大 / 还原预览（点击或 Enter/Space） | `InterviewCamera.tsx:278-291` |
| 看到监考状态（正常/无人脸/多人/视线偏离）与校准 3s 提示 | `InterviewCamera.tsx:350-364`、:11-35 |
| 文字回答审计官问题（Enter 发送） | `InterviewInput.tsx:49-72` |
| 语音回答：录音 / 停止 / 发送转写 | `InterviewInput.tsx:119-145`、`useSpeechRecognition.ts:85` |
| 切换文字/语音模式 | `InterviewHeader.tsx:42`（`VoiceToggle`） |
| 听 TTS 播报 + 字幕条；失败提示可关闭 | `InterviewView.tsx:119-151`、:251-275 |
| 查看六维覆盖进度 | `InterviewView.tsx:209-234` |
| 结束面试：导出 `gaze_*.jsonl` 与 `events_*.jsonl` → 若处于 auditing 则提交 `end_audit` → 回工作台 | :105-132（导出 :110-111、`end_audit` :118-126） |
| 打开历史抽屉 | :228 |

### 4.6 `/settings/llm`（`app/settings/llm/page.tsx` + `LlmConfigForm`）

| 交互 | 位置 |
| --- | --- |
| 填写/修改接口地址、模型名、API Key | `LlmConfigForm.tsx:182/194/208` |
| 关闭推理模型思考过程 | `LlmConfigForm.tsx:221` |
| 保存 / 测试连通性 / 清除配置 | `llmConfig.ts:48/64/57`（按钮区 :230-250 附近，未逐行核对） |
| 查看额度/用量与重置时间 | `QuotaMeter.tsx:41-103` |
| 返回工作台、阅读「怎么拿 Key」 | `page.tsx:12-18`、:35-45 |

### 4.7 `/settings/access`、`/settings/team`、`/ops`、`/login`

- access：刷新(:100-107)、打开会话(:130-141)、退出共享(:61-73)、管理成员组跳转(:108-115)、我看得见的共享角色/来源/阶段/更新时间(:143-191)、成员组列表(:193-226)。
- team：新建成员组(:59-76)、加成员（邮箱 + 角色 viewer/editor）(:78-107)、移除成员(:109-125)、删除成员组(:127-137)、返回工作台(:145-151)、「下一步」说明(:302-308)。
- ops：进入即拉 `/health/detail`(:101-119)、「刷新」(:149-156)、失败清空数据防冒充(:101-115)、未登录脱敏提示(:173-180)、Worker / 队列 / 报告质量 / 沙箱 / 持久化 / 存储 / 模型 / 额度各卡（:183-267）。
- login：邮箱验证码发送(:112-156，含 429 冷却与「邮件只写日志」提示)、密码登录(:158-180)、验证码校验(:196-208)、切换密码/邮箱模式、重发倒计时(`sessionStorage` :22-42)、`?next=` 同源校验(:100-107)。

---

## 5. 不可丢失清单（重构必须保留）

### P0（删掉就是功能事故）

1. **语音输入（服务端 STT + 浏览器识别双通道）**：`hooks/useSpeechRecognition.ts:6-110,142-289`（capabilities 探测 :52-55、MediaRecorder+180s 上限 :83,:213-224、`/api/voice/stt` :142、浏览器识别自动重启 :289）；UI 入口 `components/chat/InputBox.tsx:182-194`、`components/interview/InterviewInput.tsx:119-145`。
2. **TTS 播报与「正在播报」字幕**：`components/interview/InterviewView.tsx:119-151`（消息去重 key = 前 100 字）、`lib/audio.ts:5`；失败降级文案 `InterviewView.tsx:146`；`isPlayingAudio` 期间禁用麦克风（`InterviewInput.tsx:8-12,120-124`，B045/67/68 回声抑制）。
3. **摄像头与视线追踪（本地推理，不上传）**：`components/interview/InterviewCamera.tsx:63-390`（`getUserMedia` :182/:201-244、MediaPipe 会话 :198-212、rAF 叠加层 :134-170、事件→状态 :108-132、错误映射 :40-61、校准 :152-164、降级 :336-344）；`lib/proctor-gaze/index.ts:21-63`；导出 `InterviewCamera.tsx:225` → `interview/page.tsx:110-111`；同意卡 :165-218。
4. **画布增量生成 + 画布内确认决策**：legacy `CanvasPanel.tsx:415-483` + `CanvasToolbar.tsx:35-49` + `PipelineView/PipelineCard/PipelineArrow`（`CanvasPanel.tsx:477-482`）；v2 `CanvasV2`(`:306-409`) + `DecisionNodeAction`(`:94-209`，`confirm_decision` 为唯一入口)；store `generateCanvas`(`sessionStore.ts:374-398`)。
5. **Evidence 表单（未验证数字闭环）**：`components/evidence/EvidenceForm.tsx:32-129`；唯一挂载点 `components/audit/AuditViews.tsx:124-169`（`补充来源` → `addEvidence` → `hydrateAuditById` → toast）。
6. **Brief 卡（七字段澄清简报）**：`components/brief/BriefCard.tsx:56-441`；冲突/漂移保护 `lib/briefDraft.ts:71-129`。
7. **分享面板与共享语义**：`components/share/SharePanel.tsx:40-291`（viewer/editor、组批量应用）；入口 `app/session/[id]/page.tsx:146-170`；`lib/shares.ts:47-83`、`lib/teamGroups.ts:122`。
8. **配额徽章 / 额度仪表**：`components/quota/QuotaBadge.tsx:10-52`（仅设了上限时出现）、`components/quota/QuotaMeter.tsx:11-136`；数据 `lib/quota.ts`。
9. **审计逐题 + 回执 + 报告**：`AuditViews.tsx:306-410`（当前问题）、`:225-268`（逐题记录）、`:270-304`（continuation）、`:56-223`（报告：摘要/维度/论据/缺口/实验/局限/缺字段）、`:587-623`（closing 恢复）；页面状态机 `audit/page.tsx:142-503`；回执处理 `store/sessionCommands.ts:91-168`。
10. **闭环沙盒 + 产物视图**：`components/loop/SandboxPanel.tsx:62-293`（argv 直传、白名单、超时、stdout/stderr、运行留档）；`components/loop/LoopViews.tsx:327-466` + `LoopArtifactViews.tsx:47-360`（5 类产物）；`lib/loopSandbox.ts:69-210`。
11. **`/ops` 运维健康页**：`app/ops/page.tsx:96-267` + `lib/ops.ts:102-290`（含「未登录脱敏」「失败清空」两个安全语义）。
12. **导出能力（唯一现存导出）**：面试监考文件 `interview/page.tsx:110-111` + `lib/proctor-gaze/exportGazeFile.ts`（`exportGazeFile/exportEvents/downloadBlob`，见 `index.ts:22`）。**前端没有任何「导入」功能**（全仓 grep `type="file"`/`accept=`/「导入」无命中，仅 `LoopViews.tsx:7,71` 的「重新导出」注释）。

### P1（体验/正确性，重构时容易被静默丢掉）

1. 传输层重试与错误码中文映射：`lib/apiTransport.ts:19-57,429-471,505-640`。
2. 「正在自动重试」全局横幅：`components/system/ConnectionBanner.tsx:14-58` + `subscribeRetryNotices`(`apiTransport.ts:130-145`)。
3. SSE 断线续订与看门狗：`lib/sse.ts:190-441`（`Last-Event-ID`、45s idle、3 次连接重试）；审计页显式 `resumeRunSubscription`（`audit/page.tsx:113-120`）。
4. 轮询兜底 + 降级提示：`store/sessionStore.ts:81-132`；`stateWarnings` 展示与关闭（`CanvasPanel.tsx:361-373`、`loop/page.tsx:462-485`）。
5. 幂等键与「写操作不自动重放」文案：`apiTransport.ts:117-118`、`newRequestId`(:276)。
6. 版本冲突重同步：`audit/page.tsx:497-503`、`BriefCard.tsx`(`VERSION_CONFLICT` 分支 :164-201)、`loop/page.tsx:258-294`。
7. 乐观消息 + 失败回滚 + 重试条：`store/sessionMessages.ts:101-198`、`ChatPanel.tsx:159-229`。
8. 会话/代际守卫（防跨会话串数据）：`lib/stateGuards.ts:12-20,104-181`；`selectLoopChoices`(`loop/page.tsx:167-171`)。
9. Brief 草稿冲突与字段漂移：`lib/briefDraft.ts:71-129`、`BriefCard.tsx:328-375`。
10. 审计过期提示 / 失败恢复 / closing 轮询：`lib/auditViewProgress.ts:75-139`、`auditViewRecovery.ts:35-154`。
11. 闭环只读回看与「读产物失败可重试」：`LoopViews.tsx:407,447-455`。
12. 排队过久提示（Worker 未启动可自查）：`lib/chatNotices.ts:75-101`、`ChatPanel.tsx:95`。
13. 额度耗尽时「仍可继续的操作」说明：`QuotaMeter.tsx:95-100`。
14. 无障碍骨架：跳过导航（`layout.tsx:20-25`）、`aria-live` 监考播报（`InterviewCamera.tsx:270-276`）、`prefers-reduced-motion` 兜底（`globals.css:330-339`）。

### P2（视觉与工程习惯，可重设计但别丢语义）

1. 设计语言：`landing-shell/bg-mesh/bg-grid/bg-dots`(`globals.css:48-62`)、`command-panel/command-scan`(:94-122)、`hero-reveal`(:124-131)、`product-cinema/film-frame`(:133-172)、`audit-stage/audit-avatar-ring/audit-wave-bar`(:173-210)。
2. 消息入场与流式光标：`.msg-enter/.streaming-cursor/.typing-dot`(`globals.css:221-255`)。
3. 营销页假仪表盘（`product/page.tsx:123-183`）与落地页营销区（`page.tsx:253-295`）——内容重复，见 §6。
4. 角色头像体系：`public/avatars/*.svg` + `components/icons/index.tsx:122-144`。
5. 20 个内联 SVG 图标（`components/icons/index.tsx:32-122`）。

---

## 6. 坏味道清单（与视觉重构冲突的实现）

> 「可删」列给出判定与覆盖者；判定为「不可删」的说明它仍被唯一路径引用。

### 6.1 内联样式（重构会与设计 token 打架）

| 位置 | 内容 | 可删？ |
| --- | --- | --- |
| `app/page.tsx:94-97`、`:104` | 加载屏进度条 `style={{width:"60%"}}` 与脉冲动画内联 | 可改类名，不可删语义 |
| `frontend/components/canvas/PipelineCard.tsx:22-25` | 卡宽 230px 与 3px 角色色边框内联 | legacy 专用，见 6.3 |
| `components/interview/InterviewView.tsx:198` | 18 根波形高度 `style={{height: 8+((i*7)%18)}}` | 可改 CSS 变量/类，语义（波形）保留 |
| `app/product/page.tsx:125-144` | 内联 SVG `<path>` 硬编码面积图 | 可删（纯装饰，营销页可重画） |
| `app/product/page.tsx:165` | 四指标进度条 `style={{width: …}}` | 可改类名 |
| `components/loop/SandboxPanel.tsx:36-39` | 状态色调表用 `bg-[rgba(...)]` 任意值 | 可改 token |
| 大量 `text-[12px]`/`min-h-[40px]` 等任意值（审计/Loop/面试全域） | 逃逸 Tailwind 尺度 | 可统一为 token，语义不变 |

### 6.2 重复实现（同一能力两套）

| 重复项 | 位置 | 说明 | 可删？ |
| --- | --- | --- | --- |
| 两套 UI Kit | `components/audit/AuditUiKit.tsx:17-118` vs `components/loop/LoopUiKit.tsx:17-136`（`BTN_*`/`Section`/`EmptyHint`/`StringList`/`Spinner`/`Badge`） | 类名与尺寸基本同构，仅前缀不同 | 可合并为一份 `ui/` 原子层；**不可只删其一**，两侧组件都在直接 import（`audit/page.tsx:36-45`、`loop/page.tsx:50-59`） |
| 本地 Badge/Card/RowTable | `app/ops/page.tsx:49-93` | 与 LoopUiKit/audit 的 `Badge/Section` 重复 | 可删除，由统一原子层覆盖 |
| 两套设计 token | `app/theme.css:15-32`（`--v-*`） vs `app/globals.css:5-12`（`--bg-*/--text-*`） | 同一个深色主题两套命名 | 可合并为一套；`--v-*` 被审计/Loop/面试全部引用，`--bg-*` 被 Landing/Chat 引用，需一并替换 |
| 两套 TTS 入口 | `lib/audio.ts:5`（唯一实现）+ `InterviewView` 内联调用链 | 无重复实现，但生命周期写在组件里 | 可抽 hook，不可删逻辑 |
| 两套「消息渲染」分支 | `components/chat/MessageList.tsx:82-114`（v2/legacy 双源） | v2 快照与 legacy 数组并存 | 校验收敛后可删 legacy 分支（依赖 6.3 的 legacyMode 是否保留） |
| 两处营销内容 | `app/page.tsx:253-295` vs `app/product/page.tsx:14-46,188-251`（EXPERT/WORKFLOW 与 CAPABILITIES/STEPS 同义） | 两份文案各自维护 | 可删其一（建议保留 `/product`，落地页只留 CTA） |

### 6.3 仅在 `legacyMode` 可达的组件（默认走不到）

| 组件/函数 | 位置 | 现状 | 可删？ |
| --- | --- | --- | --- |
| `CanvasLegacy` + `CanvasToolbar` + `PipelineView` + `PipelineCard` + `PipelineArrow` | `CanvasPanel.tsx:415-488`、`CanvasToolbar.tsx:5-53`、`PipelineView.tsx:12-42`、`PipelineCard.tsx:15-61`、`PipelineArrow.tsx:1-10` | `CanvasPanel` 按 `legacyMode` 二选一（:485-488）；v2 正常路径下永不渲染 | **可删**（功能由 `CanvasV2` + `CanvasProjection` 覆盖，`contracts.product.generated.ts:128-176`）；前提是确认后端 v2 端点不再返回 404/501 需要降级 |
| `createSSEConnection` 旧流式通道 | `lib/sse.ts:465-535` | 被 `store/sessionLegacy.ts:92-260` 使用 | **不可删**（legacy 降级仍依赖）；只有在移除整个 legacyMode 时才可删 |
| legacy 字段与命令 | `store/sessionStore.ts:308-359` 旧扁平字段、`sessionLegacy.ts` 全模块（433 行） | 同上 | 与 legacyMode 同生共死 |

### 6.4 硬编码文案 / 常量（i18n 与一致性风险）

| 位置 | 内容 | 可删？ |
| --- | --- | --- |
| `components/interview/InterviewView.tsx:184-188` | 「Lead Product Auditor」「AI 产品审计官」「正在分析你的回答…」 | 不可删（页面身份信息），应抽文案表 |
| `components/brief/BriefCard.tsx:23-47` | 状态/字段文案表（已在组件内硬编码） | 可移到 `lib/` 与 audit/loop 的 labels 模块同构 |
| `components/canvas/CanvasPanel.tsx:37-74` | 节点/状态/画布状态三张映射表 | 可移到 `lib/canvasLabels.ts` |
| `app/page.tsx:29-48` | `QUICK_STARTS/EXPERTS/WORKFLOW` | 可抽配置 |
| `app/ops/page.tsx:35-47` | `TONE_TEXT/TONE_CHIP` | 可并入统一 toast/tone 表 |
| 各页 `Link`/返回文案（「← 返回工作台」等在 3 个页面各写一遍） | `audit/page.tsx:508-513`、`loop/page.tsx:424-430`、`settings/*:145-151` | 可抽 `BackToWorkbench` 原子组件 |

### 6.5 未被使用 / 低风险冗余

| 项 | 证据 | 结论 |
| --- | --- | --- |
| `PipelineCard` 的 `index/total` props | 签名 `PipelineCard({ branch }: Props)`（`PipelineCard.tsx:15`）但调用方传 `index/total`（`PipelineView.tsx:31-36`） | 死 props，可删 |
| `.touch-reveal`、`.product-cinema` 等类 | 定义在 `globals.css:133-172`、:310-315 | 有引用（`product/page.tsx:50`、`app/page.tsx`），非死代码 |
| `app/loading.tsx`(15 行) / `app/error.tsx`(45 行) | 全局兜底 | 不可删（Next 约定文件） |
| `lib/auditView.ts` / `lib/loopView.ts` 聚合出口 | 注释明确「只做再导出」（:11 / :10） | 不可删（历史 import 路径兼容层），重构后可保留为空壳 |
| `tests/` 与 `scripts/test:build` | `frontend/package.json` scripts（`tsc` 两套 project + `node --test tests/*.test.cjs` + e2e/render） | 重构时必须保留纯函数单测（`lib/*View*` 是主要被测面） |

### 6.6 结构性问题（视觉重构会踩）

1. **设计 token 双轨 + 任意值泛滥**：见 6.2 / 6.1；统一 token 是视觉重构的前置条件，否则改一处颜色要动 3 种写法。
2. **`/ops`、`/settings/access`、`/settings/team` 被 LLM 闸门拦截**（`lib/llmConfig.ts:69,88-91`）：运维/权限页在「没配 Key」时不可达。视觉重构若重排导航，需要先决定是否把它们加入白名单。
3. **页面级 store 依赖过宽**：`audit/page.tsx:68-88` 一次取 20 个字段、`loop/page.tsx:89-106` 取 18 个；任一字段变化都会重渲染整页，视觉重构做动效/过渡时会被放大。
4. **审计与 Loop 的「巨型页面文件」**：769 行 / 632 行，交互逻辑与渲染混在一起（两者都已有 lib 纯函数层可复用），重排布局时建议先抽容器组件再改样式。
5. **`theme.css` 未被前文档记录**：它是新 UI 的真正色板来源（`globals.css:1` 引入），任何「换肤」必须同时改 `theme.css` 与 `tailwind.config.ts:4-33`。

---

## 附：本次审计未逐行核对的部分（避免误判）

- `components/chat/MessageBubble.tsx` 内部渲染细节（仅核对 props :9-14）。
- `components/loop/LoopViews.tsx:1-86`（`LoopSummary` 之前的内部子组件、`:72` 再导出块的具体成员）。
- `components/audit/AuditViews.tsx:226-411`（`QuestionHistory`/`ContinuationNotice`/`CurrentQuestionCard` 的 JSX 细节，props 已核对）。
- `components/loop/LoopArtifactViews.tsx` 各视图的字段级渲染（导出与用途已核对）。
- `lib/proctor-gaze/*` 除 `index.ts`/`sampling.ts`/`createProctorSession.ts` 主流程外的规则参数（`gazeRules.ts` 653 行，仅核对默认阈值来自 B043 注释：yaw 25° / pitch 20° / iris 0.18 / awayEnterMs 3s，见 `InterviewCamera.tsx:205`）。
- `app/settings/llm/page.tsx` 中 `LlmConfigForm` 按钮区的具体行号（表单字段与 lib 调用已核对）。
