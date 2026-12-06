"use client";

/**
 * 账号：站长在这里给同事开通登录账号（邮箱 + 初始密码）。
 *
 * 为什么不发邀请链接：线上邮件通道被封（email_delivery=logs），链接只能靠站长手动
 * 转发；直接设初始密码、成员登录后自己改，更少一步也更好解释。
 *
 * 只有站长看得到管理动作。停用/删除只影响登录，不回收已授予的会话共享——
 * 撤销访问仍要在对应会话的共享列表里做。
 */
import { useCallback, useEffect, useState } from "react";

import { SettingsTabs } from "@/components/layout/SettingsTabs";
import { PageAtmosphere } from "@/components/layout/PageAtmosphere";
import { errorMessage, isApiError } from "@/lib/api";
import {
  accountInitial,
  accountPasswordError,
  accountStatusLabel,
  createLoginAccount,
  deleteLoginAccount,
  listLoginAccounts,
  normalizeAccountEmail,
  updateLoginAccount,
  type LoginAccount,
} from "@/lib/accounts";

const CARD_CLASS = "rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card)] p-4";
const INPUT_CLASS =
  "w-full min-h-[40px] rounded-lg border border-[color:var(--v-line-strong)] bg-[var(--v-bg)] px-3 text-sm text-[color:var(--v-t1)] placeholder:text-[color:var(--v-dim)] focus:border-[rgba(78,143,168,0.60)] focus:outline-none";
const BUTTON_CLASS =
  "inline-flex min-h-[36px] items-center justify-center rounded-[8px] border border-[color:var(--v-line-strong)] px-3 text-[14px] text-[color:var(--v-t2)] transition-colors hover:bg-[var(--v-elev-1)] hover:text-[color:var(--v-t1)] disabled:opacity-45";
const PRIMARY_CLASS =
  "inline-flex min-h-[40px] items-center justify-center rounded-[8px] bg-[color:var(--v-teal)] px-4 text-[14px] font-medium text-[#07121a] transition-opacity hover:opacity-90 disabled:opacity-45";

