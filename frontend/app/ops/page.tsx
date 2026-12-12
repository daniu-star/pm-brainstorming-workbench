"use client";

/**
 * `/ops` 运维健康页（第 38 批）。
 *
 * 只读聚合 `GET /health/detail`：整体状态、Worker 存活、队列深度、存储用量、
 * 模型配置、报告质量、沙箱开关。目的是「出问题时不用登服务器也能定位」——
 * 例如「发消息一直没反应」先看 Worker 是否 stalled，「执行按钮是灰的」看沙箱块。
 */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { ArrowRightIcon, SignalIcon } from "@/components/icons";
import { errorMessage } from "@/lib/api";
import { useRevealOnScroll, useSpotlight } from "@/lib/interaction";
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
    <span className={`inline-flex items-center rounded-[2px] border px-2 py-0.5 text-[13px] leading-relaxed ${TONE_CHIP[tone]}`}>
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
    <section data-reveal className="border-t border-[rgba(255,255,255,0.12)] pt-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">{title}</h2>
        {badge ? <Badge text={badge} tone={tone} /> : null}
      </div>
      {children}
    </section>
  );
}

function RowTable({ rows, emptyText = "暂无数据" }: { rows: OpsRow[]; emptyText?: string }) {
  if (rows.length === 0) {
    return <p className="text-[15px] leading-relaxed text-[color:var(--v-t3)]">{emptyText}</p>;
  }
  return (
    <dl data-hover-group className="grid grid-cols-1 gap-x-14 gap-y-1 sm:grid-cols-2">
      {rows.map((row) => (
        <div key={row.key} data-hover-item className="flex items-baseline justify-between gap-4 border-b border-[color:var(--v-line-soft)] py-2 pr-2">
          <dt className="text-[13px] text-[color:var(--v-t3)]">{row.label}</dt>
          <dd className="mono text-[13px] tabular-nums text-[color:var(--v-t2)]">{row.value}</dd>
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

  // 六种交互：整块主体做光标聚光，各分区进入视口渐显。
  const panelRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.12, panelRef);
  useRevealOnScroll();

  return (
    <div className="relative isolate min-h-dvh text-[var(--v-t1)]">
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
        <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-audit.jpg')" }} />
        <div className="plate-scrim" />
        {/* 顶栏下方压暗：底板左上高光会把 mono 眉标与返回链冲到 2:1 以下 */}
        <div className="absolute inset-x-0 top-0 h-[220px] bg-[linear-gradient(180deg,rgba(6,9,13,0.92),rgba(6,9,13,0.55)_58%,transparent)]" />
      </div>
      <main
        id="main-content"
        ref={panelRef}
        className="spot-card mx-auto flex min-h-dvh w-full max-w-[880px] flex-col gap-6 px-6 py-12 lg:px-0"
      >
      <header data-reveal className="flex flex-col gap-3 border-b border-[rgba(255,255,255,0.12)] pb-8">
        <p className="mono text-[13px] tracking-[0.14em] text-[color:var(--v-amber)]">OPS · 只读聚合</p>
        <Link
          href="/"
          className="inline-flex w-fit items-center gap-1 text-[13px] text-[color:var(--v-t2)] transition-colors hover:text-[color:var(--v-t1)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回工作台
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <SignalIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="serif text-[34px] leading-[1.24] text-[color:var(--v-t1)]">运维健康</h1>
          <Badge
            text={overall ? STATUS_LABELS[overall] ?? overall : "读取中…"}
            tone={statusTone(overall)}
          />
          <button type="button" onClick={() => void load()} disabled={busy} className="ml-auto inline-flex min-h-11 items-center px-1 text-[13px] text-[color:var(--v-t3)] underline decoration-[rgba(255,255,255,0.22)] underline-offset-[6px] hover:text-[color:var(--v-t1)] disabled:opacity-60">
            {busy ? "刷新中…" : "刷新"}
          </button>
        </div>
        <p className="max-w-[760px] text-[15px] leading-[1.78] text-[color:var(--v-t3)]">
          只读聚合 <code className="rounded bg-[rgba(0,0,0,0.36)] px-1 text-[15px]">GET /health/detail</code>
          ：Worker 存活、队列深度、存储用量、持久化与写触发、模型配置、报告质量与沙箱开关。
          未登录时只返回监控必需的脱敏子集。
          {loadedAt ? ` 最近读取：${formatTimestamp(loadedAt)}。` : ""}
        </p>
      </header>

      {loadError ? (
        <p role="alert" className="border-t border-[rgba(196,87,74,0.42)] pt-3 text-[15px] leading-relaxed text-[#e0a49c]">
          {loadError}
          {loadError.includes("请先登录") || loadError.includes("登录") ? "（请先登录再访问 /ops）" : ""}
        </p>
      ) : null}

      {anonymousNote ? (
        <p
          role="status"
          className="border-t border-[rgba(224,135,37,0.38)] pt-3 text-[15px] leading-relaxed text-[color:var(--v-amber-lit)]"
        >
          {anonymousNote}
        </p>
      ) : null}

      <div className="flex flex-col gap-8">
        <Card
          title="Worker"
          badge={ready ? (worker.tone === "red" ? "需要处理" : "正常") : pendingText ?? "—"}
          tone={ready ? worker.tone : "zinc"}
        >
          <p className={`text-[15px] leading-relaxed ${TONE_TEXT[worker.tone]}`}>{worker.text}</p>
          {detail?.worker?.hint ? (
            <p className="mt-2 border-b border-[color:var(--v-line-soft)] pb-2 text-[13px] leading-[1.7] text-[color:var(--v-t3)]">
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
          <p className={`text-[15px] leading-relaxed ${TONE_TEXT[persistence.tone]}`}>
            {persistence.text}
          </p>
          <RowTable rows={persistenceRows(detail?.persistence)} emptyText="读不到持久化状态" />
        </Card>

        <Card
          title="沙箱"
          badge={ready ? (detail.sandbox?.enabled ? "已开启" : "未开启") : pendingText ?? "—"}
          tone={ready ? sandbox.tone : "zinc"}
        >
          <p className={`text-[15px] leading-relaxed ${TONE_TEXT[sandbox.tone]}`}>{sandbox.text}</p>
          {detail?.sandbox?.note ? (
            <p className="mt-2 text-[15px] leading-relaxed text-[color:var(--v-t3)]">{detail.sandbox.note}</p>
          ) : null}
        </Card>

        <Card title="模型" badge={ready ? (detail.budget_profile ?? "standard") : pendingText ?? "—"}>
          <RowTable rows={llmSummary(detail?.llm)} emptyText="读不到模型配置" />
          <p className="mt-2 text-[15px] leading-relaxed text-[color:var(--v-t3)]">
            预算档位：{budgetSummary(detail?.budget_profile, detail?.budget_limits)}
          </p>
        </Card>

        <Card
          title="报告质量"
          badge={ready ? reportQuality.text : pendingText ?? "—"}
          tone={ready ? reportQuality.tone : "zinc"}
        >
          <p className={`text-[15px] leading-relaxed ${TONE_TEXT[reportQuality.tone]}`}>
            {detail?.report_quality?.hint ?? "报告里的数字是否都有来源，会在这里汇总成信号。"}
          </p>
        </Card>
      </div>

      <section className="border-t border-[rgba(255,255,255,0.12)] pt-6 text-[15px] leading-[1.78] text-[color:var(--v-t3)]">
        <p className="text-[17px] text-[color:var(--v-t1)]">常见问题的排查顺序</p>
        <ol className="mt-3 space-y-2">
          <li className="border-b border-[color:var(--v-line-soft)] pb-2"><span className="mono mr-2 text-[13px] text-[color:var(--v-amber)]">01</span>「发消息一直没反应」→ 看 Worker 是否 stalled；stalled 时按提示重启 Worker。</li>
          <li className="border-b border-[color:var(--v-line-soft)] pb-2"><span className="mono mr-2 text-[13px] text-[color:var(--v-amber)]">02</span>「更新很慢」→ 看队列排队数与最久排队时长，确认 Worker 数量是否够。</li>
          <li className="border-b border-[color:var(--v-line-soft)] pb-2"><span className="mono mr-2 text-[13px] text-[color:var(--v-amber)]">03</span>「执行按钮是灰的」→ 看沙箱块：未开启或白名单为空都会让按钮禁用。</li>
          <li className="border-b border-[color:var(--v-line-soft)] pb-2"><span className="mono mr-2 text-[13px] text-[color:var(--v-amber)]">04</span>「报告里全是没来源的数字」→ 看报告质量 verdict 是否 frequent，必要时补证据。</li>
        </ol>
      </section>
      </main>
    </div>
  );
}

export default function OpsPage() {
  return <OpsPageContent />;
}
