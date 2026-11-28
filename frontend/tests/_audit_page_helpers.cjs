/**
 * 审计页纯逻辑测试的共享依赖（拆分自 audit-page.test.cjs）。
 *
 * 被测模块：frontend/lib/auditView.ts（经 tsconfig.test.json 编译到
 * node_modules/.cache/test-build/lib/auditView.js）。
 */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const view = require("../node_modules/.cache/test-build/lib/auditView.js");

module.exports = { test, assert, view };
