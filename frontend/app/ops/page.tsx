"use client";

/**
 * `/ops` 运维健康页（第 38 批）。
 *
 * 只读聚合 `GET /health/detail`：整体状态、Worker 存活、队列深度、存储用量、
 * 模型配置、报告质量、沙箱开关。目的是「出问题时不用登服务器也能定位」——
 * 例如「发消息一直没反应」先看 Worker 是否 stalled，「执行按钮是灰的」看沙箱块。
 */
import Link from "next/link";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { useCallback, useEffect, useState } from "react";

import { ArrowRightIcon, SignalIcon } from "@/components/icons";
import { errorMessage } from "@/lib/api";
import {
  budgetSummary,
  getHealthDetail,
  llmSummary,
  persistenceRows,
  persistenceSummary,
  queueRows,
  reportQualitySummary,
  sandboxSummary,
  statusTone,
  STATUS_LABELS,
  storageRows,
  visibilityNote,
  workerSummary,
  type HealthDetail,
  type OpsRow,
  type OpsTone,
} from "@/lib/ops";
import { formatTimestamp } from "@/lib/loopView";

const TONE_TEXT: Record<OpsTone, string> = {
  zinc: "text-[color:var(--v-t3)]",
  emerald: "text-[color:var(--v-sage)]",
  amber: "text-[color:var(--v-amber)]",
  red: "text-[color:var(--v-danger)]",
};

const TONE_CHIP: Record<OpsTone, string> = {
  zinc: "border-[color:var(--v-line)] bg-[rgba(255,255,255,0.04)] text-[color:var(--v-t2)]",
  emerald: "border-[rgba(84,122,95,0.40)] bg-[rgba(52,80,63,0.20)] text-[color:var(--v-sage)]",
  amber: "border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] text-[color:var(--v-amber)]",
  red: "border-[rgba(140,58,49,0.40)] bg-[rgba(196,87,74,0.1)] text-[#e0a49c]",
};

function Badge({ text, tone = "zinc" }: { text: string; tone?: OpsTone }) {
  return (
    <span className={`rounded-full border px-2 py-0.5 text-[14px] leading-relaxed ${TONE_CHIP[tone]}`}>
      {text}
    </span>
  );
}

function Card({
  title,
  badge,
  tone = "zinc",
  children,
}: {
  title: string;
  badge?: string;
  tone?: OpsTone;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-[color:var(--v-t1)]">{title}</h2>
        {badge ? <Badge text={badge} tone={tone} /> : null}
      </div>
      {children}
    </section>
  );
}

