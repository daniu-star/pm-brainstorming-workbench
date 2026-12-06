/**
 * 账号工具的契约：邮箱归一化、密码长度、状态文案。
 *
 * 这三条都在 UI 与后端之间充当「第一道闸门」——错了不会崩，但会让人看到
 * 「邮箱格式不正确」却不知道自己哪儿错了，或者把 7 位密码发到服务端再被拒。
 */
const test = require("node:test");
const assert = require("node:assert/strict");

const accounts = require("../node_modules/.cache/test-build/lib/accounts.js");

test("normalizeAccountEmail 去掉空白、统一小写并拒绝坏形态", () => {
  assert.equal(accounts.normalizeAccountEmail("  Owner@Example.COM "), "owner@example.com");
  assert.equal(accounts.normalizeAccountEmail("a@b"), null);
  assert.equal(accounts.normalizeAccountEmail("a@@b.com"), null);
  assert.equal(accounts.normalizeAccountEmail(""), null);
  assert.equal(accounts.normalizeAccountEmail(null), null);
});

test("accountPasswordError 只校验长度边界", () => {
  assert.equal(accounts.accountPasswordError("1234567"), "密码至少 8 位");
  assert.equal(accounts.accountPasswordError("12345678"), null);
  assert.equal(accounts.accountPasswordError("x".repeat(129)), "密码最多 128 位");
});

test("账号状态与首字母用于列表展示", () => {
  const base = {
    email: "kim@example.com",
    display_name: "",
    disabled: false,
    created_by: "owner@example.com",
    created_at: "",
    updated_at: "",
    last_login_at: "",
    is_owner: false,
  };
  assert.equal(accounts.accountStatusLabel({ ...base, disabled: true }), "已停用");
  assert.equal(accounts.accountStatusLabel(base), "可登录");
  assert.equal(accounts.accountStatusLabel({ ...base, is_owner: true }), "站长");
  assert.equal(accounts.accountInitial({ ...base, display_name: "小林" }), "小");
  assert.equal(accounts.accountInitial(base), "K");
});
