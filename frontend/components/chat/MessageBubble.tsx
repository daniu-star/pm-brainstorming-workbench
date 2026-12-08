"use client";

import type { Message } from "@/lib/types";
import { ROLE_MAP } from "@/lib/types";
import ReactMarkdown from "react-markdown";
import { getRoleAvatar, getRoleAvatarSrc } from "@/components/icons";
import { AiGeneratedBadge } from "@/components/common/AiGeneratedBadge";

interface Props {
  message: Message;
  isStreaming?: boolean;
}

export function MessageBubble({ message, isStreaming }: Props) {
  const isUser = message.role === "user";
  const roleName = message.role_name;
  const roleInfo = roleName ? ROLE_MAP[roleName] : null;

  if (isUser) {
    // User message - right aligned, green-ish (like WeChat)
    return (
      <div className="msg-enter flex justify-end mb-4">
        <div className="max-w-[75%]">
          <div className="bg-[rgba(48,107,127,0.25)] border border-[rgba(78,143,168,0.20)] rounded-[4px] rounded-br-md px-4 py-2.5">
            <p className="text-[15px] leading-[1.75] text-[color:var(--v-t2)] whitespace-pre-wrap">
              {message.content}
            </p>
          </div>
        </div>
      </div>
    );
  }

  // Interviewer special styling
  if (roleName === "interviewer" || roleName === "AI面试官") {
    return (
      <div className="msg-enter flex gap-3 mb-4">
        <div className="w-9 h-9 rounded-full border border-[rgba(196,87,74,0.3)] flex items-center justify-center shrink-0 mt-0.5 overflow-hidden">
          <img src={getRoleAvatarSrc(roleName)} alt="AI 面试官" loading="lazy" className="w-full h-full object-cover" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold text-[color:var(--v-danger)]">AI 面试官</span>
            <span className="text-[15px] text-[color:var(--v-t3)]">压力测试中</span>
            <AiGeneratedBadge title="面试官提问由模型生成，回答前请自行判断" />
          </div>
          <div className={`bg-[rgba(196,87,74,0.5)] border border-[rgba(196,87,74,0.15)] rounded-[4px] rounded-tl-sm px-4 py-2.5 ${isStreaming ? "streaming-cursor" : ""}`}>
            <div className="msg-body max-w-none text-[color:var(--v-t2)]">
              <ReactMarkdown>{message.content}</ReactMarkdown>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Agent role message - group chat style
  return (
    <div className="msg-enter flex gap-3 mb-4">
      {/* Avatar：8 位角色用实拍头像，外圈用角色色做细环，不再用描边卡片 */}
      <div
        className="mt-0.5 h-10 w-10 shrink-0 overflow-hidden rounded-full"
        style={{ boxShadow: `0 0 0 1.5px ${roleInfo?.color || "#52525b"}55` }}
      >
        {roleName ? (
          <img
            src={getRoleAvatarSrc(roleName)}
            alt={roleInfo?.name || roleName}
            width={40}
            height={40}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <span className="flex h-full w-full items-center justify-center text-[color:var(--v-t3)]">?</span>
        )}
      </div>

      {/* Message body */}
      <div className="min-w-0 flex-1">
        {/* 角色名 + 来源标记，一行解决，避免每条消息多出一行 */}
        <div className="mb-1 flex items-center gap-2">
          <span
            className="text-[13px] font-semibold leading-none"
            style={{ color: roleInfo?.color || "#a1a1aa" }}
          >
            {roleInfo?.name || roleName || "未知角色"}
          </span>
          <AiGeneratedBadge />
        </div>

        {/* 气泡：改用更宽的引线式容器（左侧 2px 色条），而不是又一圈描边卡 */}
        <div
          className={`rounded-[10px] bg-[var(--v-card)] py-2.5 pl-3 pr-4 ${isStreaming ? "streaming-cursor" : ""}`}
          style={{ borderLeft: `2px solid ${roleInfo?.color || "#52525b"}66` }}
        >
          <div className="msg-body max-w-none text-[15px] leading-[1.78] text-[color:var(--v-t2)]">
            <ReactMarkdown>{message.content}</ReactMarkdown>
          </div>
        </div>
      </div>
    </div>
  );
}
