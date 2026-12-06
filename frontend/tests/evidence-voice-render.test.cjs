/**
 * 证据补录表单的语音入口渲染测试。
 *
 * 背景：`EvidenceForm` 只在报告出现「数字未验证」徽标并被点开时挂载，
 * 测试库里没有这种报告，浏览器验证走不到这条分支。这里用 react-dom/server
 * 真渲染，断言语音按钮与摘录输入框同时存在，防止后续改版把入口弄丢。
 */
"use strict";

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
const { renderToStaticMarkup } = require("react-dom/server");
const { EvidenceForm } = require(path.join(BUILD_ROOT, "components/evidence/EvidenceForm.js"));

test("证据表单带语音录入入口与摘录输入框", () => {
  const html = renderToStaticMarkup(
    React.createElement(EvidenceForm, {
      numbers: ["68"],
      suggestion: "请补充实测值与统计口径",
      busy: false,
      onCancel: () => {},
      onSubmit: () => {},
    })
  );

  assert.match(html, /aria-label="证据摘录"/);
  assert.match(html, /aria-label="语音录入证据"/);
  assert.match(html, /补充来源/);
});
