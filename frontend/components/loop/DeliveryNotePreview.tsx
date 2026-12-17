"use client";

/**
 * 交付单预览浮层（Round160）。
 *
 * 为什么需要它：Round159 只能把交付单下载成 .md，用户在手机上打不开、在会议里也没法
 * 直接展示。这里把同一份 Markdown 摆到屏幕上，并给出「复制 / 下载 / 打印（另存为 PDF）」，
 * 让交付单成为真正能拿出去的东西，而不是一个只能躺在下载目录里的文件。
 *
 * 组件只接收拼装好的 Markdown 与文件名，不读 store、不调接口；所有按钮动作都在前端完成。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { BTN_PRIMARY, BTN_SECONDARY } from "@/components/loop/LoopUiKit";
import { buildDeliveryNotePrintHtml } from "@/lib/deliveryNote";

export interface DeliveryNotePreviewProps {
  open: boolean;
  /** 议题标题（用于打印窗口的文档标题） */
  title: string;
  markdown: string;
  fileName: string;
  onClose: () => void;
}

/** 复制到剪贴板：优先 Clipboard API；不可用（http/旧浏览器）时退回隐藏 textarea。 */
async function copyText(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* 继续走 textarea 兜底 */
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "true");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

export function DeliveryNotePreview({ open, title, markdown, fileName, onClose }: DeliveryNotePreviewProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const close = useCallback(() => {
    setNotice(null);
    onClose();
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    returnFocusRef.current = document.activeElement as HTMLElement | null;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      close();
    };
    window.addEventListener("keydown", onKey);
    const timer = window.setTimeout(() => dialogRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
      const previous = returnFocusRef.current;
      if (previous && typeof previous.focus === "function" && previous.isConnected) {
        previous.focus();
      }
      returnFocusRef.current = null;
    };
  }, [open, close]);

  if (!open) return null;

  const handleDownload = () => {
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = fileName;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    setNotice("已开始下载交付单");
  };

  const handleCopy = async () => {
    const ok = await copyText(markdown);
    setNotice(ok ? "已复制到剪贴板，可以直接粘贴到文档或聊天里" : "复制失败，请改用下载或打印");
  };

  const handlePrint = () => {
    const target = window.open("", "_blank", "noopener,noreferrer,width=900,height=1100");
    if (!target) {
      setNotice("浏览器拦截了打印窗口，请允许弹出窗口后重试");
      return;
    }
    target.document.open();
    target.document.write(buildDeliveryNotePrintHtml(title, markdown));
    target.document.close();
    target.focus();
    window.setTimeout(() => {
      try {
        target.print();
      } catch {
        /* 用户取消了打印；新窗口仍保留，可手动打印 */
      }
    }, 120);
    setNotice("已打开打印窗口，可另存为 PDF");
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[rgba(4,6,9,0.72)] p-4 backdrop-blur-sm sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-label="交付单预览"
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="solid relative flex h-[86vh] w-full max-w-[880px] flex-col overflow-hidden outline-none"
      >
        <div className="flex items-center justify-between gap-4 border-b border-[rgba(255,255,255,0.10)] px-5 py-4">
          <div className="min-w-0">
            <p className="text-[15px] text-[var(--v-t1)]">交付单预览</p>
            <p className="mono mt-0.5 truncate text-[13px] text-[var(--v-t4)]">{fileName}</p>
          </div>
          <button type="button" className={BTN_SECONDARY} onClick={close} aria-label="关闭交付单预览">
            关闭
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto px-5 py-4">
          <pre className="mono whitespace-pre-wrap break-words text-[13px] leading-[1.75] text-[var(--v-t2)]">
            {markdown}
          </pre>
        </div>
        <div className="border-t border-[rgba(255,255,255,0.10)] px-5 py-4">
          {notice ? <p className="mb-3 text-[13px] text-[var(--v-t3)]" role="status">{notice}</p> : null}
          <div className="flex flex-wrap gap-2">
            <button type="button" className={BTN_PRIMARY} onClick={handleCopy}>
              复制 Markdown
            </button>
            <button type="button" className={BTN_SECONDARY} onClick={handleDownload}>
              下载 .md
            </button>
            <button type="button" className={BTN_SECONDARY} onClick={handlePrint}>
              打印 / 另存为 PDF
            </button>
            <button type="button" className={BTN_SECONDARY} onClick={close}>
              回到闭环
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
