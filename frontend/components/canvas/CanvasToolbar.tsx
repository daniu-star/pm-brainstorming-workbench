"use client";

import { useSessionStore } from "@/store/sessionStore";

export function CanvasToolbar() {
  const { canvasTree, generateCanvas, isStreaming, isGeneratingCanvas } = useSessionStore();

  return (
    <div className="h-10 bg-[var(--v-card)] backdrop-blur border-b border-[color:var(--v-line-soft)] flex items-center justify-between px-4 shrink-0">
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-[color:var(--v-t2)]">实时画布</span>
          {isStreaming && (
            <span className="flex items-center gap-1 text-[14px] text-[color:var(--v-teal-lit)]">
              <span className="w-1.5 h-1.5 bg-[var(--v-teal-deep)] rounded-full animate-pulse" />
              分析中
            </span>
          )}
        </div>
        {canvasTree?.root && (
          <>
            <span className="text-[color:var(--v-t3)]">|</span>
            <span className="text-xs text-[color:var(--v-t3)] truncate max-w-[300px]">
              {canvasTree.root}
            </span>
          </>
        )}
      </div>
      <div className="flex items-center gap-2">
        {canvasTree?.branches && (
          <span className="text-[14px] text-[color:var(--v-t3)]">
            {canvasTree.branches.length} 分支 · {canvasTree.branches.reduce((s, b) => s + (b.children?.length || 0), 0)} 节点
          </span>
        )}
        <button type="button"
          onClick={() => void generateCanvas()}
          disabled={isStreaming || isGeneratingCanvas}
          className="flex items-center gap-1.5 text-xs px-2.5 py-1 min-h-[44px] min-w-[44px] bg-[rgba(48,107,127,0.20)] text-[color:var(--v-teal-lit)] border border-[rgba(78,143,168,0.30)] rounded-md hover:bg-[rgba(48,107,127,0.30)] transition-colors duration-200 disabled:opacity-70 disabled:cursor-not-allowed"
          aria-label="重新生成画布"
        >
          {isGeneratingCanvas ? (
            <>
              <span className="inline-block size-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
              重新生成中
            </>
          ) : (
            "重新生成"
          )}
        </button>
      </div>
    </div>
  );
}
