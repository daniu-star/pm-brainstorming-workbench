/**
 * M3 审计页纯逻辑测试（node --test，无第三方 runner）——半场 B：
 * 失败/收尾文案、快照读取失败 vs 确实没审计、closing 恢复、
 * clarifying 阶段让路、进度分母口径、错误分类与失败计划恢复/过期标注。
 *
 * 半场 A（标签/归一化/进度/当前问题/回答校验/错误码）见 audit-page.test.cjs。
 */
"use strict";

const { test, assert, view } = require("./_audit_page_helpers.cjs");

// ---------------------------------------------------------------------------
// 7. 审计页关键文案：失败继续 / 收尾等待
// ---------------------------------------------------------------------------
test("审计页文案常量与产品口径一致（失败继续、收尾可刷新）", () => {
  assert.equal(view.CONTINUATION_NOTICE_TEXT, "上一问处理失败，可重试继续或结束审计");
  assert.equal(view.CLOSING_NOTICE_TEXT, "正在生成报告，可稍候或点刷新");
});

// ---------------------------------------------------------------------------
// 8. 快照读取失败 vs 「确实没有审计」：读取失败不得渲染成「开始审计」
// ---------------------------------------------------------------------------
test("resolveAuditEntryState：读取 500 时只渲染错误态 + 重试，canStart=false", () => {
  const state = view.resolveAuditEntryState({
    auditId: "a_fail",
    hasAudit: false,
    auditError: { message: "服务器内部错误", notFound: false },
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  });
  assert.equal(state.showLoadError, true);
  assert.equal(state.showStartPanel, false, "读取失败时不能显示「开始审计」");
  assert.equal(state.canStart, false, "读取失败时不能点「开始审计」");
  assert.equal(state.loadErrorText, "服务器内部错误");
  assert.equal(state.showLoading, false);
});

test("resolveAuditEntryState：确认 404 后才允许「开始审计」", () => {
  const state = view.resolveAuditEntryState({
    auditId: "a_missing",
    hasAudit: false,
    auditError: { message: "审计不存在", notFound: true },
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  });
  assert.equal(state.showLoadError, false);
  assert.equal(state.showStartPanel, true);
  assert.equal(state.canStart, true);
});

test("resolveAuditEntryState：没有 auditId 直接进入开始审计；加载中显示占位", () => {
  const fresh = view.resolveAuditEntryState({
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  });
  assert.equal(fresh.showStartPanel, true);
  assert.equal(fresh.canStart, true);

  const loading = view.resolveAuditEntryState({
    auditId: "a_loading",
    hasAudit: false,
    auditError: null,
    auditLoading: true,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  });
  assert.equal(loading.showLoading, true);
  assert.equal(loading.showStartPanel, false, "快照未回来前不能先闪一下「开始审计」");
  assert.equal(loading.canStart, false);
});

test("resolveAuditEntryState：sessionLoading / legacy / starting 时禁止开始审计", () => {
  const base = {
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  };
  assert.equal(view.resolveAuditEntryState({ ...base, sessionLoading: true }).canStart, false);
  assert.equal(view.resolveAuditEntryState({ ...base, legacyMode: true }).canStart, false);
  assert.equal(view.resolveAuditEntryState({ ...base, starting: true }).canStart, false);
});

test("AUDIT_LOAD_ERROR_TEXT 文案包含「读取失败」与「重试」", () => {
  assert.match(view.AUDIT_LOAD_ERROR_TEXT, /读取失败/);
  assert.match(view.AUDIT_LOAD_ERROR_TEXT, /重试/);
  assert.match(view.AUDIT_LOADING_TEXT, /读取/);
});

// ---------------------------------------------------------------------------
// 9. closing 超时 / 失败恢复入口
// ---------------------------------------------------------------------------
test("resolveClosingRecoveryState：轮询耗尽显示超时重试，未耗尽保持原提示", () => {
  const exhausted = view.resolveClosingRecoveryState({
    status: "closing",
    pollExhausted: true,
    hasFailedRun: false,
  });
  assert.equal(exhausted.showRecovery, true);
  assert.equal(exhausted.noticeText, view.CLOSING_TIMEOUT_TEXT);
  assert.match(exhausted.noticeText, /超时/);
  assert.match(exhausted.noticeText, /重试/);

  const waiting = view.resolveClosingRecoveryState({
    status: "closing",
    pollExhausted: false,
    hasFailedRun: false,
  });
  assert.equal(waiting.showRecovery, false);
  assert.equal(waiting.noticeText, view.CLOSING_NOTICE_TEXT);

  // 已终结的审计不再显示收尾恢复入口
  assert.equal(
    view.resolveClosingRecoveryState({
      status: "completed",
      pollExhausted: true,
      hasFailedRun: false,
    }).showRecovery,
    false
  );
});

