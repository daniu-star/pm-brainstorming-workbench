"use client";

/**
 * 团队工作区：管理「成员组」名单（建组 / 加人 / 改角色 / 移除 / 删组）。
 *
 * 这里刻意不授予任何权限：组只是常用协作名单，真正授权发生在会话页的
 * 「共享」面板（把组一次性应用到会话，逐条写成 session_shares）。
 * 删除组不会回收已授予的访问，撤销访问必须在会话的共享列表里移除那个人。
 */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRightIcon, LayersIcon } from "@/components/icons";
import { SettingsTabs } from "@/components/layout/SettingsTabs";
import { useSpotlight } from "@/lib/interaction";

import { errorMessage } from "@/lib/api";
import { SHARE_ROLE_LABELS } from "@/lib/shares";
import {
  MAX_GROUP_NAME,
  MAX_MEMBERS_PER_GROUP,
  addTeamGroupMember,
  createTeamGroup,
  deleteTeamGroup,
  groupErrorHint,
  groupSummary,
  listTeamGroups,
  normalizeGroupName,
  removeTeamGroupMember,
  type TeamGroup,
  type TeamGroupRole,
} from "@/lib/teamGroups";

const INPUT_CLASS =
  "v-field-line w-full max-w-[340px] text-[15px]";

export default function TeamSettingsPage() {
  const createRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.14, createRef);
  const [groups, setGroups] = useState<TeamGroup[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  // 每个组各自的「新增成员」输入，避免整页共用一个状态导致串行操作时分不清
  const [memberEmail, setMemberEmail] = useState<Record<string, string>>({});
  const [memberRole, setMemberRole] = useState<Record<string, TeamGroupRole>>({});
  const [notice, setNotice] = useState<Record<string, string>>({});

  const reload = useCallback(async () => {
    setLoadError(null);
    try {
      const page = await listTeamGroups();
      setGroups(page.items ?? []);
    } catch (err) {
      setGroups([]);
      setLoadError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const create = async () => {
    const normalized = normalizeGroupName(name);
    if (!normalized) {
      setFormError(`成员组名称不能为空，且不超过 ${MAX_GROUP_NAME} 个字符`);
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      const created = await createTeamGroup(normalized);
      setGroups((prev) => [...(prev ?? []).filter((g) => g.id !== created.id), created]);
      setName("");
    } catch (err) {
      setFormError(groupErrorHint(err));
    } finally {
      setBusy(false);
    }
  };

  const addMember = async (group: TeamGroup) => {
    const email = (memberEmail[group.id] ?? "").trim();
    if (!email) {
      setNotice((prev) => ({ ...prev, [group.id]: "请输入对方的登录邮箱" }));
      return;
    }
    setBusy(true);
    setNotice((prev) => ({ ...prev, [group.id]: "" }));
    try {
      const member = await addTeamGroupMember(group.id, {
        email,
        role: memberRole[group.id] ?? "viewer",
      });
      setGroups((prev) =>
        (prev ?? []).map((item) =>
          item.id !== group.id
            ? item
            : {
                ...item,
                members: [...item.members.filter((m) => m.email !== member.email), member],
              }
        )
      );
      setMemberEmail((prev) => ({ ...prev, [group.id]: "" }));
    } catch (err) {
      setNotice((prev) => ({ ...prev, [group.id]: groupErrorHint(err) }));
    } finally {
      setBusy(false);
    }
  };

  const dropMember = async (group: TeamGroup, email: string) => {
    setBusy(true);
    try {
      await removeTeamGroupMember(group.id, email);
      setGroups((prev) =>
        (prev ?? []).map((item) =>
          item.id !== group.id
            ? item
            : { ...item, members: item.members.filter((m) => m.email !== email) }
        )
      );
    } catch (err) {
      setNotice((prev) => ({ ...prev, [group.id]: groupErrorHint(err) }));
    } finally {
      setBusy(false);
    }
  };

  const dropGroup = async (group: TeamGroup) => {
    setBusy(true);
    try {
      await deleteTeamGroup(group.id);
      setGroups((prev) => (prev ?? []).filter((item) => item.id !== group.id));
    } catch (err) {
      setNotice((prev) => ({ ...prev, [group.id]: groupErrorHint(err) }));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main
      id="main-content"
      className="relative isolate mx-auto flex min-h-dvh w-full max-w-[1248px] flex-col gap-6 px-6 py-8 lg:px-0"
    >
      <div aria-hidden className="pointer-events-none plate-layer"><div className="plate plate--fixed" data-plate="settings" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} /><div className="bokeh" style={{ opacity: 0.3 }}><i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "8%" }} /></div></div><div aria-hidden className="pointer-events-none plate-scrim" />

      <SettingsTabs current="team" />

      <header className="flex flex-col gap-2">
        <p className="text-[13px] tracking-[0.06em] text-[color:var(--v-t4)]">设定 · 02 · 成员组决定谁能看到哪一次讨论</p>
        <Link
          href="/"
          className="inline-flex min-h-11 w-fit items-center gap-1 text-[13px] text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t2)]"
        >
          <ArrowRightIcon size={14} className="rotate-180" />
          返回工作台
        </Link>
        <div className="flex items-center gap-2">
          <LayersIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="serif text-[34px] leading-[1.24] text-[color:var(--v-t1)]">团队工作区</h1>
        </div>
        <p className="max-w-[560px] text-[15px] leading-[1.75] text-[color:var(--v-t3)]">
          把常一起评审的同事存成成员组，之后在会话的「共享」面板里一次加进去。
          成员组只保存名单，不授予任何权限：授权发生在会话级共享，删除成员组不会回收已经给出的访问权限。
        </p>
      </header>

      <div className="grid gap-8 border-t border-[rgba(255,255,255,0.14)] pt-8 lg:grid-cols-[minmax(0,600px)_minmax(0,1fr)] lg:items-start">
      <section ref={createRef} aria-label="创建成员组" className="spot-card p-1">
        <h2 className="text-[17px] text-[color:var(--v-t1)]">新建成员组</h2>
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
          <input
            aria-label="成员组名称"
            className={INPUT_CLASS}
            placeholder="例如：核心评审团"
            maxLength={MAX_GROUP_NAME}
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={busy}
          />
          <button type="button" onClick={() => void create()} disabled={busy} className="v-btn v-btn-paper min-h-11 shrink-0 rounded-[2px] px-6">
            {busy ? "处理中…" : "创建成员组"}
          </button>
        </div>
        <p className="mt-3 text-[13px] leading-[1.7] text-[color:var(--v-t3)]">
          名称在你自己名下唯一，最多 {MAX_MEMBERS_PER_GROUP} 人一组。
        </p>
        {formError ? (
          <p role="alert" className="mt-2 text-[13px] text-[color:var(--v-danger)]">
            {formError}
          </p>
        ) : null}
      </section>

      <section className="flex flex-col gap-2 text-[13px] leading-[1.75] text-[color:var(--v-t3)] lg:border-l lg:border-[rgba(255,255,255,0.10)] lg:pl-8">
        <h2 className="text-[15px] text-[color:var(--v-t2)]">下一步</h2>
        <p>
          进入某个会话页，点右上「共享」，选成员组后应用到这个会话。组内成员按各自的只读 /
          可操作角色加入共享列表，已在列表里的人会被跳过。
        </p>
      </section>
      </div>

      <section aria-label="成员组列表" className="flex flex-col gap-3">
        {groups === null ? (
          <p className="text-xs text-[color:var(--v-t3)]">正在读取成员组…</p>
        ) : loadError ? (
          <p role="alert" className="text-xs text-[color:var(--v-danger)]">
            读取成员组失败：{loadError}
          </p>
        ) : groups.length === 0 ? (
          <p className="text-xs text-[color:var(--v-t3)]">还没有成员组，先在上方创建一个。</p>
        ) : (
          groups.map((group) => {
            const role = memberRole[group.id] ?? "viewer";
            return (
              <article
                key={group.id}
                className="border-t border-[rgba(255,255,255,0.12)] pt-4 pb-2"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-[color:var(--v-t1)]">{group.name}</h3>
                  <span className="rounded-full border border-[color:var(--v-line-strong)] px-2 text-[15px] text-[color:var(--v-t3)]">
                    {groupSummary(group)}
                  </span>
                  <button type="button" onClick={() => void dropGroup(group)} disabled={busy} aria-label={`删除成员组：${group.name}`} className="ml-auto min-h-[44px] rounded-lg px-2 text-[15px] text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:opacity-70">
                    删除
                  </button>
                </div>

                {group.members.length === 0 ? (
                  <p className="mt-2 text-[15px] text-[color:var(--v-t3)]">还没有成员。</p>
                ) : (
                  <ul className="mt-3 flex flex-col gap-0.5">
                    {group.members.map((member) => (
                      <li
                        key={member.email}
                        className="flex items-center gap-3 py-1.5"
                      >
                        <span className="truncate text-xs text-[color:var(--v-t2)]">{member.email}</span>
                        <span className="shrink-0 rounded-full border border-[color:var(--v-line-strong)] px-2 text-[15px] text-[color:var(--v-t3)]">
                          {SHARE_ROLE_LABELS[member.role] ?? member.role}
                        </span>
                        <button type="button" onClick={() => void dropMember(group, member.email)} disabled={busy} aria-label={`从成员组移除：${member.email}`} className="ml-auto min-h-[44px] shrink-0 rounded-lg px-2 text-[15px] text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:opacity-70">
                          移除
                        </button>
                      </li>
                    ))}
                  </ul>
                )}

                <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                  <input
                    aria-label={`添加成员邮箱：${group.name}`}
                    className={INPUT_CLASS}
                    placeholder="同事的登录邮箱"
                    value={memberEmail[group.id] ?? ""}
                    onChange={(event) =>
                      setMemberEmail((prev) => ({ ...prev, [group.id]: event.target.value }))
                    }
                    disabled={busy}
                  />
                  <select
                    aria-label={`成员角色：${group.name}`}
                    className={`${INPUT_CLASS} sm:w-[120px]`}
                    value={role}
                    onChange={(event) =>
                      setMemberRole((prev) => ({
                        ...prev,
                        [group.id]: event.target.value as TeamGroupRole,
                      }))
                    }
                    disabled={busy}
                  >
                    <option value="viewer">只读</option>
                    <option value="editor">可操作</option>
                  </select>
                  <button type="button" onClick={() => void addMember(group)} disabled={busy} className="min-h-[44px] shrink-0 rounded-lg border border-[rgba(110,125,139,0.70)] bg-[rgba(255,255,255,0.04)] px-3 text-xs text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.07)] disabled:opacity-70">
                    加入组
                  </button>
                </div>
                {notice[group.id] ? (
                  <p role="alert" className="mt-2 text-[15px] text-[color:var(--v-amber)]">
                    {notice[group.id]}
                  </p>
                ) : null}
              </article>
            );
          })
        )}
      </section>

    </main>
  );
}
