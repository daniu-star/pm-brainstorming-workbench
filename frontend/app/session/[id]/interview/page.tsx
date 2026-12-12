"use client";

import { useCallback, useEffect, useRef, useState, Suspense } from "react";
import { useRevealOnScroll, useSpotlight, useTilt } from "@/lib/interaction";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useSessionStore } from "@/store/sessionStore";
import { InterviewView } from "@/components/interview/InterviewView";
import { HistoryDrawer } from "@/components/HistoryDrawer";
import { ShieldIcon, VideoIcon } from "@/components/icons";
import { downloadBlob } from "@/lib/proctor-gaze/exportGazeFile";
import type { ProctorSession } from "@/lib/proctor-gaze/types";

/** B007：同意模式 —— camera = 摄像头面试，text = 仅文字面试 */
type ConsentMode = "camera" | "text";

const CONSENT_STORAGE_PREFIX = "interview_consent_";

function readStoredConsent(sessionId: string | null): ConsentMode | null {
  if (!sessionId || typeof window === "undefined") return null;
  try {
    const stored = window.sessionStorage.getItem(`${CONSENT_STORAGE_PREFIX}${sessionId}`);
    return stored === "camera" || stored === "text" ? stored : null;
  } catch {
    return null;
  }
}

function writeStoredConsent(sessionId: string | null, mode: ConsentMode) {
  if (!sessionId || typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(`${CONSENT_STORAGE_PREFIX}${sessionId}`, mode);
  } catch {
    // sessionStorage 不可用时静默降级（每次进入重新确认）
  }
}

