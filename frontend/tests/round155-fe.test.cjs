"use strict";

/**
 * round155 前端逻辑修复回归（P1-1 / P1-3 / P1-4 / P1-5 / P1-6 / P1-7 / P1-8 + 报告页）。
 *
 * 行为用例走真实 zustand store / createSessionMessages（node --test，无第三方 runner）；
 * 纯 UI 交互（滚动、焦点陷阱、dialog 语义、metadata）用源码断言锁定关键结构，
 * 避免与 copy/visual 队友正在改的渲染测试文件互相干扰。
 */

const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const assert = require("node:assert/strict");

const {
  BUILD_DIR,
  useSessionStore,
  SESSION_VIEW,
  messageView,
  prime,
  realFetch,
} = require("./_session_store_helpers.cjs");

const ROOT = path.join(__dirname, "..");
function readSource(...segments) {
  return fs.readFileSync(path.join(ROOT, ...segments), "utf8");
}

function jsonRes(payload, status = 200) {
  const text = JSON.stringify(payload);
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name) =>
        String(name).toLowerCase() === "content-type" ? "application/json" : null,
    },
    json: async () => payload,
    text: async () => text,
  };
}

function createMessageHarness(sessionId = "s1") {
  let state = {
    currentSessionId: sessionId,
    phase: "interview",
    messagesBySession: {},
    messages: [],
    streamingContent: "",
    lastFailedSend: null,
    error: null,
  };
  const set = (partial) => {
    const patch = typeof partial === "function" ? partial(state) : partial;
    state = { ...state, ...patch };
  };
  const get = () => state;
  const { createSessionMessages } = require(
    path.join(BUILD_DIR, "store", "sessionMessages.js")
  );
  const messages = createSessionMessages({
    set,
    get,
    dispatchCommand: async () => ({}),
    setError: (message) => set({ error: message }),
  });
  return { messages, get, set };
}

// ---------------------------------------------------------------------------
// P1-6：乐观消息配对（FIFO 单条）与 seq 单调
// ---------------------------------------------------------------------------
test("P1-6 同文连发两条：第一条回执只抵消最早一条本地消息，第二条仍在", () => {
  const { messages, get } = createMessageHarness();
  const first = messages.appendOptimisticUserMessage("s1", "同文连发");
  const second = messages.appendOptimisticUserMessage("s1", "同文连发");
  assert.notEqual(first.localId, second.localId);
  assert.notEqual(
    get().messagesBySession.s1[0].seq,
    get().messagesBySession.s1[1].seq,
    "两条同文乐观消息不能拿到同一个 seq"
  );

  messages.mergeMessages("s1", [
    messageView(1, { id: "m_confirm_1", content: "同文连发", sender_kind: "human" }),
  ]);

  let views = get().messagesBySession.s1;
  let locals = views.filter((view) => view.id.startsWith("local-"));
  assert.equal(locals.length, 1, "一次回执只能确认一条本地消息");
  assert.equal(locals[0].id, second.localId, "被抵消的必须是最早一条（FIFO）");
  assert.equal(
    views.filter((view) => view.content === "同文连发" && view.sender_kind === "human").length,
    2,
    "界面上应保留「已确认 1 条 + 未确认 1 条」"
  );

  messages.mergeMessages("s1", [
    messageView(2, { id: "m_confirm_2", content: "同文连发", sender_kind: "human" }),
  ]);
  views = get().messagesBySession.s1;
  assert.equal(views.filter((view) => view.id.startsWith("local-")).length, 0);
  assert.deepEqual(
    views.filter((view) => view.sender_kind === "human").map((view) => view.id),
    ["m_confirm_1", "m_confirm_2"]
  );
});

