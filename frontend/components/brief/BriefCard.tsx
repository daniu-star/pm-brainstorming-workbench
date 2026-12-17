"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useSessionStore } from "@/store/sessionStore";
import {
  briefActionsVisible,
  briefFieldsAwaitingConfirm,
  briefPhaseNotice,
  briefReviseAllowed,
  BRIEF_FIELD_DRIFT_NOTICE,
  decideBriefDraftOnServerVersion,
  missingRequiredBriefFields,
} from "@/lib/briefDraft";
import {
  BRIEF_FIELDS,
  BRIEF_FIELD_LABELS,
  BRIEF_REQUIRED_FIELDS,
} from "@/lib/contracts.generated";
import type { BriefField, BriefFieldStatus, BriefStatus } from "@/lib/contracts.generated";
import { errorMessage, isApiError } from "@/lib/api";
import { toast } from "@/components/Toast";
import { useSpotlight, useTilt } from "@/lib/interaction";

const BRIEF_STATUS_LABELS: Record<BriefStatus, string> = {
  draft: "草稿",
  ready: "待确认",
  confirmed: "已确认",
  skipped: "已跳过",
};

const BRIEF_STATUS_CLASSES: Record<BriefStatus, string> = {
  draft: "text-[color:var(--v-t2)] border-[rgba(110,125,139,0.50)] bg-[rgba(183,205,229,0.20)]",
  ready: "text-[color:var(--v-amber)] border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.1)]",
  confirmed: "text-[color:var(--v-sage)] border-[rgba(127,169,140,0.34)] bg-[rgba(127,169,140,0.1)]",
  skipped: "text-[color:var(--v-t3)] border-[rgba(110,125,139,0.50)] bg-[rgba(183,205,229,0.20)]",
};

const FIELD_STATUS_LABELS: Record<BriefFieldStatus, string> = {
  unknown: "未提及",
  proposed: "待确认",
  confirmed: "已确认",
};

const FIELD_STATUS_CLASSES: Record<BriefFieldStatus, string> = {
  unknown: "text-[color:var(--v-t3)] border-[color:var(--v-line)]",
  proposed: "text-[color:var(--v-amber)] border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.1)]",
  confirmed: "text-[color:var(--v-sage)] border-[rgba(127,169,140,0.34)] bg-[rgba(127,169,140,0.1)]",
};

type Edits = Record<string, string>;

/**
 * 澄清简报卡：七字段 + 每字段 status + 缺失提示。
 * confirm_brief / skip_clarification / revise_brief 走 POST /sessions/{id}/commands，
 * 带 expected_session_version（payload 内额外带 expected_product_version）。
 */
