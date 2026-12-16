# 九组产品评审会 · 共享简报（2026-12-16）

## 产品一句话
**「提前审」**（PM Brainstorming Workbench）：一个 AI 驱动的产品评审台。用户写下一个「动工之前要先审清楚」的议题 → 教练澄清 1–3 个关键问题 → 八席 AI 评审官（产品/用户/商业/技术/设计/数据/运营/风控）分轮讨论 → 六维审计官逐题追问（3–6 题，可提前结束）→ 产出六维结论报告（带证据、缺口、下一步）→ 可生成 30 天公开只读链接、进入闭环工作台、面试演练。

线上：`https://www.brainstorming.top`　本地：前端 `http://127.0.0.1:3001`、后端 `http://127.0.0.1:8001`。
账号：`qa.realkey@example.com` / `audit-pass-2026`（本地可用；生产密码账号是 `18229499131@163.com`，评审不要碰生产登录）。

## 技术栈与目录
- `frontend/`：Next 14 App Router + Tailwind 3.4 + zustand。页面：`app/page.tsx`（落地）、`app/login`、`app/product`、`app/ops`、`app/settings/{llm,team,access,accounts}`、`app/session/[id]`（工作台/`audit`/`report`/`loop`/`interview`）、`app/r/[token]`（公开报告）；组件 `components/**`；状态 `store/sessionLegacy.ts`；API `lib/api.ts`；设计 token `app/theme.css` + `app/globals.css`。
- `backend/`：FastAPI，`api/` 路由、`workflows/` 编排（`runner_drive.py`、`audit.py`、`audit_apply.py`、`brainstorm*.py`、`synthesis.py`、`loop_round.py`）、`services/`（`control_intents.py`、`llm_client.py`、`text_hygiene.py`、`quota`、`rag` 等）、`core/`（`config.py`、`role_prompts.py`、`auth.py`）、`repositories/`、`domain/`、`workers/run_worker.py`。
- 数据：SQLite `backend/data/local_ui_review.db`（本地）；生产为 Postgres（HF Space）。
- 设计文档：`PM_Brainstorm_产品与UIUX重构_PRD_V3.0_源码实测版.md`、`design-audit/reviews-v10/00-frontend-problems.md`（上一轮 8 组评审，151 条，很多已修）、`design-audit/reviews-v8/00-decisions.md`（D1–D12 决议）。

## 已上线/已修（写问题前先确认别重复）
最近提交（`git log --oneline -15`）：`a84200c` 提示词瘦身（单轮固定开销 -20.5%）、`1b06104` 清理误提交、`78cac28` 按钮统一 `v-btn`（4px/44px）、`94d1c0b` 首屏三条请求并行、`34b1c31` 审计作答框「必填」+ `role=alert`、`9ce84e1` 安全整改（生产验证码不再写日志、公开报告签名 fail-closed、邮件代理恒定时间比较/拒 587）、`bb5717b` 登录态与模型配置并行校验（`/api/auth/me` 全站只打一次）、`5e223c8` 审计结束入口常驻行 + 提前结束按已答题数记原因、`7a2b44a` 发码改异步投递（TTFB 4.3s→1.2s）+ 落地页回原型。
已知未解：生产 `STEP_TIMEOUT_SECONDS` 保持 90 默认；`frontend/tsconfig.json` 的 `strict: false` 未开；`rounded-lg`/`rounded-full` 仍有存量；W5 其余（`answered_count` 列、去预演收尾、`seed + report_meta`）；`/session/[id]/interview` 已从报告页/工作台接入但无人验证完整流程。

## 现场事实（2026-12-16 13:20 本地栈）
- 前端 3001 运行当前构建（`a84200c`）；后端 8001 已用当前代码重启（`/health` → `build:"2026-12-15-prompt-slim"`，`llm_model:"google/gemini-4-neon"`，经 360 网关）；8899 cookie 代理；9944 无头 Chrome（1440×900，`prefers-reduced-motion:no-preference`）。
- 本地登录 cookie：`curl -s -X POST http://127.0.0.1:8001/api/auth/password -H 'Content-Type: application/json' -d '{"email":"qa.realkey@example.com","password":"audit-pass-2026"}' -c .ardot/tmp/ck_jar.txt`；之后带 `-b .ardot/tmp/ck_jar.txt` 访问 `http://127.0.0.1:8001/api/...` 或 `http://127.0.0.1:3001/backend/api/...` 即可。
- 演示会话（本地库）：
  - `683207d018c546f8b7b84e8d43a7eb37` — `audit_completed`，有报告（`/session/<id>`、`/audit`、`/report`、`/loop`）。
  - `590a085043b9400e86801dd754dad04f` — `auditing`（进行中，可看作答态）。
- 现状截图（1440×900@2x）：`design-audit/prototype/v110/`：`landing.png`、`login.png`、`product.png`、`ops.png`、`settings-llm.png`、`settings-team.png`、`settings-access.png`、`settings-accounts.png`、`workbench-done.png`、`audit-done.png`、`audit-active.png`、`report.png`、`loop.png`。
- 截新图：`export NODE_PATH="D:/trae/node_global/node_modules"` 后 `node .ardot/cdp_png.mjs "<路径>" "design-audit/prototype/v111/<名字>.png" 9944`（输出目录先 `mkdir -p`；**9944 只有一个 Chrome，9 个组不要同时截，需要截图请复用 `v110/` 现有图或只截 1–2 张**）。读图：`read_image` 或 `modlens_read_image`。
- VLM 可用：`PYTHONIOENCODING=utf-8 timeout 200 python .ardot/vlm_review.py <png> "<不超过40字的短问题>"`（偶发超时，重试即可；不要滥用，一次评审最多 2–3 次）。
- 只读约束：**除自己的 `design-audit/reviews-v11/NN-<组名>.md` 外，不要改任何文件、不要起新服务、不要重启进程、不要跑 `next build`/`git` 写操作**。允许运行只读命令、读代码、读库（`sqlite3` 只读查）、curl 本地接口、跑现成测试（`cd backend && PYTHONPATH=. python -m pytest tests -q -k ...`，仅限相关子集）。

## 你要交的东西
写入 `design-audit/reviews-v11/NN-<组名>.md`，**全中文、不用问句、不写客套话**，结构固定：
1. **一句话结论** + 五维评分（满分 100，各维度自定义，需与产品相关）。
2. **P0（必须修）/ P1（应该修）/ P2（锦上添花）清单**：每条 = 一句话问题判断 + `file:line` 或可复现步骤 + 影响 + 建议改法（1 句）。P0 不超过 8 条。
3. **用户没测出来、也想不到的 bug / 边界**：至少 3 条，必须是你从代码或实测里挖出来的真问题（带证据）。
4. **优化空间（产品/体验层面）**：至少 3 条，说明「为什么现在不够好」与「改成什么」。
5. **最狠的一条判断**（直说，不要留情面）。

每组 60–120 行，不要重复其他组也会写的浅层问题（如「按钮圆角不统一」「间距不一」）；优先写只有本组视角才看得到的问题。发现跨组问题写进你自己的清单即可，我会在总纪要里合并。
