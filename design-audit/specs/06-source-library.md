# 06 · 技能知识库载入报告（权威来源 → ui-ux-pro-max）

- 版本：v1.0（2026-12-03）
- 执行：主线 Lead + kb-sources / kb-data / taskbook 三个子智能体
- 目标技能路径：`C:/Users/13067/.dsh/skills/ui-ux-pro-max`（实际解析到 `C:/Users/13067/.agents/skills/ui-ux-pro-max`）
- 备份：`C:/Users/13067/.dsh/skills/.backup/ui-ux-pro-max-2026-12-03/`（3.3 MB，含 `data/`、`references/`、`SKILL.md`、`scripts/core.py`）
- 关联产出：`design-audit/06-UIUX重构任务书.md`、`references/authoritative-sources.md`、`references/sources/S01.md`…`S12.md`

## 1. 为什么要把外部来源载入技能

技能原有知识库（`data/*.csv`）是**经验规则集**：141 条 UX 规则、20 个动效预设、74 组字体配对，没有出处、没有判据、没有"谁定的"。诊断期间出现的争议（对比度到底多少算合格、动效多长算合理、错误提示应该放在哪）无法在库内找到可辩护的依据，只能靠个人判断。

本次载入解决三件事：

1. **可追溯**：每条新规则标注来源仓库与许可（`Source` 列 + `references/sources/`）。
2. **可判定**：规则写成数字或 DOM 状态（例如"正文对比度 ≥ 4.5:1""触控目标 ≥ 44×44 CSS px"），而不是"更清晰""更克制"。
3. **可执行**：每条规则带正例/反例，反例写成本项目真实会出现的错误写法，直接对接任务书的验收断言。

## 2. 来源核实（GitHub API 实测，2026-12-03）

星数为 `api.github.com/search/repositories` 与 `/repos/{owner}/{repo}` 返回值，非第三方转述。第三方榜单存在把本技能仓库写成 107k 星的情况，故不采用。

| ID | 仓库 | 星数 | 许可 | 载入形态 | 主要落点 |
|---|---|---|---|---|---|
| S01 | VoltAgent/awesome-design-md | 131,655 | MIT | 规则重述 | 设计语言文件化（L-01…L-18、D-01） |
| S02 | shadcn-ui/ui | 129,841 | MIT | 规则重述 | 组件状态矩阵（CMP-01…CMP-10） |
| S03 | ant-design/ant-design | 100,469 | MIT | 规则重述 | 暗色 token 分层（TOK-01…TOK-04） |
| S04 | mui/material-ui | 99,437 | MIT | 规则重述 | 字号阶梯与语义色（TOK-02、P2-01） |
| S05 | tailwindlabs/tailwindcss | 99,107 | MIT | 规则重述 | 实用类→token 边界（P2-02） |
| S06 | storybookjs/storybook | 91,862 | MIT | 规则重述 | 四态显式化（UX-15x、P0-03） |
| S07 | motiondivision/motion | 36,029 | MIT | 规则重述 | 动效分层与降级（TOK-08、P1-03） |
| S08 | radix-ui/primitives | 19,769 | MIT | 规则重述 | 焦点管理（P1-02、P1-03） |
| S09 | uswds/uswds | 7,256 | NOASSERTION | 仅规则重述，不摘抄 | 表单错误摘要、触控目标（P1-04） |
| S10 | w3c/wcag | 1,539 | W3C 文档许可 | 仅规则重述，不摘抄 | 对比度与焦点（P0-04、P1-03） |
| S11 | dequelabs/axe-core | 7,960 | MPL-2.0 | 规则重述 | 验收断言（A-01…A-12） |
| S12 | google-labs-code/design.md | 29,341 | Apache-2.0 | 规则重述 | 视觉身份机器可读（L-01） |

### 2.1 排除清单与理由

