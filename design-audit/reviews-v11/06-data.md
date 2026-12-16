# 数据产品组 · 提前审 v11 评审（指标口径 / 可解释性 / 数据一致性 / 隐私留存）

> 只读评审：`sqlite3 -readonly`（URI `file:backend/data/local_ui_review.db` 加 `mode=ro`）、本地 8001 只读接口、源码静态阅读。未改代码、未起服务、未跑 build。所有数字为 2026-12-16 14:2x–14:5x 实测。

## 一句话结论与评分

- 总分 **31 / 100**。
- 分项：指标口径一致性 30 · 结论可解释性 34 · 数据一致性 32 · 隐私与留存 38 · 可观测性（埋点/配额）24。
- 一句话：界面是「六维」的，数据不是——同一个「缺口」在一屏里能是 3、5、7，导出件里是 0。
- 实测基线：`audits` 12 行（completed 5 / closing 2 / active 3 / failed 1 / opening 1）、`runs` 82 行、`evidence` 0 行、`audit_report_revisions` 4 行、`events` 280 行 9 种 type。
- 核对方式：DB 只读查询 + `GET /api/v2/audits/{id}` + `POST /api/v2/sessions/{id}/report-link` + `GET /api/v2/public/reports/{token}`（cookie 会话，本地 8001）。

## 对账明细（页面 N vs 库内 N）

| # | 位置 | 页面/导出显示 | 库内实值 | 对账 SQL 或出处 |
|---|---|---|---|---|
| 1 | bbaa46b5 右栏 | 6 问已回答 | 6 题、6 题已答 | `SELECT COUNT(*), SUM(answer_message_id IS NOT NULL) FROM audit_questions WHERE audit_id LIKE 'bbaa46b5%'` |
| 2 | bbaa46b5 摘要 | 「覆盖 6 个维度」 | 覆盖 3/6（supported 0 + gap 3） | `json_extract(report_json,'$.summary')` vs `json_each(report_json,'$.dimension_states')` |
| 3 | bbaa46b5 缺口 | 3（统计块）/ 5（摘要）/ 7（清单） | gap 维度 3、gap+needs_clarification 5、unresolved_gaps 7 | 同上 |
| 4 | 0ba9aa5c 已回答 | 4 问已回答 | 题行 1、已答 0，报告维度 answered 求和 4 | `SELECT COUNT(*), SUM(answer_message_id IS NOT NULL) FROM audit_questions WHERE audit_id LIKE '0ba9aa5c%'` |
| 5 | 0ba9aa5c 待补 | 3（摘要「3 维待补」） | 2（awaiting 1 + needs_clarification 1），另 1 维是 gap | `json_each(report_json,'$.dimension_states')` 逐维 assessment |
| 6 | 0ba9aa5c 快照 | 公开 payload `dimension_states=[]` | report 内 6 维完整 | `SELECT json_type(dimension_states_json) FROM audits WHERE id LIKE '0ba9aa5c%'` → `object` |
| 7 | 3fb3ef5c 结束原因 | 页面「正常结束」 | 代码规则应 `user_ended`（1 题 1 答），实际 `completed` | `SELECT end_reason FROM audits WHERE id LIKE '3fb3ef5c%'` |
| 8 | bbaa46b5 导出 | 「待答问题 0 条」 | 页面「待补 3」「缺口 3」「未解决缺口 7 条」 | `frontend/lib/reportExport.ts` 元信息 `Σ max(0, asked-answered)` |

## P0（7 条）

