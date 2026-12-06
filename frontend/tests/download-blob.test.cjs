/**
 * downloadBlob 的时序契约。
 *
 * 这个函数的失败方式很隐蔽：下载「看起来触发了」，但文件 0 字节或被取消。
 * 根因是紧跟 click 的 revokeObjectURL 抢在 blob 提交前执行。
 * 这里用假 DOM 把「立即 revoke」钉死成回归。
 */
const test = require("node:test");
const assert = require("node:assert/strict");

const { downloadBlob } = require("../node_modules/.cache/test-build/lib/proctor-gaze/exportGazeFile.js");

function withFakeDom(run) {
  const calls = { created: [], revoked: [], clicks: 0, appended: [], removed: [] };
  const prev = { document: global.document, URL: global.URL, setTimeout: global.setTimeout };
  global.URL = {
    createObjectURL: (blob) => {
      calls.created.push(blob);
      return `blob:fake/${calls.created.length}`;
    },
    revokeObjectURL: (url) => calls.revoked.push(url),
  };
  const anchor = {
    href: "",
    download: "",
    rel: "",
    style: {},
    click() {
      calls.clicks += 1;
      return undefined;
    },
    remove() {
      calls.removed.push(this.href);
    },
  };
  global.document = {
    createElement: (tag) => {
      assert.equal(tag, "a");
      return anchor;
    },
    body: {
      appendChild: (el) => calls.appended.push(el),
    },
  };
  run(calls, anchor, prev);
}

test("点击后 1 秒内不 revoke，锚点先入 DOM 再移除", () => {
  const realSetTimeout = global.setTimeout;
  withFakeDom((calls, anchor) => {
    const timers = [];
    global.setTimeout = (fn, ms) => {
      timers.push(ms);
      fn; // 不自动执行：先断言「立即 revoke」不存在
      return timers.length;
    };
    try {
      downloadBlob(new Blob(["# 报告"], { type: "text/markdown" }), "r.md");
    } finally {
      global.setTimeout = realSetTimeout;
      global.document = undefined;
      global.URL = undefined;
    }
    assert.equal(calls.clicks, 1);
    assert.equal(calls.created.length, 1);
    assert.equal(calls.appended.length, 1, "锚点必须先挂进 DOM");
    assert.deepEqual(calls.removed, ["blob:fake/1"], "点击后立即从 DOM 移除");
    assert.equal(anchor.download, "r.md");
    assert.equal(anchor.style.display, "none");
    assert.deepEqual(calls.revoked, [], "同一 tick 里不能 revoke（会取消下载）");
    assert.deepEqual(timers, [1000], "revoke 必须延后到 1000ms");
  });
});

test("revoke 延后执行时确实调用了 revokeObjectURL", () => {
  const realSetTimeout = global.setTimeout;
  withFakeDom((calls) => {
    const pending = [];
    global.setTimeout = (fn, ms) => {
      pending.push({ fn, ms });
      return pending.length;
    };
    try {
      downloadBlob(new Blob(["{}"], { type: "application/json" }), "r.json");
      assert.equal(pending.length, 1);
      assert.equal(pending[0].ms, 1000);
      // 必须在假 DOM 仍生效时执行回调，否则 revoke 找不到全局 URL
      pending[0].fn();
    } finally {
      global.setTimeout = realSetTimeout;
      global.document = undefined;
      global.URL = undefined;
    }
    assert.deepEqual(calls.revoked, ["blob:fake/1"]);
  });
});
