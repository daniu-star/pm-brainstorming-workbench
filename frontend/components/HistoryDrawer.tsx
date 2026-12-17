"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useSessionStore } from "@/store/sessionStore";
import { deleteSession, errorMessage } from "@/lib/api";
import { sessionRoleBadge } from "@/lib/access";
import { leadForSummary, summaryStageText } from "@/lib/lead";

interface HistoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
}

const PHASE_BADGES: Record<string, { label: string; color: string }> = {
  // v2 四阶段（Round157）：徽标与七步进度条同一套阶段名，列表里能一眼看出走到哪。
  clarifying: { label: "澄清简报", color: "bg-[rgba(224,135,37,0.20)] text-[color:var(--v-amber)] border-[rgba(224,135,37,0.3)]" },
  brainstorming: { label: "八席讨论", color: "bg-[rgba(78,143,168,0.20)] text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.30)]" },
  auditing: { label: "六维审计", color: "bg-[rgba(196,87,74,0.20)] text-[color:var(--v-danger)] border-[rgba(196,87,74,0.3)]" },
  audit_completed: { label: "闭环迭代", color: "bg-[rgba(84,122,95,0.24)] text-[color:var(--v-sage)] border-[rgba(84,122,95,0.46)]" },
  brainstorm: { label: "脑暴", color: "bg-[rgba(78,143,168,0.20)] text-[color:var(--v-teal-lit)] border-[rgba(78,143,168,0.30)]" },
  interview: { label: "面试", color: "bg-[rgba(196,87,74,0.20)] text-[color:var(--v-danger)] border-[rgba(196,87,74,0.3)]" },
  coach: { label: "梳理", color: "bg-[rgba(224,135,37,0.20)] text-[color:var(--v-amber)] border-[rgba(224,135,37,0.3)]" },
  define: { label: "定义", color: "bg-[rgba(154,166,178,0.20)] text-[color:var(--v-t3)] border-[rgba(154,166,178,0.30)]" },
};

function formatTime(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const diff = now.getTime() - d.getTime();
  const mins = Math.floor(diff / 60000);
  const hours = Math.floor(diff / 3600000);
  const days = Math.floor(diff / 86400000);

  if (mins < 1) return "刚刚";
  if (mins < 60) return `${mins} 分钟前`;
  if (hours < 24) return `${hours} 小时前`;
  if (days < 30) return `${days} 天前`;
  return d.toLocaleDateString("zh-CN");
}