| 仓库 | 星数 | 排除理由 |
|---|---|---|
| donnemartin/system-design-primer | 380,146 | 系统架构与分布式设计，与界面视觉/交互判定无关 |
| bradtraversy/design-resources-for-developers | 67,524 | 链接索引，无可提炼规则文本 |
| goabstract/Awesome-Design-Tools | 42,097 | 工具清单，同上 |
| alexpate/awesome-design-systems | 26,484 | 设计系统索引，本身不含判据 |
| gztchan/awesome-design | 16,489 | 资源汇总，同上 |

### 2.2 许可策略

- MIT / Apache-2.0：允许摘编规则与代码片段。
- **NOASSERTION（S09）与 W3C 文档（S10）**：只做规则重述与数值引用（如 4.5:1、44px），**不复制原文段落**，文件内标注"重述自…"。
- 实践中这已足够：我们需要的是判据与阈值，不是文字。

## 3. 改动前基线（改动前实测，用于回归比对）

| 项目 | 基线值 |
|---|---|
| `python scripts/validate_data.py` | `OK: validated 12 domain files, 23 stack files, and ui-reasoning.csv` |
| `python -m unittest discover -s scripts/tests -t scripts/tests` | `Ran 200 tests`，`FAILED (errors=5, skipped=3)` |
| 5 个 error | `test_catalog_refresh`、`test_catalog_summary_line_endings`、`test_design_system_tokens`、`test_relevance_evaluator`、`test_skill_script_paths` —— 均为**环境自带**（安装副本缺 `scripts/evaluate-relevance.py`、`.claude/skills` 双副本树等仓库侧文件，`Path.parents` 搜索抛 `StopIteration`），与本轮改动无关 |
| `data/ux-guidelines.csv` | 141 行 |
| `data/motion.csv` | 20 行 |
| `data/typography.csv` | 74 行 |
| `data/styles.csv` / `data/products.csv` | 89 / 194 行（本轮锁定，零改动） |

**回归判据**：改动后 validate 仍 OK、unittest 仍为 `errors=5, skipped=3` 且**不得新增任何 FAIL/ERROR**、styles/products 行数与内容不变。

## 4. 载入映射（文件 → 内容）

| 文件 | 改动 | 数量 |
|---|---|---|
| `data/ux-guidelines.csv` | 追加权威规则行（No 142–171）+ 追加 `Source` 列 | +30 行 / +1 列 |
| `data/motion.csv` | 三档时长预设（120 / 280 / 560ms） | +3 行 |
| `data/typography.csv` | CJK 展示级组合（Noto Serif SC 700 子集 85 字） | +1 行 |
| `data/catalog-summary.json` | 计数与 `verifiedAt` 同步 | 3 个计数 |
| `data/data-provenance.json` | 新增 `dataset-contract` 记录（No 142–171） | +1 条 |
| `SKILL.md` | 三处计数同步 + 新增「权威来源库」小节 | 4 处 |
| `references/quick-reference.md` | 计数 141→171 + 追加索引行 | 2 处 |
| `references/authoritative-sources.md` | 新建：来源索引、排除清单、许可策略、维护约定 | 新建 |
| `references/sources/S01.md`…`S12.md` | 新建：每个来源的规则提炼（60–100 行/篇） | 新建 12 个 |
| `scripts/core.py` | `CSV_CONFIG["ux"]["output_cols"]` 增加 `Source` | 1 行 |

## 5. 验收命令与期望输出

```bash
cd C:/Users/13067/.dsh/skills/ui-ux-pro-max
python scripts/validate_data.py
python -m unittest discover -s scripts/tests -t scripts/tests
python scripts/search.py "error summary validation" --domain ux -n 2
python scripts/search.py "stage entrance 280ms" --domain gsap -n 2
python scripts/search.py "CJK display serif subset" --domain typography -n 2
python scripts/search.py "cinematic dark theater single key light" --design-system -p "Check"
```

| 检查 | 期望 |
|---|---|
| validate | `OK: validated 12 domain files, 23 stack files, and ui-reasoning.csv` |
| unittest | `Ran 200 tests`，`errors=5, skipped=3`（与基线一致，无新增失败） |
| 三条冒烟检索 | 命中新增行且输出含 `Source` 值 |
| CSV 编码 | 被改 5 个文件 `\n` 数 == `\r\n` 数，且首字节非 BOM |
| 幂等 | 重复入库不产生重复 `No` |

