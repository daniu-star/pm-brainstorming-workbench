"use strict";

/**
 * Round157 LeadBar 顶部进度条渲染测试（react-dom/server 真渲染）。
 *
 * 锁住：七步点阵、当前步 aria-current、下一步按钮在「有回调 / 只有 href / 无去向」
 * 三种情况下的形态，以及 quiet（landing 只显示进度、不显示下一步）与次要入口。
 */

const path = require("node:path");
const Module = require("node:module");
const test = require("node:test");
const assert = require("node:assert/strict");

const BUILD_ROOT = path.join(process.cwd(), "node_modules", ".cache", "render-build");
const originalResolve = Module._resolveFilename;
Module._resolveFilename = function (request, parent, ...rest) {
  if (typeof request === "string" && request.startsWith("@/")) {
    request = path.join(BUILD_ROOT, request.slice(2));
  }
  return originalResolve.call(this, request, parent, ...rest);
};

const React = require("react");
const originalLoad = Module._load;
Module._load = function (request, parent, isMain) {
  if (request === "next/link") {
    return function Link(props) {
      const { href, children, ...rest } = props;
      return React.createElement("a", { href: typeof href === "string" ? href : "#", ...rest }, children);
    };
  }
  return originalLoad.call(this, request, parent, isMain);
};

const { renderToStaticMarkup } = require("react-dom/server");
const { LeadBar } = require(path.join(BUILD_ROOT, "components/nav/LeadBar.js"));
const leadLib = require(path.join(BUILD_ROOT, "lib/lead.js"));

function makeLead(overrides = {}) {
  return leadLib.leadFromSession({
    sessionId: "s1",
    v2Phase: "brainstorming",
    currentLoopId: null,
    loopStatus: null,
    hasProduct: true,
    pathname: "/session/s1",
    legacy: false,
    ...overrides,
  });
}

test("有 href 的下一步渲染成链接：第 4/7 步、画布步、指向审计", () => {
  const html = renderToStaticMarkup(React.createElement(LeadBar, { lead: makeLead() }));
  assert.ok(html.includes('aria-label="流程进度与下一步"'));
  assert.ok(html.includes('data-leadbar="canvas"'));
  assert.ok(html.includes('data-step="4"'));
  assert.ok(html.includes("第 4/7 步"));
  assert.ok(html.includes("产品画布（当前步骤）"), "当前步有可读状态");
  assert.ok(html.includes("输入问题（已完成）"));
  assert.ok(html.includes("产品落地（未开始）"));
  assert.equal((html.match(/<li /g) || []).length, 7, "七步点阵");
  assert.equal((html.match(/aria-current="step"/g) || []).length, 1, "只有一个当前步");
  assert.match(html, /<a href="\/session\/s1\/audit"[^>]*>下一步：进入六维审计/);
  assert.ok(!html.includes("disabled"), "有 href 时不应禁用");
});

test("跨页意图（闭环）即使传了 onNext 也渲染成链接：可新开、可键盘", () => {
  const loopLead = makeLead({
    v2Phase: "audit_completed",
    hasProduct: true,
    pathname: "/session/s1",
  });
  const html = renderToStaticMarkup(
    React.createElement(LeadBar, { lead: loopLead, onNext: () => {} })
  );
  assert.match(html, /<a href="\/session\/s1\/loop"[^>]*>下一步：进入闭环工作台/);
  assert.ok(!html.includes("<button type=\"button\""));
});

test("传 onNext 时下一步是按钮（工作台内动作，不跳页）", () => {
  const clarify = makeLead({ v2Phase: "clarifying", hasProduct: false });
  const html = renderToStaticMarkup(
    React.createElement(LeadBar, { lead: clarify, onNext: () => {} })
  );
  assert.match(html, /<button type="button"[^>]*>下一步：完成澄清/);
  assert.ok(!html.includes("disabled"));
});

test("下一步没有 href 也没传 onNext：渲染为禁用按钮，不给假跳转", () => {
  const clarify = makeLead({ v2Phase: "clarifying", hasProduct: false });
  const html = renderToStaticMarkup(React.createElement(LeadBar, { lead: clarify }));
  assert.match(html, /<button type="button"[^>]*disabled[^>]*>下一步：完成澄清/);
});

test("quiet（landing）：只显示七步进度，不渲染下一步；第 1/7 步", () => {
  const html = renderToStaticMarkup(
    React.createElement(LeadBar, { lead: leadLib.leadForLanding(), quiet: true })
  );
  assert.ok(html.includes('data-leadbar="input"'));
  assert.ok(html.includes('data-step="1"'));
  assert.ok(html.includes("第 1/7 步"));
  assert.ok(html.includes("输入问题（当前步骤）"));
  assert.equal((html.match(/下一步：/g) || []).length, 0, "landing 的下一步由创建表单承担");
  assert.equal((html.match(/aria-current="step"/g) || []).length, 1);
});

test("secondary：onClick 渲染按钮，href 渲染链接；与下一步共存", () => {
  const withButton = renderToStaticMarkup(
    React.createElement(LeadBar, {
      lead: makeLead({ v2Phase: "audit_completed", currentLoopId: "loop_1", loopStatus: "awaiting_decision", pathname: "/session/s1/report" }),
      secondary: { label: "看报告", href: "/session/s1/report" },
    })
  );
  assert.match(withButton, /<a href="\/session\/s1\/report"[^>]*>看报告/);
  assert.ok(withButton.includes("下一步：继续闭环迭代"));
  assert.ok(withButton.includes('href="/session/s1/loop"'));

  const withAction = renderToStaticMarkup(
    React.createElement(LeadBar, {
      lead: makeLead(),
      secondary: { label: "查看画布", onClick: () => {} },
    })
  );
  assert.match(withAction, /<button type="button"[^>]*>查看画布/);
  assert.ok(withAction.includes("下一步：进入六维审计"));
});

test("extra 内容渲染在右侧；已交付时 landed 的下一步是「查看交付物」", () => {
  const shipped = makeLead({
    v2Phase: "audit_completed",
    currentLoopId: "loop_1",
    loopStatus: "shipped",
    pathname: "/session/s1/loop",
  });
  const html = renderToStaticMarkup(
    React.createElement(LeadBar, { lead: shipped, extra: React.createElement("span", null, "交付完成") })
  );
  assert.ok(html.includes('data-leadbar="ship"'));
  assert.ok(html.includes("第 7/7 步"));
  assert.ok(html.includes("交付完成"));
  assert.ok(html.includes("下一步：查看交付物"));
});

test("当前页就是目标页（live）：即使有 href 也走 onNext 页内滚动，不再 self-link", () => {
  const shipped = makeLead({
    v2Phase: "audit_completed",
    currentLoopId: "loop_1",
    loopStatus: "shipped",
    pathname: "/session/s1/loop",
  });
  assert.equal(shipped.live, true);
  const html = renderToStaticMarkup(
    React.createElement(LeadBar, { lead: shipped, onNext: () => {} })
  );
  assert.match(html, /<button type="button"[^>]*>下一步：查看交付物/);
  assert.ok(!html.includes('href="/session/s1/loop"'), "当前页不应再给自己一个链接");
  // 没有 onNext 时仍保留链接，保证可键盘访问
  const noHandler = renderToStaticMarkup(React.createElement(LeadBar, { lead: shipped }));
  assert.match(noHandler, /<a href="\/session\/s1\/loop"[^>]*>下一步：查看交付物/);
});
