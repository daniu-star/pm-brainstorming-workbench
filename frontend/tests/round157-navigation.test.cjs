"use strict";

/**
 * Round157 线性流程与导航重构：关键页面/组件的源码契约断言。
 *
 * 防回归点（都是本轮修掉的真问题）：
 * 1. Chrome 不再用营销锚点（/#start、/product#…）当「阶段导航」，点哪都跳回落地页；
 * 2. landing 有「继续上次会话」入口，建会话后保留草稿，不再逼用户重敲；
 * 3. 工作台 / 审计 / 报告 / 闭环页都挂同一条 LeadBar，下一步统一由 lib/lead.ts 推导；
 * 4. 报告页主 CTA 是「进入闭环工作台」，不是回落地页；
 * 5. 工作台在 <xl 宽度也能完成澄清（简报 tab），不再只有 1280px 以上才看得到确认按钮；
 * 6. 「查看画布」语义正确（打开画布投影），闭环页有「产品已落地」交付区；
 * 7. 登录回跳保留 query；历史抽屉用 v2 阶段名与「下一步」提示。
 */

const path = require("node:path");
const fs = require("node:fs");
const test = require("node:test");
const assert = require("node:assert/strict");

const FRONTEND_ROOT = path.join(__dirname, "..");

function readSource(...parts) {
  return fs.readFileSync(path.join(FRONTEND_ROOT, ...parts), "utf8");
}

test("Chrome：移除营销锚点阶段导航，品牌/阶段不再把用户送回落地页", () => {
  const src = readSource("components", "layout", "Chrome.tsx");
  assert.ok(!src.includes("/#start"), "阶段条不能再链到落地页锚点");
  assert.ok(!src.includes("/product#"), "阶段条不能再链到产品全景锚点");
  assert.ok(!src.includes('aria-label="阶段"'), "旧的五阶段营销导航已删除");
  assert.ok(src.includes("const brandHref = sessionId ? `/session/${sessionId}` : \"/\""), "品牌在会话内回工作台");
  assert.ok(src.includes('"返回当前会话工作台"'));
  assert.ok(src.includes('resumeHref = sessionId ? `/session/${sessionId}` : "/#resume"'), "使用记录在落地页指向续接区");
  assert.ok(src.includes("历史会话"), "桌面端有历史会话入口");
  assert.ok(src.includes("登录后会自动打开") || src.includes("pm:auth-resolved"), "匿名看历史先登录、登录后自动打开");
});

test("landing：新增「继续上次会话」区与 LeadBar；建会话后不再清空草稿", () => {
  const src = readSource("app", "page.tsx");
  assert.ok(src.includes('id="resume"'), "落地页必须提供 #resume 锚点");
  assert.ok(src.includes("继续上次会话"));
  assert.ok(src.includes("listSessions({ limit: 3 })"), "只拉最近 3 条，不做重列表");
  assert.ok(src.includes("LeadBar"));
  assert.ok(src.includes("<LeadBar lead={leadForLanding()} quiet />"), "landing 展示第 1 步但不给下一步按钮");
  assert.ok(!src.includes('writeDraft("")'), "建会话后保留草稿，回来不用重输");
  assert.ok(src.includes("下一步：${nextText}"), "最近会话卡片带下一步提示");
  assert.ok(src.includes("/session/${item.id}"), "卡片直达对应会话工作台");
});

test("landing/product：不再给 Chrome 传已删除的 current 属性", () => {
  const landing = readSource("app", "page.tsx");
  const product = readSource("app", "product", "page.tsx");
  assert.ok(!/current="0[1-5]"/.test(landing), "landing 不应再传 current");
  assert.ok(!/current="0[1-5]"/.test(product), "product 不应再传 current");
  assert.ok(product.includes("<Chrome loginTone=\"line\" />"));
});

