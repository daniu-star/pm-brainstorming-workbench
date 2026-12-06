"use client";

import { apiUrl } from "@/lib/api";

function speakLocally(text: string): () => void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    throw new Error("当前浏览器不支持本地语音合成");
  }

  const synth = window.speechSynthesis;
  const utterance = new SpeechSynthesisUtterance(text);
  const zhVoice = synth
    .getVoices()
    .find((voice) => voice.lang.toLowerCase().startsWith("zh"));
  if (zhVoice) utterance.voice = zhVoice;
  utterance.lang = zhVoice?.lang ?? "zh-CN";
  utterance.rate = 1;
  utterance.pitch = 1;

  const cleanup = () => {
    synth.cancel();
  };

  synth.cancel();
  synth.speak(utterance);
  return cleanup;
}

export async function playTTS(text: string): Promise<() => void> {
  let aborted = false;

  const res = await fetch(apiUrl("/api/voice/tts"), {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });

  if (!res.ok || aborted) {
    // 服务端没有可用的 TTS provider 时退回浏览器本地合成（Windows 上有 zh-CN 系统音色）。
    return speakLocally(text);
  }

  const blob = await res.blob();
  if (aborted) return () => {};

  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);

  const cleanup = () => {
    audio.pause();
    audio.src = "";
    URL.revokeObjectURL(url);
  };

  audio.onended = cleanup;
  audio.onerror = cleanup;

  try {
    await audio.play();
  } catch (error) {
    // B084：主动 cleanup 释放资源；AbortError（被新播放/暂停打断）静默处理
    cleanup();
    if (error instanceof DOMException && error.name === "AbortError") {
      return () => {};
    }
    throw error;
  }

  return cleanup;
}
