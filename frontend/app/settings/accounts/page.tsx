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
import { useCallback, useEffect, useRef, useState } from "react";

import { SettingsTabs } from "@/components/layout/SettingsTabs";
import { useRevealOnScroll, useSpotlight } from "@/lib/interaction";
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

const CARD_CLASS = "border-t border-[rgba(255,255,255,0.12)] pt-5";
const INPUT_CLASS = "v-field-line text-[15px]";
const BUTTON_CLASS =
  "inline-flex min-h-11 min-w-11 items-center justify-center rounded-[2px] px-2 text-[13px] text-[color:var(--v-t3)] transition-colors hover:text-[color:var(--v-t1)] disabled:opacity-45";
const PRIMARY_CLASS =
  "inline-flex min-h-11 items-center justify-center rounded-[2px] bg-[#F1ECE1] px-4 text-[13px] font-medium text-[#14110c] transition-opacity hover:bg-[#FBF8F2] disabled:opacity-45";

export default function AccountsSettingsPage() {
  const createRef = useRef<HTMLElement | null>(null);
  useSpotlight<HTMLElement>(0.14, createRef);
  useRevealOnScroll();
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
    <main className="relative isolate mx-auto w-full max-w-[1248px] px-6 py-8 lg:px-0">
      <div aria-hidden className="pointer-events-none plate-layer"><div className="plate plate--fixed" data-plate="settings" style={{ backgroundImage: "url('/media/v24/plate-workbench.jpg')" }} /><div className="bokeh" style={{ opacity: 0.3 }}><i className="lg warm" style={{ width: 200, height: 200, left: "2%", top: "8%" }} /></div></div><div aria-hidden className="pointer-events-none plate-scrim" />

      <SettingsTabs current="accounts" />

      <header className="mb-5">
        <p className="text-[13px] tracking-[0.06em] text-[color:var(--v-t4)]">设定 · 04 · 账号与额度在同一个地方结算</p>
        <h1 className="mt-2 serif text-[34px] leading-[1.24] text-[color:var(--v-t1)]">账号</h1>
        <p className="mt-2 max-w-[640px] text-[17px] leading-[1.75] text-[color:var(--v-t2)]">
          给同事开通登录账号，每人一份密码。开通后对方用「邮箱 + 密码」登录，工作区、会话与共享都归到自己名下。
        </p>
      </header>

      {forbidden ? (
        <p className={`${CARD_CLASS} mt-5 text-[15px] text-[color:var(--v-t2)]`}>
          只有站长可以管理账号。当前登录身份不是站长，这一页只对站长开放。
        </p>
      ) : (
        <>
          <section ref={createRef} className="spot-card mt-6" aria-label="开通账号">
            <h2 className="flex items-baseline gap-3">
              <span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">01</span>
              <span className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">开通成员账号</span>
              <span className="text-[13px] text-[color:var(--v-t4)]">平台代发验证码登录</span>
            </h2>
            <p className="mt-1.5 text-[13px] leading-[1.7] text-[color:var(--v-t3)]">
              初始密码至少 8 位；对方首次登录后，你可以在这里把密码改成他熟悉的。
            </p>
            <div className="mt-4 grid gap-3 md:grid-cols-[1fr_1fr_1fr_auto]">
              <label className="block">
                <span className="mb-1.5 block text-[13px] text-[color:var(--v-t3)]">登录邮箱</span>
                <input
                  className={INPUT_CLASS}
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="name@company.com"
                  autoComplete="off"
                />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-[13px] text-[color:var(--v-t3)]">显示名（可选）</span>
                <input
                  className={INPUT_CLASS}
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="例如 运营 · 小林"
                  autoComplete="off"
                />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-[13px] text-[color:var(--v-t3)]">初始密码</span>
                <input
                  className={INPUT_CLASS}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="至少 8 位"
                  type="password"
                  autoComplete="new-password"
                />
              </label>
              <button type="button" className={`${PRIMARY_CLASS} self-end`} onClick={() => void submitCreate()} disabled={busy}>
                开通
              </button>
            </div>
            {formError ? (
              <p className="mt-2 text-[15px] text-[color:var(--v-danger)]">{formError}</p>
            ) : null}
            {notice ? (
              <p className="mt-2 text-[15px] text-[color:var(--v-teal-lit)]">{notice}</p>
            ) : null}
          </section>

          <section className="mt-14 border-t border-[rgba(255,255,255,0.08)] pt-7" aria-label="账号列表">
            <div className="flex items-baseline justify-between">
              <h2 className="flex items-baseline gap-3">
                <span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">02</span>
                <span className="text-[17px] leading-[1.5] text-[color:var(--v-t1)]">已开通</span>
                <span className="text-[13px] text-[color:var(--v-t4)]">可改密码、停用或删除</span>
              </h2>
              <span className="text-[15px] text-[color:var(--v-t3)]">
                {loadError
                  ? "读取失败"
                  : accounts === null
                    ? "读取中…"
                    : `${members.length} 个成员账号`}
              </span>
            </div>

            {loadError ? (
              <div className="mt-3 flex items-center gap-3">
                <p className="text-[15px] text-[color:var(--v-danger)]">{loadError}</p>
                <button type="button" className={BUTTON_CLASS} onClick={() => void load()}>
                  重试
                </button>
              </div>
            ) : accounts === null ? (
              <p className="mt-3 text-[15px] text-[color:var(--v-t3)]">正在读取账号…</p>
            ) : members.length === 0 ? (
              <p className="mt-3 text-[15px] text-[color:var(--v-t3)]">
                还没有成员账号。开通后对方即可用邮箱和初始密码登录，不需要改动部署配置。
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-[color:var(--v-line-soft)]">
                {members.map((account) => (
                  <li key={account.email} className="py-3">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[rgba(78,143,168,0.18)] text-[15px] text-[color:var(--v-teal-lit)]">
                        {accountInitial(account)}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[15px] text-[color:var(--v-t1)]">
                          {account.display_name || account.email}
                        </p>
                        <p className="truncate text-[15px] text-[color:var(--v-t3)]">
                          {account.email}
                          {account.last_login_at
                            ? ` · 最近登录 ${account.last_login_at.replace("T", " ").replace("Z", "")}`
                            : " · 尚未登录"}
                        </p>
                      </div>
                      <span
                        className={`inline-flex items-center gap-1.5 text-[13px] ${
                          account.disabled ? "text-[color:var(--v-danger)]" : "text-[color:var(--v-sage)]"
                        }`}
                      >
                        <span
                          aria-hidden
                          className={`h-1.5 w-1.5 rounded-full ${
                            account.disabled ? "bg-[var(--v-danger)]" : "bg-[var(--v-sage)]"
                          }`}
                        />
                        {accountStatusLabel(account)}
                      </span>
                      <div className="flex items-center gap-3.5">
                        <button type="button" className={BUTTON_CLASS} onClick={() => { setResetting(resetting === account.email ? null : account.email); setNewPassword(""); }} disabled={busy}>
                          改密码
                        </button>
                        <button type="button" className={BUTTON_CLASS} onClick={() => void toggleDisabled(account)} disabled={busy}>
                          {account.disabled ? "恢复" : "停用"}
                        </button>
                        <button type="button" className={BUTTON_CLASS} onClick={() => void remove(account)} disabled={busy}>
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
                        <button type="button" className={PRIMARY_CLASS} onClick={() => void resetPassword(account)} disabled={busy}>
                          保存
                        </button>
                        <button type="button" className={BUTTON_CLASS} onClick={() => setResetting(null)} disabled={busy}>
                          取消
                        </button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <p className="mt-4 text-[15px] leading-6 text-[color:var(--v-t3)]">
            停用或删除只影响登录，不会回收已授予的会话共享；要撤销访问，请在对应会话的「共享」里移除这个人。
          </p>
        </>
      )}
    </main>
  );
}
