# PM Brainstorm 问题总结

- 来源：`design-audit/seminar/01-art.md` … `09-user.md` 十份角色评审 + 本轮实测
- 判定口径：P0 = 阻断主流程或让结论不可信；P1 = 明显削弱可用性或可信度；P2 = 工艺层面的不统一
- 编号规则：G-xx 为问题，D-x 为 `00-meeting-minutes.md` 的决议

## 一、五条根因

1. **没有「每页一个焦点」的决策**——光位均分、首屏无主行动、21 套列模板、用户不知先看哪，都是同一件事。
2. **两套刻度并存**——令牌与 Tailwind 数值错位，于是 14px 正文、7 级圆角、6 套容器宽、18 种字号各自生长。
3. **判定权交给了模型，而不是规则**——六维没有分数、唯一分数不可复算、证据等级无人写入。
4. **状态机没有对外表达**——同一会话在不同页面显示不同阶段，错误与空态不可区分。
5. **宣传语超前于实现**——交叉质询不存在、证据驱动是自述驱动、审计报告不独立。

## 二、P0（阻断级，12 条）

| 编号 | 问题 | 证据 | 影响 | 责任域 | 决议 |
| --- | --- | --- | --- | --- | --- |
| G-01 | 陌生人进不来：公开路由只有 `/login`、`/product`，落地页需登录；登录后未配 Key 被全屏 BYOK 闸门替换 | `frontend/components/auth/AuthGate.tsx:10`；`frontend/lib/llmConfig.ts:69`；实测 `/` → `/login` | 新用户首屏是登录表单，看不见产品 | 产品 + 客户端 | D7 |
| G-02 | 自助注册不存在 | `backend/api/auth_routes.py` 仅邮箱验证码与密码两种方式，无注册路由 | 只能等管理员开号 | 服务端 | D7 |
| G-03 | 401 白屏永不退出 | `frontend/lib/llmConfig.ts:90` 返回 `"loading"`；`frontend/components/llm/LlmConfigGate.tsx:37-41` 只 `setFailed(false)` 不置 `view` | 会话页整屏「正在检查模型配置…」卡死 | 客户端 | — |
| G-04 | 证据链在报告层断裂 | `backend/services/` 报告草稿仅守「无 supported 时清空」；证据段 droppable，预算不足即全量降级 | 报告结论无法回溯到原话 | 算法 | D5 |
| G-05 | 六维没有 0–100 分，唯一分数不可复算 | `AuditReport` 无 score 字段；`clamp_score` 为七维求和 + 截断；`temperature=0.2` 无 seed | 结论不可引用、不可审计 | 算法 | D5 |
| G-06 | 「交叉质询」不存在 | `backend/core/brainstorm_prompts.py` 明写首轮互不可见；四角色并行独白 | 宣传与实现不一致 | 产品 + 算法 | D5 |
| G-07 | 快照恢复从未接通 | `restore_snapshot` 无调用点；启动顺序为建空库→装写标记→上传 | 容器重启覆盖远端唯一历史 | 服务端 | D6 |
| G-08 | 读后写事务在 SQLite 必失败 | 实测 `upgrade FAILED → OperationalError: database is locked`；全库无 `BEGIN IMMEDIATE` | 审计/闭环升级偶发 503 | 服务端 | D6 |
| G-09 | 审计页首屏把产物全挡住 | `frontend/app/session/[id]/audit/page.tsx`：15px 标题 → 164px 装饰图 → 三条状态横幅 → 主行动 | 用户不知道审计在哪开始 | 客户端 + UIUX | D7 |
| G-10 | 报告没有独立路由 | 报告只是 `finished` 分支；`/session/[id]/audit` 无 report 子路由 | 报告无法分享、无法回看 | 产品 + 客户端 | D7 |
| G-11 | `/interview` 零入口 | 全仓 grep 无指向 `/session/[id]/interview` 的 `href` | 面试监考功能等于不存在 | 客户端 | D7 |
| G-12 | 需求描述与四角色能力不匹配 | 16 项能力 0 项完整（7 半成品、5 空壳） | 产品无法对外承诺 | 产品 | 见 PRD |

