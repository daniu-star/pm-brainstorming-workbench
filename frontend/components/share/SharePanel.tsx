"use client";

/**
 * 会话共享面板（只挂在会话页头部，只有所有者能看到管理按钮）。
 *
 * 交互：
 * * 打开时拉 `GET /api/v2/sessions/{id}/shares` 与团队成员组列表；
 * * 填邮箱 + 选角色 → `POST`，列表就地更新；
 * * 每行「移除」→ `DELETE`，成功后从列表删掉；
 * * 选一个成员组 → 「应用到这个会话」→ `POST /shares/from-group`，按组内角色一次性写入，
 *   幂等（已在共享列表里的人被跳过），成功后重新拉一遍共享列表。
 * 角色语义见 `frontend/lib/shares.ts` 的 SHARE_ROLE_HINTS；组语义见 `frontend/lib/teamGroups.ts`。
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { errorMessage, isApiError } from "@/lib/api";
import {
  SHARE_ROLE_HINTS,
  SHARE_ROLE_LABELS,
  addShare,
  listShares,
  normalizeShareEmail,
  removeShare,
  withoutSelf,
  type SessionShare,
  type SessionShareRole,
} from "@/lib/shares";
import {
  applyGroupHint,
  applyGroupToSession,
  groupErrorHint,
  groupSummary,
  listTeamGroups,
  type TeamGroup,
} from "@/lib/teamGroups";

const INPUT_CLASS =
  "w-full min-h-[40px] rounded-lg border border-[color:var(--v-line-strong)] bg-[var(--v-bg)] px-3 text-sm text-[color:var(--v-t1)] placeholder:text-[color:var(--v-dim)] focus:border-[rgba(78,143,168,0.60)] focus:outline-none";

export function SharePanel({
  sessionId,
  myEmail,
  onClose,
}: {
  sessionId: string;
  myEmail: string | null;
  onClose: () => void;
}) {
  const [shares, setShares] = useState<SessionShare[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<SessionShareRole>("viewer");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [groups, setGroups] = useState<TeamGroup[] | null>(null);
  const [groupError, setGroupError] = useState<string | null>(null);
  const [selectedGroup, setSelectedGroup] = useState("");
  const [groupNotice, setGroupNotice] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoadError(null);
    try {
      const page = await listShares(sessionId);
      setShares(withoutSelf(page.items ?? [], myEmail));
    } catch (err) {
      setShares([]);
      setLoadError(errorMessage(err));
    }
  }, [sessionId, myEmail]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    let aborted = false;
    listTeamGroups()
      .then((page) => {
        if (aborted) return;
        const items = page.items ?? [];
        setGroups(items);
        setSelectedGroup((prev) => prev || items[0]?.id || "");
      })
      .catch((err) => {
        if (aborted) return;
        setGroups([]);
        setGroupError(errorMessage(err));
      });
    return () => {
      aborted = true;
    };
  }, []);

  const applyGroup = async () => {
    if (!selectedGroup) {
      setGroupNotice("先选择一个成员组");
      return;
    }
    setBusy(true);
    setGroupNotice(null);
    try {
      const receipt = await applyGroupToSession(sessionId, selectedGroup);
      setGroupNotice(applyGroupHint(receipt));
      await reload();
    } catch (err) {
      setGroupNotice(groupErrorHint(err));
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    const normalized = normalizeShareEmail(email);
    if (!normalized) {
      setFormError("请输入对方的登录邮箱");
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      const created = await addShare(sessionId, { email: normalized, role });
      setShares((prev) => {
        const rest = (prev ?? []).filter((item) => item.email !== created.email);
        return [...rest, created];
      });
      setEmail("");
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const drop = async (target: string) => {
    setBusy(true);
    setFormError(null);
    try {
      await removeShare(sessionId, target);
      setShares((prev) => (prev ?? []).filter((item) => item.email !== target));
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label="会话共享"
      className="shrink-0 border-b border-[color:var(--v-line-soft)] bg-[var(--v-card)] px-4 py-3"
    >
      <div className="flex items-center gap-2">
        <h2 className="text-xs font-semibold text-[color:var(--v-t2)]">共享这个会话</h2>
        <span className="text-[14px] text-[color:var(--v-t3)]">只有所有者能管理成员</span>
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭共享面板"
          className="ml-auto min-h-[32px] rounded-lg px-2 text-xs text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
        >
          关闭
        </button>
      </div>

      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
        <input
          aria-label="共享对象邮箱"
          className={INPUT_CLASS}
          placeholder="同事的登录邮箱"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          disabled={busy}
        />
        <select
          aria-label="共享角色"
          className={`${INPUT_CLASS} sm:w-[120px]`}
          value={role}
          onChange={(event) => setRole(event.target.value as SessionShareRole)}
          disabled={busy}
        >
          <option value="viewer">只读</option>
          <option value="editor">可操作</option>
        </select>
        <button
          type="button"
          onClick={() => void submit()}
          disabled={busy}
          className="min-h-[40px] shrink-0 rounded-lg border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.20)] px-3 text-xs font-medium text-[color:var(--v-teal-lit)] hover:bg-[rgba(48,107,127,0.30)] disabled:opacity-70"
        >
          {busy ? "处理中…" : "添加"}
        </button>
      </div>

      <p className="mt-2 text-[14px] text-[color:var(--v-t3)]">{SHARE_ROLE_HINTS[role]}</p>
      {formError ? (
        <p role="alert" className="mt-2 text-[14px] text-[color:var(--v-danger)]">
          {formError}
        </p>
      ) : null}

      <div className="mt-3">
        {shares === null ? (
          <p className="text-[14px] text-[color:var(--v-t3)]">正在读取共享成员…</p>
        ) : loadError ? (
          <p role="alert" className="text-[14px] text-[color:var(--v-danger)]">
            读取共享成员失败：{loadError}
          </p>
        ) : shares.length === 0 ? (
          <p className="text-[14px] text-[color:var(--v-t3)]">还没有共享给任何人。</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {shares.map((item) => (
              <li
                key={item.email}
                className="flex items-center gap-2 rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)] px-3 py-1.5"
              >
                <span className="truncate text-xs text-[color:var(--v-t2)]">{item.email}</span>
                <span className="shrink-0 rounded-full border border-[color:var(--v-line-strong)] px-2 text-[14px] text-[color:var(--v-t3)]">
                  {SHARE_ROLE_LABELS[item.role] ?? item.role}
                </span>
                <button
                  type="button"
                  onClick={() => void drop(item.email)}
                  disabled={busy}
                  aria-label={`移除共享：${item.email}`}
                  className="ml-auto min-h-[32px] shrink-0 rounded-lg px-2 text-[14px] text-[color:var(--v-t3)] hover:text-[#e0a49c] disabled:opacity-70"
                >
                  移除
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mt-3 border-t border-[color:var(--v-line)] pt-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-[14px] font-semibold text-[color:var(--v-t2)]">从成员组一次性添加</h3>
          {groups && groups.length > 0 ? (
            <>
              <select
                aria-label="选择成员组"
                className={`${INPUT_CLASS} sm:w-[220px]`}
                value={selectedGroup}
                onChange={(event) => setSelectedGroup(event.target.value)}
                disabled={busy}
              >
                {groups.map((group) => (
                  <option key={group.id} value={group.id}>
                    {group.name}（{groupSummary(group)}）
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => void applyGroup()}
                disabled={busy || !selectedGroup}
                className="min-h-[36px] shrink-0 rounded-lg border border-[rgba(110,125,139,0.70)] bg-[rgba(255,255,255,0.04)] px-3 text-[14px] text-[color:var(--v-t2)] hover:bg-[rgba(255,255,255,0.07)] disabled:opacity-70"
              >
                应用到这个会话
              </button>
            </>
          ) : groups === null ? (
            <span className="text-[14px] text-[color:var(--v-t3)]">正在读取成员组…</span>
          ) : (
            <span className="text-[14px] text-[color:var(--v-t3)]">
              还没有成员组，先
              <Link href="/settings/team" className="ml-1 text-[color:var(--v-teal-lit)] underline">
                在团队工作区建一个
              </Link>
              。
            </span>
          )}
        </div>
        {groupError ? (
          <p role="alert" className="mt-1 text-[14px] text-[color:var(--v-danger)]">
            读取成员组失败：{groupError}
          </p>
        ) : null}
        {groupNotice ? (
          <p role="status" className="mt-1 text-[14px] text-[color:var(--v-amber)]">
            {groupNotice}
          </p>
        ) : null}
        <p className="mt-1 text-[14px] text-[color:var(--v-t3)]">
          组内成员按各自的只读 / 可操作角色写入，已在列表里的人会被跳过。
        </p>
      </div>
    </section>
  );
}