export default function AccountsSettingsPage() {
  const [accounts, setAccounts] = useState<LoginAccount[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const [resetting, setResetting] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState("");

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoadError(null);
    try {
      const items = await listLoginAccounts(signal);
      setAccounts(items);
      setForbidden(false);
    } catch (error) {
      if (signal?.aborted) return;
      if (isApiError(error) && error.code === "FORBIDDEN") {
        setForbidden(true);
        setAccounts([]);
        return;
      }
      setLoadError(errorMessage(error));
      setAccounts([]);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const submitCreate = async () => {
    setFormError(null);
    setNotice(null);
    const normalized = normalizeAccountEmail(email);
    if (!normalized) {
      setFormError("邮箱格式不正确");
      return;
    }
    const passwordIssue = accountPasswordError(password);
    if (passwordIssue) {
      setFormError(passwordIssue);
      return;
    }
    setBusy(true);
    try {
      const created = await createLoginAccount({
        email: normalized,
        password,
        display_name: displayName.trim() || undefined,
      });
      setAccounts((prev) => [...(prev ?? []), created]);
      setEmail("");
      setDisplayName("");
      setPassword("");
      setNotice(`已开通 ${created.email}。把初始密码交给对方；要换密码在这个列表里改。`);
    } catch (error) {
      setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const toggleDisabled = async (account: LoginAccount) => {
    setBusy(true);
    setNotice(null);
    try {
      const next = await updateLoginAccount(account.email, { disabled: !account.disabled });
      setAccounts((prev) => (prev ?? []).map((item) => (item.email === next.email ? next : item)));
      setNotice(`${next.email} 已${next.disabled ? "停用" : "恢复"}登录`);
    } catch (error) {
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (account: LoginAccount) => {
    setBusy(true);
    setNotice(null);
    try {
      await deleteLoginAccount(account.email);
      setAccounts((prev) => (prev ?? []).filter((item) => item.email !== account.email));
      setNotice(`已删除 ${account.email}，该账号立即无法登录`);
    } catch (error) {
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const resetPassword = async (account: LoginAccount) => {
    const issue = accountPasswordError(newPassword);
    if (issue) {
      setNotice(issue);
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      await updateLoginAccount(account.email, { password: newPassword });
      setResetting(null);
      setNewPassword("");
      setNotice(`${account.email} 的密码已更新`);
    } catch (error) {
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const members = (accounts ?? []).filter((account) => !account.is_owner);

  return (
    <main className="mx-auto w-full max-w-[1080px] px-6 py-10">
      <PageAtmosphere photo="bg-dusk-void.jpg" light="left" tone="amber" veil={0.64} />
      <div className="relative -mx-6 -mt-10 mb-1 h-[190px] overflow-hidden">
        <img src="/img/poster-library.jpg" alt="" className="size-full object-cover opacity-[0.92] saturate-[0.86]" />
        <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(13,19,26,0.04)_0%,rgba(13,19,26,0.62)_58%,rgba(13,19,26,0.96)_100%)]" />
        <div className="absolute inset-x-0 bottom-0 h-px bg-[linear-gradient(90deg,transparent,rgba(99,194,222,0.55),transparent)]" />
      </div>
      <header className="mb-5">
        <p className="text-[14px] font-medium tracking-[0.14em] text-[color:var(--v-t3)]">ACCOUNTS</p>
        <h1 className="mt-2 text-[28px] font-semibold text-[color:var(--v-t1)]">账号</h1>
        <p className="mt-2 max-w-[640px] text-[15px] leading-7 text-[color:var(--v-t2)]">
          给同事开通登录账号，每人一份密码。开通后对方用「邮箱 + 密码」登录，工作区、会话与共享都归到自己名下。
        </p>
      </header>

      <SettingsTabs current="accounts" />

      {forbidden ? (
        <p className={`${CARD_CLASS} mt-5 text-[14px] text-[color:var(--v-t2)]`}>
          只有站长可以管理账号。当前登录身份不是站长，这一页只对站长开放。
        </p>
      ) : (
        <>
          <section className={`${CARD_CLASS} mt-5`} aria-label="开通账号">
            <h2 className="text-[16px] font-medium text-[color:var(--v-t1)]">开通成员账号</h2>
            <p className="mt-1 text-[14px] text-[color:var(--v-t3)]">
              初始密码至少 8 位；对方首次登录后，你可以在这里把密码改成他熟悉的。
            </p>
            <div className="mt-4 grid gap-3 md:grid-cols-[1fr_1fr_1fr_auto]">
              <label className="block">
                <span className="mb-1 block text-[14px] text-[color:var(--v-t3)]">登录邮箱</span>
                <input
                  className={INPUT_CLASS}
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="name@company.com"
                  autoComplete="off"
                />
              </label>
              <label className="block">
                <span className="mb-1 block text-[14px] text-[color:var(--v-t3)]">显示名（可选）</span>
                <input
                  className={INPUT_CLASS}
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="例如 运营 · 小林"
                  autoComplete="off"
                />
              </label>
              <label className="block">
                <span className="mb-1 block text-[14px] text-[color:var(--v-t3)]">初始密码</span>
                <input
                  className={INPUT_CLASS}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="至少 8 位"
                  type="password"
                  autoComplete="new-password"
                />
              </label>
              <button
                type="button"
                className={`${PRIMARY_CLASS} self-end`}
                onClick={() => void submitCreate()}
                disabled={busy}
              >
                开通
              </button>
            </div>
            {formError ? (
              <p className="mt-2 text-[14px] text-[color:var(--v-danger)]">{formError}</p>
            ) : null}
            {notice ? (
              <p className="mt-2 text-[14px] text-[color:var(--v-teal-lit)]">{notice}</p>
            ) : null}
          </section>

          <section className={`${CARD_CLASS} mt-4`} aria-label="账号列表">
            <div className="flex items-baseline justify-between">
              <h2 className="text-[16px] font-medium text-[color:var(--v-t1)]">已开通</h2>
              <span className="text-[14px] text-[color:var(--v-t3)]">
                {loadError
                  ? "读取失败"
                  : accounts === null
                    ? "读取中…"
                    : `${members.length} 个成员账号`}
              </span>
            </div>

            {loadError ? (
              <div className="mt-3 flex items-center gap-3">
                <p className="text-[14px] text-[color:var(--v-danger)]">{loadError}</p>
                <button type="button" className={BUTTON_CLASS} onClick={() => void load()}>
                  重试
                </button>
              </div>
            ) : accounts === null ? (
              <p className="mt-3 text-[14px] text-[color:var(--v-t3)]">正在读取账号…</p>
            ) : members.length === 0 ? (
              <p className="mt-3 text-[14px] text-[color:var(--v-t3)]">
                还没有成员账号。开通后对方即可用邮箱和初始密码登录，不需要改动部署配置。
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-[color:var(--v-line-soft)]">
                {members.map((account) => (
                  <li key={account.email} className="py-3">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="flex h-9 w-9 items-center justify-center rounded-full bg-[rgba(78,143,168,0.18)] text-[14px] text-[color:var(--v-teal-lit)]">
                        {accountInitial(account)}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[14px] text-[color:var(--v-t1)]">
                          {account.display_name || account.email}
                        </p>
                        <p className="truncate text-[14px] text-[color:var(--v-t3)]">
                          {account.email}
                          {account.last_login_at
                            ? ` · 最近登录 ${account.last_login_at.replace("T", " ").replace("Z", "")}`
                            : " · 尚未登录"}
                        </p>
                      </div>
                      <span
                        className={`rounded-[6px] border px-2 py-[2px] text-[14px] ${
                          account.disabled
                            ? "border-[rgba(196,87,74,0.45)] text-[color:var(--v-danger)]"
                            : "border-[rgba(127,169,140,0.45)] text-[color:var(--v-sage)]"
                        }`}
                      >
                        {accountStatusLabel(account)}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          className={BUTTON_CLASS}
                          onClick={() => {
                            setResetting(resetting === account.email ? null : account.email);
                            setNewPassword("");
                          }}
                          disabled={busy}
                        >
                          改密码
                        </button>
                        <button
                          type="button"
                          className={BUTTON_CLASS}
                          onClick={() => void toggleDisabled(account)}
                          disabled={busy}
                        >
                          {account.disabled ? "恢复" : "停用"}
                        </button>
                        <button
                          type="button"
                          className={BUTTON_CLASS}
                          onClick={() => void remove(account)}
                          disabled={busy}
                        >
                          删除
                        </button>
                      </div>
                    </div>
                    {resetting === account.email ? (
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <input
                          className={`${INPUT_CLASS} max-w-[280px]`}
                          value={newPassword}
                          onChange={(event) => setNewPassword(event.target.value)}
                          placeholder="新密码，至少 8 位"
                          type="password"
                          autoComplete="new-password"
                          aria-label={`${account.email} 的新密码`}
                        />
                        <button
                          type="button"
                          className={PRIMARY_CLASS}
                          onClick={() => void resetPassword(account)}
                          disabled={busy}
                        >
                          保存
                        </button>
                        <button
                          type="button"
                          className={BUTTON_CLASS}
                          onClick={() => setResetting(null)}
                          disabled={busy}
                        >
                          取消
                        </button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <p className="mt-4 text-[14px] leading-6 text-[color:var(--v-t3)]">
            停用或删除只影响登录，不会回收已授予的会话共享；要撤销访问，请在对应会话的「共享」里移除这个人。
          </p>
        </>
      )}
    </main>
  );
}