## 三、P1（明显削弱，18 条）

| 编号 | 问题 | 证据 | 责任域 | 决议 |
| --- | --- | --- | --- | --- |
| G-13 | 照片被遮罩压成纯色块 | 10 处照片带高 104–132px，遮罩后内部亮度差 <1/255；`w2-four-objects` 132px 只取原图 58/620 | 客户端 | D2 |
| G-14 | 全场只有一盏固定的灯 | `theme.css` 的 `html::before`/`body::before` 均在左上；8 页左上减右下 +2.3~+7.1 L% | 客户端 | D1 |
| G-15 | 画面「平」 | 32×32 块亮度 std 中位 0.09–0.34，<1 L% 的面积占 72.7%–87.9% | 客户端 | D1/D2 |
| G-16 | 渐变脏、噪点像纱窗 | 7 个径向叠加 + 青 H194/琥珀 H32 交汇；3px 点阵在 1:1 下成网 | 客户端 | 本轮已换 `noise.png` |
| G-17 | 令牌只被颜色消费 | `var(--v-*)` 1176 次；`var(--fs-*)`/`var(--r-*)`/`var(--gap-*)` 各 0 次 | 客户端 | D3 |
| G-18 | 令牌与 Tailwind 错位 | `--gap-5:24px` vs `gap-5=20px`；`--r-lg:12px` vs `rounded-lg=8px` | 客户端 | D3 |
| G-19 | 正文字号实为 14px | 685 处声明中 14px 342 次（49.9%），令牌正文 18.2% | 客户端 | D4 |
| G-20 | 行高两套节奏 | 90 处 `leading-relaxed`（14px→22.75px 行盒），`theme.css` 声明 15×1.7=25.5 | 客户端 | D4 |
| G-21 | 21 套列模板、6 套容器宽 | 12 页 1320/1280/1240/1180/1080/1024；零复用列模板 | 客户端 | D3 |
| G-22 | 圆角 7 级、图标 18 种尺寸 | 最高频 8px（143 次）与 4px（126 次）都不是令牌值 | 客户端 | D3 |
| G-23 | 中文排版未处理 | `text-spacing`/`hanging-punctuation`/`line-break` 全仓 0 声明 | 客户端 | D4 |
| G-24 | 首屏 190 kB 的 markdown 解析链 | `/session/[id]` 189 kB、`/interview` 180 kB，chunk 551 114.6 kB 仅两路由引用 | 客户端 | — |
| G-25 | 零 memo、零虚拟化、18 处订阅整 store | 全仓 `React.memo` 0；`MessageList.tsx:214` 全量 map；`seenEvents` 只写不删 | 客户端 | — |
| G-26 | 假进度条与歧义空态 | 工作台/面试固定 60% 永不前进；闭环「暂无记录」兼表未开始与无数据 | 客户端 | D7 |
| G-27 | 可达性偏低 | `:focus-visible` 仅 8 处；14 行 `focus:outline-none` 中 7 行无 ring；123 个 `<button>` 缺 `type` 38 个；`aria-invalid` 0 | 客户端 | — |
| G-28 | 术语四套叫法 | 闭环：循环工作室/闭环工作室/Loop 工作室；六维三套名字（代码常量、首页、产品页） | 文案 + 客户端 | D8 |
| G-29 | 六维与「不打分」自相矛盾 | 审计页写「不打分」，报告页给 64 分与上线线 72 | 算法 + 客户端 | D5 |
| G-30 | 中文语气像部署手册 | `lib/chatNotices.ts` 要求「运行 start.bat…执行 python -m workers.run_worker」；登录页讲容器封 SMTP | 文案 | D8 |

## 四、P2（工艺层面，10 条）

