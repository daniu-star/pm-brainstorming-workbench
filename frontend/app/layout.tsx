import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { AuthGate } from "@/components/auth/AuthGate";
import { AuthDialogHost } from "@/components/auth/AuthDialogHost";
import { ConnectionBanner } from "@/components/system/ConnectionBanner";
import { LlmConfigGate } from "@/components/llm/LlmConfigGate";
import { CursorSpotlight } from "@/components/motion/CursorSpotlight";
import { ToastProvider } from "@/components/Toast";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: "PM Brainstorm｜产品决策智能工作台",
  description: "为产品经理打造的 AI 多角色推演、可视化画布与六维审计系统。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" className={inter.variable}>
      <head>
        <link
          rel="preload"
          href="/fonts/NotoSansSC-400.subset.woff2"
          as="font"
          type="font/woff2"
          crossOrigin="anonymous"
        />
        <link
          rel="preload"
          href="/fonts/NotoSerifSC-600.subset.woff2"
          as="font"
          type="font/woff2"
          crossOrigin="anonymous"
        />
      </head>
      <body className="min-h-dvh bg-transparent text-[color:var(--v-t2)] antialiased">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:top-2 focus:left-2 focus:px-3 focus:py-2 focus:bg-[var(--v-teal)] focus:text-[var(--v-bg)] focus:rounded"
        >
          跳到主要内容
        </a>
        <ToastProvider>
          <ConnectionBanner />
          <AuthGate>
            <LlmConfigGate>{children}</LlmConfigGate>
          </AuthGate>
          <AuthDialogHost />
          <CursorSpotlight />
        </ToastProvider>
      </body>
    </html>
  );
}