test("P1-6 乱序回执：先确认后发的那条，也不误删前一条", () => {
  const { messages, get } = createMessageHarness();
  const first = messages.appendOptimisticUserMessage("s1", "先发 A");
  const second = messages.appendOptimisticUserMessage("s1", "后发 B");

  messages.mergeMessages("s1", [
    messageView(1, { id: "m_b", content: "后发 B", sender_kind: "human" }),
  ]);
  let views = get().messagesBySession.s1;
  assert.deepEqual(
    views.filter((view) => view.id.startsWith("local-")).map((view) => view.id),
    [first.localId],
    "B 的回执不能消耗 A 的本地占位"
  );

  messages.mergeMessages("s1", [
    messageView(2, { id: "m_a", content: "先发 A", sender_kind: "human" }),
  ]);
  views = get().messagesBySession.s1;
  assert.equal(views.filter((view) => view.id.startsWith("local-")).length, 0);
  assert.ok(views.some((view) => view.id === "m_a"));
  assert.ok(views.some((view) => view.id === "m_b"));
  assert.ok(!views.some((view) => view.id === second.localId));
});

test("P1-6 已在列表里的同文服务端消息（重放/刷新）不能抵消新发的本地消息", () => {
  const { messages, get } = createMessageHarness();
  messages.mergeMessages("s1", [
    messageView(1, { id: "m_old", content: "重发一下", sender_kind: "human" }),
  ]);
  const local = messages.appendOptimisticUserMessage("s1", "重发一下");
  // 刷新最新一页/重放快照：同一条旧服务端消息再次进入，不应被当成新确认。
  messages.mergeMessages("s1", [
    messageView(1, { id: "m_old", content: "重发一下", sender_kind: "human" }),
  ]);
  const views = get().messagesBySession.s1;
  assert.ok(
    views.some((view) => view.id === local.localId),
    "新发的同文本地消息必须保留，等同一条新的服务端回执"
  );
  assert.equal(views.filter((view) => view.id === "m_old").length, 1);
});

test("P1-6 nextSeq 单调递增：回滚/重试与连续分配都不撞号", () => {
  const { messages } = createMessageHarness();

  messages.mergeMessages("s1", [messageView(10)]);
  assert.equal(messages.nextSeq("s1"), 11);
  assert.equal(messages.nextSeq("s1"), 12, "即使尚未写入消息，连续分配也不能复用 seq");

  const first = messages.appendOptimisticUserMessage("s1", "重试内容");
  const firstView = messages.findMessage("s1", first.localId);
  assert.equal(firstView.seq, 13);

  // 发送失败精确回滚后再重试：旧实现会按当前最大 seq 重新算出 13 而撞号。
  messages.rollbackOptimisticMessage("s1", first.localId);
  const retry = messages.appendOptimisticUserMessage("s1", "重试内容");
  const retryView = messages.findMessage("s1", retry.localId);
  assert.ok(retryView.seq > firstView.seq, "重试的乐观消息必须拿到更大的 seq");

  // 不同会话的序号水位互不影响。
  assert.equal(messages.nextSeq("s2"), 1);
});

// ---------------------------------------------------------------------------
// P1-8：refreshCanvas 并发请求序号，只接受最新请求
// ---------------------------------------------------------------------------
test("P1-8 refreshCanvas：旧请求迟到返回不得覆盖最新画布", async () => {
  const pending = [];
  global.fetch = (url, init = {}) => {
    if (String(url).includes("/canvas")) {
      return new Promise((resolve, reject) => {
        pending.push({
          resolve: (payload) => resolve(jsonRes(payload)),
          reject,
        });
      });
    }
    return Promise.resolve(jsonRes({}));
  };
  try {
    prime({ productVersion: 2, canvas: null });
    const first = useSessionStore.getState().refreshCanvas(2);
    const second = useSessionStore.getState().refreshCanvas(2);
    assert.equal(pending.length, 2, "两次并发的画布刷新应各发一个请求");

    // 第二次（最新）请求先返回
    pending[1].resolve({ product_version: 2, nodes: [{ id: "latest" }], edges: [] });
    assert.equal(await second, true);
    let state = useSessionStore.getState();
    assert.deepEqual(state.canvas?.projection?.nodes, [{ id: "latest" }]);
    assert.equal(state.canvas?.status, "latest");
    assert.equal(state.canvasLoading, false);

    // 第一次（更旧）请求迟到：不得覆盖画布、不得改加载态
    pending[0].resolve({ product_version: 2, nodes: [{ id: "stale" }], edges: [] });
    assert.equal(await first, false, "过期请求的响应必须被丢弃");
    state = useSessionStore.getState();
    assert.deepEqual(
      state.canvas?.projection?.nodes,
      [{ id: "latest" }],
      "迟到响应不能覆盖最新画布"
    );
    assert.equal(state.canvasLoading, false);
    assert.equal(state.isGeneratingCanvas, false);
  } finally {
    global.fetch = realFetch;
  }
});