| 编号 | 问题 | 证据 | 责任域 |
| --- | --- | --- | --- |
| G-31 | 疑问句确认框 6 处、1 处「不是 X 而是 Y」 | `08-copy.md` 逐条列出 | 文案 |
| G-32 | 中文避头尾缺失导致的孤字 | 截图可见「到发言与原话。」独占一行 | 客户端 |
| G-33 | 图无统一裁切规则 | 同一产品内 center/upper/top 三种裁法混用 | 客户端 |
| G-34 | 服务端 worker 单线程长事务 | claim 与 maintenance 共用 `session_scope`；`local_active=0`，并发上限 2 | 服务端 |
| G-35 | `llm_max_retries=3` 是死配置 | 只在健康页回显，SDK 重试为 0 | 服务端 |
| G-36 | 账户日配额默认 0 | `backend/api/v2/quota.py` 默认值 | 服务端 |
| G-37 | 导出只有客户端 md/json | 无 PDF、无服务端渲染 | 客户端 |
| G-38 | 共享链接需对方已有账号 | `backend/api/v2/shares.py` | 服务端 |
| G-39 | 额度在 BYOK 下不产生收入 | 计费口径与成本口径不同源 | 产品 |
| G-40 | 测试与 lint 缺配 | `npm test` 357/358（本轮已修）；`next lint` 进交互向导；`strict` 关闭 | 客户端 |

## 四·补 · 真实用户独有的四条（09-user）

| 编号 | 问题 | 证据 | 级别 | 责任域 |
| --- | --- | --- | --- | --- |
| G-41 | 陌生访客第一屏就吃「登录已过期，请重新登录」 | `frontend/components/auth/AuthGate.tsx:52` | P1 | 客户端 |
| G-42 | 「结束审计并生成报告」无答题门槛，5 题即可收尾，报告一半「未讨论」 | `frontend/app/session/[id]/audit/page.tsx:103,710` | **P0** | 客户端 + 算法 |
| G-43 | 公开 `/product` 的 `68 / 100`、17 关键洞察是写死仪表盘，被用户当作演示 | `frontend/app/product/page.tsx:136,188-192` | P1 | 客户端 |
| G-44 | 模型名填错的提示藏在页面最底部（「404 一般是 base_url 少了 /v1」） | `frontend/app/settings/llm/page.tsx:52-53` | P2 | 客户端 |
| G-45 | 闭环页把后端函数名写进界面（「后端 retry_run 支持 loop 子 Run」） | `frontend/app/session/[id]/loop/page.tsx:607` | P2 | 客户端 + 文案 |

G-42 是十条角色里唯一由用户直接判定为 P0 的问题：它让「结论可信」这个卖点当场失效。



## 五、问题 ↔ 角色 ↔ 决议 对照

| 角色 | 独立提出的 P0 | 独立提出的 P1 | 直接支撑的决议 |
| --- | --- | --- | --- |
| 美术组 | G-13、G-14 | G-15、G-16 | D1、D2 |
| 设计/图形组 | G-17 | G-18…G-23 | D3、D4 |
| UI/UX 组 | G-09、G-10、G-11 | G-26、G-27 | D7 |
| 客户端组 | G-03 | G-24、G-25 | — |
| 服务端组 | G-07、G-08 | G-34…G-36 | D6 |
| 算法组 | G-04、G-05 | G-29 | D5 |
| 产品组 | G-01、G-02、G-06、G-12 | G-37…G-40 | 见 PRD |
| 文案组 | — | G-28、G-30 | D8 |
| 用户 | 见 `09-user.md` | — | 见 PRD |

## 六、本轮已闭环（不必再排期）

1. 空气层可见性：`PageAtmosphere` + 页面根容器透明化 + `body::before` 层序修正（覆盖 G-14、G-15 的一半）。
2. 照片可读：10 张 seedream 素材 + 照片带加高至 160–190px + 遮罩顶部 alpha 0.04（覆盖 G-13）。
3. 噪点替换：`noise.png` 96×96 真噪点替换 3px 点阵（覆盖 G-16 的一半）。
4. 测试修复：`frontend/tests/report-cover-render.test.cjs:99` 改为兼容新图名，4/4 通过（G-40 的测试部分）。
5. 可访问性实测：9 条路由 WCAG AA 不达标 0 处，中位对比度 10.34–14.89。
