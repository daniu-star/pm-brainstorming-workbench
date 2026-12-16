"use client";

/**
 * 统一权限页：一眼看清「我共享出去了什么」「别人共享给我什么」「成员组里都有谁」。
 *
 * 数据来自 `GET /api/v2/access`（第 39 批）：一次拿全，权限页本身不写任何权限，
 * 只有「退出共享」这一个动作——它删除的是我自己的 session_shares 行，不会
 * 影响其他成员，也不会影响会话所有者。
 */
import Link from "next/link";
import { SettingsTabs } from "@/components/layout/SettingsTabs";

import { useCallback, useEffect, useState } from "react";
import { ArrowRightIcon, LayersIcon, ShieldIcon } from "@/components/icons";
import { errorMessage } from "@/lib/api";
import { SHARE_ROLE_LABELS } from "@/lib/shares";
import {
  accessErrorHint,
  accessTotalsText,
  formatUpdated,
  getAccessOverview,
  leaveSharedSession,
  phaseLabel,
  phaseTone,
  sessionRoleBadge,
  sharesSummary,
  type AccessOverview,
  type IncomingSession,
  type OwnedSession,
} from "@/lib/access";

const CARD_CLASS = "border-t border-[rgba(255,255,255,0.12)] py-4";

export default function AccessSettingsPage() {
  const [overview, setOverview] = useState<AccessOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // 三态：加载中 / 失败 / 有数据。旧实现在失败时 overview 仍为 null，
  // 三个分区会一直显示「正在读取权限信息…」，用户误以为页面还在加载（P1-5）。
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    setLoadError(null);
    setLoading(true);
    try {
      setOverview(await getAccessOverview());
    } catch (err) {
      setOverview(null);
      setLoadError(accessErrorHint(err));
    } finally {
      setLoading(false);
    }
  }, []);
  const placeholder = loading
    ? "正在读取权限信息…"
    : loadError
      ? "权限信息读取失败，点上方「刷新」重试。": "（暂无数据）";

  useEffect(() => {
    void reload();
  }, [reload]);

  const leave = async (item: IncomingSession) => {
    setBusyId(item.session_id);
    setNotice(null);
    try {
      await leaveSharedSession(item.session_id);
      setNotice(`已退出「${item.title}」的共享，访问权限已收回。`);
      await reload();
    } catch (err) {
      setNotice(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <main
      id="main-content"
      className="relative isolate mx-auto flex min-h-dvh w-full max-w-[920px] flex-col gap-6 px-6 py-8 lg:px-0"
    >
      <div aria-hidden className="pointer-events-none plate-layer"><div className="plate plate--fixed" data-plate="settings" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} /><div className="bokeh" style={{ opacity: 0.3 }}><i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "8%" }} /></div></div><div aria-hidden className="pointer-events-none plate-scrim" />

      <SettingsTabs current="access" />

      <header className="flex flex-col gap-2">
        <p className="text-[13px] tracking-[0.06em] text-[color:var(--v-t4)]">设定 · 03 · 会话可见范围</p>
        <Link
          href="/"
          className="inline-flex min-h-11 w-fit items-center gap-1 text-[13px] text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回首页
        </Link>
        <div className="flex items-center gap-2">
          <ShieldIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="serif text-[34px] leading-[1.24] text-[color:var(--v-t1)]">权限总览</h1>
        </div>
        <p className="text-sm leading-6 text-[color:var(--v-t3)]">
          谁在用你创建的会话、你被加进了哪些会话、成员组里都有谁，都在这一页。
          共享是会话级授权：所有者可以改成员与角色，可操作成员能提交命令，只读成员只能看。
        </p>
        <p role="status" className="text-[13px] text-[color:var(--v-t3)]">
          {accessTotalsText(overview?.totals)}
        </p>
        <div className="flex flex-wrap items-center gap-3 text-[13px]">
          <button
            type="button"
            onClick={() => void reload()}
            disabled={loading}
            className="inline-flex min-h-11 items-center rounded-[2px] px-3.5 text-[13px] text-[color:var(--v-t2)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.16)] transition-colors hover:bg-[rgba(255,255,255,0.05)] hover:text-[color:var(--v-t1)] disabled:opacity-70"
          >
            {loading ? "刷新中…" : "刷新"}
          </button>
          <Link
            href="/settings/team"
            className="inline-flex min-h-11 items-center gap-1.5 rounded-[2px] px-3.5 text-[13px] text-[color:var(--v-t2)] shadow-[inset_0_0_0_1px_rgba(255,255,255,0.16)] transition-colors hover:bg-[rgba(255,255,255,0.05)] hover:text-[color:var(--v-t1)]"
          >
            <LayersIcon size={13} />
            管理成员组
          </Link>
        </div>
      </header>

      {notice ? (
        <p role="status" className="rounded-[4px] border border-[rgba(224,135,37,0.34)] bg-[rgba(224,135,37,0.1)] px-3 py-2 text-xs text-[color:var(--v-amber-lit)]">
          {notice}
        </p>
      ) : null}

      {loadError ? (
        <p role="alert" className="rounded-[4px] border border-[rgba(196,87,74,0.34)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[#e0a49c]">
          {loadError}
        </p>
      ) : null}

      <section aria-label="我创建的会话" className="mt-12 flex flex-col border-t border-[rgba(255,255,255,0.08)] pt-7">
        <h2 className="flex items-baseline gap-3">
          <span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">01</span>
          <span className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">我创建的会话</span>
          <span className="text-[13px] text-[color:var(--v-t4)]">{overview ? `${overview.owned.length} 个` : ""}</span>
        </h2>

        {overview === null ? (
          <p className="text-[13px] text-[color:var(--v-t3)]">{placeholder}</p>
        ) : overview.owned.length === 0 ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-[color:var(--v-t3)]">
            <p>还没有创建任何会话。</p>
            <Link href="/#start" className="inline-flex min-h-11 items-center gap-1 text-[color:var(--v-t2)] underline-offset-4 hover:underline">
              去工作台创建
              <ArrowRightIcon size={14} />
            </Link>
          </div>
        ) : (
          overview.owned.map((item) => <OwnedCard key={item.session_id} item={item} />)
        )}
      </section>

      <section aria-label="共享给我的会话" className="mt-12 flex flex-col border-t border-[rgba(255,255,255,0.08)] pt-7">
        <h2 className="flex items-baseline gap-3">
          <span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">02</span>
          <span className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">共享给我的会话</span>
          <span className="text-[13px] text-[color:var(--v-t4)]">{overview ? `${overview.incoming.length} 个` : ""}</span>
        </h2>

        {overview === null ? (
          <p className="text-[13px] text-[color:var(--v-t3)]">{placeholder}</p>
        ) : overview.incoming.length === 0 ? (
          <div className="flex flex-col gap-1 text-[13px] text-[color:var(--v-t3)]">
            <p>暂时没有别人共享给你的会话。</p>
            <p>需要协作时，在自己的会话页点「共享」，把成员或成员组加进来。</p>
          </div>
        ) : (
          overview.incoming.map((item) => {
            const badge = sessionRoleBadge(item.role);
            return (
              <article key={item.session_id} className={`${CARD_CLASS} group relative`}>
                <Link href={`/session/${item.session_id}`} aria-label={`打开会话：${item.title}`} className="absolute inset-0 z-10 rounded-[2px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--v-amber-2)]" />
                <div className="grid items-baseline gap-x-6 gap-y-1 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
                  <h3 className="min-w-0 truncate text-[17px] text-[color:var(--v-t1)]">
                    {item.title}
                  </h3>
                  {badge ? <span className="shrink-0 text-[13px] text-[color:var(--v-t4)]">{badge}</span> : null}
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-3">
                  <span className="text-[15px] text-[color:var(--v-t3)]">
                    {item.owner_email} · <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-1.5 w-1.5 rounded-full align-middle" style={{ background: phaseTone(item.phase) }} />{phaseLabel(item.phase)}</span> · {formatUpdated(item.updated_at)}
                  </span>
                  <button type="button" onClick={() => void leave(item)} disabled={busyId === item.session_id} aria-label={`退出共享：${item.title}`} className="relative z-20 min-h-11 px-1 text-[13px] text-[color:var(--v-t4)] hover:text-[#e0a49c] disabled:opacity-70">
                    {busyId === item.session_id ? "处理中…" : "退出共享"}
                  </button>
                </div>
              </article>
            );
          })
        )}
      </section>

      <section aria-label="我的成员组" className="mt-12 flex flex-col border-t border-[rgba(255,255,255,0.08)] pt-7">
        <h2 className="flex items-baseline gap-3">
          <span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">03</span>
          <span className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">我的成员组</span>
          <span className="text-[13px] text-[color:var(--v-t4)]">{overview ? `${overview.groups.length} 个` : ""}</span>
        </h2>

        {overview === null ? (
          <p className="text-[13px] text-[color:var(--v-t3)]">{placeholder}</p>
        ) : overview.groups.length === 0 ? (
          <p className="text-[13px] text-[color:var(--v-t3)]">
            还没有成员组，去
            <Link href="/settings/team" className="mx-1 inline-flex min-h-11 items-center text-[color:var(--v-teal-lit)] underline-offset-2 hover:underline">
              团队工作区
            </Link>
            建一个，就能在会话里一次性共享给多人。
          </p>
        ) : (
          overview.groups.map((group) => (
            <article key={group.id} className={CARD_CLASS}>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-medium text-[color:var(--v-t1)]">{group.name}</h3>
                <span className="text-[13px] text-[color:var(--v-t4)]">{group.members.length} 人</span>
              </div>
              <p className="mt-1 text-[15px] text-[color:var(--v-t3)]">
                {group.members.length === 0
                  ? "还没有成员"
                  : group.members
                      .map((member) => `${member.email}（${SHARE_ROLE_LABELS[member.role]}）`)
                      .join("、")}
              </p>
            </article>
          ))
        )}
      </section>

      <footer className="text-[15px] leading-5 text-[color:var(--v-t3)]">
        安全提醒：「可操作」成员能替你提交命令，额度与模型 Key 仍记在会话所有者名下；
        不再需要的共享及时移除，退出共享只影响你自己。
      </footer>
    </main>
  );
}