1. **「缺口」是一个词、四个数，演示审计一屏内互不相容。**
   证据：`bbaa46b5aa254b0c91476ee5213d649a` 的 `SELECT json_extract(report_json,'$.summary')` 写「0 个已支撑、5 个存在缺口或需澄清、0 个未讨论」；页面大字按维度数渲染「3 维存在缺口」（`frontend/components/audit/AuditViews.tsx:188-196`）、统计块「缺口 3 / 待补 3 / 未讨论 0」（`:198-227`）、「未解决缺口」区按清单条数渲染「7 条」（`:378`）、右栏按覆盖口径渲染「覆盖 3/6」（`frontend/components/audit/DimensionRail.tsx:52`）。导出件是第五个口径：「待答问题 0 条」（`frontend/lib/reportExport.ts` 元信息累加 `Σ max(0, asked-answered)`）。
   影响：用户无法判断哪一个是结论，对外汇报引用哪个都会被质疑。
   建议：后端下发唯一 `AuditMetrics`（coverage/gap/unresolved 各带 definition），前端只渲染不计算。

2. **`end_reason` 在数据层被覆盖成假的「正常结束」，全库 `user_ended` 为 0。**
   证据：`SELECT COALESCE(end_reason,'<NULL>'), COUNT(*) FROM audits GROUP BY 1` → `completed 7 / failed 1 / NULL 4`，无 `user_ended`、无 `cancelled`；`3fb3ef5c`（1 题 1 答）、`9631078a`（2 题答 1）、`e9af3276`（2 题答 2）都低于 3 题门槛，却都是 `completed`。代码 `backend/services/control_intents.py:282-287` 明写「不足 3 题记 `user_ended`，避免报告谎称正常结束」，同文件 `:440-450` 扫描器补推进分支硬写 `end_reason=C.EndReason.completed`；`backend/workflows/audit_apply.py:370-390`、`:455-475` 用 `_end_reason_of(audit)` 原样落库。
   影响：产品承诺「提前结束如实标注」在数据里一次都没发生，三份报告对外都是「正常结束」。
   建议：补推进分支复用 `end_reason_for_question_count()`，并给 `audits.end_reason` 加枚举 CHECK。

3. **题目硬上限有三份常量（6 / 12 / 18），给用户看的那个是错的。**
   证据：`backend/domain/contracts/constants.py:124-126` = TARGET 6 / HARD_LIMIT 12 / MIN_ANSWERED 3；`frontend/lib/auditViewLabels.ts:11` = 18，`:122-126 questionOrdinalText()` 缺省 total=18，题卡实际渲染「第 N / 18 问」；`backend/domain/contracts/models_product.py:447` `ordinal` 上限 = 12；DB `audits`/`audit_questions` 两表 CHECK 又是 18。
   影响：第 13 题起 Pydantic 先炸、DB 放行、UI 显示「/18」，三个组件对「还能问几题」三种答案。
   建议：删掉前端常量，改由 `GET /audits/{id}` 下发 `question_target / hard_limit`。

4. **「已回答 N」可以由报告反推并超过实际题数：右栏「4 问已回答」，库里只有 1 题、0 题已答。**
   证据：`SELECT COUNT(*), SUM(answer_message_id IS NOT NULL) FROM audit_questions WHERE audit_id LIKE '0ba9aa5c%'` → `1 / 0`，但 `report.dimension_states` 的 answered 求和为 4、`report.question_count=4`；`frontend/lib/auditViewProgress.ts:40-54 answeredCount()` 先数问题=0，再用报告维度求和=4，最后只对 `report.questionCount` 做 `Math.min(4,4)=4`。
   影响：「已回答」不可复核，且能大于总题数（页脚模板为 `已答 ${answeredNow}/${questions.length} 题`，`frontend/app/session/[id]/audit/page.tsx:860`）。
   建议：answered 只认 `audit_questions.answer_message_id`，报告维度值禁止参与计数。

