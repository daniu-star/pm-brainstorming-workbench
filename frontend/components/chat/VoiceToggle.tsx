"use client";

interface VoiceToggleProps {
  mode: "voice" | "text";
  onChange: (mode: "voice" | "text") => void;
}

export function VoiceToggle({ mode, onChange }: VoiceToggleProps) {
  return (
    <div className="flex items-center rounded-lg border border-white/10 bg-[rgba(0,0,0,0.2)] p-0.5">
      <button type="button"
        onClick={() => onChange("text")}
        className={`flex min-h-[44px] min-w-[44px] items-center rounded-md px-3 py-1.5 text-xs transition-colors duration-150 ${
          mode === "text"
            ? "bg-[var(--v-teal)] text-[#031014]"
            : "text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
        }`}
        aria-label="文字输入模式"
        aria-pressed={mode === "text"}
      >
        文字
      </button>
      <button type="button"
        onClick={() => onChange("voice")}
        className={`flex min-h-[44px] min-w-[44px] items-center rounded-md px-3 py-1.5 text-xs transition-colors duration-150 ${
          mode === "voice"
            ? "bg-[var(--v-teal)] text-[#031014]"
            : "text-[color:var(--v-t3)] hover:text-[color:var(--v-t2)]"
        }`}
        aria-label="语音输入模式"
        aria-pressed={mode === "voice"}
      >
        语音
      </button>
    </div>
  );
}