test("P1-8 refreshCanvas：旧请求先到时，不得把最新请求的 loading 提前复位", async () => {
  const pending = [];
  global.fetch = (url, init = {}) => {
    if (String(url).includes("/canvas")) {
      return new Promise((resolve, reject) => {
        pending.push({
          resolve: (payload) => resolve(jsonRes(payload)),
          reject,
        });
      });
    }
    return Promise.resolve(jsonRes({}));
  };
  try {
    prime({ productVersion: 2, canvas: null });
    const first = useSessionStore.getState().refreshCanvas(2);
    const second = useSessionStore.getState().refreshCanvas(2);
    assert.equal(pending.length, 2);

    pending[0].resolve({ product_version: 2, nodes: [{ id: "first" }], edges: [] });
    assert.equal(await first, false);
    let state = useSessionStore.getState();
    assert.equal(state.canvasLoading, true, "最新请求仍在途，loading 不能被旧响应复位");
    assert.equal(state.isGeneratingCanvas, true);
    assert.equal(state.canvas?.projection, null, "旧响应不得写入画布");

    pending[1].resolve({ product_version: 2, nodes: [{ id: "latest" }], edges: [] });
    assert.equal(await second, true);
    state = useSessionStore.getState();
    assert.deepEqual(state.canvas?.projection?.nodes, [{ id: "latest" }]);
    assert.equal(state.canvasLoading, false);
    assert.equal(state.isGeneratingCanvas, false);
  } finally {
    global.fetch = realFetch;
  }
});

// ---------------------------------------------------------------------------
// P1-3：hydrateMessages 失败态 + 重试
// ---------------------------------------------------------------------------
test("P1-3 hydrateMessages 失败不再静默：记录可重试错误，重试成功后恢复并清除", async () => {
  const { getMessagesError, subscribeMessagesError, retryHydrateMessages } = require(
    path.join(BUILD_DIR, "store", "sessionHydration.js")
  );

  prime();
  let messageCalls = 0;
  global.fetch = async (url) => {
    const href = String(url);
    if (href.includes("/messages")) {
      messageCalls += 1;
      if (messageCalls === 1) {
        return jsonRes(
          { error: { code: "MESSAGES_UNAVAILABLE", message: "消息列表暂时不可用" } },
          400
        );
      }
      return jsonRes({ items: [messageView(1), messageView(2)], next_before_seq: null });
    }
    if (href.includes("/product-state")) return jsonRes({ version: 2 });
    if (href.includes("/canvas")) return jsonRes({ product_version: 2, nodes: [], edges: [] });
    return jsonRes({ ...SESSION_VIEW, current_audit_id: null });
  };

  const events = [];
  const unsubscribe = subscribeMessagesError(() => events.push(getMessagesError("s1")));
  try {
    await useSessionStore.getState().loadSession("s1");

    // 失败可见：错误条有文案，但会话本身仍可用（消息失败不阻塞首屏）。
    assert.equal(getMessagesError("s1"), "消息列表暂时不可用");
    assert.ok(events.includes("消息列表暂时不可用"), "订阅者必须收到失败通知");
    const afterFail = useSessionStore.getState();
    assert.equal(afterFail.sessionLoading, false, "消息失败不应让整页停在加载中");
    assert.equal((afterFail.messagesBySession.s1 ?? []).length, 0);

    // 重试：拉回消息、同步 legacy 列表、清除错误态。
    assert.equal(await retryHydrateMessages("s1"), true);
    assert.equal(getMessagesError("s1"), null);
    assert.equal(events[events.length - 1], null, "恢复后订阅者必须收到清空通知");
    const afterRetry = useSessionStore.getState();
    assert.equal(afterRetry.messagesBySession.s1.length, 2);
    assert.equal(afterRetry.messages.length, 2);
    assert.equal(afterRetry.error, null);

    // 非当前会话不触发重试（避免把别的会话写进当前页）。
    assert.equal(await retryHydrateMessages("s-other"), false);
  } finally {
    unsubscribe();
    global.fetch = realFetch;
  }
});