5. **六维快照与报告是两份数据源，旧数据的 object 型快照被静默吞成空数组。**
   证据：`SELECT substr(id,1,8), json_type(dimension_states_json) FROM audits` → `0ba9aa5c|object`（`{"states":[...]}`），其余 11 行 `array`；`backend/repositories/audit_common.py:96-104 _load_list()` 非 list 一律 `return []` 仅 warning；`backend/repositories/audit_report.py:125-145 audit_to_snapshot()` 与 `backend/api/v2/public_reports.py:140-147 _public_snapshot()` 都用它 → 该审计公开 payload 的 `dimension_states=[]`，只有 `report.dimension_states` 有 6 维；前端靠 `frontend/lib/auditViewNormalize.ts` 的快照/报告 fallback 掩盖。
   影响：页面看不出，任何直接读 API 的消费方看到 0 维——这正是此前修过的「snapshot 与 report 冲突」在数据层的残留。
   建议：迁移期把 object 型转 array 并加 `json_type` 校验，`_load_list` 对非 list 改为 fail-loud。

6. **30 天公开链接不是快照，还把内部 ID 发出去，与页面承诺相反。**
   证据：`POST /api/v2/sessions/683207d0.../report-link` 的 token base64 解码即 `683207d0...:bbaa46b5...:1799995838`（session_id、audit_id 明文，`backend/api/v2/public_reports.py:102-109 issue_token()`）；`GET /api/v2/public/reports/{token}` 实测 8773 字节，`report.audit_id`、`dimension_states[].asked_question_ids/answered_question_ids/open_issue_ids` 全在 payload 里（`public_reports.py:36-46 _PUBLIC_FIELDS` 只做顶层白名单）；读取走 `audit_repo.get_audit()` 当前行而非 `audit_report_revisions`，且 `backend/repositories/audit_report.py:79-122 _remark_report_numbers()` 每次读都按当前证据重算 `unverified_numbers`；页面却写「不含问答原文，也不含内部字段」（`frontend/app/session/[id]/report/page.tsx:130-140`）。
   影响：链接内容 30 天内可变、不可复现、无法撤销，内部题号/议题号随链接外泄，且没有「谁看过」的记录。
   建议：签发时冻结报告与维度到独立表，读取只认冻结副本；白名单改递归，或把 ID 换成不可反查的公开短码。

7. **「结论可追溯」在数据层是空的：证据表 0 行、`evidence_refs` 全空、已支撑/缺口是纯字符串。**
   证据：`SELECT COUNT(*) FROM evidence` = 0；`SELECT COUNT(*) FROM audit_questions WHERE evidence_refs_json NOT IN ('[]','')` = 0；`GET /api/v2/audits/bbaa46b5...` 的 6 条 question 全部 `evidence_refs=[]`；`AuditReport` 的 `supported_points/unresolved_gaps/recommended_experiments` 都是 `list[str]`，无 question_id/issue_id/refs 字段（`backend/domain/contracts/models_product.py:462-481`）。
   影响：用户点开任何一条「缺口」，追不到是哪一问、哪条证据、哪个议题；报告被质疑时无法自证。
   建议：报告条目改为 `{text, source_question_ids, evidence_refs}` 结构，并在 UI 上加可点证据。

## P1（7 条）

