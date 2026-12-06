"use client";

import { useEffect, useState } from "react";
import { SignalIcon } from "@/components/icons";
import { formatTokens, getQuota, quotaSummary, resetInText, type QuotaView } from "@/lib/quota";

/**
 * 账户模型额度卡片：把「滚动 24 小时用了多少」画出来，避免用户只在被 429 拒绝时才知道超限。
 * 上限由部署方通过 `ACCOUNT_DAILY_TOKEN_LIMIT` / `ACCOUNT_DAILY_CALL_LIMIT` 设置，0 表示不限。
 */
export function QuotaMeter() {
  const [view, setView] = useState<QuotaView | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    getQuota(controller.signal)
      .then((next) => {
        if (alive) setView(next);
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
      controller.abort();
    };
  }, []);

  const summary = view ? quotaSummary(view) : null;
  const reset = view ? resetInText(view.reset_at) : null;
  const barColor =
    summary?.kind === "exceeded"
      ? "bg-[rgba(196,87,74,0.80)]"
      : summary?.kind === "warning"
        ? "bg-[rgba(237,179,107,0.80)]"
        : "bg-[rgba(143,201,219,0.80)]";

  return (
    <section className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-[color:var(--v-t2)]">模型额度与用量</h2>
        {summary ? (
          <span
            className={`rounded-full px-2 py-0.5 text-[12px] ${
              summary.kind === "exceeded"
                ? "bg-[rgba(196,87,74,0.1)] text-[#e0a49c]"
                : summary.kind === "warning"
                  ? "bg-[rgba(224,135,37,0.1)] text-[color:var(--v-amber)]"
                  : "bg-[rgba(255,255,255,0.05)] text-[color:var(--v-t3)]"
            }`}
          >
            {summary.label}
          </span>
        ) : null}
      </div>

      {failed ? (
        <p className="mt-3 text-xs text-[color:var(--v-t3)]">额度信息读取失败，稍后刷新页面再试。</p>
      ) : null}

      {!failed && !view ? <p className="mt-3 text-xs text-[color:var(--v-t3)]">正在读取额度…</p> : null}

      {view && summary ? (
        <>
          <p className="mt-1 text-xs text-[color:var(--v-t3)]">
            按最近 {view.window_hours} 小时滚动统计（token 与调用次数都算），到点自动恢复。
          </p>

          <div className="mt-4 space-y-3">
            <QuotaRow
              label="token"
              used={formatTokens(view.total_tokens)}
              limit={view.token_limit > 0 ? formatTokens(view.token_limit) : "不限"}
              percent={summary.tokenPercent}
              barColor={barColor}
            />
            <QuotaRow
              label="调用次数"
              used={String(view.total_calls)}
              limit={view.call_limit > 0 ? String(view.call_limit) : "不限"}
              percent={summary.callPercent}
              barColor={barColor}
            />
          </div>

          {reset ? <p className="mt-3 text-[12px] text-[color:var(--v-t3)]">{reset}</p> : null}
          {view.reserved_tokens > 0 || view.reserved_calls > 0 ? (
            <p className="mt-1 text-[12px] text-[color:var(--v-dim)]">
              其中排队/执行中的任务预占 {formatTokens(view.reserved_tokens)} tokens、{view.reserved_calls} 次调用。
            </p>
          ) : null}

          {summary.kind === "exceeded" ? (
            <p className="mt-3 flex items-start gap-1.5 rounded-lg bg-[rgba(196,87,74,0.1)] px-3 py-2 text-[12px] leading-5 text-[#e0a49c]">
              <SignalIcon size={14} className="mt-0.5 shrink-0" />
              额度已用尽：需要模型的处理会被拒绝；改稿、登记证据、确认决策、取消与结束审计仍可继续。
            </p>
          ) : null}
          {summary.kind === "unlimited" ? (
            <p className="mt-3 text-[12px] text-[color:var(--v-dim)]">平台未对该账户设置额度上限，此处仅展示实际用量。</p>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function QuotaRow({
  label,
  used,
  limit,
  percent,
  barColor,
}: {
  label: string;
  used: string;
  limit: string;
  percent: number;
  barColor: string;
}) {
  return (
    <div>
      <div className="flex items-baseline justify-between text-[12px] text-[color:var(--v-t3)]">
        <span>{label}</span>
        <span className="text-[color:var(--v-t2)]">
          {used} / {limit}
        </span>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[rgba(255,255,255,0.06)]">
        <div className={`h-full rounded-full ${barColor}`} style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}