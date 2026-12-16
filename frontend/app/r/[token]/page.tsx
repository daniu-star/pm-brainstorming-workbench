import type { Metadata } from "next";
import ReportPublicClient from "./ReportPublicClient";

/**
 * 公开报告页（/r/<token>）—— 服务端壳。
 *
 * 旧实现整页是 `"use client"`：页面只能继承 app/layout.tsx 的通用 title，
 * 分享链接发给别人时，链接预览/标签页里看到的是站点标题而不是「这份报告在审什么」
 * （评审 P1-5）。这里保持 URL、样式与错误文案完全不变，只把 metadata 提到服务端：
 * - `generateMetadata` 先取一次公开报告（只读白名单接口），拿议题/摘要拼 title + description；
 * - 取不到（token 失效、后端不可达、超时）时回退通用 metadata，**绝不抛错**；
 * - client 子组件仍按原逻辑 fetch/渲染，包含撤销/过期/格式异常三类文案。
 */

const SITE_NAME = "产品脑暴工作台";
const DEFAULT_TITLE = "六维审计报告｜产品脑暴工作台";
const DEFAULT_DESCRIPTION = "八位专家同台推演，六维审计逐题追问，结论保留出处。";
const DEFAULT_SITE_URL = "https://www.brainstorming.top";
const METADATA_TIMEOUT_MS = 2000;

/**
 * 解析服务端可直连的后端基址。
 *
 * 浏览器侧走同源 `/backend` rewrite；但服务端 fetch 不能用相对路径，
 * 必须拼出绝对地址。优先级：内部地址 → BACKEND_ORIGIN → 绝对 NEXT_PUBLIC_API_URL
 * → 站点域名 + 相对 API 前缀 → 站点域名 + `/backend`。
 */
function resolveServerApiBase(): string {
  const internal = (process.env.INTERNAL_API_BASE ?? "").trim();
  if (/^https?:\/\//i.test(internal)) return internal.replace(/\/+$/, "");

  const backendOrigin = (process.env.BACKEND_ORIGIN ?? "").trim();
  if (/^https?:\/\//i.test(backendOrigin)) return backendOrigin.replace(/\/+$/, "");

  const publicApi = (process.env.NEXT_PUBLIC_API_URL ?? "").trim();
  const publicSite = (process.env.NEXT_PUBLIC_SITE_URL ?? "").trim() || DEFAULT_SITE_URL;
  if (/^https?:\/\//i.test(publicApi)) return publicApi.replace(/\/+$/, "");
  if (publicApi.startsWith("/")) return `${publicSite.replace(/\/+$/, "")}${publicApi}`;

  return `${publicSite.replace(/\/+$/, "")}/backend`;
}

interface PublicReportPayload {
  problem_statement?: unknown;
  audit?: {
    status?: unknown;
    report?: {
      title?: unknown;
      summary?: unknown;
      topic?: unknown;
    } | null;
  } | null;
}

interface PublicReportMeta {
  title: string;
  description: string;
}

function firstText(...candidates: unknown[]): string {
  for (const candidate of candidates) {
    if (typeof candidate === "string" && candidate.trim()) return candidate.trim();
  }
  return "";
}

function clip(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max)}…`;
}

function buildMetadata(topic: string, summary: string, token?: string): Metadata {
  const title = topic ? `${clip(topic, 48)}｜六维审计报告` : DEFAULT_TITLE;
  const description = summary
    ? clip(summary, 120)
    : topic
      ? clip(`${topic}的六维审计报告：结论、证据与待补清单。`, 120)
      : DEFAULT_DESCRIPTION;
  const siteUrl = ((process.env.NEXT_PUBLIC_SITE_URL ?? "").trim() || DEFAULT_SITE_URL).replace(
    /\/+$/,
    ""
  );
  return {
    title,
    description,
    // 报告页是「带 token 的私密链接」：不把完整 URL 通过 Referer 泄漏给外部站点。
    referrer: "no-referrer",
    openGraph: {
      title,
      description,
      type: "article",
      siteName: SITE_NAME,
      url: token ? `${siteUrl}/r/${encodeURIComponent(token)}` : siteUrl,
    },
    twitter: {
      card: "summary",
      title,
      description,
    },
  };
}

async function fetchReportMeta(token: string): Promise<PublicReportMeta> {
  const base = resolveServerApiBase();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), METADATA_TIMEOUT_MS);
  try {
    const response = await fetch(
      `${base}/api/v2/public/reports/${encodeURIComponent(token)}`,
      { cache: "no-store", signal: controller.signal }
    );
    if (!response.ok) return { title: "", description: "" };
    const body = (await response.json()) as PublicReportPayload;
    const report = body?.audit?.report ?? null;
    const topic = firstText(body?.problem_statement, report?.topic, report?.title);
    const summary = firstText(report?.summary, report?.title);
    return { title: topic, description: summary };
  } catch {
    // 取不到就回退通用 metadata：分享链接失效时页面本身仍会显示错误文案。
    return { title: "", description: "" };
  } finally {
    clearTimeout(timer);
  }
}

export async function generateMetadata({
  params,
}: {
  params: { token?: string };
}): Promise<Metadata> {
  const token = typeof params?.token === "string" ? params.token : "";
  if (!token) return buildMetadata("", "");
  const meta = await fetchReportMeta(token);
  return buildMetadata(meta.title, meta.description, token);
}

export default function PublicReportPage({ params }: { params: { token?: string } }) {
  return <ReportPublicClient token={params?.token} />;
}