1. **模型把内部 32 位 ID 写进了用户可读摘要。** `9631078a` 的 `report_json.summary` 原文含 `a3b5c07173c94cc7b5e2fedbcbd504bf`（仍为 open 的 issue）、`98134d24bf4448d69e92ffe9de414973`（决策）、`8e65d74463354e3e9bfcc18e845c7f75`（成功标准），这些 ID 只在 `product_states.payload_json` 与 `audit_questions.issue_refs_json` 出现，`messages.content` 中 0 次（SQL `LIKE '%a3b5c071%'` 可复现）。影响：用户看不懂、复制出去就是内部标识；建议摘要生成后做 ID→标题替换。
2. **「数字未验证」把报告自己算出来的计数判成外部事实。** `bbaa46b5` 的 `unverified_numbers=["0"]`（来自摘要「0 个已支撑」）、`3fb3ef5c` 的 `["30"]`（来自「近 30 天」时间窗口）；机制是 `backend/services/number_guard.py` 的 `_NUMBER_RE` + `number_is_traceable()` 只比数值是否出现在来源原文，不看单位/量纲（`backend/workflows/audit.py:205-215` 传入的 texts 含 summary）。影响：每份报告都被标「数字未验证」，徽标疲劳；建议对「计数类数字」建立结构化来源（指标 ID）后再校验。
3. **事件流说「审计被取消」，实际最终完成。** `3fb3ef5c` 在 `2026-12-13T10:05:13Z` 有 `audit.updated` payload `{"audit":{"audit_id":"3fb3…","status":"cancelled"},"control":"cancel_requested"}`（只是取消在跑的 answer run），最终审计 `completed`；来源 `backend/services/control_intents.py:276-279 cancel_audit_event()` 返回 `{"status":"cancelled"}`、`:328` 以 `audit_updated` 发出。影响：任何基于事件的看板/告警会统计出「取消率」假数据；建议拆成 `audit.run_cancel_requested` 与 `audit.ended` 两种 type。
4. **会话阶段与审计状态长期脱节。** `SELECT phase FROM sessions WHERE id LIKE '2e87b342%'` = `auditing`，其审计 `0ba9aa5c` 已 `completed`；`132f87f4` 同为 `auditing` 但审计为 `opening`。影响：工作台仍显示「审计中」、`audit_completed` 才放行的「重新审计」入口不可用；建议以 `audits.status` 为会话阶段的唯一真源并在读取时兜底推进。
5. **配额按会话主归集，跨账号串账 13 条。** `SELECT s.owner_email, r.owner_email, COUNT(*) FROM runs r JOIN sessions s ON s.id=r.session_id WHERE s.owner_email<>r.owner_email` → `qa.realkey@example.com | 18229499131@163.com | 5`、`| a@example.com | 2`、`| qa.browser@example.com | 6`；`backend/services/quota_service.py:89-97 usage_since()` 只按 `SessionRow.owner_email` 过滤，未用 `runs.owner_email`；token 实测 `qa.browser` 名下 11977 tok 被记到会话主头上。另有 `_budget_numbers()` 对未终结 Run 按 `60000+14000=74000` 全额预占（`:82-87`），两个排队即可顶爆 5 万日限；`snapshot()` 的 `reset_at = 此刻+24h`（`:135`）恒定，滚动窗口语义没落地。
6. **导出件与页面不同源，且导出用客户端时钟。** 页面「待补 3 / 缺口 3 / 未解决缺口 7 条」，导出 Markdown 写「待答问题 0 条」（`frontend/lib/reportExport.ts` 用 `Σ(asked-answered)`），并含审计 ID 与会话 ID；文件名与「导出时间」取浏览器 `new Date()`。影响：同一份审计的纸面结论与屏幕结论不一致，导出时间可伪造。
7. **关键动作零埋点。** `SELECT type, COUNT(*) FROM events GROUP BY 1` 只有 `run.queued 51 / run.completed 50 / run.started 36 / step.started 35 / run.failed 34 / audit.updated 19 / product_state.updated 17 / run.cancelled 3 / loop.updated 2`，没有 question/answer/assess/report/export/public-view/quota-denied；导出是纯前端 Blob（无请求），公开链接的生成与查看均不落库不写事件。影响：无法回答「用户在第几问放弃」「谁导出了报告」「谁看过公开链接」，也无法做留存/漏斗。

## P2（4 条）

1. `frontend/lib/auditViewProgress.ts:63-72 auditProgressLabel()` 全局无调用点（仅测试引用），且注释把常量路径写成 `domain/constants.py`（实际 `backend/domain/contracts/constants.py`），属于会误导下一次改动的死代码，建议删除或接回真渲染。
2. `audits.updated_at` 存在 epoch 秒字符串 `1796433091`（`0ba9aa5c`），与其余 ISO 行混排在同一 VARCHAR 列，任何按字符串排序或 `>= since` 过滤都会出错，建议统一 ISO 并加格式校验。
3. `audit_report_revisions` 4 行、`audit_assessment_revisions` 8 行有数据但无任何 API/UI 暴露（`backend/repositories/audit_report.py:63 list_report_revisions()` 无路由），修订历史写了没人能看，建议提供「报告变更对比」入口。
4. `_FINISHED_STATUSES` 含 `failed/cancelled`（`backend/api/v2/public_reports.py:49-53`），失败的审计也能签发公开链接，访客看到「已取消，未生成结论」的空页，建议只允许 `completed` 且报告非空时签发。