test("resolveClosingRecoveryState：关联 Run 失败显示失败重试，重试目标为 retry-failed", () => {
  const state = view.resolveClosingRecoveryState({
    status: "closing",
    pollExhausted: false,
    hasFailedRun: true,
  });
  assert.equal(state.showRecovery, true);
  assert.equal(state.noticeText, view.CLOSING_FAILED_TEXT);
  assert.match(state.noticeText, /失败/);
  assert.match(state.noticeText, /重试/);
  // 有 failed run 时页面必须调用 retryFailedRun，而不是只刷新快照
  assert.equal(view.resolveClosingRetryTarget("run_failed"), "retry_failed_run");
  assert.equal(view.resolveClosingRetryTarget(null), "refresh_snapshot");
});

// ---------------------------------------------------------------------------
// 10. clarifying 阶段：审计入口必须让路给澄清引导
// ---------------------------------------------------------------------------
test("resolveAuditEntryState：clarifying 不显示「开始审计」，引导先完成澄清", () => {
  const state = view.resolveAuditEntryState({
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
    v2Phase: "clarifying",
  });
  assert.equal(state.showStartPanel, false);
  assert.equal(state.canStart, false);
  assert.equal(state.showNotReady, true);
  assert.equal(state.showLoading, false);
  assert.match(state.notReadyText, /澄清/);
  assert.match(state.notReadyText, /审计/);
});

test("resolveAuditEntryState：brainstorming 可开始；旧调用不传 v2Phase 行为不变", () => {
  const base = {
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  };
  const brainstorming = view.resolveAuditEntryState({ ...base, v2Phase: "brainstorming" });
  assert.equal(brainstorming.showStartPanel, true);
  assert.equal(brainstorming.canStart, true);
  assert.equal(brainstorming.showNotReady, false);

  const legacyCaller = view.resolveAuditEntryState(base);
  assert.equal(legacyCaller.showStartPanel, true, "旧调用（无 v2Phase）保持原行为");

  // 已确认 404 但仍在 clarifying：同样不应放行「开始审计」
  const notFoundClarifying = view.resolveAuditEntryState({
    ...base,
    auditId: "a_missing",
    auditError: { message: "审计不存在", notFound: true },
    v2Phase: "clarifying",
  });
  assert.equal(notFoundClarifying.showNotReady, true);
  assert.equal(notFoundClarifying.showStartPanel, false);
});

test("AUDIT_NOT_READY 错误码映射为「先完成澄清」文案", () => {
  assert.match(view.auditErrorText("AUDIT_NOT_READY"), /澄清/);
  assert.match(view.auditErrorText("AUDIT_NOT_READY"), /审计/);
});

// ---------------------------------------------------------------------------
// UX-D3：会话快照未加载时不得放行「开始审计」
// ---------------------------------------------------------------------------
test("resolveAuditEntryState：sessionLoaded=false 时 canStart=false（会话状态未加载）", () => {
  const base = {
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
    v2Phase: "brainstorming",
  };
  const unloaded = view.resolveAuditEntryState({ ...base, sessionLoaded: false });
  assert.equal(unloaded.showStartPanel, true, "仍展示开始审计区块（含重新加载入口）");
  assert.equal(unloaded.canStart, false, "会话状态未加载时按钮必须禁用");

  // 旧调用不传 sessionLoaded 视为已加载，保持既有行为
  assert.equal(view.resolveAuditEntryState({ ...base }).canStart, true);
  assert.equal(view.resolveAuditEntryState({ ...base, sessionLoaded: true }).canStart, true);
});

// ---------------------------------------------------------------------------
// PROD-07：进度分母恒 18 会误导（六维都有结论即收尾，目标 12 问）
// ---------------------------------------------------------------------------
test("auditProgressLabel：显示六维覆盖 k/6，并把 18 标成上限而非目标", () => {
  const states = [
    { key: "problem_validity", assessment: "supported" },
    { key: "solution_effectiveness", assessment: "supported" },
    { key: "technical_risk", assessment: "gap" },
    { key: "business_loop", assessment: "gap" },
    { key: "user_adoption", assessment: "not_applicable" },
    { key: "execution_risk", assessment: "supported" },
  ];
  const label = view.auditProgressLabel(6, states);
  assert.ok(label.includes("已回答 6 问"));
  assert.ok(label.includes("六维覆盖 6/6"));
  assert.ok(label.includes("上限 18 问"));
  assert.ok(label.includes("即收尾"));
});

