# 上线与测试报告（v14 前端批次 · 2026-12-07）

## 1. 本轮交付范围

按 `design-audit/seminar/10-problem-summary.md` 的 P0 排序，取「3 小时内可验证」的五项前端缺陷 + 两项信任缺陷：

| 编号 | 问题 | 改法 | 验证方式 |
| --- | --- | --- | --- |
| G-01 | 未登录访问 `/` 被重定向到登录页，落地页成死页 | `AuthGate` 公开路由加入 `/`；`llmConfig` 闸门白名单同步 | 无 Cookie 渲染 `/` → 落地页完整文案，HTTP 200 |
| G-02 | 已登录未配 Key 被整屏闸门替换，全站不可读 | 保持闸门，但首页与设置页在白名单内，可从落地页进入 | 本地登录态渲染 `/` 与 `/settings/llm` 正常 |
| G-03 | 401 时只显示「正在检查模型配置…」永久白屏 | `LlmConfigGate` 增加 `unauthorized` 分支：登录失效卡 + 重新登录 / 我已登录重试 | `/session/:id/audit` 注入失效 Cookie → 卡面可读、按钮可点 |
| G-09 | 审计首屏 164px 装饰大图挤掉问题卡 | 删除首屏海报；六维侧栏 64px 装饰图一并删除 | 审计页首屏直接是审计状态与问题区 |
| G-10 | 报告只能从审计页 finished 分支看到 | 新增 `/session/[id]/report` 独立路由，复用 `ReportView` | 已完成审计会话 → 报告全文（六维、摘要、维度评估、导出） |
| G-42 | 「结束审计并生成报告」无答题门槛，5 题收尾产出半份报告 | `MIN_ANSWERS_TO_END = 3`：不足时按钮置灰并显示「当前 x/3」；`handleEndAudit` 二次校验 | tsc + 逻辑分支；已有审计会话渲染确认按钮态 |
| G-13 | 一级导航 8 个平铺入口，模型/团队/权限与业务混排 | 收敛为 会话 / 新会话 / 审计与报告 / 闭环 / 设置（+ 额度、退出）；新增 `LoopIcon`、`SettingsIcon` | 登录态工作台顶栏渲染确认 |
| G-14 | 术语不统一，「循环工作室」「Loop 工作室」混用 | 闭环页标题统一为「闭环工作室」；审计页入口文案改为「进入闭环工作室」 | 闭环页与审计页文案核对 |
| P1-08 | 失败原因直出 `sqlite3.OperationalError … SELECT steps.…` | `FailureText`：技术细节折叠进「技术详情（给开发看）」，默认给可行动文案 | 收尾中会话审计页渲染：默认文案 + 折叠详情 |
| A11y | 原生控件缺失、`<button>` 无 type | 35 个 tsx 补齐 `type="button"`；主题已有 `:focus-visible` 2px 焦点环 | `grep -rn "<button" | grep -v 'type='` 为空 |

改动提交：

- `74e7dad` fix(p0): 报告独立路由、结束审计 3 题门槛、401 不再白屏、一级入口收敛为 5 个、全局按钮类型与焦点环
- `3170445` fix(trust): 失败原因不再直出 SQL 原文；六维侧栏去掉装饰大图

## 2. 静态与单元测试

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 | `npx tsc --noEmit -p tsconfig.json` | 0 error |
| 前端测试 | `npm test`（tsc test + render + node --test） | 358 tests / 358 pass / 0 fail（26.6s） |
| 生产构建 | `next build` | 成功，14 条路由；`/session/[id]/report` 1.63 kB / 143 kB first load；首页静态 9.48 kB / 134 kB |

## 3. 本地联调（前端 3101 + 后端 8001）

环境：`BACKEND_ORIGIN=http://127.0.0.1:8001`、`NEXT_PUBLIC_API_URL=/backend`（与线上同源反代形态一致），后端用 `local_ui_review.db` 副本 + 密码账号 `qa.realkey@example.com`。

用 CDP 注入会话 Cookie 后逐页渲染（1440×900）：

| 路径 | 结果 |
| --- | --- |
| `/` | 200；落地页完整（先过审，再上线。/ 四席位 / 六维 / 五阶段 / 三张海报墙）；`overflowX = 0` |
| `/session/:id` | 工作台正常：五段阶段轨、简报（目标用户/场景/核心问题/成功标准）、画布 v5、顶栏 5 入口 |
| `/session/:id/audit` | 审计页正常：无 164px 海报，直接显示状态、六维 0/6、问题记录、审计信息 |
| `/session/:id/report`（未完成） | 「报告尚未生成 · 当前状态准备中」+ 回到审计现场 |
| `/session/:id/report`（已完成） | 报告全文：六维审计结论、已支撑 2 / 存在缺口 1 / 待补 2、报告摘要、维度评估、导出 Markdown/JSON |
| `/session/:id/loop` | 「闭环工作室」，空态说明「需先完成头脑风暴或审计」+ 刷新状态 |
| `/settings/llm` | 模型配置页：模型接口 / 成员组 / 权限总览 / 账号 四个 tab、配额用量 |

异常态：收尾中会话的审计页默认文案为「服务端执行失败，进度已暂停。已提交的回答不会丢失…」，技术详情折叠，`OperationalError` 不再出现在正文。

## 4. 线上部署与验证（https://www.brainstorming.top）

| 检查 | 结果 |
| --- | --- |
| 部署 | `git push origin HEAD:main` → Vercel 自动构建，两个提交均已上线 |
| `/` | 200；headless 渲染出完整落地页（H1、四席位、六维、五阶段、海报墙），无「正在检查模型配置」 |
| `/login` | 200；密码登录 + 邮箱验证码两条路径均渲染 |
| `/product` | 200；产品页完整 |
| `/session/demo/report` | 200；路由存在，页面 chunk `app/session/[id]/report/page-*.js` 已产出 |
| `/session/demo/audit` | 200；页面 chunk 含「至少回答」「进入闭环工作室」「在报告页打开」 |
| 共享 chunk | 含「技术详情」→ 信任修复已上线 |
| `/backend/api/auth/methods` | 200 JSON（同源反代到 HF Space 正常，`email_code/password/account_login` 均为 true） |
| 移动端 390×844 | `/`、`/login`、`/product` `overflowX = 0`，无横向滚动 |

## 5. 未覆盖与残余风险

1. **线上真实账号登录态未在浏览器内验证**：生产密码账号 `1****@163.com` 的密码不在本仓库，登录后页面由本地等价环境完成验证（同源 `/backend` + 同后端代码）。
2. **审计 3 题门槛**只作用于「可结束」状态；在 `opening/closing` 等状态下按钮本就隐藏，因此线上无可用样本触发提示文案。
3. **分享链接**（报告公开访问）未做，仍是最小可信闭环的缺口，建议下一批与证据等级一起做。
4. 本轮为前端与文案层修复，`backend/` 零改动；判定规则、六维命名统一仍待 W2。
5. 审计页展示的 `sqlite3` 报错来自 `local_ui_review.db`（旧 schema 副本），生产库 schema 正常；该报错同时被 `FailureText` 收纳。

## 6. 回滚方案

- 前端回滚：`git revert 3170445 74e7dad` 后推 main，Vercel 自动回滚；或 Vercel 面板 "Instant Rollback" 到上一部署。
- 无数据库迁移、无后端变更，回滚不涉及数据。
