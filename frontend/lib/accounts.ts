/**
 * 应用内账号：站长开通成员账号，成员用「邮箱 + 自己的密码」登录。
 *
 * 后端接口 `/api/v2/accounts`（只有站长可用）与 `/api/auth/password`（登录）。
 * 这里只做类型与请求封装——账号不授予任何会话/组权限，登录后走的是既有邮箱身份。
 */
import { apiV2 } from "./api";

export interface LoginAccount {
  email: string;
  display_name: string;
  disabled: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
  last_login_at: string;
  is_owner: boolean;
}

export interface LoginAccountListPage {
  items: LoginAccount[];
}

export interface CreateLoginAccountInput {
  email: string;
  password: string;
  display_name?: string;
}

export const MIN_ACCOUNT_PASSWORD = 8;
export const MAX_ACCOUNT_PASSWORD = 128;

/** 邮箱形态：与后端 `normalize_email` 同口径（够用即可，不做 RFC 校验）。 */
export function normalizeAccountEmail(raw: string | null | undefined): string | null {
  const text = (raw ?? "").trim().toLowerCase();
  if (!text || text.length > 320) return null;
  const at = text.indexOf("@");
  if (at <= 0 || at !== text.lastIndexOf("@")) return null;
  if (!text.slice(at + 1).includes(".")) return null;
  return text;
}

/** 密码校验：只做长度，不猜强度（避免把「Aa1!」这类规则强加给团队）。 */
export function accountPasswordError(password: string): string | null {
  if (password.length < MIN_ACCOUNT_PASSWORD) return `密码至少 ${MIN_ACCOUNT_PASSWORD} 位`;
  if (password.length > MAX_ACCOUNT_PASSWORD) return `密码最多 ${MAX_ACCOUNT_PASSWORD} 位`;
  return null;
}

export function accountStatusLabel(account: LoginAccount): string {
  if (account.is_owner) return "站长";
  return account.disabled ? "已停用" : "可登录";
}

export function accountInitial(account: LoginAccount): string {
  const name = account.display_name || account.email;
  return name.slice(0, 1).toUpperCase();
}

export async function listLoginAccounts(signal?: AbortSignal): Promise<LoginAccount[]> {
  const page = await apiV2<LoginAccountListPage>("/api/v2/accounts", { signal });
  return page.items ?? [];
}

export function createLoginAccount(
  input: CreateLoginAccountInput,
  options: { signal?: AbortSignal } = {}
): Promise<LoginAccount> {
  return apiV2<LoginAccount>("/api/v2/accounts", {
    method: "POST",
    body: {
      email: input.email,
      password: input.password,
      ...(input.display_name ? { display_name: input.display_name } : {}),
    },
    signal: options.signal,
  });
}

export function updateLoginAccount(
  email: string,
  patch: { password?: string; disabled?: boolean },
  options: { signal?: AbortSignal } = {}
): Promise<LoginAccount> {
  return apiV2<LoginAccount>(`/api/v2/accounts/${encodeURIComponent(email)}`, {
    method: "PATCH",
    body: patch,
    signal: options.signal,
  });
}

export function deleteLoginAccount(
  email: string,
  options: { signal?: AbortSignal } = {}
): Promise<{ deleted: boolean }> {
  return apiV2<{ deleted: boolean }>(`/api/v2/accounts/${encodeURIComponent(email)}`, {
    method: "DELETE",
    signal: options.signal,
  });
}