test("auditProgressLabel：未回答维度不计入覆盖，answered 非法值归零", () => {
  const states = [
    { key: "problem_validity", assessment: "supported" },
    { key: "solution_effectiveness", assessment: "awaiting_answer" },
    { key: "technical_risk", assessment: "not_discussed" },
    { key: "business_loop", assessment: "needs_clarification" },
  ];
  const label = view.auditProgressLabel(2, states);
  assert.ok(label.includes("已回答 2 问"));
  assert.ok(label.includes("六维覆盖 1/6"));
  assert.ok(view.auditProgressLabel(NaN, null).includes("已回答 0 问"));
  assert.ok(view.auditProgressLabel(-1, undefined).includes("六维覆盖 0/6"));
});

// ---------------------------------------------------------------------------
// DX-06 / DX-07：空态文案按阶段分支 + 错误分类去文案耦合
// ---------------------------------------------------------------------------
test("shouldResyncAuditAfterError 只按 error.code 判定是否需要重新同步（DX-07）", () => {
  assert.equal(view.shouldResyncAuditAfterError(null), false);
  assert.equal(view.shouldResyncAuditAfterError(undefined), false);
  assert.equal(view.shouldResyncAuditAfterError("AUDIT_NOT_READY"), false);
  assert.equal(view.shouldResyncAuditAfterError("VERSION_CONFLICT"), true);
  assert.equal(view.shouldResyncAuditAfterError("AUDIT_VERSION_CONFLICT"), true);
});

test("resolveAuditEntryState：auditing 阶段缺审计记录时不再提示「先完成澄清」（DX-06）", () => {
  const base = {
    auditId: null,
    hasAudit: false,
    auditError: null,
    auditLoading: false,
    sessionLoading: false,
    legacyMode: false,
    starting: false,
  };

  const auditing = view.resolveAuditEntryState({ ...base, v2Phase: "auditing" });
  assert.equal(auditing.showNotReady, true);
  assert.match(auditing.notReadyText, /重新进入审计/);
  assert.doesNotMatch(auditing.notReadyText, /澄清/);

  // clarifying 保持原文案（审计入口确实要让路给澄清引导）
  const clarifying = view.resolveAuditEntryState({ ...base, v2Phase: "clarifying" });
  assert.match(clarifying.notReadyText, /澄清/);
});

// ---------------------------------------------------------------------------
// 12. 失败审计：end_reason 不再折叠成 completed（DX-R3-01）
// ---------------------------------------------------------------------------
test("normalizeAudit 保留失败 end_reason 原文，不折叠成正常结束", () => {
  const audit = view.normalizeAudit({
    id: "aud_failed",
    status: "failed",
    end_reason: "MODEL_OUTPUT_INVALID",
    questions: [],
  });
  assert.equal(audit.endReason, null, "未知失败码不能被当成 EndReason");
  assert.equal(audit.endReasonRaw, "MODEL_OUTPUT_INVALID");
  assert.notEqual(view.endReasonLabel(audit.endReasonRaw), "正常结束");
  assert.match(view.endReasonLabel(audit.endReasonRaw), /MODEL_OUTPUT_INVALID/);
});

test("resolveAuditFailureRecoveryState 失败态给出原因与恢复指引", () => {
  const failed = view.resolveAuditFailureRecoveryState({
    status: "failed",
    endReasonRaw: "MODEL_OUTPUT_INVALID",
    hasFailedRun: true,
    runErrorText: "开场问题未能通过协议校验，审计未启动",
  });
  assert.equal(failed.isFailed, true);
  assert.equal(failed.showRecovery, true);
  assert.match(failed.reasonText, /协议校验/);
  assert.match(failed.hintText, /重试/);

  // 没有 Run 文案时回退到原始 end_reason 标签
  const rawOnly = view.resolveAuditFailureRecoveryState({
    status: "failed",
    endReasonRaw: "MODEL_OUTPUT_INVALID",
    hasFailedRun: false,
  });
  assert.match(rawOnly.reasonText, /MODEL_OUTPUT_INVALID/);

  const active = view.resolveAuditFailureRecoveryState({ status: "active", hasFailedRun: false });
  assert.equal(active.isFailed, false);
  assert.equal(active.showRecovery, false);
});