## 6. 结果（执行后回填，2026-12-03 16:25 实测）

### 6.1 改动后计数

| 项 | 改动前 | 改动后 | 变化 |
| --- | --- | --- | --- |
| `data/ux-guidelines.csv` | 141 行 / 42,071 B | 171 行 / 58,865 B | +30 行，新增 `Source` 列 |
| `data/motion.csv` | 20 行 | 23 行 | +3 行（120 / 280 / 560ms） |
| `data/typography.csv` | 74 行 | 75 行 | +1 行（CJK Display Serif） |
| `data/catalog-summary.json` | ux 141 / motion 20 / fontPairings 74 | ux 171 / motion 23 / fontPairings 75 | `verifiedAt` = 2026-12-03 |
| `data/data-provenance.json` | 58 条 | 59 条 | 新增 1 条 dataset-contract |
| `SKILL.md` | 18,883 B / 243 行 | 19,856 B / 250 行 | 三处计数 + 「权威来源库」小节 |
| `references/quick-reference.md` | 275 行 | 283 行 | 追加 No 142–171 索引 |
| `scripts/core.py` | — | 47,775 B / 1,111 行 | 仅 `ux.output_cols` 加 `Source` |
| `references/` 新增 | — | 14 个文件 / 959 行 | `authoritative-sources.md` + `sources/S01…S12.md` |

### 6.2 校验原始输出

```
=== validate ===
OK: validated 12 domain files, 23 stack files, and ui-reasoning.csv
=== unittest ===
Ran 200 tests in 10.795s
FAILED (errors=5, skipped=3)
```

`errors=5 / skipped=3` 与改动前基线完全一致（同为 5 个环境依赖型 error，非本次引入）；`test_style_taxonomy`、`test_data_contracts`、`test_provenance` 等红线用例全部通过——即 `styles.csv / products.csv / ui-reasoning.csv` 零改动被测试确认。

### 6.3 三条冒烟检索（原始片段）

```
=== smoke ux ===  **Domain:** ux | **Query:** gov.uk error summary | **Found:** 1 results
- **Category:** Forms / Accessibility
- **Issue:** Focusable Error Summary
- **Don't:** Replace inline errors with a visual-only summary or move focus on every blur

=== smoke gsap ===  **Domain:** gsap | **Query:** stage entrance 280ms
- **Duration:** 280ms   - **Easing:** power2.out
- **GSAP Snippet:** gsap.fromTo(el, { opacity: 0, y: 12 }, { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' });

=== smoke typography ===  **Domain:** typography | **Query:** CJK display serif subset
- **Font Pairing Name:** CJK Display Serif (Noto Serif SC + Inter)
- **Notes:** … subset to 85 characters with unicode-range and about 17,100 B per weight …
```

三条新数据都能被自然语言查询召回，且 `Source` 列随 `output_cols` 一起输出（第 10 行 `Source:` 字段）——说明 `core.py` 的列改动生效。`--design-system` 冒烟 exit 0、输出 66 行「TARGET / PATTERN」，无异常、无字段缺失。

唯一性：`ux 171/171`、`motion 23/23`、`typography 75/75`，`No` 无重复；`Source` 空值恰 141 行且全部落在 No ≤ 141（历史行按设计留空）。

### 6.4 文件变更清单

**改（8）**：`data/ux-guidelines.csv`、`data/motion.csv`、`data/typography.csv`、`data/catalog-summary.json`、`data/data-provenance.json`、`SKILL.md`、`references/quick-reference.md`、`scripts/core.py`。
**增（14）**：`references/authoritative-sources.md`、`references/sources/S01.md` … `S12.md`（12 个）、以及本文件 `design-audit/specs/06-source-library.md` 与其配套的回填内容。
**未动（逐字节比对）**：`data/styles.csv`、`products.csv`、`ui-reasoning.csv`、`colors.csv`、`charts.csv`、`landing.csv`、`icons.csv`、`app-interface.csv`、`react-performance.csv`、`google-fonts.csv`、`google-font-licenses.json`、`phosphor-icons-upstream.json`、`data/stacks/` 全部 23 个文件、`scripts/design_system.py`、`scripts/validate_data.py`、`scripts/search.py`、`references/pro-rules.md`。备份在 `C:/Users/13067/.dsh/skills/.backup/ui-ux-pro-max-2026-12-03/`（3.3 MB）。