function RowTable({ rows, emptyText = "暂无数据" }: { rows: OpsRow[]; emptyText?: string }) {
  if (rows.length === 0) {
    return <p className="text-[14px] leading-relaxed text-[color:var(--v-t3)]">{emptyText}</p>;
  }
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2">
      {rows.map((row) => (
        <div key={row.key} className="flex items-baseline justify-between gap-3 border-b border-[color:var(--v-line-soft)] py-1">
          <dt className="text-[14px] text-[color:var(--v-t3)]">{row.label}</dt>
          <dd className="font-mono text-[14px] text-[color:var(--v-t2)]">{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function OpsPageContent() {
  const [detail, setDetail] = useState<HealthDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadedAt, setLoadedAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const body = await getHealthDetail();
      setDetail(body);
      setLoadError(null);
      setLoadedAt(new Date().toISOString());
    } catch (err) {
      setLoadError(errorMessage(err));
      // 读取失败时清空 detail：宁可显示「—」，也不能拿上次的成功数据冒充当前状态。
      setDetail(null);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // 第 42 批：detail 为 null 时以前会渲染「Worker 正常 / 排队 0 / 模型 standard」——
  // 故障时误导值班判断。这里显式区分 loading / error / ready 三态。
  const ready = detail !== null;
  const pendingText = busy && !ready ? "读取中…" : void 0;
  const overall = detail?.status ?? null;
  const worker = workerSummary(detail?.worker);
  const reportQuality = reportQualitySummary(detail?.report_quality);
  const sandbox = sandboxSummary(detail?.sandbox);
  const persistence = persistenceSummary(detail?.persistence);
  const anonymousNote = visibilityNote(detail);

  return (
    <main id="main-content" className="mx-auto flex min-h-dvh w-full max-w-5xl flex-col gap-5 bg-transparent px-4 py-10">
      <PageAtmosphere photo="bg-dusk-void.jpg" light="right" tone="cool" veil={0.64} />
      <div className="relative -mx-4 -mt-10 mb-1 h-[176px] overflow-hidden">
        <img src="/img/band-workbench.jpg" alt="" className="size-full object-cover opacity-[0.50] saturate-[0.62]" />
        <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(13,19,26,0.20)_0%,rgba(13,19,26,0.62)_58%,rgba(13,19,26,0.96)_100%)]" />
        <div className="absolute inset-x-0 bottom-0 h-px bg-[linear-gradient(90deg,transparent,rgba(99,194,222,0.55),transparent)]" />
      </div>
      <header className="flex flex-col gap-2">
        <Link
          href="/"
          className="inline-flex w-fit items-center gap-1 text-xs text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回工作台
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <SignalIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="text-xl font-semibold text-[color:var(--v-t1)]">运维健康</h1>
          <Badge
            text={overall ? STATUS_LABELS[overall] ?? overall : "读取中…"}
            tone={statusTone(overall)}
          />
          <button
            type="button"
            onClick={() => void load()}
            disabled={busy}
            className="ml-auto min-h-[36px] rounded-lg border border-[color:var(--v-line)] px-3 text-[14px] text-[color:var(--v-t2)] disabled:opacity-70"
          >
            {busy ? "刷新中…" : "刷新"}
          </button>
        </div>
        <p className="text-sm leading-6 text-[color:var(--v-t3)]">
          只读聚合 <code className="rounded bg-[rgba(0,0,0,0.36)] px-1 text-[14px]">GET /health/detail</code>
          ：Worker 存活、队列深度、存储用量、持久化与写触发、模型配置、报告质量与沙箱开关。
          未登录时只返回监控必需的脱敏子集。
          {loadedAt ? ` 最近读取：${formatTimestamp(loadedAt)}。` : ""}
        </p>
      </header>

      {loadError ? (
        <p role="alert" className="rounded-[12px] border border-[rgba(140,58,49,0.40)] bg-[rgba(196,87,74,0.1)] px-4 py-3 text-[14px] leading-relaxed text-[#e0a49c]">
          {loadError}
          {loadError.includes("请先登录") || loadError.includes("登录") ? "（请先登录再访问 /ops）" : ""}
        </p>
      ) : null}

      {anonymousNote ? (
        <p
          role="status"
          className="rounded-[12px] border border-[rgba(224,135,37,0.3)] bg-[rgba(224,135,37,0.10)] px-4 py-3 text-[14px] leading-relaxed text-[color:var(--v-amber-lit)]"
        >
          {anonymousNote}
        </p>
      ) : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card
          title="Worker"
          badge={ready ? (worker.tone === "red" ? "需要处理" : "正常") : pendingText ?? "—"}
          tone={ready ? worker.tone : "zinc"}
        >
          <p className={`text-[14px] leading-relaxed ${TONE_TEXT[worker.tone]}`}>{worker.text}</p>
          {detail?.worker?.hint ? (
            <p className="mt-2 rounded-lg border border-[color:var(--v-line)] bg-[rgba(0,0,0,0.28)] px-2 py-1 text-[14px] leading-relaxed text-[color:var(--v-t3)]">
              {detail.worker.hint}
            </p>
          ) : null}
        </Card>

        <Card
          title="队列"
          badge={ready ? `排队 ${detail.queues?.queued ?? 0}` : pendingText ?? "—"}
          tone={ready && (detail.queues?.queued ?? 0) > 0 ? "amber" : "zinc"}
        >
          <RowTable rows={queueRows(detail?.queues)} />
        </Card>

        <Card
          title="存储"
          badge={ready ? (detail.storage?.db ? "可读" : "不可用") : pendingText ?? "—"}
          tone={ready && !detail.storage?.db ? "red" : "zinc"}
        >
          <RowTable rows={storageRows(detail?.storage)} emptyText="读不到数据库用量" />
        </Card>

        <Card
          title="持久化"
          badge={ready ? (detail.persistence?.durable ? "已开启" : "会丢数据") : pendingText ?? "—"}
          tone={ready ? persistence.tone : "zinc"}
        >
          <p className={`text-[14px] leading-relaxed ${TONE_TEXT[persistence.tone]}`}>
            {persistence.text}
          </p>
          <RowTable rows={persistenceRows(detail?.persistence)} emptyText="读不到持久化状态" />
        </Card>

        <Card
          title="沙箱"
          badge={ready ? (detail.sandbox?.enabled ? "已开启" : "未开启") : pendingText ?? "—"}
          tone={ready ? sandbox.tone : "zinc"}
        >
          <p className={`text-[14px] leading-relaxed ${TONE_TEXT[sandbox.tone]}`}>{sandbox.text}</p>
          {detail?.sandbox?.note ? (
            <p className="mt-2 text-[14px] leading-relaxed text-[color:var(--v-t3)]">{detail.sandbox.note}</p>
          ) : null}
        </Card>

        <Card title="模型" badge={ready ? (detail.budget_profile ?? "standard") : pendingText ?? "—"}>
          <RowTable rows={llmSummary(detail?.llm)} emptyText="读不到模型配置" />
          <p className="mt-2 text-[14px] leading-relaxed text-[color:var(--v-t3)]">
            预算档位：{budgetSummary(detail?.budget_profile, detail?.budget_limits)}
          </p>
        </Card>

        <Card
          title="报告质量"
          badge={ready ? reportQuality.text : pendingText ?? "—"}
          tone={ready ? reportQuality.tone : "zinc"}
        >
          <p className={`text-[14px] leading-relaxed ${TONE_TEXT[reportQuality.tone]}`}>
            {detail?.report_quality?.hint ?? "报告里的数字是否都有来源，会在这里汇总成信号。"}
          </p>
        </Card>
      </div>

      <section className="rounded-[12px] border border-[rgba(183,205,229,0.80)] bg-[rgba(12,17,22,0.60)] p-4 text-[14px] leading-6 text-[color:var(--v-t3)]">
        <p className="font-medium text-[color:var(--v-t3)]">常见问题的排查顺序</p>
        <ol className="mt-1 list-decimal space-y-1 pl-5">
          <li>「发消息一直没反应」→ 看 Worker 是否 stalled；stalled 时按提示重启 Worker。</li>
          <li>「更新很慢」→ 看队列排队数与最久排队时长，确认 Worker 数量是否够。</li>
          <li>「执行按钮是灰的」→ 看沙箱块：未开启或白名单为空都会让按钮禁用。</li>
          <li>「报告里全是没来源的数字」→ 看报告质量 verdict 是否 frequent，必要时补证据。</li>
        </ol>
      </section>
    </main>
  );
}

export default function OpsPage() {
  return <OpsPageContent />;
}
