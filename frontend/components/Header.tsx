"use client";

import { useSessionStore } from "@/store/sessionStore";
import Link from "next/link";
import { BrainIcon } from "@/components/icons";
import { NavButtons } from "@/components/NavButtons";

const PHASE_LABELS: Record<string, { label: string; color: string }> = {
  coach: { label: "产品教练 · 思路梳理", color: "text-[color:var(--v-amber)]" },
  brainstorm: { label: "多角色脑暴", color: "text-[color:var(--v-teal-lit)]" },
  interview: { label: "AI 面试官", color: "text-[color:var(--v-danger)]" },
};

/** v2 阶段文案：auditing 与 audit_completed 不能被旧 phase 混成「AI 面试官」 */
const V2_PHASE_LABELS: Record<string, { label: string; color: string }> = {
  clarifying: { label: "产品教练 · 思路梳理", color: "text-[color:var(--v-amber)]" },
  brainstorming: { label: "多角色脑暴", color: "text-[color:var(--v-teal-lit)]" },
  auditing: { label: "AI 审计中", color: "text-[color:var(--v-danger)]" },
  audit_completed: { label: "审计已完成", color: "text-[color:var(--v-sage)]" },
};

export function Header() {
  const { phase, v2Phase, sessionId, toggleHistory } = useSessionStore();

  const phaseInfo =
    (v2Phase ? V2_PHASE_LABELS[v2Phase] : null) ??
    PHASE_LABELS[phase] ?? { label: "脑暴中", color: "text-[color:var(--v-t3)]" };

  return (
    <header className="flex shrink-0 flex-wrap items-center justify-between gap-y-1 border-b border-[color:var(--v-line-soft)] bg-[var(--v-card)] px-3 py-1.5 backdrop-blur sm:h-14 sm:flex-nowrap sm:px-4 sm:py-0">
      <div className="flex min-w-0 flex-1 items-center gap-4 sm:flex-none">
        <Link
          href="/"
          className="flex items-center gap-2.5 transition-colors"
          aria-label="PM Brainstorm 首页"
        >
          <span className="flex size-8 items-center justify-center rounded-lg border border-[rgba(84,217,234,0.3)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
            <BrainIcon size={17} />
          </span>
          <span className="leading-tight">
            <span className="block text-xs font-bold tracking-wide text-[color:var(--v-teal-lit)]">PM BRAINSTORM</span>
            <span className="block text-[15px] text-[color:var(--v-t3)] max-sm:hidden">产品决策智能工作台</span>
          </span>
        </Link>
        <span className="max-sm:hidden text-[color:var(--v-t3)]">|</span>
        <span className={`text-xs font-medium max-sm:hidden ${phaseInfo.color}`}>{phaseInfo.label}</span>
      </div>

      <div className="-mx-1 flex w-full items-center justify-end overflow-x-auto sm:mx-0 sm:w-auto">
        <NavButtons
          currentPage="workbench"
          sessionId={sessionId}
          onToggleHistory={toggleHistory}
        />
      </div>
    </header>
  );
}
