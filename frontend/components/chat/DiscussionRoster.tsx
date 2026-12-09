"use client";

import { ROLES } from "@/lib/types";
import { getRoleAvatarSrc, roleAvatarId } from "@/components/icons";

interface Props {
  /** 当前正在发言的角色（RoleCode 或中文名），null 表示无人发声 */
  activeRole?: string | null;
  /** 紧凑模式：只显示头像，名字放在 aria-label 里 */
  compact?: boolean;
}

const ACTIVE_NAMES: Record<string, string> = {
  ops: "产品经理",
  designer: "前端设计师",
  art: "美术组",
  cto: "服务端开发",
  client_dev: "客户端开发",
  algo: "算法组",
  qa: "测试组",
  user: "用户",
};

function labelFor(roleId: string, fallback: string): string {
  return ACTIVE_NAMES[roleId] ?? fallback;
}

export function DiscussionRoster({ activeRole, compact = false }: Props) {
  const activeId = activeRole ? roleAvatarId(activeRole) : null;

  return (
    <div className="shrink-0 border-b border-[color:var(--v-line-soft)] bg-[rgba(12,17,22,0.55)]">
      <div className="flex items-start gap-1.5 overflow-x-auto px-3 py-2.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {ROLES.map((role) => {
          const active = activeId === role.id;
          const label = labelFor(role.id, role.name);
          return (
            <div
              key={role.id}
              className="flex w-[52px] shrink-0 flex-col items-center gap-1"
              aria-current={active ? "true" : undefined}
            >
              <div
                className={`relative h-11 w-11 overflow-hidden rounded-full transition-[box-shadow,opacity] duration-200 ${
                  active ? "opacity-100" : "opacity-80"
                }`}
                style={{
                  boxShadow: active
                    ? "0 0 0 2px #e08725, 0 0 14px rgba(224,135,37,0.36)"
                    : "0 0 0 1px rgba(206,224,242,0.28)",
                }}
                role="img"
                aria-label={active ? `${label} 正在发言` : label}
              >
                <img
                  src={getRoleAvatarSrc(role.id)}
                  alt={label}
                  width={36}
                  height={36}
                  loading="lazy"
                  className="h-full w-full object-cover"
                />
              </div>
              <span
                className={`w-full truncate text-center text-[13px] leading-none ${
                  active ? "font-medium text-[color:var(--v-t1)]" : "text-[color:var(--v-t3)]"
                }`}
              >
                {label}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