function InterviewContent() {
  const params = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const isPreview = searchParams.get("preview") === "1";
  const { sessionId, loadSession, startInterview, isHistoryOpen, toggleHistory } =
    useSessionStore();
  const v2Phase = useSessionStore((state) => state.v2Phase);
  const sessionView = useSessionStore((state) => state.sessionView);
  const sendCommand = useSessionStore((state) => state.sendCommand);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  // B007：同意状态（sessionStorage 持久，刷新不重复弹窗）
  const [consent, setConsent] = useState<ConsentMode | null>(null);
  const [consentChecked, setConsentChecked] = useState(false);
  // 六种交互：告知卡做聚光 + 微倾，三段说明进入视口渐显。
  const consentCardRef = useRef<HTMLDivElement | null>(null);
  useSpotlight<HTMLDivElement>(0.14, consentCardRef);
  useTilt<HTMLDivElement>(2.2, consentCardRef);
  useRevealOnScroll();
  // B048：摄像头失败后可降级隐藏摄像头区域
  const [cameraEnabled, setCameraEnabled] = useState(false);
  const triggeredRef = useRef(false);
  // B041：由 InterviewCamera 暴露的监考会话（结束面试时导出）
  const proctorSessionRef = useRef<ProctorSession | null>(null);

  useEffect(() => {
    const id = params?.id as string;
    if (id) {
      loadSession(id)
        .then(() => setLoading(false))
        .catch((err) => {
          setLoadError(err instanceof Error ? err.message : "加载会话失败");
          setLoading(false);
        });
    }
  }, [params?.id]);

  // B007：加载完成后读取已存储的同意状态
  useEffect(() => {
    if (loading) return;
    setConsent(readStoredConsent(sessionId));
    setConsentChecked(true);
  }, [loading, sessionId]);

  // B007：仅当用户已做出选择（本次或此前存储）后才自动开始一次面试
  useEffect(() => {
    if (!loading && sessionId && consent && !triggeredRef.current && !isPreview) {
      triggeredRef.current = true;
      startInterview();
    }
  }, [loading, sessionId, consent, startInterview, isPreview]);

  // 摄像头渲染条件：用户同意摄像头模式（预览模式不启动摄像头）
  useEffect(() => {
    setCameraEnabled(!isPreview && consent === "camera");
  }, [consent, isPreview]);

  const chooseConsent = useCallback(
    (mode: ConsentMode) => {
      writeStoredConsent(sessionId, mode);
      setConsent(mode);
    },
    [sessionId],
  );

  const handleProctorSession = useCallback((session: ProctorSession | null) => {
    proctorSessionRef.current = session;
  }, []);

  const handleSkipCamera = useCallback(() => setCameraEnabled(false), []);

  // B041/B087：结束面试——先结束审计（派发 end_audit 让后端收尾并生成报告，
  // 回执里的收尾 Run 由 store 订阅），再导出监考数据（本地落盘）后返回工作台
  const handleEndInterview = useCallback(() => {
    const session = proctorSessionRef.current;
    if (session) {
      const ts = Date.now();
      try {
        downloadBlob(session.exportGazeFile(), `gaze_${sessionId ?? "unknown"}_${ts}.jsonl`);
        downloadBlob(session.exportEvents(), `events_${sessionId ?? "unknown"}_${ts}.jsonl`);
      } catch {
        // 导出失败不阻断退出流程
      }
      try {
        session.stop();
      } catch {
        // 已在卸载路径兜底停止
      }
      proctorSessionRef.current = null;
    }
    // 只有审计进行中才需要结束审计（audit_completed 下无需再结束）
    const auditId = sessionView?.current_audit_id ?? null;
    if (v2Phase === "auditing" && auditId) {
      void sendCommand(
        "end_audit",
        { audit_id: auditId },
        { expectedSessionVersion: sessionView?.session_version ?? null }
      ).catch(() => undefined);
    }
    router.push(sessionId ? `/session/${sessionId}` : "/");
  }, [router, sessionId, v2Phase, sessionView, sendCommand]);

  if (loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center">
        <div className="flex items-center gap-3 text-[15px] text-[var(--v-t3)]">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-[rgba(255,255,255,0.16)] border-t-[var(--v-amber-2)]" />
          正在准备面试…
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="relative isolate flex min-h-dvh items-center justify-center px-6">
        <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
          <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-audit.jpg')" }} />
          <div className="plate-scrim" />
          <div className="absolute inset-0 bg-[radial-gradient(900px_620px_at_0%_0%,rgba(6,9,13,0.88),transparent_64%)]" />
        </div>
        <div className="max-w-[420px]">
          <p className="mono text-[13px] tracking-[0.14em] text-[var(--v-amber)]">INTERVIEW</p>
          <h1 className="serif mt-3 text-[34px] leading-[1.24]">面试页没有加载起来</h1>
          <p className="mt-3 text-[15px] leading-[1.78] text-[var(--v-t3)]">{loadError}</p>
          <a href="/" className="v-btn v-btn-line mt-6 inline-flex">返回首页</a>
        </div>
      </div>
    );
  }

  // B007：未做出同意选择前，先渲染告知卡片（预览模式/无会话除外）
  if (!consent && !isPreview && consentChecked && sessionId) {
    return (
      <main id="main-content" className="relative isolate flex min-h-dvh items-center px-6 py-16">
        <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10">
          <div className="plate" style={{ backgroundImage: "url('/media/v24/plate-audit.jpg')" }} />
          <div className="plate-scrim" />
          <div className="absolute inset-0 bg-[radial-gradient(900px_620px_at_0%_0%,rgba(6,9,13,0.88),transparent_64%)]" />
        </div>
        <div className="mx-auto max-w-[620px]">
          <div ref={consentCardRef} data-tilt className="glass glass--text spot-card rounded-[4px] p-8 sm:p-10">
            <div className="mb-6 flex items-center gap-4">
              <span className="flex size-11 shrink-0 items-center justify-center rounded-[6px] bg-[rgba(224,135,37,0.14)] text-[color:var(--v-amber-lit)]">
                <VideoIcon size={20} />
              </span>
              <div>
                <h1 className="serif text-[24px] leading-[1.24] text-[color:var(--v-t1)]">面试监考告知与同意</h1>
                <p className="mt-1 text-[13px] text-[color:var(--v-t3)]">开始前读完这三段</p>
              </div>
            </div>

            <div data-reveal className="space-y-6 border-t border-[rgba(255,255,255,0.12)] pt-5 text-[15px] leading-[1.92] text-[color:var(--v-t2)]">
              <p>
                为辅助产品方案审计，你可以选择开启摄像头面试。开启后，将在你的浏览器本地分析以下信息：
              </p>
              <ul className="space-y-2 pl-1 text-[13px] leading-[1.9] text-[color:var(--v-t3)]">
                <li>· 人脸关键点（478 点，用于检测是否有人脸、是否多人入镜）</li>
                <li>· 头部姿态（俯仰 / 偏转角度）</li>
                <li>· 视线方向（基于虹膜位置的视线偏离估计）</li>
              </ul>
              <p className="flex items-start gap-2 text-[color:var(--v-t3)]">
                <ShieldIcon size={14} className="mt-0.5 shrink-0 text-[color:var(--v-sage)]" />
                <span>
                  所有分析均在本地浏览器完成，不会上传任何视频或人脸数据；仅在结束面试时可导出本地审计文件，且仅用于面试辅助审计。
                </span>
              </p>
              <p className="text-[color:var(--v-t3)]">不同意开启摄像头也可继续仅文字面试，不影响审计流程。</p>
            </div>

            <div data-reveal style={{ ["--reveal-delay" as string]: "120ms" }} className="mt-8 flex flex-col gap-3">
              <button type="button" onClick={() => chooseConsent("camera")} className="v-btn v-btn-paper w-full rounded-[2px]">
                同意并开启摄像头面试
              </button>
              <button type="button" onClick={() => chooseConsent("text")} className="v-btn v-btn-line w-full rounded-[2px] text-[color:var(--v-t3)]">
                仅文字面试（不开摄像头）
              </button>
            </div>
          </div>
        </div>
      </main>
    );
  }

  return (
    <>
      <InterviewView
        showCamera={cameraEnabled}
        onSkipCamera={handleSkipCamera}
        onProctorSession={handleProctorSession}
        onEndInterview={handleEndInterview}
      />
      <HistoryDrawer isOpen={isHistoryOpen} onClose={toggleHistory} />
    </>
  );
}

export default function InterviewPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-dvh items-center justify-center">
          <div className="h-9 w-9 animate-spin rounded-full border-2 border-[rgba(255,255,255,0.14)] border-t-[var(--v-amber-2)]" />
        </div>
      }
    >
      <InterviewContent />
    </Suspense>
  );
}
