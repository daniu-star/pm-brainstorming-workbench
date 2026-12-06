import Link from "next/link";
import { BrainIcon } from "@/components/icons";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-[var(--v-bg)] bg-mesh px-6 text-center">
      <div className="flex size-14 items-center justify-center rounded-[12px] border border-[rgba(84,217,234,0.3)] bg-[rgba(78,143,168,0.1)] text-[color:var(--v-teal-lit)]">
        <BrainIcon size={26} />
      </div>
      <h1 className="mt-6 text-3xl font-semibold text-[color:var(--v-t1)]">页面不存在</h1>
      <p className="mt-3 max-w-sm text-sm leading-6 text-[color:var(--v-t3)]">
        你访问的页面可能已被移除、重命名，或地址输入有误。
      </p>
      <Link
        href="/"
        className="mt-8 inline-flex h-11 items-center rounded-lg bg-[var(--v-teal)] px-6 text-sm font-semibold text-[var(--v-bg)] transition-opacity hover:opacity-90"
      >
        返回首页
      </Link>
    </main>
  );
}
