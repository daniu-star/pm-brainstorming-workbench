# 10 · 问题总结（去重后全量）

> 来源：[01 美术](01-art-graphic.md) · [02 UX](02-uiux.md) · [03 前端](03-frontend.md) · [05 模型](05-model-algo.md) · [06 产品](06-pm.md) · [07 文案](07-copy.md) · [08 用户](08-user.md)
> 计数：**P0 14 条 · P1 21 条 · P2 14 条**，去重前 80 条。

## 一、五个根因（所有条目的来源）

| # | 根因 | 表现 | 证据 |
|---|---|---|---|
| R1 | **主张与实现脱钩**：「六维审计」是承诺，实现只问 6 题、答 3 题就能出报告 | 报告里「未讨论」维度照样流出 | `backend/domain/contracts/constants.py:111-113`、`backend/workflows/audit_pure.py:251-267` |
| R2 | **价值证明在账号之后**：先要登录、再要 Key，最后才让用户看到产出 | 首访 1.4 秒弹窗、BYOK 前置 | `frontend/app/page.tsx:119`、`frontend/components/llm/LlmConfigGate.tsx:151` |
| R3 | **多角色未真正分化**：同一段语气前置 + 完全相等去重 | 八角色一个嗓门、近义重复当独立证据 | `backend/core/role_prompts.py:60-76`、`backend/services/reducer.py:656-657` |
| R4 | **视觉没有像素级判据**：靠「层次感」「高级感」这类词迭代 | 6 层背景互相抵消，暖色 0.6%、彩度 8/255 | `frontend/app/theme.css:132-143`、`:426-438` |
| R5 | **一致性没有门禁**：无 ESLint、`strict:false`、两套 UI kit、手写原子类 | 338 次 `text-[15px]`、590 处 rgba、六维两套名 | `next.config.js:20`、`tsconfig.json:7`、`AuditUiKit.tsx:17-18` vs `LoopUiKit.tsx:49-50` |
| R6 | **两套状态迁移写法并存**：`_claim_once` 用「条件 UPDATE + rowcount」正确，recover/requeue/`_ensure_no_active_run`/`touch_session` 用「SELECT 后改 Python 对象」，后者绕过前者保护的不变量 | 活 Run 被抢、同会话双 Run、版本跳号 | `run_claim.py:253-303`、`command_support.py:289-296`、`database_schema.py:143-192` |

## 二、P0（阻断，12 条）

| # | 问题 | 证据 | 归属 |
|---|---|---|---|
| P0-1 | 六维名不副实：目标 6 问、3 题即可出报告 | `constants.py:111-113`、`audit/page.tsx:69` | 产品 / 后端 |
| P0-2 | 首访 1.4 秒主动弹登录，在第一句主张还没读完时打断 | `app/page.tsx:119` | 前端 |
| P0-3 | 「看一场演示」跳到 `/product` 营销页，没有任何演示 | `app/page.tsx:227` | 前端 |
| P0-4 | BYOK 出现在价值证明之前，平台无可用额度 | `LlmConfigGate.tsx:151-154`、`core/config.py:80,87-88` | 产品 |
| P0-5 | 8 角色预算算术冲突：60 000÷8=7 500 < 单角色 12 000；14 次调用 < 8×2 修复 | `constants.py:22,25`、`brainstorm.py:247` | 模型 |
| P0-6 | 已成功角色在整轮 failed 时不进 `ProductState`，白烧一轮 | `brainstorm.py` 失败分支 | 模型 |
| P0-7 | 角色同质化：共用 `TONE_PREAMBLE`，去重只做完全相等 | `role_prompts.py:60-76`、`reducer.py:656-657` | 模型 |
| P0-8 | 公开链接无问答原文，读者无法追溯结论出处 | `app/session/[id]/report/page.tsx:115` | 产品 |
| P0-9 | 视觉方案在像素层不成立：暖色 0.6%、彩度 8/255、`body::before` 被实底 100% 遮死成死代码 | `theme.css:132-143`、`:426-438` | 美术 |
| P0-10 | 术语多源：六维两套名、工作台四个叫法 | `product/page.tsx:204` vs `page.tsx:234`；`audit/page.tsx:541`、`LoginForm.tsx:256`、`page.tsx:312` | 文案 |
| P0-11 | 审计文案「最多 18 问」与后端 6 问矛盾 | `AuditViews.tsx:691` | 文案 |
| P0-12 | `/session/[id]/interview` 孤岛：全仓无 href 指向，却挂着 478 点监考 | `app/session/[id]/interview/page.tsx` | UX |
| P0-13 | **同一 Run 双执行**：`recover_expired_leases` 先 SELECT 再改 Python 对象，UPDATE 只带 `WHERE id`、不带 `lease_epoch`，续约线程（每 10s）在窗口内续约成功时，活 Run 被改回 interrupted 并重新排队，模型调用与计费重复 | `repositories/run_claim.py:253-282`、`runner_drive.py:213-251` | 后端 |
| P0-14 | **同会话双 Run / 孤儿 Run**：`_ensure_no_active_run` 是 check-then-act，`RunRow` 无「每会话一活跃 run」部分唯一索引、无 `(owner_email, request_id)` 唯一键，`active_run_id` 末写者覆盖，另一条成可被领取的孤儿，`ProductStateRow` 版本两条链路各推一次 | `services/command_support.py:289-296`、`database_schema.py:143-192` | 后端 |

