"use client";

/**
 * 一轮讨论的折叠卡。
 *
 * 八位专家同一轮会连续产出 8 条消息，平铺在对话流里会把「输入框」和「本轮结论」
 * 都挤出视口。这里把同一 run 的脑暴消息收成一张卡：默认只显示发言人、条数与一句开头，
 * 需要读原文时再展开。展开后仍是原来的消息气泡，不改任何消息内容与顺序。
 */
import { useState } from "react";
import { MessageBubble } from "./MessageBubble";
import { getRoleAvatarSrc } from "@/components/icons";
import type { Message } from "@/lib/types";

export interface RoundItem {
  key: string;
  message: Message;
  roleCode?: string;
}

function speakerLabel(roleCode: string | undefined): string {
  return roleCode ?? "";
}

export function DiscussionRound({
  roundNumber,
  items,
  live = false,
}: {
  roundNumber: number;
  items: readonly RoundItem[];
  live?: boolean;
}) {
  const [open, setOpen] = useState(live);
  const speakers = items.map((item) => item.roleCode).filter((code): code is string => Boolean(code));
  const uniqueSpeakers = Array.from(new Set(speakers));
  const lead = items[0]?.message.content?.trim() ?? "";
  const preview = lead.length > 96 ? `${lead.slice(0, 96)}…` : lead;

  return (
    <section
      className="rounded-[12px] border border-[color:var(--v-line)] bg-[var(--v-card-raised)]"
      aria-label={`第 ${roundNumber} 轮讨论`}
    >
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-start gap-3 rounded-[12px] px-3 py-2.5 text-left"
      >
        <span className="mt-0.5 shrink-0 rounded-full border border-[color:var(--v-line)] px-2 py-0.5 text-[11px] tabular-nums text-[color:var(--v-t3)]">
          {`第 ${roundNumber} 轮`}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5">
            {uniqueSpeakers.slice(0, 8).map((code) => (
              <img
                key={code}
                src={getRoleAvatarSrc(code)}
                alt=""
                loading="lazy"
                className="h-5 w-5 rounded-full border border-[color:var(--v-line)] object-cover"
                title={speakerLabel(code)}
              />
            ))}
            <span className="ml-1 text-[12px] tabular-nums text-[color:var(--v-t4)]">
              {`${items.length} 条发言`}
            </span>
            {live ? (
              <span className="ml-1 rounded-full border border-[rgba(78,143,168,0.4)] bg-[rgba(48,107,127,0.16)] px-1.5 text-[11px] leading-[1.4] text-[color:var(--v-teal-lit)]">
                进行中
              </span>
            ) : null}
          </span>
          {!open && preview ? (
            <span className="mt-1 line-clamp-2 block text-[13px] leading-relaxed text-[color:var(--v-t2)]">
              {preview}
            </span>
          ) : null}
        </span>
        <span className="mt-0.5 shrink-0 text-[12px] text-[color:var(--v-t3)]">
          {open ? "收起" : "展开"}
        </span>
      </button>
      {open ? (
        <div className="space-y-1 border-t border-[color:var(--v-line-soft)] px-2 pb-2 pt-2">
          {items.map((item) => (
            <MessageBubble key={item.key} message={item.message} />
          ))}
        </div>
      ) : null}
    </section>
  );
}