## 用户没测出来、也想不到的 bug（4 条）

1. **「已答 4/1 题」是可达状态。** `answeredCount()` 的 `Math.min` 只对 `report.questionCount` 截断，不对 `questions.length` 截断；只要报告维度里的 answered 和实际题行数不一致（legacy 导入、删题、重试写报告都会造成），页脚就会渲染出大于分母的分子。证据：`frontend/lib/auditViewProgress.ts:40-54` 与 `0ba9aa5c` 的 `1 题 / 0 答` vs 报告 4。
2. **「数字未验证 0」这个徽标本身就是错的。** `bbaa46b5` 的 `["0"]` 点击后在正文按 `(^|\D)0(\D|$)` 找最短命中（`frontend/components/audit/AuditViews.tsx:151-175`），命中的是「0 个未讨论」这种统计句——把报告自己的口径计数标成了需要外部来源的事实断言。
3. **30 天链接里藏着 audit_id 与 session_id。** `_PUBLIC_FIELDS` 是顶层白名单，`report.audit_id` 与 `dimension_states[].asked_question_ids` 一路下发；token 本身也只是 base64（`public_reports.py:102-109`），拿到链接的人 decode 就得到内部会话标识，与页面「不含内部字段」的文案直接冲突。
4. **`generated_by` 是无条件写死的。** `backend/workflows/audit.py:221` 无论摘要是否走了 fallback 都写 `generated_by="model"`；`bbaa46b5` 的摘要原文却是「本摘要由结构化审计记录生成，未使用模型撰写」，同屏徽标显示「模型生成」（`AuditViews.tsx:194-196`）——字段与文本互相打脸，且用户无法判断哪句可信。

## 优化空间（4 条）

1. **把「算数」从页面收回到服务端。** 现状是覆盖数、缺口数、已回答数各自由组件现场 reduce（`AuditViews.tsx:139-147`、`auditViewProgress.ts:40-72`、`DimensionRail.tsx:31-52`），任何一处改口径都会分叉。应下发 `AuditMetrics` 并附 `definition` 文本，页面零计算，导出复用同一份。
2. **公开报告从「活链接」改成「冻结快照」。** 现在读当前 `audits` 行、每次重算未验证数字、无撤销、白名单不递归。改成签发时冻结 JSON + 维度 + 未验证数字，配撤销接口与访问日志，白名单递归到字段级。
3. **补上能回答产品问题的埋点。** 至少 question_asked / question_answered / assessment_written / report_generated / report_exported / public_report_viewed / quota_denied 七类，带 `audit_id`、`question_id`、`ordinal`、`duration_ms`；导出改服务端签发（可审计、可下载计数）。
4. **加数据质量门禁。** 启动或 CI 校验：`dimension_states_json` 必须是 array、`end_reason` 必须在枚举内、`audits.question_count` 必须等于 `audit_questions` 行数、时间列必须 ISO、`evidence_refs` 非空率。当前这些问题都是「静默降级 + 前端兜底」掩盖的，门禁一上就能挡住 0ba9 这类脏数据。

## 最狠的一条判断

**这套系统的「六维结论」不是数据，是三个组件各自算出来的文案。** 覆盖、缺口、已回答、未验证数字各有独立算法和回退链，没有任何一个数能被另一处复核；`evidence` 表 0 行意味着「结论可追溯」从数据层就没建立，所谓可解释性只到措辞层。而它又以「30 天快照」的名义把这份自相矛盾、含内部 ID、不可撤销的报告发给外部——审计产品的唯一卖点是「结论经得起查」，现在用户看到的每个数字都是一次前端 reduce 的即时结果，刷新一屏就可能换一个说法。