// ---------------------------------------------------------------------------
// 源码级回归：纯 UI/服务端边界结构（无 jsdom，锁关键实现点）
// ---------------------------------------------------------------------------
test("P1-1 MessageList：近底才滚、rAF/80ms 合并、scrollTop 落底、单 live region", () => {
  const src = readSource("components", "chat", "MessageList.tsx");
  assert.match(src, /NEAR_BOTTOM_PX = 120/);
  assert.match(src, /AUTO_SCROLL_MIN_INTERVAL_MS = 80/);
  assert.ok(src.includes("requestAnimationFrame"), "自动滚动必须走 rAF 合并");
  assert.ok(src.includes("el.scrollTop = el.scrollHeight"), "流式滚动用 scrollTop 落底，避免 smooth 重置");
  assert.ok(!src.includes("scrollIntoView"), "不能再用逐 token scrollIntoView({behavior:'smooth'})");

  const liveMatches = src.match(/aria-live=/g) ?? [];
  assert.equal(liveMatches.length, 1, "整列表容器不再 aria-live，只保留一个低噪声 live region");
  assert.match(src, /role="status" aria-live="polite"/);
  assert.ok(src.includes("新回复："), "live region 只播报短文本");
  const scrollLine = src.split("\n").find((line) => line.includes("overflow-y-auto px-2 pb-3 pt-5"));
  assert.ok(scrollLine, "滚动容器仍在");
  assert.ok(!scrollLine.includes("aria-live"), "滚动容器本身不能再 aria-live");
  assert.match(src, /aria-busy=\{isStreaming\}/);

  const bubble = readSource("components", "chat", "MessageBubble.tsx");
  assert.match(bubble, /export const MessageBubble = memo\(MessageBubbleView\)/);
  assert.match(bubble, /function MessageBubbleView\(/);
});

test("P1-4 AuthGate：超时放行后的迟到 401 只失效登录态，不再整页 replace", () => {
  const src = readSource("components", "auth", "AuthGate.tsx");
  const releasedDecl = src.indexOf("let released = false;");
  const releasedGuard = src.indexOf("if (released) {");
  const replaceAt = src.indexOf("router.replace(`/login?next=${next}`)", releasedGuard);
  assert.ok(releasedDecl > 0, "必须在 effect 内声明「已放行」标记");
  assert.ok(src.includes("released = true;"), "超时/网络分支必须标记已放行");
  assert.ok(releasedGuard > 0, "401 分支必须判断是否已放行");
  assert.ok(releasedDecl < releasedGuard, "guard 依赖的 released 必须先声明");
  assert.ok(
    replaceAt > releasedGuard,
    "迟到 401 的 return 必须在 router.replace 之前，明确 401 仍保留跳转"
  );
  assert.ok(src.includes('toast.error("登录已过期，请重新登录")'));
  // Promise.race 超时定格后，迟到的 401 由 mePromise 的独立 catch 接住：只失效登录态 + 提示。
  const lateCatch = src.indexOf("void mePromise.catch(");
  assert.ok(lateCatch > 0, "必须单独接住超时后才返回的 401");
  assert.ok(src.includes("!released"), "迟到 401 只在已放行时处理");
  assert.ok(src.includes("markAuthExpired()"));
  // 明确 401（未超时）的跳转逻辑保留
  assert.ok(src.includes("loginNext(pathname)"), "back target keeps pathname and query");
});

test("P1-7 AuthDialogHost：Tab/Shift+Tab 焦点陷阱 + 初始聚焦 + 关闭还原", () => {
  const src = readSource("components", "auth", "AuthDialogHost.tsx");
  assert.ok(src.includes('if (event.key !== "Tab") return;'));
  assert.ok(src.includes("dialog.contains(active)"));
  assert.ok(src.includes("event.shiftKey"));
  assert.ok(src.includes("last.focus()") && src.includes("first.focus()"));
  assert.ok(src.includes("event.key === \"Escape\""));
  assert.ok(src.includes("tabIndex={-1}"));
  assert.ok(src.includes("previousFocus.current?.focus?.()"), "关闭后焦点还原必须保留");
  assert.ok(src.includes('role="dialog"') && src.includes('aria-modal="true"'));
});

test("P1-7 会话页画布浮层：dialog 语义 + Escape 关闭 + 焦点还原 + 消息错误条 + 文案", () => {
  const src = readSource("app", "session", "[id]", "page.tsx");
  assert.ok(src.includes('role="dialog"'));
  assert.ok(src.includes('aria-modal="true"'));
  assert.ok(src.includes('aria-label="实时画布"'));
  assert.ok(src.includes('if (event.key !== "Escape") return;'));
  assert.ok(src.includes("canvasDialogRef"));
  assert.ok(src.includes("tabIndex={-1}"));
  assert.ok(src.includes("收起"), "「收起」按钮保留");
  assert.ok(src.includes("本段讨论 {sessionMessages.length} 条发言"));
  assert.ok(!src.includes("本轮 {"), "旧文案「本轮 N 条发言」已替换");
  assert.ok(src.includes("getMessagesError"));
  assert.ok(src.includes("retryHydrateMessages"));
  assert.ok(src.includes("subscribeMessagesError"));
  assert.ok(src.includes("讨论消息没加载出来"));
  assert.match(src, /\{\s*messagesRetrying \? "重试中…" : "重试"\s*\}/);
});

test("P1-5 /r/[token]：服务端 generateMetadata + 客户端子组件，保留错误文案与样式", () => {
  const server = readSource("app", "r", "[token]", "page.tsx");
  assert.ok(!/^"use client";/m.test(server), "入口 page.tsx 必须是服务端组件");
  assert.match(server, /export async function generateMetadata/);
  assert.ok(server.includes('referrer: "no-referrer"'));
  assert.ok(server.includes("openGraph:"));
  assert.ok(server.includes('cache: "no-store"'));
  assert.ok(server.includes("new AbortController()"));
  assert.match(server, /METADATA_TIMEOUT_MS = 2000/);
  assert.ok(server.includes("INTERNAL_API_BASE") && server.includes("BACKEND_ORIGIN"));
  assert.ok(server.includes("ReportPublicClient"));
  assert.ok(server.includes("catch"), "metadata 取数失败必须回退通用 metadata，不能抛错");
  assert.ok(server.includes("六维审计报告"));

  const client = readSource("app", "r", "[token]", "ReportPublicClient.tsx");
  assert.ok(/^"use client";/m.test(client), "取数/渲染仍在客户端子组件");
  assert.ok(client.includes("apiUrl("), "保留原有公开报告接口调用");
  assert.ok(client.includes("这份报告打不开"), "错误标题文案不变");
  assert.ok(client.includes("链接 30 天有效"), "撤销/过期说明不变");
  assert.ok(client.includes("正在读取报告…"));
  assert.ok(client.includes("公开报告 · 只读"));
  assert.ok(client.includes("bg-[rgba(6,9,13,0.86)]"));
  assert.ok(client.includes("max-w-[880px]"));
});

test("报告页：「审一个新议题」主按钮 + 链接到期日；顶栏保持 1248/72/.86", () => {
  const src = readSource("app", "session", "[id]", "report", "page.tsx");
  assert.ok(src.includes("审一个新议题"));
  assert.ok(src.includes('href="/?from=report"'));
  assert.ok(src.includes("expires_at?: number"));
  assert.ok(src.includes("setLinkExpiresAt("));
  assert.ok(src.includes("链接有效期至"));
  assert.ok(src.includes("setLinkExpiresAt(null)"), "撤销/重新生成链接时清空到期日");
  assert.ok(src.includes("formatEpochDay"));
  // 顶栏对齐已由前序视觉任务完成，本轮只做必要调整，不回退。
  assert.ok(src.includes("max-w-[1248px]"));
  assert.ok(src.includes("h-[72px]"));
  assert.ok(src.includes("bg-[rgba(6,9,13,0.86)]"));
});