test("session 工作台：挂 LeadBar；<xl 也有简报/画布 tab；监听 pm:open-canvas；闭环入口不再散落", () => {
  const src = readSource("app", "session", "[id]", "page.tsx");
  assert.ok(src.includes("LeadBar"));
  assert.ok(src.includes("leadFromSession({"));
  assert.ok(src.includes('aria-label="视图切换"'), "窄屏视图切换保留");
  assert.ok(src.includes('xl:hidden'), "tabs 在 <xl 必须可见（原 md:hidden 让 768–1279 完全没入口）");
  assert.ok(src.includes("brief-mobile") && src.includes("brief-desktop"), "简报在窄屏与宽屏都有落点");
  assert.ok(src.includes("pm:open-canvas"), "画布按钮通过事件打开浮层");
  assert.ok(!src.includes("shouldShowLoopEntry"), "闭环入口统一由 LeadBar 的下一步承担");
  assert.ok(src.includes("查看画布") || src.includes("leadSecondary"), "画布步有次要入口");
});

test("画布空态按钮是「刷新画布」：画布是确定性投影，语义不再叫「生成」", () => {
  const src = readSource("components", "canvas", "CanvasPanel.tsx");
  assert.ok(src.includes("刷新画布"), "空态按钮叫刷新");
  assert.ok(!src.includes('"生成画布"'), "不再出现生成话术");
  const store = readSource("store", "sessionStore.ts");
  assert.ok(store.includes("刷新画布失败"), "失败提示同名");
});

test("InputBox：按钮改「查看画布」；audit_completed 引导进入闭环（不再同时出现审计入口）", () => {
  const src = readSource("components", "chat", "InputBox.tsx");
  assert.ok(src.includes("查看画布"));
  assert.ok(!src.includes("生成画布"), "画布是确定性投影，不是模型生成");
  assert.ok(src.includes("pm:open-canvas"));
  assert.ok(src.includes("下一步进入闭环工作台"));
  assert.ok(src.includes("进入闭环"));
  assert.ok(src.includes("router.push(`/session/${sessionId}/loop`)"));
  assert.ok(src.includes('v2Phase === "brainstorming" : phase === "brainstorm"'), "画布/审计入口只在讨论阶段出现");
});

test("BriefCard：有稳定锚点 id，供 LeadBar 的「完成澄清」定位", () => {
  const src = readSource("components", "brief", "BriefCard.tsx");
  assert.ok(src.includes('id="brief-card"'), "简报卡必须有锚点");
  const clean = src.replace(/\r/g, "");
  assert.ok(clean.includes('id="brief-card"\n        data-tilt'), "id 必须单独成行，不能破坏原属性");
});

test("audit 页：挂 LeadBar；report 页：主 CTA 改成进入闭环、审新议题降为次链", () => {
  const audit = readSource("app", "session", "[id]", "audit", "page.tsx");
  assert.ok(audit.includes("LeadBar"));
  assert.ok(audit.includes("leadFromSession({"));
  assert.ok(audit.includes("pathname: `/session/${sessionIdParam ?? \"\"}/audit`"));

  const report = readSource("app", "session", "[id]", "report", "page.tsx");
  assert.ok(report.includes("LeadBar"));
  assert.ok(report.includes("进入闭环工作台"));
  assert.ok(report.includes("查看闭环进度"));
  assert.ok(report.includes("href={`/session/${sessionIdParam}/loop`}"));
  assert.ok(report.includes('href="/?from=report"'), "审新议题仍可达，但只是文字链");
  // 主按钮不再是回落地页
  assert.ok(!/className="v-btn v-btn-solid mt-3 w-full justify-center"\s*>\s*审一个新议题/.test(report));
});

test("loop 页：挂 LeadBar；决策区/启动区有锚点；shipped 显示产品已落地交付区", () => {
  const src = readSource("app", "session", "[id]", "loop", "page.tsx");
  assert.ok(src.includes("LeadBar"));
  assert.ok(src.includes('id="loop-start"'));
  assert.ok(src.includes('id="loop-decision"'))
  assert.ok(src.includes("atLoopStart: !currentLoopId"), "闭环启动页的下一步落在启动面板");
  assert.ok(src.includes("产品已落地"));
  assert.ok(src.includes("交付完成"));
  assert.ok(src.includes("/session/${sessionId}/report"));
  assert.ok(src.includes("/?from=ship"));
  assert.ok(src.includes("shipped") && src.includes('currentLoop?.status === "shipped"'));
});

