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
  return (
    <nav aria-label="设置分区" className="flex flex-wrap items-center gap-1 border-b border-[color:var(--v-line-soft)] pb-3">
      {TABS.map((tab) => {
        const active = tab.key === current;
        return (
          <Link
            key={tab.key}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={`inline-flex h-9 items-center rounded-[6px] px-3 text-[14px] transition-colors ${
              active
                ? "bg-[rgba(78,143,168,0.16)] text-[color:var(--v-teal-lit)]"
                : "text-[color:var(--v-t3)] hover:bg-[var(--v-elev-1)] hover:text-[color:var(--v-t2)]"
            }`}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}