## 三、P1（明显降低可用性，21 条）

### 工程与结构
1. 两套 UI kit 共 287 行逐字重复 —— `AuditUiKit.tsx:17-18` / `LoopUiKit.tsx:49-50`
2. 单个 785 行组件 + 12 个 state + 7 个 effect —— `app/session/[id]/audit/page.tsx:76-860`
3. 338 次 `text-[15px]`、91 次 `text-[13px]`、590 处手写 rgba（去重 194 种），配置里已有 token 却不用 —— `tailwind.config.ts:11-14`
4. 无 ESLint：`next.config.js:20` 忽略构建期 lint
5. 非严格 TS：`tsconfig.json:7` `strict: false`
6. JSON 兜底只 `json.loads` 不剥代码围栏 —— 模型侧
7. `finish_reason` 采了但全仓无人读 —— 截断无告警
8. `number_guard` 只标注不拦截 —— 未验证数字照样进报告
9. `ensure_step` 不比 `input_hash` —— 输入变了仍复用旧产物
10. `runs` 表无 `model` / `prompt_version` 列 —— 无法回溯报告由哪版提示词产出
11. 测试全 mock、无离线评测集 —— 评测分 38 为六项最低

### 交互与信息架构
12. 工作台三栏（对话/画布/简报）无「现在该看哪」的引导 —— `app/session/[id]/page.tsx`
13. 审计无「已覆盖几维」进度，只有答了几题 —— `app/session/[id]/audit/page.tsx`
14. 报告页五个动作同权重（导出 MD/导出 JSON/公开链接/分享/回工作台）—— `report/page.tsx`
15. 设置页按实现对象切分（模型/成员组/权限/额度），普通用户只用第一个 —— `app/settings/*`
16. 画布与闭环工坊空态是大面积空白，无「先做什么」—— `CanvasPanel.tsx`
17. 加载态只有头像跳动，无「第几步 / 还剩多久」—— `app/session/[id]/page.tsx`
18. 错误态只到「请求参数有误」，不指向字段 —— `BriefCard.tsx`
19. 下拉菜单 Tab 顺序与视觉顺序不一致，焦点环对比度 < 3:1 —— `NavButtons.tsx`
20. 审计选项整行点击区在 375px 宽与滚动容器冲突，易误触 —— `audit/page.tsx`

### 数据与真实使用
21. `evidence` 表在所有库中 0 行、`member_groups` 0 行 —— 证据与团队分组功能无人使用（`local_ui_review.db`：sessions 45 / runs 50 / messages 91 / audits 7 / shares 6）

## 四、P2（打磨，14 条）

1. `/ops` 对普通账号开放导航却全是内部指标
2. 面包屑层级在深浅页面不一致（两级/三级混用）
3. 「闭环工作室」在报告页的先后顺序与五阶段叙述错位
4. 产品页「四步」与首页「五阶段」计数冲突 —— `product/page.tsx:196`
5. 八角色同屏气泡上限未约束，长会话一屏 8 个头像
6. 报告摘要句式模板化（「先补…再谈…」与建议实验同构）
7. 空 `alt` 被审计脚本误报为缺失（应视为装饰图，脚本口径需修）
8. 首屏 241 KB 视频 + 529 KB 图片仍有压缩空间（现已压到 84 KB + 807 KB 总量）
9. 12px 元信息与 40px 宽关闭按钮残留（已收敛 13px，剩 40px 宽按钮）
10. 审计页左列 932px 只用 720px，右侧 212px 死白
11. 落地页 188px 装饰大图占屏 21% 零信息（已删，需确认无回退）
12. 「就绪」小圆点背后无状态可读（已删）
13. 中文字距 `+0.18em` 套在中文上（已压到 0.06em）
14. 语音输入位置挤在提交按钮旁

## 五、交叉验证：同一问题被几个角色独立指出

| 问题 | 指出者 | 意义 |
|---|---|---|
| 六维名不副实 / 3 题出报告 | 产品 + UX + 用户 + 文案 | **四方独立命中，最高优先级** |
| 新用户漏斗三墙 | 产品 + UX + 用户 | 三方命中 |
| 八角色一个嗓门 | 模型 + 用户 + 文案 | 三方命中，且模型给了结构原因 |
| 术语不一致 | 文案 + UX | 两方命中 |
| 视觉不成立 | 美术 + 用户（「AI 味」） | 两方命中 |
