"use client";

/**
 * 团队工作区：管理「成员组」名单（建组 / 加人 / 改角色 / 移除 / 删组）。
 *
 * 这里刻意不授予任何权限：组只是常用协作名单，真正授权发生在会话页的
 * 「共享」面板（把组一次性应用到会话，逐条写成 session_shares）。
 * 删除组不会回收已授予的访问，撤销访问必须在会话的共享列表里移除那个人。
 */
import Link from "next/link";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { useCallback, useEffect, useState } from "react";
import { ArrowRightIcon, LayersIcon } from "@/components/icons";import { SettingsTabs } from "@/components/layout/SettingsTabs";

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
  "w-full min-h-[40px] rounded-lg border border-[color:var(--v-line-strong)] bg-[var(--v-bg)] px-3 text-sm text-[color:var(--v-t1)] placeholder:text-[color:var(--v-dim)] focus:border-[rgba(78,143,168,0.60)] focus:outline-none";

export default function TeamSettingsPage() {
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
      className="mx-auto flex min-h-dvh w-full max-w-[1080px] flex-col gap-5 px-6 py-10"
    >
      <PageAtmosphere photo="bg-dusk-void.jpg" light="left" tone="teal" veil={0.66} />
      <div className="relative -mx-6 -mt-10 mb-1 h-[190px] overflow-hidden">
        <img src="/img/band-workbench.jpg" alt="" className="size-full object-cover opacity-[0.92] saturate-[0.86]" />
        <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(13,19,26,0.04)_0%,rgba(13,19,26,0.70)_58%,rgba(13,19,26,0.96)_100%)]" />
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
        <div className="flex items-center gap-2">
          <LayersIcon size={22} className="text-[color:var(--v-teal-lit)]" />
          <h1 className="text-xl font-semibold text-[color:var(--v-t1)]">团队工作区</h1>
        </div>
        <p className="text-sm leading-6 text-[color:var(--v-t3)]">
          把常一起评审的同事存成成员组，之后在会话的「共享」面板里一次加进去。
          成员组只保存名单，不授予任何权限：授权发生在会话级共享，删除成员组不会回收已经给出的访问权限。
        </p>
      </header>

      <SettingsTabs current="team" />

      <section
        aria-label="创建成员组"
        className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-5"
      >
        <h2 className="text-xs font-semibold text-[color:var(--v-t2)]">新建成员组</h2>
        <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
          <input
            aria-label="成员组名称"
            className={INPUT_CLASS}
            placeholder="例如：核心评审团"
            maxLength={MAX_GROUP_NAME}
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={busy}
          />
          <button
            type="button"
            onClick={() => void create()}
            disabled={busy}
            className="min-h-[40px] shrink-0 rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.20)] px-3 text-xs font-medium text-[color:var(--v-teal-lit)] hover:bg-[rgba(48,107,127,0.30)] disabled:opacity-70"
          >
            {busy ? "处理中…" : "创建成员组"}
          </button>
        </div>
        <p className="mt-2 text-[14px] text-[color:var(--v-t3)]">
          名称在你自己名下唯一，最多 {MAX_MEMBERS_PER_GROUP} 人一组。
        </p>
        {formError ? (
          <p role="alert" className="mt-2 text-[14px] text-[color:var(--v-danger)]">
            {formError}
          </p>
        ) : null}
      </section>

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
                className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-4"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-[color:var(--v-t1)]">{group.name}</h3>
                  <span className="rounded-full border border-[color:var(--v-line-strong)] px-2 text-[14px] text-[color:var(--v-t3)]">
                    {groupSummary(group)}
                  </span>
                  <button
                    type="button"
                    onClick={() => void dropGroup(group)}
                    disabled={busy}
                    aria-label={`删除成员组：${group.name}`}
                    className="ml-auto min-h-[32px] rounded-lg px-2 text-[14px] text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:opacity-70"
                  >
                    删除
                  </button>
                </div>

                {group.members.length === 0 ? (
                  <p className="mt-2 text-[14px] text-[color:var(--v-t3)]">还没有成员。</p>
                ) : (
                  <ul className="mt-2 flex flex-col gap-1">
                    {group.members.map((member) => (
                      <li
                        key={member.email}
                        className="flex items-center gap-2 rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-3 py-1.5"
                      >
                        <span className="truncate text-xs text-[color:var(--v-t2)]">{member.email}</span>
                        <span className="shrink-0 rounded-full border border-[color:var(--v-line-strong)] px-2 text-[14px] text-[color:var(--v-t3)]">
                          {SHARE_ROLE_LABELS[member.role] ?? member.role}
                        </span>
                        <button
                          type="button"
                          onClick={() => void dropMember(group, member.email)}
                          disabled={busy}
                          aria-label={`从成员组移除：${member.email}`}
                          className="ml-auto min-h-[32px] shrink-0 rounded-lg px-2 text-[14px] text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:opacity-70"
                        >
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
                  <button
                    type="button"
                    onClick={() => void addMember(group)}
                    disabled={busy}
                    className="min-h-[40px] shrink-0 rounded-lg border border-[rgba(110,125,139,0.70)] bg-[rgba(255,255,255,0.04)] px-3 text-xs text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.07)] disabled:opacity-70"
                  >
                    加入组
                  </button>
                </div>
                {notice[group.id] ? (
                  <p role="alert" className="mt-2 text-[14px] text-[color:var(--v-amber)]">
                    {notice[group.id]}
                  </p>
                ) : null}
              </article>
            );
          })
        )}
      </section>

      <section className="rounded-[12px] border border-[rgba(183,205,229,0.80)] bg-[rgba(12,17,22,0.60)] p-4 text-xs leading-6 text-[color:var(--v-t3)]">
        <p className="font-medium text-[color:var(--v-t3)]">下一步</p>
        <p className="mt-1">
          进入某个会话页，点右上「共享」→ 选成员组 → 「应用到这个会话」，组内成员会按各自的
          只读 / 可操作角色加入共享列表；已在列表里的人会被跳过，重复应用是安全的。
        </p>
      </section>
    </main>
  );
}
