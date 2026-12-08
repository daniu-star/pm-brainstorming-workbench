"use client";

import { useSessionStore } from "@/store/sessionStore";
import { ROLES, type Role } from "@/lib/types";
import { CrosshairIcon, getRoleAvatarSrc } from "@/components/icons";

export function RoleSelector() {
  const { isStreaming, targetRole, setTargetRole } = useSessionStore();

  const handleRoleClick = (role: Role | "all") => {
    if (isStreaming) return;
    setTargetRole(role);
  };

  return (
    <div className="px-4 py-2.5 border-t border-[rgba(183,205,229,0.30)]">
      <div className="flex items-center gap-2 overflow-x-auto">
        <span className="text-[15px] text-[color:var(--v-t3)] mr-1 shrink-0">@谁:</span>
        {ROLES.map((role) => {
          const selected = targetRole === role.id;
          return (
            <button type="button"
              key={role.id}
              onClick={() => handleRoleClick(role.id)}
              disabled={isStreaming}
              aria-pressed={selected}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border transition-all duration-200 disabled:opacity-70 disabled:cursor-not-allowed hover:scale-105 active:scale-95 shrink-0 min-h-[44px] focus:outline-none focus:ring-2 focus:ring-offset-1 focus:ring-offset-dark-900"
              style={{
                color: selected ? "var(--v-t1)" : "var(--v-t2)",
                borderColor: selected ? "rgba(224,135,37,0.72)" : "rgba(206,224,242,0.24)",
                backgroundColor: selected ? "rgba(224,135,37,0.14)" : "transparent",
                boxShadow: selected ? "0 0 0 1px rgba(224,135,37,0.35)" : undefined,
              }}
              aria-label={`向 ${role.name} 提问${selected ? "（当前定向对象）" : ""}`}
            >
              <span className="w-5 h-5 rounded-full overflow-hidden shrink-0">
                <img src={getRoleAvatarSrc(role.id)} alt={role.name} loading="lazy" className="w-full h-full object-cover" />
              </span>
              <span>{role.name}</span>
              {selected && (
                <span aria-hidden="true" className="ml-0.5 text-[15px]">
                  ●
                </span>
              )}
            </button>
          );
        })}
        <button type="button"
          onClick={() => handleRoleClick("all")}
          disabled={isStreaming}
          aria-pressed={targetRole === "all"}
          className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold border transition-all duration-200 disabled:opacity-70 disabled:cursor-not-allowed hover:scale-105 active:scale-95 shrink-0 min-h-[44px] focus:outline-none focus:ring-2 focus:ring-[rgba(78,143,168,0.50)] focus:ring-offset-1 focus:ring-offset-dark-900 ${
            targetRole === "all"
              ? "bg-[rgba(78,143,168,0.25)] text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.60)]"
              : "bg-[rgba(78,143,168,0.10)] text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.30)]"
          }`}
          aria-label={targetRole === "all" ? "全员讨论（当前选中）" : "让所有角色一起讨论"}
        >
          <CrosshairIcon size={14} />
          <span>全部 @</span>
          {targetRole === "all" && (
            <span aria-hidden="true" className="ml-0.5 text-[15px]">
              ●
            </span>
          )}
        </button>
      </div>
    </div>
  );
}