function OwnedCard({ item }: { item: OwnedSession }) {
  return (
    <article className={`${CARD_CLASS} relative`}>
      <Link
        href={`/session/${item.session_id}`}
        aria-label={`打开会话：${item.title}`}
        className="absolute inset-0 z-10 rounded-[2px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--v-amber-2)]"
      />
      <div className="flex flex-wrap items-baseline gap-3">
        <h3 className="min-w-0 flex-1 truncate text-[17px] text-[color:var(--v-t1)]">{item.title}</h3>
        <span className="inline-flex shrink-0 items-center gap-1.5 text-[13px] text-[color:var(--v-t3)]"><span aria-hidden className="h-1.5 w-1.5 rounded-full" style={{ background: phaseTone(item.phase) }} />{phaseLabel(item.phase)}</span>
      </div>
      <p className="mt-1.5 text-[15px] text-[color:var(--v-t3)]">
        {sharesSummary(item.shares)} · {formatUpdated(item.updated_at)}
      </p>
      {item.shares.length > 0 ? (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {item.shares.map((share) => (
            <li key={share.email} className="text-[13px] text-[color:var(--v-t3)]">
              {share.email}
              <span className="ml-1 text-[color:var(--v-t4)]">{SHARE_ROLE_LABELS[share.role]}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </article>
  );
}