// ---------------------------------------------------------------------------
// P1-1：开场/回答阶段失败（审计仍停在 opening/active）必须可见、可重试
// 复现：backend/.tmp_tests/test_repro_audit_open_llm.py 令 FakeLLM 抛 LLMAuthError，
// 实际得 audit.status=opening / end_reason=None（workflows/audit.py:1229-1235）。
// ---------------------------------------------------------------------------
test("resolveAuditStepFailureState：opening + 属于当前审计的失败 Run 给出原因与重试指引", () => {
  const opening = view.resolveAuditStepFailureState({
    status: "opening",
    failedRunBelongsToAudit: true,
    runErrorText: "模型服务鉴权失败（401），请检查 LLM_API_KEY",
  });
  assert.equal(opening.show, true);
  assert.match(opening.reasonText, /鉴权失败/);
  assert.match(opening.hintText, /重试/);
  assert.match(opening.hintText, /返回工作台/);

  // 回答阶段失败同样认领（audit 停在 active）
  const active = view.resolveAuditStepFailureState({
    status: "active",
    failedRunBelongsToAudit: true,
    endReasonRaw: "LLM_UPSTREAM_ERROR",
  });
  assert.equal(active.show, true);
  assert.ok(active.reasonText.length > 0);

  // 没有 Run 文案时也要有可读原因，不能空白
  const bare = view.resolveAuditStepFailureState({ status: "opening", failedRunBelongsToAudit: true });
  assert.match(bare.reasonText, /失败/);
});

test("resolveAuditStepFailureState：失败 Run 不属于当前审计时不认领（不串审计/会话）", () => {
  const other = view.resolveAuditStepFailureState({
    status: "opening",
    failedRunBelongsToAudit: false,
    runErrorText: "上一次审计的失败",
  });
  assert.equal(other.show, false);
  assert.equal(other.reasonText, "");
});

test("resolveAuditStepFailureState：终态交给失败卡，closing 交给收尾恢复，避免重复卡片", () => {
  for (const status of ["failed", "completed", "cancelled", "closing", null]) {
    assert.equal(
      view.resolveAuditStepFailureState({ status, failedRunBelongsToAudit: true }).show,
      false,
      String(status),
    );
  }
});

// ---------------------------------------------------------------------------
// P1-4：旧版本简报生成的报告必须标注过期（PRD v4:464）
// ---------------------------------------------------------------------------
test("resolveAuditStaleness：报告版本落后当前产品版本时给出过期提示", () => {
  const stale = view.resolveAuditStaleness({ auditProductVersion: 1, currentProductVersion: 2 });
  assert.equal(stale.stale, true);
  assert.match(stale.text, /v1/);
  assert.match(stale.text, /v2/);
  assert.match(stale.text, /重新审计/);
});

test("resolveAuditStaleness：版本相同/报告更新/版本缺失时不误报过期", () => {
  for (const input of [
    { auditProductVersion: 2, currentProductVersion: 2 },
    { auditProductVersion: 3, currentProductVersion: 2 },
    { auditProductVersion: 0, currentProductVersion: 5 },
    { auditProductVersion: 3, currentProductVersion: 0 },
    { auditProductVersion: null, currentProductVersion: 4 },
    {},
  ]) {
    const state = view.resolveAuditStaleness(input);
    assert.equal(state.stale, false, JSON.stringify(input));
    assert.equal(state.text, "");
  }
});

test("审计报告：未验证数字与建议原样透出，缺失字段不当作缺字段", () => {
  const report = view.normalizeReport({
    supported_points: ["目标用户明确"],
    unresolved_gaps: ["缺少付费意愿证据"],
    recommended_experiments: ["做试点"],
    limitations: "样本有限",
    dimension_states: [{ key: "problem_validity", assessment: "supported" }],
    generated_by: "model",
    unverified_numbers: ["2", "66"],
    verification_suggestion: "请补充这些数字的来源与统计日期。",
  });

  assert.deepEqual(report.unverifiedNumbers, ["2", "66"]);
  assert.equal(report.verificationSuggestion, "请补充这些数字的来源与统计日期。");
  assert.equal(report.missingFields.length, 0, "有标注字段的报告仍算完整，不能提示缺字段");
});
