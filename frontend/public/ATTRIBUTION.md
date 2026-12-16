# 第三方素材署名与许可清单（frontend/public）

本文件是 `frontend/public/**` 内所有非本项目自制素材的署名/许可唯一入口
（问题 H4：v24 五图无 MANIFEST、CC BY 素材未署名）。新增或替换素材时，
必须同时更新对应目录的 `MANIFEST.json` 和本文件；`backend/tests/test_round154_rag.py`
会校验 v24 清单存在且覆盖全部 v24 文件。

- 生成时间：2026-12-16
- 许可文本链接：CC BY 3.0 <https://creativecommons.org/licenses/by/3.0/> ·
  CC BY-SA 2.0 <https://creativecommons.org/licenses/by-sa/2.0/> ·
  CC BY-SA 4.0 <https://creativecommons.org/licenses/by-sa/4.0/> ·
  CC0 1.0 <https://creativecommons.org/publicdomain/zero/1.0/>

## 1. 当前在用的第三方素材（必须署名）

| 文件 | 用途（引用位置） | 作者 | 许可 | 来源 |
| --- | --- | --- | --- | --- |
| `media/doc-letterpress.webp` | `frontend/components/HistoryDrawer.tsx:188` 历史抽屉缩略图（第 4 张轮换） | VIGNERON | CC BY 3.0 | <https://commons.wikimedia.org/wiki/File:Casse_de_typographe,_Grandjean_-_mus%C3%A9e_Champollion.JPG> |

CC BY 3.0 要求：署名作者、标注许可、给出许可链接，并说明是否作修改。本项目对该图
只做了裁切/压缩（属于修改），署名文字建议：

> 照片：VIGNERON，《Casse de typographe, Grandjean - musée Champollion》，CC BY 3.0，
> 经裁切与压缩；来源 Wikimedia Commons。

**待办（不在本修复写作用域内）**：`frontend/app/**`、`frontend/components/**` 由其他小组
负责，在应用内（如关于页或图片旁）补上述署名；本文件先保证仓库侧有可追溯的署名文本。

## 2. 未引用但保留的第三方素材（一旦启用必须先署名）

这些文件当前零运行时引用，保留原因见第 5 节；**若未来被引用，署名义务立即生效**，
尤其 CC BY-SA 系列还带 ShareAlike（相同方式共享）义务。

| 文件 | 作者 | 许可 | 来源 |
| --- | --- | --- | --- |
| `media/v19/city-bokeh.jpg` | i see world in lines（Flickr） | CC BY-SA 2.0 | <https://commons.wikimedia.org/wiki/File:EOS_RF_50_F12._bokeh_distant_lights_(31351925867).jpg> |
| `media/v19/forest-light.jpg` | 见 Commons 文件页（元数据以 HTML 形式存于旧清单） | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:D%C3%BClmen,_Umland_--_2014_--_7056.jpg> |
| `media/v19/wet-asphalt.jpg` | SchuminWeb | CC BY-SA 2.0 | <https://commons.wikimedia.org/wiki/File:Reflection_of_the_Roanoke_Star_on_wet_asphalt_(02).png> |
| `media/v19/glass-facade.jpg` | Wiki.cullin | CC0 | <https://commons.wikimedia.org/wiki/File:Curved_modern_apartment_building_with_glass_stairwell_tower.jpg> |
| `media/v19/silk-flow.jpg` | Daderot | CC0 | <https://commons.wikimedia.org/wiki/File:Kosode_(garment_with_small_wrist_openings),_view_4,_Edo_period,_19th_century,_stream,_flowing_plant,_house_and_insect_cage_design_on_purple_and_light_green_tussah_silk_crepe_ground_-_Tokyo_National_Museum_-_DSC06004.JPG> |
| `media/doc-paper-scan.webp` | Scanned by Aristeas（Roman Eisele） | Public domain | <https://commons.wikimedia.org/wiki/File:Blue_and_golden_paper_marbling,_book_back_cover,_Germany,_around_1880.jpg> |
| `media/doc-reading-room.webp` | Carol M. Highsmith | Public domain | <https://commons.wikimedia.org/wiki/File:LOC_Main_Reading_Room_Highsmith.jpg> |

## 3. 本项目自制 / AI 生成素材

| 范围 | 来源 | 许可 |
| --- | --- | --- |
| `media/plate-*.webp`、`media/tex-*.webp` | 自研生成（`seedream-5.5`，模型 `bytedance/doubao-seedream-5.5`，prompt 见根 `media/MANIFEST.json`） | 自持，无第三方权利 |
| `media/loop-night-desk.mp4` | ffmpeg Ken Burns，派生自 `plate-night-window.webp` | 跟随上游（自持） |
| `media/v19/glow-*.jpg` | 程序化生成（PIL） | 自持 |
| `media/v19/poster-*.jpg` | `seedream-5.5` 生成 | 自持 |
| `media/v24/plate-*.jpg` | **来源未知（仓库无生成记录）** | **UNKNOWN，待补**（见 `media/v24/MANIFEST.json`） |
| `frontend/public/avatars/*.jpg`、`fonts/*.woff2` | 项目自制 / 按 SIL OFL 分发的 Noto 子集 | 见各目录说明 |

## 4. 已移除素材（2026-12-16，H4）

以下文件零运行时引用、无脚本生成或消费，且随 `public/` 公开可下载，等于免费分发，
已删除并在对应清单保留哈希以便追溯（grep 证据：对 `frontend/app|components|lib|hooks|store`
与 `backend|scripts` 搜索文件名词根，唯一命中是 `frontend/app/theme.css:729` 的注释
`.ardot/html/v22/*.html`，不是资源路径）：

- `media/v22/plate-audit.webp`、`plate-landing.webp`、`plate-login.webp`、
  `plate-report.webp`、`plate-workbench.webp`（5 个，594 KB，v24 的前一代原型底图）
- `media/v24/bg-a.jpg`、`bg-b.jpg`、`bg-c.jpg`（3 个，777 KB，零引用背景图）

## 5. 未引用但保留的素材（标 unused，不删除）

删除需要同时确认「无运行时引用 + 无生成/消费脚本 + 无未来耦合」，以下仅满足第一项：

| 文件 | 保留原因 |
| --- | --- |
| `media/plate-night-window.webp`、`media/loop-night-desk.mp4` | `scripts/assets/build_v18.py` 生成并用 `__IMG:` 引用；落地页 hero 视频候选 |
| `media/plate-paper-stack.webp`、`media/plate-proof-desk.webp`、`media/tex-lamp-flare.webp`、`media/doc-paper-scan.webp`、`media/doc-reading-room.webp` | 由 `scripts/assets/collect.py` 生成、`build_v18.py` 引用；`frontend/components/layout/PageAtmosphere.tsx` 仍保留 `/media/${plate}` 动态接口 |
| `media/v19/**`（13 图） | `scripts/assets/prep_v19.py`、`scout.py`、`build_v19.py` 以该目录为输入；删除会破坏素材流水线 |
| `img/noise.png`、`logo/mark-ink.svg`、`logo/mark-paper.svg`、`logo/mark-small.svg` | 被 `frontend/app/theme.css:509`、`frontend/public/logo/README.md` 声明为设计资源；体积可忽略 |

维护规则：以上任一项被真正启用时，先把它加入 `usage: in-use` 并补署名，再删除 unused 标记。

## 6. ShareAlike 提醒

CC BY-SA 2.0 / 4.0 素材一旦出现在对外发布物中，其**改编作品**需以相同许可发布。
当前这些图片均未被渲染，因此不触发；若要启用，请先确认产品自身的许可策略，
或改用 CC0 / 自持素材。