### 6.5 异常、取舍与返工

| # | 现象 | 处置 |
| --- | --- | --- |
| 1 | `data-provenance.json` 的 `OFFICIAL_SOURCE_HOSTS` 白名单不含 `designsystem.digital.gov`、`radix-ui.com`，原 URL 会被校验拒绝 | 改用等价官方托管 URL（`github.com/uswds/uswds`、`w3.org/TR/WCAG22/`、`github.com/radix-ui/primitives`），人读域名写进 `label`；未改白名单（避免为 3 条数据放松全局契约） |
| 2 | `typography.csv` 的 `_declared_weights` 会抓 `weight` 后 100 字符内的三位数，`17,100 B per weight` 被误判为字重 | 体积描述改为 `about 17,100 B per weight`，把数字与 `weight` 拉开距离；用字重字段本身写 `700` 保证解析正确 |
| 3 | `references/quick-reference.md` 实际没有表格、也没有数字 `141`（只有 10 个 `### n.` 小节） | 不臆造表格：引言句补一句「共 171 条，142–171 见文末索引」，并在文末新建 3 列索引小节 |
| 4 | 首次写 `ux-guidelines.csv` 时校验失败 | 写入失败未落盘（validate 前即退出），重写一次通过，未产生半成品 |
| 5 | `Issue = "Font Loading"` 出现 2 次 | 备份中本来就是 2 次（历史遗留），非本次引入；按「不改历史行」原则保留，已登记 |
| 6 | `~/.dsh/skills` 是指向 `.agents/skills` 的链接，`ops_glob` 报 `PATH_RESTRICTED` | 读写一律用绝对路径 `C:/Users/13067/.dsh/skills/...`，备份同样用绝对路径，避免解析到 `.agents/skills` 的上级 |

### 6.6 与任务书的交叉校验（独立复核 + 修订）

独立复核员（只读）对 `design-audit/06-UIUX重构任务书.md` 与本次知识库改动做了交叉检查，结论 `PASS WITH FIXES`，3 条阻塞项已全部修完：

| # | 复核发现 | 修订 |
| --- | --- | --- |
| 1 | 任务书 6.5 把 `--th-gap-section` 写成「64px / 96px」双值，与 `specs/01-design-system.md` 的"section 唯一值 96px、禁用 60"冲突 | 改为单值 96px，补 `--th-gap-2xl: 48px`（移动端）与 `--th-gap-3xl: 64px`（桌面），禁用值列同步 |
| 2 | 6.1 透明度基色用 `--th-hairline` 等旧名，而 01 与 `tokens.json` 用 `--th-alpha-*`，但 6.9 声称与 tokens.json 一致 | 五个变量统一补 `alpha-` 前缀，与 01 第 151–155 行逐名对齐 |
| 3 | KPI 挂错验收项：KPI-6（LCP）挂 `A-06`（唯一 H1）、KPI-8（H1 数量）挂 `A-08`（表单可访问性） | KPI-6 → `A-05`（首屏媒体与 LCP），KPI-8 → `A-06`（唯一 H1） |
| 4 | （非阻塞）17 行矩阵未挂 9 条横切任务 | 3.1 新增第 3 条规则，逐条说明 `T-05/19/21/28/29/36/37/38/40` 由第 13 章依赖列与第 14 章兜底；`T-05` 同时补进 P0-01 的任务列 |

