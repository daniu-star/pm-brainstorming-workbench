import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { AuthGate } from "@/components/auth/AuthGate";
import { AuthDialogHost } from "@/components/auth/AuthDialogHost";
import { ConnectionBanner } from "@/components/system/ConnectionBanner";
import { LlmConfigGate } from "@/components/llm/LlmConfigGate";
import { CursorAura } from "@/components/motion/CursorAura";
import { ToastProvider } from "@/components/Toast";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: "产品脑暴工作台｜写下决定之前，先把这件事审清楚",
  description: "八位专家同台推演，六维审计逐题追问，结论保留出处。",
  icons: {
    icon: [{ url: "/logo/mark.svg", type: "image/svg+xml" }],
    apple: [{ url: "/logo/mark.svg" }],
  },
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
          <CursorAura />
        </ToastProvider>
      </body>
    </html>
  );
}