export function HistoryDrawer({ isOpen, onClose }: HistoryDrawerProps) {
  const router = useRouter();
  const { historySessions, historyLoading, historyError, fetchHistory } = useSessionStore();
  const drawerRef = useRef<HTMLDivElement>(null);
  const lastActiveElementRef = useRef<HTMLElement | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  // 删除失败必须让用户看到（旧实现 catch 里静默吞掉，条目还在、看着像按钮坏了）。
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // 删除会话（带确认），完成后刷新列表（B115）。
  const handleDelete = async (id: string) => {
    if (!window.confirm("删除后不可恢复，会话与报告一起消失。")) return;
    setDeletingId(id);
    setDeleteError(null);
    try {
      // 第 42 批：改走 v2（幂等键 + 瞬时网络失败自动重试），旧 v1 DELETE 一次失败就报错。
      await deleteSession(id);
      await fetchHistory();
    } catch (err) {
      setDeleteError(`删除失败：${errorMessage(err)}`);
    } finally {
      setDeletingId(null);
    }
  };

  useEffect(() => {
    if (!isOpen) return;

    // Remember the trigger element so focus can be restored on close
    lastActiveElementRef.current = document.activeElement as HTMLElement | null;

    fetchHistory();

    // Move focus into the drawer
    requestAnimationFrame(() => drawerRef.current?.focus());

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);

    return () => {
      window.removeEventListener("keydown", onKeyDown);
      // Return focus to the element that opened the drawer
      lastActiveElementRef.current?.focus?.();
    };
  }, [isOpen, fetchHistory, onClose]);

  if (!isOpen) return null;

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/50 z-40"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer */}
      <div
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-label="历史会话"
        tabIndex={-1}
        className="fixed top-0 right-0 h-full w-[360px] max-w-[90vw] bg-[var(--v-bg)] border-l border-[color:var(--v-line-soft)] z-50 flex flex-col shadow-2xl animate-[slideInRight_0.2s_ease-out] outline-none"
      >
        {/* Header */}
        <div className="h-12 border-b border-[color:var(--v-line-soft)] flex items-center justify-between px-4 shrink-0">
          <span className="text-sm font-medium text-[color:var(--v-t2)]">历史会话</span>
          <button type="button"
            onClick={onClose}
            className="min-h-[44px] min-w-[44px] flex items-center justify-center text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)] transition-colors"
            aria-label="关闭历史会话"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          {deleteError && (
            <div className="m-3 rounded-[12px] border border-[rgba(196,87,74,0.34)] bg-[rgba(196,87,74,0.1)] px-3 py-2 text-xs text-[#e0a49c]" role="alert">
              <div className="flex items-start gap-2">
                <span className="min-w-0 flex-1">{deleteError}</span>
                <button type="button" onClick={() => setDeleteError(null)} className="shrink-0 text-[15px] text-[color:var(--v-danger-soft)] hover:text-red-100">
                  知道了
                </button>
              </div>
            </div>
          )}
          {historyLoading && (
            <div className="p-3 space-y-3">
              {[1, 2, 3, 4].map((i) => (
                <div key={i} className="bg-[var(--v-card)] rounded-[12px] p-4 animate-pulse space-y-3">
                  <div className="h-4 bg-[rgba(183,205,229,0.50)] rounded w-3/4" />
                  <div className="h-3 bg-[rgba(255,255,255,0.04)] rounded w-1/2" />
                  <div className="flex gap-2">
                    <div className="h-5 w-12 bg-[rgba(255,255,255,0.04)] rounded-full" />
                    <div className="h-5 w-16 bg-[rgba(183,205,229,0.20)] rounded-full" />
                  </div>
                </div>
              ))}
            </div>
          )}

          {historyError && (
            <div className="p-4 text-center">
              <p className="text-sm text-[color:var(--v-danger)] mb-3">{historyError}</p>
              <button type="button"
                onClick={() => void fetchHistory()}
                className="px-4 py-2 text-xs text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)] bg-[rgba(78,143,168,0.10)] rounded-lg transition-colors min-h-[44px] min-w-[44px]"
              >
                重试
              </button>
            </div>
          )}

          {!historyLoading && !historyError && historySessions.length === 0 && (
            <div className="p-8 text-center">
              <p className="text-sm text-[color:var(--v-t3)] mb-4">暂无历史会话</p>
              <button type="button"
                onClick={() => { onClose(); router.push("/"); }}
                className="px-4 py-2 text-xs text-[color:var(--v-teal-lit)] hover:text-[color:var(--v-teal-lit)] bg-[rgba(78,143,168,0.10)] rounded-lg transition-colors min-h-[44px] min-w-[44px]"
              >
                创建新会话
              </button>
            </div>
          )}

          {!historyLoading && !historyError && historySessions.length > 0 && (
            <div className="p-3 space-y-2">
              {historySessions.map((s, rowIndex) => {
                const itemLead = leadForSummary(s);
                const nextLabel = itemLead?.next?.label ?? null;
                const badge = PHASE_BADGES[s.phase] || {
                  label: summaryStageText(s.phase),
                  color: PHASE_BADGES.define.color,
                };
                // 第 39 批：共享给我的会话显示角色徽标；只有所有者能删除，
                // 否则点了只会静默 403，看起来像「按钮坏了」。
                const sharedBadge = sessionRoleBadge(s.my_role);
                const isOwner = !s.my_role || s.my_role === "owner";
                return (
                  <div
                    key={s.id}
                    className="group relative bg-[var(--v-card)] hover:bg-[rgba(255,255,255,0.06)] border border-[color:var(--v-line-soft)] rounded-[12px] transition-all duration-200"
                  >
                    <button type="button"
                      onClick={() => { onClose(); router.push(`/session/${s.id}`); }}
                      className="flex w-full items-start gap-3 p-3 text-left"
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={["/media/plate-typewriter.webp", "/media/tex-paper-fiber.webp", "/media/tex-ink-wash.webp", "/media/doc-letterpress.webp"][rowIndex % 4]}
                        alt=""
                        className="mt-0.5 size-[56px] shrink-0 rounded-[8px] object-cover opacity-80 saturate-[0.5]"
                      />
                      <div className="min-w-0 flex-1">
                      <p className="text-sm text-[color:var(--v-t2)] truncate mb-2">
                        {s.problem_statement || "未命名会话"}
                      </p>
                      <div className="flex items-center gap-2">
                        <span className={`text-[15px] px-2 py-0.5 rounded-full border ${badge.color}`}>
                          {badge.label}
                        </span>
                        {sharedBadge ? (
                          <span className="text-[15px] px-2 py-0.5 rounded-full border border-[rgba(78,143,168,0.40)] bg-[rgba(48,107,127,0.10)] text-[color:var(--v-teal-lit)]">
                            {sharedBadge}
                          </span>
                        ) : null}
                        <span className="text-[15px] text-[color:var(--v-t3)]">
                          {s.message_count} 条消息
                        </span>
                        <span className="text-[15px] text-[color:var(--v-t3)] ml-auto">
                          {formatTime(s.created_at)}
                        </span>
                      </div>
                      {nextLabel ? (
                        <p className="mt-1.5 truncate text-[13px] leading-[1.5] text-[color:var(--v-t3)]">
                          {`下一步：${nextLabel}`}
                        </p>
                      ) : null}
                      </div>
                    </button>
                    {isOwner ? (
                      <button type="button"
                        onClick={() => void handleDelete(s.id)}
                        disabled={deletingId === s.id}
                        aria-label={`删除会话：${s.problem_statement || "未命名会话"}`}
                        className="touch-reveal absolute top-2 right-2 min-h-[44px] min-w-[36px] rounded-lg text-[color:var(--v-dim)] hover:text-[color:var(--v-danger)] hover:bg-[rgba(196,87,74,0.1)] opacity-0 group-hover:opacity-100 focus-visible:opacity-100 focus-visible:pointer-events-auto pointer-events-none group-hover:pointer-events-auto transition-all flex items-center justify-center disabled:opacity-70"
                      >
                        {deletingId === s.id ? (
                          <span className="inline-block w-3 h-3 border-2 border-[rgba(154,166,178,1)] border-t-transparent rounded-full animate-spin" />
                        ) : (
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                            <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
                          </svg>
                        )}
                      </button>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>


    </>
  );
}
