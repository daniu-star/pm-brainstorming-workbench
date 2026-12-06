/**
 * 监考数据导出的文件协议测试（B041 / B086）。
 *
 * 真实链路（浏览器里点「结束面试」触发两次下载）已在 v13 验收里跑通，
 * 这里锁住协议本身：首行 `_meta`、样本数/事件数与行数一致、文件以换行结尾、
 * 空导出仍要给出合法 `_meta`（否则下游解析器会因为空文件崩掉）。
 */
"use strict";

const path = require("node:path");
const Module = require("node:module");
const test = require("node:test");
const assert = require("node:assert/strict");

const TEST_ROOT = path.join(process.cwd(), "node_modules", ".cache", "test-build");
const originalResolve = Module._resolveFilename;
Module._resolveFilename = function (request, parent, ...rest) {
  if (request === "@/lib/proctor-gaze/exportGazeFile") {
    return path.join(TEST_ROOT, "lib", "proctor-gaze", "exportGazeFile.js");
  }
  return originalResolve.call(this, request, parent, ...rest);
};

const { exportGazeFile, exportEvents } = require("@/lib/proctor-gaze/exportGazeFile");

async function lines(blob) {
  const text = await blob.text();
  return { text, rows: text.trim().split("\n").map((line) => JSON.parse(line)) };
}

test("gaze 导出：首行 _meta，后接逐条样本，行数与 sampleCount 一致", async () => {
  const samples = [
    { t: 1, faceCount: 0 },
    { t: 2, faceCount: 1, headPose: { pitch: 1, yaw: 2, roll: 3 } },
  ];
  const { text, rows } = await lines(exportGazeFile(samples, { eventCount: 2 }));
  assert.equal(rows[0]._meta.sampleCount, 2);
  assert.equal(rows[0]._meta.eventCount, 2);
  assert.match(rows[0]._meta.exportedAt, /^\d{4}-\d{2}-\d{2}T/);
  assert.equal(rows.length, 3);
  assert.deepEqual(rows[1], samples[0]);
  assert.equal(rows[2].headPose.yaw, 2);
  assert.ok(text.endsWith("\n"), "文件必须以换行结尾，否则逐行解析会吞掉最后一条");
  assert.equal(exportGazeFile(samples).type, "application/x-ndjson");
});

test("events 导出：首行 _meta 带 sampleCount，事件按原样保留", async () => {
  const events = [
    { type: "session_started", t: 1, detail: "tier=hd", payload: { width: 1280 } },
    { type: "away_enter", t: 2, detail: "3s", payload: {} },
  ];
  const { rows } = await lines(exportEvents(events, { sampleCount: 14 }));
  assert.equal(rows[0]._meta.eventCount, 2);
  assert.equal(rows[0]._meta.sampleCount, 14);
  assert.equal(rows[1].type, "session_started");
  assert.equal(rows[2].type, "away_enter");
});

test("空导出也要有合法 _meta（下游不能因空文件崩溃）", async () => {
  const { rows } = await lines(exportGazeFile([]));
  assert.equal(rows.length, 1);
  assert.equal(rows[0]._meta.sampleCount, 0);
  assert.equal(rows[0]._meta.eventCount, 0);
});

test("中文 detail 按 UTF-8 原样写出，不被转义成 \\u 序列", async () => {
  const { text } = await lines(exportEvents([{ type: "note", t: 1, detail: "用户离开画面", payload: {} }]));
  assert.ok(text.includes("用户离开画面"));
});