test("HistoryDrawer：v2 阶段徽标 + 下一步提示，旧四阶段兜底", () => {
  const src = readSource("components", "HistoryDrawer.tsx");
  assert.ok(src.includes("clarifying: { label: \"澄清简报\""));
  assert.ok(src.includes("brainstorming: { label: \"八席讨论\""));
  assert.ok(src.includes("auditing: { label: \"六维审计\""));
  assert.ok(src.includes("audit_completed: { label: \"闭环迭代\""));
  assert.ok(src.includes("leadForSummary"));
  assert.ok(src.includes("下一步：${nextLabel}"));
});

test("AuthGate：登录回跳保留 query（loginNext），不再只带 pathname", () => {
  const src = readSource("components", "auth", "AuthGate.tsx");
  assert.ok(src.includes("function loginNext"));
  assert.ok(src.includes("window.location.search"));
  assert.equal((src.match(/loginNext\(pathname\)/g) || []).length, 2, "两个 401 跳转点都走 loginNext");
  assert.ok(!src.includes('const next = encodeURIComponent(pathname || "/")'));
});

test("Round159 交付单：shipped 终局区提供导出按钮，数据由闭环快照前端拼装", () => {
  const src = readSource("app", "session", "[id]", "loop", "page.tsx");
  assert.ok(src.includes("buildDeliveryNoteMarkdown"));
  assert.ok(src.includes("deliveryDigest"));
  assert.ok(src.includes("deliveryNoteFileName"));
  assert.ok(src.includes("导出交付单（Markdown）"));
  assert.ok(src.includes("handleExportDelivery"));
  assert.ok(src.includes("deliverySummary.join"));
  // 只在 shipped 状态允许导出：非交付态没有这份产物
  assert.ok(src.includes("currentLoop && shipped"), "只有 shipped 才拼交付单");
  assert.ok(src.includes("if (!deliveryMarkdown) return;"), "没有交付单就不下载");
  assert.ok(!src.includes("fetch("), "交付单导出不依赖新接口");
  // 交付终局卡有锚点，顶部「下一步：查看交付物」在闭环页滚到这里
  assert.ok(src.includes('id="delivery-note"'));
  assert.ok(src.includes('shippedNow'));
  const bar = readSource("components", "nav", "LeadBar.tsx");
  assert.ok(bar.includes("!lead.live &&"), "当前页即目标页时不再渲染 self-link");
});

test("Round160 交付单 2.0：可预览/复制/打印，落地页承接 from=ship", () => {
  const src = readSource("app", "session", "[id]", "loop", "page.tsx");
  assert.ok(src.includes("DeliveryNotePreview"), "闭环页要挂交付单预览浮层");
  assert.ok(src.includes("预览交付单"), "shipped 终局卡主按钮是预览");
  assert.ok(src.includes("deliveryChecklistItems"), "交付验收清单来自快照");
  assert.ok(src.includes("交付验收清单"));
  const preview = readSource("components", "loop", "DeliveryNotePreview.tsx");
  assert.ok(preview.includes("buildDeliveryNotePrintHtml"));
  assert.ok(preview.includes("打印 / 另存为 PDF"));
  assert.ok(preview.includes("复制 Markdown"));
  assert.ok(preview.includes('role="dialog"'));
  assert.ok(preview.includes("aria-modal"));
  assert.ok(preview.includes("window.open"), "打印版走独立窗口，不在当前页重渲染");
  const landing = readSource("app", "page.tsx");
  assert.ok(landing.includes('from === "ship"'), "落地页承接 from=ship");
  assert.ok(landing.includes("交付单在闭环工作台里"), "承接文案要说清交付单在哪");
});

test("Round160 交付验收清单：五项按快照判定，缺项明确写未生成", () => {
  const note = require("../node_modules/.cache/test-build/lib/deliveryNote.js");
  const list = note.deliveryChecklist({ mvp_spec: { title: "x" }, validation: null, prototype: { title: "p" }, test_report: null, scorecard: { total: 80 } });
  assert.equal(list.length, 5);
  assert.deepEqual(list.filter((item) => !item.ready).map((item) => item.label), ["验证结论", "测试报告"]);
  assert.equal(note.deliveryReadiness({ mvp_spec: { title: "x" }, validation: null, prototype: { title: "p" }, test_report: null, scorecard: { total: 80 } }), "3/5 已生成（缺失：验证结论、测试报告）");
});
