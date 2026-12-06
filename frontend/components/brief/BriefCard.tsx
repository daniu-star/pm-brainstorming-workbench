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
  if (!brief && !sessionLoading) {
    // 非加载中也可能是产品状态尚未生成：给空态卡，避免整个简报区消失
    return (
      <div className="shrink-0 mx-3 mt-3 rounded-[12px] border border-dashed border-[color:var(--v-line)] bg-[rgba(18,24,31,0.40)] px-3 py-3">
        <div className="text-xs text-[color:var(--v-t3)]">暂无澄清简报</div>
        <div className="mt-1 text-[12px] leading-relaxed text-[color:var(--v-t3)]">
          与产品教练对话后，七个字段会自动汇总到这里。
        </div>
      </div>
    );
  }
  if (!brief) {
    return (
      <div className="shrink-0 mx-3 mt-3 px-3 py-2 rounded-[12px] border border-[color:var(--v-line)] bg-[rgba(18,24,31,0.40)]">
        <span className="text-xs text-[color:var(--v-t3)]">正在读取澄清简报…</span>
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

  return (
    <div className="shrink-0 mx-3 mt-3 rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] overflow-hidden">
      <div className="flex items-center gap-2 px-3 py-2 border-b border-[color:var(--v-line-soft)]">
        <span className="text-sm font-medium text-[color:var(--v-t2)]">澄清简报</span>
        <span className={`text-[12px] leading-none px-2 py-1 rounded-full border ${statusClass}`}>
          {statusLabel}
        </span>
        {version >= 1 ? (
          <span className="text-[12px] text-[color:var(--v-t3)] px-1.5 py-0.5 rounded border border-[color:var(--v-line)]">
            v{version}
          </span>
        ) : null}
        <button
          type="button"
          onClick={() => setEditing((value) => !value)}
          disabled={busy || isSkipped || !canRevise}
          className="ml-auto min-h-[32px] px-2 text-[12px] text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] disabled:opacity-70"
        >
          {editing ? "收起编辑" : "编辑"}
        </button>
      </div>

      {isSkipped ? (
        <div className="px-3 py-3 text-xs text-[color:var(--v-t3)]">
          已跳过澄清，直接进入脑暴。缺失字段将以假设参与后续讨论，不会回填简报。
        </div>
      ) : (
        <div className="px-3 py-2.5 space-y-1.5 max-h-64 overflow-y-auto">
          {BRIEF_FIELDS.map((field) => {
            const item: BriefField | undefined = brief[field];
            const fieldStatus: BriefFieldStatus = item?.status ?? "unknown";
            const required = BRIEF_REQUIRED_FIELDS.includes(field);
            const value = item?.value ?? "";
            return (
              <div key={field} className="flex items-start gap-2">
                <div className="w-[72px] shrink-0 pt-0.5">
                  <span className="text-[12px] text-[color:var(--v-t3)]">
                    {BRIEF_FIELD_LABELS[field] ?? field}
                    {required ? <span className="text-[color:var(--v-danger)]">*</span> : null}
                  </span>
                </div>
                <div className="flex-1 min-w-0">
                  {editing ? (
                    <textarea
                      value={edits[field] ?? value}
                      onChange={(event) =>
                        setEdits((prev) => ({ ...prev, [field]: event.target.value }))
                      }
                      rows={2}
                      placeholder={`补充${BRIEF_FIELD_LABELS[field] ?? field}`}
                      className="w-full resize-y rounded-lg border border-[color:var(--v-line)] bg-[var(--v-bg)] px-2 py-1 text-xs text-[color:var(--v-t2)] placeholder:text-[color:var(--v-dim)] focus:outline-none focus:border-[rgba(78,143,168,0.60)]"
                    />
                  ) : (
                    <p
                      className={`text-xs leading-relaxed whitespace-pre-wrap ${
                        value ? "text-[color:var(--v-t2)]" : "text-[color:var(--v-dim)]"
                      }`}
                    >
                      {value || "还没有内容"}
                    </p>
                  )}
                </div>
                <span
                  className={`shrink-0 text-[12px] leading-none px-1.5 py-1 rounded-full border ${
                    FIELD_STATUS_CLASSES[fieldStatus] ?? FIELD_STATUS_CLASSES.unknown
                  }`}
                >
                  {FIELD_STATUS_LABELS[fieldStatus] ?? fieldStatus}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {missingRequired.length > 0 ? (
        <div className="mx-3 mb-2 px-2.5 py-1.5 rounded-lg border border-[rgba(224,135,37,0.3)] bg-[rgba(224,135,37,0.1)] text-[12px] text-[color:var(--v-amber)]">
          {isSkipped ? "已按假设推进，缺失字段：" : "还缺必填字段："}
          {missingRequired.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}
          {isSkipped ? "（不会回填简报）" : null}
        </div>
      ) : null}

      {staleNotice ? (
        <div className="mx-3 mb-2 flex flex-wrap items-center gap-2 rounded-lg border border-[rgba(224,135,37,0.3)] bg-[rgba(224,135,37,0.1)] px-2.5 py-1.5 text-[12px] text-[color:var(--v-amber)]">
          <span className="min-w-0 flex-1">{staleNotice}</span>
          <button
            type="button"
            onClick={() => setStaleNotice(null)}
            className="min-h-[32px] rounded-md border border-[rgba(224,135,37,0.34)] px-2 text-[12px] font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(224,135,37,0.1)]"
          >
            保留草稿（覆盖）
          </button>
          <button
            type="button"
            onClick={() => {
              setEdits({});
              setStaleNotice(null);
              setEditing(false);
            }}
            className="min-h-[32px] rounded-md px-2 text-[12px] text-[color:var(--v-amber-lit)] hover:text-[color:var(--v-amber-lit)]"
          >
            丢弃草稿
          </button>
        </div>
      ) : null}

      {errorText ? (
        <div className="mx-3 mb-2 px-2.5 py-1.5 rounded-lg border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] text-[12px] text-[#e0a49c]">
          {errorText}
        </div>
      ) : null}

      {driftFields.length > 0 ? (
        <div className="mx-3 mb-2 space-y-1.5 rounded-lg border border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.1)] px-2.5 py-1.5 text-[12px] leading-relaxed text-[color:var(--v-amber-lit)]">
          <p>{BRIEF_FIELD_DRIFT_NOTICE}</p>
          <div className="flex flex-wrap items-center gap-2">
            <span className="min-w-0 flex-1 text-[color:var(--v-amber-lit)]">
              {`待并入：${driftFields.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}`}
            </span>
            <button
              type="button"
              onClick={handleConfirmDrift}
              disabled={locked}
              className="min-h-[32px] rounded-md border border-[rgba(224,135,37,0.34)] px-2 text-[12px] font-medium text-[color:var(--v-amber-lit)] hover:bg-[rgba(224,135,37,0.1)] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {pendingAction === "确认字段修订" ? "确认中…" : "确认字段修订"}
            </button>
          </div>
        </div>
      ) : null}
      {phaseNotice ? (
        <div className="mx-3 mb-2 px-2.5 py-1.5 rounded-lg border border-[rgba(110,125,139,0.50)] bg-[rgba(12,17,22,0.60)] text-[12px] leading-relaxed text-[color:var(--v-t3)]">
          {phaseNotice}
        </div>
      ) : null}

      {!isSkipped && (canConfirmOrSkip || (editing && canRevise)) ? (
        <div className="flex flex-wrap items-center gap-2 px-3 pb-3 pt-1">
          {canConfirmOrSkip && isConfirmed ? (
            <span className="text-[12px] font-medium text-[color:var(--v-sage)]">
              {`已确认 v${version}（可编辑）`}
            </span>
          ) : canConfirmOrSkip && missingRequired.length > 0 ? (
            <>
              <button
                type="button"
                onClick={handleSkip}
                disabled={locked}
                className="min-h-[40px] px-3 text-xs font-medium rounded-lg border border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.20)] text-[color:var(--v-amber)] hover:bg-[rgba(224,135,37,0.30)] disabled:opacity-70 disabled:cursor-not-allowed inline-flex items-center gap-1.5"
              >
                {pendingAction === "skip_clarification" ? (
                  <span className="w-3 h-3 rounded-full border-2 border-current border-t-transparent animate-spin" />
                ) : null}
                带假设进入脑暴
              </button>
              <p className="w-full text-[12px] leading-relaxed text-[color:var(--v-t3)]">
                {"将带入的缺失项/假设："}
                {missingRequired.map((field) => BRIEF_FIELD_LABELS[field] ?? field).join("、")}
                ，以假设参与后续讨论（不会回填简报）。
              </p>
            </>
          ) : canConfirmOrSkip ? (
            <button
              type="button"
              onClick={handleConfirm}
              disabled={locked}
              className="min-h-[40px] px-3 text-xs font-medium rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.20)] text-[color:var(--v-teal-lit)] hover:bg-[rgba(48,107,127,0.30)] disabled:opacity-70 disabled:cursor-not-allowed inline-flex items-center gap-1.5"
            >
              {pendingAction === "confirm_brief" ? (
                <span className="w-3 h-3 rounded-full border-2 border-current border-t-transparent animate-spin" />
              ) : null}
              确认简报
            </button>
          ) : null}
          {editing && canRevise ? (
            <button
              type="button"
              onClick={handleRevise}
              disabled={locked || Object.keys(changedFields).length === 0}
              className="min-h-[40px] px-3 text-xs font-medium rounded-lg border border-[color:var(--v-line-strong)] bg-[var(--v-card)] text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.06)] disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {pendingAction === "revise_brief" ? "提交中…" : "保存修订"}
            </button>
          ) : null}
          {canConfirmOrSkip && !isConfirmed && missingRequired.length === 0 ? (
            <button
              type="button"
              onClick={handleSkip}
              disabled={locked}
              className="min-h-[40px] px-3 text-xs rounded-lg text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.06)] disabled:opacity-70"
            >
              {pendingAction === "skip_clarification" ? "跳过中…" : "跳过澄清"}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
