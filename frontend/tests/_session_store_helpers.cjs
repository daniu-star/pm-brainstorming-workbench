"use strict";

/**
 * session-store 行为测试共享夹具（自 tests/session-store.test.cjs 抽出）。
 *
 * 复用方式：两个测试文件都 require 本模块，拿到同一套编译产物解析钩子与夹具；
 * node --test 每个文件独立进程，因此 PRISTINE_STATE 快照互不影响。
 */

const path = require("node:path");
const Module = require("node:module");
const { test } = require("node:test");
const assert = require("node:assert/strict");

const BUILD_DIR = path.join(__dirname, "..", "node_modules", ".cache", "test-build");
const STORE_PATH = path.join(BUILD_DIR, "store", "sessionStore.js");

// 编译产物里的 `@/lib/x` 无法被 Node 直接解析，这里映射回 test-build 目录。
const originalResolve = Module._resolveFilename;
Module._resolveFilename = function (request, parent, isMain, options) {
  if (request.startsWith("@/")) {
    return originalResolve.call(
      this,
      path.join(BUILD_DIR, request.slice(2)),
      parent,
      isMain,
      options
    );
  }
  return originalResolve.call(this, request, parent, isMain, options);
};

const { useSessionStore } = require(STORE_PATH);
const phaseRouter = require(path.join(BUILD_DIR, "lib", "phaseRouter.js"));

/** 模块初始 state 快照：每个用例前用它整体复位，避免用例互相污染。 */
const PRISTINE_STATE = useSessionStore.getState();

const SESSION_VIEW = {
  id: "s1",
  session_version: 3,
  phase: "audit_completed",
  current_product_version: 2,
  current_audit_id: "a1",
  active_run_id: null,
  legacy_mode: false,
};

/** 最小 MessageView 夹具：只填 store 合并/排序用得到的字段。 */
function messageView(seq, overrides = {}) {
  return {
    id: `m${seq}`,
    session_id: "s1",
    seq,
    sender_kind: "human",
    role_code: null,
    stage: "clarify",
    content: `第 ${seq} 条`,
    status: "completed",
    run_id: null,
    audit_id: null,
    created_at: new Date(0).toISOString(),
    ...overrides,
  };
}

function prime(overrides = {}) {
  useSessionStore.setState({ ...PRISTINE_STATE }, true);
  useSessionStore.setState({
    sessionId: "s1",
    currentSessionId: "s1",
    legacyMode: false,
    // 模拟「审计刚结束」：旧 phase 仍是 interview，v2 阶段是 audit_completed
    phase: "interview",
    v2Phase: "audit_completed",
    sessionView: { ...SESSION_VIEW },
    isStreaming: false,
    ...overrides,
  });
}

function waitFor(predicate, timeoutMs = 1000) {
  const startedAt = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      if (predicate()) return resolve();
      if (Date.now() - startedAt > timeoutMs) {
        return reject(new Error("waitFor 超时：期望的异步写入没有发生"));
      }
      setTimeout(tick, 5);
    };
    tick();
  });
}

/** 桩 fetch：记录请求，按 handler 返回 JSON；不发起真实网络请求。 */
function stubFetch(handler) {
  const calls = [];
  global.fetch = async (url, init = {}) => {
    const body = init.body ? JSON.parse(init.body) : null;
    calls.push({ url: String(url), method: init.method ?? "GET", body });
    const payload = typeof handler === "function" ? handler(String(url), body) : handler;
    return {
      ok: true,
      status: 200,
      json: async () => payload,
      text: async () => JSON.stringify(payload),
      headers: { get: () => "application/json" },
    };
  };
  return calls;
}

const realFetch = global.fetch;

module.exports = {
  path,
  BUILD_DIR,
  STORE_PATH,
  useSessionStore,
  phaseRouter,
  PRISTINE_STATE,
  SESSION_VIEW,
  messageView,
  prime,
  waitFor,
  stubFetch,
  realFetch,
};
