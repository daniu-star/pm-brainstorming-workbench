"use client";

import Link from "next/link";

export type SettingsSection = "llm" | "team" | "access" | "accounts";

const TABS: ReadonlyArray<{ key: SettingsSection; href: string; label: string }> = [
  { key: "llm", href: "/settings/llm", label: "模型接口" },
  { key: "team", href: "/settings/team", label: "成员组" },
  { key: "access", href: "/settings/access", label: "权限总览" },
  { key: "accounts", href: "/settings/accounts", label: "账号" },
];

export function SettingsTabs({ current }: { current: SettingsSection }) {
  const active = TABS.find((tab) => tab.key === current) ?? TABS[0];
  return (
    <nav aria-label="设置分区" className="text-[13px]">
      <ul className="flex flex-wrap items-center gap-x-6 gap-y-1" aria-label={`设置分区，当前 ${active.label}`}>
        {TABS.map((tab) => {
          const on = tab.key === current;
          return (
            <li key={tab.key}>
              <Link
                href={tab.href}
                aria-current={on ? "page" : undefined}
                className={`inline-flex min-h-11 items-center transition-colors ${
                  on
                    ? "text-[color:var(--v-amber)] underline decoration-[var(--v-amber)] decoration-1 underline-offset-[6px]"
                    : "text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
                }`}
              >
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