export function BriefCard() {
  const surfaceRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.16, surfaceRef);
  useTilt<HTMLElement>(2.4, surfaceRef);
  const {
    legacyMode,
    productState,
    productVersion,
    sessionView,
    sessionLoading,
    v2Phase,
    isStreaming,
    sendCommand,
    reloadSession,
  } = useSessionStore();

  const [editing, setEditing] = useState(false);
  const [edits, setEdits] = useState<Edits>({});
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);
  /** 简报编辑器：七字段集中编辑，避免在主面板里铺满占位行 */
  const [editorOpen, setEditorOpen] = useState(false);
  /** 服务端版本更新但本地仍有草稿：提示用户「覆盖 / 丢弃」 */
  const [staleNotice, setStaleNotice] = useState<string | null>(null);

  const brief = productState?.brief ?? null;
  const version = productState?.version ?? productVersion;
  const currentSessionVersion = sessionView?.session_version ?? null;

  // 用 ref 读取最新草稿，避免把 edits 放进 effect 依赖导致每次输入都触发版本判断
  const editsRef = useRef<Edits>({});
  useEffect(() => {
    editsRef.current = edits;
  }, [edits]);

  // 产品版本变化时：有草稿则保留并提示冲突，无草稿才清空（不再静默丢弃用户输入）。
  // 依赖产品状态版本而非全局 productVersion：切会话时全局版本会重置，容易被误判成服务端更新。
  useEffect(() => {
    const decision = decideBriefDraftOnServerVersion(editsRef.current);
    setErrorText(null);
    if (decision.keepEdits) {
      setStaleNotice(decision.notice);
      return;
    }
    setEdits({});
    setStaleNotice(null);
  }, [productState?.version]);

  const missingRequired = useMemo(
    () => missingRequiredBriefFields(brief, edits, BRIEF_REQUIRED_FIELDS),
    [brief, edits]
  );

  const changedFields = useMemo(() => {
    const result: Record<string, { value: string; status: BriefFieldStatus }> = {};
    if (!brief) return result;
    // 已确认简报的修订必须显式提交 confirmed：否则后端按缺省 proposed 落库，
    // 出现「头部已确认 / 字段待确认」并存（command_service.py:1387-1406）。
    const nextStatus: BriefFieldStatus = brief.status === "confirmed" ? "confirmed" : "proposed";
    for (const field of BRIEF_FIELDS) {
      const next = edits[field];
      if (typeof next !== "string") continue;
      const current = brief[field]?.value ?? "";
      if (next === current) continue;
      result[field] = { value: next, status: nextStatus };
    }
    return result;
  }, [brief, edits]);

  // 历史数据兜底：已确认简报仍带「待确认」字段时给一个真实的再确认入口
  const driftFields = useMemo(() => briefFieldsAwaitingConfirm(brief), [brief]);

  if (legacyMode) return null;
  if (!brief) {
    return (
      <div className="shrink-0 px-3 pt-3">
        <div className="rounded-[4px] bg-[rgba(255,255,255,0.024)] px-3 py-3 text-[15px] text-[color:var(--v-dim)]">
          {sessionLoading ? "正在读取澄清简报…" : "与产品教练聊完，七个字段会自动汇总到这里。"}
        </div>
      </div>
    );
  }

  const status = brief.status ?? "draft";
  const statusLabel = BRIEF_STATUS_LABELS[status] ?? status;
  const statusClass = BRIEF_STATUS_CLASSES[status] ?? BRIEF_STATUS_CLASSES.draft;
  const busy = pendingAction !== null;
  /**
   * Run 流式期间状态机不接受 confirm/skip/revise：按钮必须同步禁用，
   * 否则点击必被拒绝且会暴露内部阶段名（DX-04）。
   */
  const locked = busy || isStreaming;
  const isSkipped = status === "skipped";
  const isConfirmed = status === "confirmed";
  /**
   * UX-D2 阶段门控：confirm_brief / skip_clarification 只在 clarifying 阶段合法
   * （backend/domain/state_machine.py ACTION_PHASES），非澄清阶段渲染只读说明，
   * 避免点击必被状态机拒绝的按钮。
   */
  const phase = v2Phase ?? sessionView?.phase ?? null;
  const canConfirmOrSkip = briefActionsVisible(phase);
  const canRevise = briefReviseAllowed(phase);
  const phaseNotice = briefPhaseNotice(phase);

  async function runCommand(
    label: string,
    action: "confirm_brief" | "skip_clarification" | "revise_brief",
    payload: Record<string, unknown>
  ) {
    if (locked) return;
    setPendingAction(label);
    setErrorText(null);
    try {
      await sendCommand(action, payload, {
        expectedSessionVersion: currentSessionVersion,
      });
      if (action === "confirm_brief") toast.success("简报已确认");
      else if (action === "skip_clarification") toast.success("已跳过澄清");
      else if (label === "确认字段修订") toast.success("字段修订已确认");
      else if (phase === "audit_completed")
        // 后端 revise_brief 会把 phase 写回 brainstorming（command_service.py），
        // 这是用户可感知的阶段回退，必须显式提示而不是静默。
        toast.success("修订已提交，会话阶段已回退到「脑暴」，需要重新审计");
      else toast.success("修订已提交");
      setEdits({});
      setEditing(false);
      // 命令成功即关闭编辑器：确认/修订都已落库，留着弹层会让人以为还没生效。
      setEditorOpen(false);
    } catch (error) {
      if (isApiError(error) && error.code === "VERSION_CONFLICT") {
        // 版本冲突：提示并重新加载当前会话（服务端为准）
        toast.error("内容已在别处更新，已刷新");
        setEdits({});
        setEditing(false);
        await reloadSession();
        return;
      }
      const message = errorMessage(error);
      setErrorText(message);
      toast.error(message);
    } finally {
      setPendingAction(null);
    }
  }

  function handleConfirm() {
    // 服务端 brief 必填齐全不代表本地编辑后的值齐全：edits 会覆盖服务端字段。
    if (missingRequired.length > 0) {
      setErrorText(
        `还缺必填字段：${missingRequired.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}`
      );
      return;
    }
    const payload: Record<string, unknown> = { expected_product_version: version };
    if (edits && Object.keys(edits).length > 0) payload.fields = edits;
    void runCommand("confirm_brief", "confirm_brief", payload);
  }

  function handleSkip() {
    void runCommand("skip_clarification", "skip_clarification", {});
  }

  function handleRevise() {
    if (Object.keys(changedFields).length === 0) {
      toast.error("还没有修改任何字段");
      return;
    }
    void runCommand("revise_brief", "revise_brief", {
      expected_product_version: version,
      fields: changedFields,
    });
  }

  function handleConfirmDrift() {
    if (!brief || driftFields.length === 0) return;
    // 复用 revise_brief（clarifying/brainstorming/audit_completed 均允许），
    // 显式提交 confirmed 即可把字段并入已确认版本（command_service.py:1390-1396）。
    const fields: Record<string, { value: string | null; status: BriefFieldStatus }> = {};
    for (const field of driftFields) {
      fields[field] = { value: brief[field]?.value ?? "", status: "confirmed" };
    }
    void runCommand("确认字段修订", "revise_brief", {
      expected_product_version: version,
      fields,
    });
  }

  const filledFields = BRIEF_FIELDS.filter(
    (field) => ((brief[field]?.value ?? "") as string).trim().length > 0
  );
  const requiredTotal = BRIEF_REQUIRED_FIELDS.length;
  const requiredDone = requiredTotal - missingRequired.length;

  return (
    <div className="shrink-0 px-4 pt-5">
      <section
        ref={surfaceRef}
        id="brief-card"
        data-tilt
        className="spot-card rounded-[12px] px-6 py-6"
        style={{
          background:
            "linear-gradient(168deg, rgba(9,13,18,0.66), rgba(9,13,18,0.34) 62%, rgba(9,13,18,0.22))",
          boxShadow: "inset 0 1px 0 rgba(255,255,255,0.10)",
        }}
      >
        <div className="flex items-center gap-2">
          <h3 className="text-[15px] font-medium tracking-[0.02em] text-[color:var(--v-t2)]">
            澄清简报
          </h3>
          <span className={`rounded-full px-1.5 py-0.5 text-[13px] leading-none ${statusClass}`}>
            {statusLabel}
          </span>
          {version >= 1 ? (
            <span className="font-mono text-[13px] text-[color:var(--v-dim)]">v{version}</span>
          ) : null}
          <span
            className="ml-auto font-mono text-[13px] tabular-nums text-[color:var(--v-t3)]"
            aria-label={`必填完成 ${requiredDone}/${requiredTotal}`}
          >
            {requiredDone}/{requiredTotal}
          </span>
        </div>

        {isSkipped ? (
          <p className="mt-2 text-[13px] leading-relaxed text-[color:var(--v-t3)]">
            已跳过澄清，缺失字段按假设参与讨论，不回填简报。
          </p>
        ) : filledFields.length === 0 ? (
          <p className="mt-2 text-[15px] leading-relaxed text-[color:var(--v-t2)]">
            七个字段还都是空的。填完必填项就能开始推演。
          </p>
        ) : (
          <dl className="mt-5 space-y-4">
            {filledFields.slice(0, 2).map((field) => (
              <div key={field} className="flex items-baseline gap-2">
                <dt className="w-[76px] shrink-0 text-[13px] text-[color:var(--v-t3)]">
                  {BRIEF_FIELD_LABELS[field] ?? field}
                </dt>
                <dd className="line-clamp-2 min-w-0 flex-1 text-[17px] leading-[1.65] text-[color:var(--v-t2)]">
                  {brief[field]?.value}
                </dd>
              </div>
            ))}
            {filledFields.length > 2 ? (
              <p className="text-[13px] text-[color:var(--v-dim)]">
                {`另有 ${filledFields.length - 2} 项`}
              </p>
            ) : null}
          </dl>
        )}

        {missingRequired.length > 0 && !isSkipped ? (
          <p className="mt-2 text-[13px] leading-relaxed text-[color:var(--v-amber)]">
            {`还缺 ${missingRequired.length} 项必填：`}
            {missingRequired.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}
          </p>
        ) : null}

        {phaseNotice ? (
          <p className="mt-2 text-[13px] leading-relaxed text-[color:var(--v-t3)]">{phaseNotice}</p>
        ) : null}

        {errorText ? (
          <p className="mt-2 text-[13px] leading-relaxed text-[#e0a49c]">{errorText}</p>
        ) : null}

        {driftFields.length > 0 ? (
          <div className="mt-2 flex flex-wrap items-center gap-2 rounded-[4px] bg-[rgba(224,135,37,0.07)] px-2.5 py-1.5">
            <p className="min-w-0 flex-1 text-[13px] leading-relaxed text-[color:var(--v-amber)]">
              {`${BRIEF_FIELD_DRIFT_NOTICE}待并入：${driftFields
                .map((field) => BRIEF_FIELD_LABELS[field] ?? field)
                .join("、")}`}
            </p>
            <button
              type="button"
              onClick={handleConfirmDrift}
              disabled={locked}
              className="min-h-[44px] rounded-[4px] px-2 text-[13px] font-medium text-[color:var(--v-amber)] hover:bg-[rgba(224,135,37,0.12)] disabled:opacity-60"
            >
              {pendingAction === "确认字段修订" ? "确认中…" : "确认字段修订"}
            </button>
          </div>
        ) : null}

        <div className="mt-6 flex flex-wrap items-center gap-3">
          {!isSkipped ? (
            <button
              type="button"
              onClick={() => setEditorOpen(true)}
              disabled={!canRevise}
              title={canRevise ? "编辑七个字段" : "当前阶段不可改简报"}
              className="v-btn v-btn-line px-5 text-[15px] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {filledFields.length === 0 ? "填写简报" : "编辑简报"}
            </button>
          ) : null}

          {canConfirmOrSkip && missingRequired.length === 0 ? (
            <button
              type="button"
              onClick={handleConfirm}
              disabled={locked}
              className="v-btn v-btn-solid gap-2 px-5 text-[15px] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {pendingAction === "confirm_brief" ? (
                <span className="size-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
              ) : null}
              确认简报，进入脑暴
            </button>
          ) : null}

          {canConfirmOrSkip ? (
            <button
              type="button"
              onClick={handleSkip}
              disabled={locked}
              title={
                missingRequired.length > 0
                  ? "不再等简报补全，带着现有假设直接进入脑暴"
                  : "简报已经齐全，也可以跳过确认直接进入脑暴"
              }
              className="inline-flex min-h-[44px] items-center rounded-[4px] px-3 text-[13px] font-medium text-[color:var(--v-amber)] transition-colors hover:bg-[rgba(224,135,37,0.12)] disabled:opacity-60"
            >
              {pendingAction === "skip_clarification"
                ? "跳过中…"
                : missingRequired.length > 0
                  ? "带假设进入脑暴"
                  : "跳过澄清，直接脑暴"}
            </button>
          ) : null}
        </div>
      </section>

      {editorOpen && canRevise ? (
        <div
          className="fixed inset-0 z-[70] flex items-stretch justify-center bg-[rgba(4,8,12,0.66)] p-0 sm:items-center sm:p-6"
          role="dialog"
          aria-modal="true"
          aria-labelledby="brief-editor-title"
          onKeyDown={(event) => {
            if (event.key === "Escape") setEditorOpen(false);
          }}
        >
          <div className="flex h-full w-full max-w-[620px] flex-col overflow-hidden bg-[var(--v-card-solid)] sm:h-auto sm:max-h-[86vh] sm:rounded-[12px] sm:border sm:border-[color:var(--v-line-soft)]">
            <div className="flex items-center gap-3 border-b border-[color:var(--v-line-soft)] px-5 py-4">
              <h2 id="brief-editor-title" className="text-[17px] font-semibold text-[color:var(--v-t1)]">
                澄清简报
              </h2>
              <span className="text-[13px] text-[color:var(--v-dim)]">
                {`必填 ${requiredDone}/${requiredTotal}`}
              </span>
              {staleNotice ? (
                <span className="text-[13px] text-[color:var(--v-amber)]">服务端已更新</span>
              ) : null}
              <button
                type="button"
                onClick={() => setEditorOpen(false)}
                className="ml-auto flex size-[44px] items-center justify-center rounded-[4px] text-[15px] text-[color:var(--v-t3)] hover:bg-[rgba(255,255,255,0.05)] hover:text-[color:var(--v-t1)]"
                aria-label="关闭简报编辑器"
              >
                ✕
              </button>
            </div>

            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
              {BRIEF_FIELDS.map((field) => {
                const item: BriefField | undefined = brief[field];
                const fieldStatus: BriefFieldStatus = item?.status ?? "unknown";
                const required = BRIEF_REQUIRED_FIELDS.includes(field);
                return (
                  <label key={field} className="block">
                    <span className="flex items-center gap-2">
                      <span className="text-[13px] font-medium text-[color:var(--v-t2)]">
                        {BRIEF_FIELD_LABELS[field] ?? field}
                        {required ? <span className="text-[color:var(--v-danger)]"> *</span> : null}
                      </span>
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[13px] leading-none ${
                          FIELD_STATUS_CLASSES[fieldStatus] ?? FIELD_STATUS_CLASSES.unknown
                        }`}
                      >
                        {FIELD_STATUS_LABELS[fieldStatus] ?? fieldStatus}
                      </span>
                    </span>
                    <textarea
                      value={edits[field] ?? item?.value ?? ""}
                      onChange={(event) =>
                        setEdits((prev) => ({ ...prev, [field]: event.target.value }))
                      }
                      rows={2}
                      placeholder={`填写${BRIEF_FIELD_LABELS[field] ?? field}，一句话即可`}
                      className="mt-1.5 w-full resize-none rounded-none border-0 border-b border-[rgba(255,255,255,0.14)] bg-transparent px-0 py-2 text-[15px] leading-[1.7] text-[color:var(--v-t1)] placeholder:text-[rgba(246,242,234,0.40)] focus:border-[var(--v-amber-2)] focus:outline-none"
                    />
                  </label>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-[color:var(--v-line-soft)] px-5 py-3">
              {missingRequired.length > 0 ? (
                <p className="min-w-0 flex-1 text-[13px] text-[color:var(--v-amber)]">
                  {`还缺：${missingRequired.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}`}
                </p>
              ) : (
                <p className="min-w-0 flex-1 text-[13px] text-[color:var(--v-sage)]">必填已齐</p>
              )}
              <button
                type="button"
                onClick={handleRevise}
                disabled={locked || Object.keys(changedFields).length === 0}
                className="inline-flex min-h-[44px] items-center rounded-[4px] px-3 text-[13px] font-medium text-[color:var(--v-t2)] transition-colors hover:bg-[rgba(255,255,255,0.05)] disabled:opacity-50"
              >
                {pendingAction === "revise_brief" ? "保存中…" : "只保存修订"}
              </button>
              {canConfirmOrSkip ? (
                <button
                  type="button"
                  onClick={handleConfirm}
                  disabled={locked || missingRequired.length > 0}
                  className="inline-flex min-h-[44px] items-center rounded-[4px] bg-[var(--v-teal)] px-4 text-[13px] font-semibold text-[#04121a] transition-colors hover:bg-[var(--v-teal-lit)] disabled:cursor-not-allowed disabled:bg-[rgba(255,255,255,0.06)] disabled:text-[color:var(--v-dim)]"
                >
                  {pendingAction === "confirm_brief" ? "确认中…" : "确认并进入脑暴"}
                </button>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