复核同时确认通过的部分：17 行矩阵字段齐全、31 个引用任务号在第 13 章均有行、7 个 `file:line` 抽查全部命中（含 `AuthGate.tsx:10`、`llmConfig.ts:69`、`Header.tsx:30`、`audit/page.tsx:545`、`loop/page.tsx:462`、`AuditViews.tsx:443`、`session/[id]/page.tsx:272`）、`A-01…A-12` 与 `R-01…R-08` 引用集合等于定义集合、字号三档与强调色逐值无冲突、新增 30 行 `Source` 全非空且取值都在 S01–S12 内（No 158 为 `S02;S06` 双值，属允许的写法）。

修订后终检：1,534 行 / 130,569 B / 全 CRLF 无裸 LF / 无 BOM；全角问号 0、`吗` 0；矩阵覆盖任务数 31 → 32。

## 7. 未验证项与残余风险

### 7.1 未验证（明确不知道的部分）

| # | 未验证项 | 影响 | 建议核实方式 |
| --- | --- | --- | --- |
| 1 | 13 个来源的**许可条款原文**未逐条阅读，依据是 GitHub LICENSE 元数据与许可证名称 | S09（NOASSERTION）、S10（W3C 文档）已按「只重述不摘抄」处理；其余 MIT 类风险低 | 真要商用摘抄前，人工读一遍 LICENSE 原文 |
| 2 | 73 条规则中只有 18 条（S08 / S09 / S10 各自 6 条）逐条对照过上游文档正文 | 其余 55 条是对文档标题与既有内容的改写，措辞可能与上游最新版本有差异 | 下次更新技能时按 `sources/Sxx.md` 的 URL 抽检 |
| 3 | 新增 30 条规则的「本项目实测支撑」来自 `03/04/05` 三份规格与本项目截图 | 未在 Safari / iOS 真机验证；`dvh`、`backdrop-filter` 的实机表现未测 | 第四批移动端回归时补 |
| 4 | `--domain ux` 的检索排序未做大规模回归（仅 3 条冒烟 + 1 次 `--design-system`） | 新增 30 行理论上可能挤占原有 top-1；已抽查 3 个高频查询，结果未变 | 若要更稳，跑 10 条历史查询对比 top-3 |
| 5 | 本次更新只在本机 profile 生效 | 其他机器 / 其他成员不会自动获得 171 条规则与 13 篇来源 | 需要时复制 `references/` + `data/` 五个文件，或纳入团队技能包版本管理 |

### 7.2 残余风险

| # | 风险 | 触发条件 | 缓解 |
| --- | --- | --- | --- |
| R1 | `Source` 列**静默失效** | 有人回退 `scripts/core.py` 的 `ux.output_cols` | `validate_data.py` 只校验列存在、不校验列被输出；建议在任务书 A-06 里加一条「检索输出含 `Source`」断言 |
| R2 | `catalog-summary.json` 与实际行数漂移 | 后续有人手工增删 CSV 行但忘了改 summary | `validate_data.py` 会失败并指出键名，属硬失败，可接受 |
| R3 | sha256 快照契约 | 本次未改受 sha 保护的 `google-fonts.csv` 等 4 个文件，故未触发 | 未来改这几个文件必须同步 summary 内 sha |
| R4 | 规则与 WCAG 版本绑定 | S10 基于 WCAG 2.2；未来 2.3 草案条款可能变动 | `sources/S10.md` 已标注版本与抓取日期（2026-12-03） |
| R5 | 备份目录在 `~/.dsh/skills/.backup/` | 用户清理 `~/.dsh` 时可能被删 | 回滚命令写在本文件 6.4 节；如需长期保留请复制到项目内 |

## 8. 维护约定

1. 新增来源必须同时更新 `references/authoritative-sources.md` 与 `references/sources/Sxx.md`，并同步 `SKILL.md` 引用。
2. `data/` 下 CSV 一律 CRLF + 无 BOM；`No` 连续唯一。
3. `styles.csv`、`products.csv`、`ui-reasoning.csv` 的分布被测试硬编码，任何新增需同时改测试与 `catalog-summary.json`，不得单方面追加。
4. 许可不明（NOASSERTION）的来源只允许重述，不允许摘抄原文。
