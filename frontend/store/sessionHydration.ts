/**
 * 会话 Store 的加载簇：产品状态 / 画布 / 消息分页 / 审计 / 闭环快照。
 *
 * 从 sessionStore.ts 抽出（rubric B 维单文件行数）。这里只做「拉数据 + 写回 Store」，
 * 不持有 React 状态；`set`/`get` 与内部辅助函数由 Store 注入。
 */

import {
  errorMessage,
  getAudit,
  getCanvas,
  getLoop,
  getMessage as apiGetMessage,
  getProductState,
  getSession,
  isApiError,
  listMessages,
} from "@/lib/api";
import type {
  AuditSnapshot,
  MessageView,
  ProductState,
  SessionView,
} from "@/lib/contracts.generated";
import { shouldRefetchCanvas } from "@/lib/stateGuards";
import { normalizeLoopSnapshot } from "@/lib/loopView";
import { acceptProductVersion, type SessionGuard } from "@/lib/stateGuards";
import { mapV2Phase, type CanvasState, type CanvasStatus, type SessionState } from "./sessionModel";

export interface SessionHydrationDeps {
  set: (partial: Partial<SessionState> | ((state: SessionState) => Partial<SessionState>)) => void;
  get: () => SessionState;
  capture: () => SessionGuard;
  assertCurrent: (captured: SessionGuard) => boolean;
  pushWarning: (warning: string | null | undefined) => void;
  clearWarningsMatching: (match: (warning: string) => boolean) => void;
  mergeMessages: (sessionId: string, incoming: MessageView[]) => void;
  minMessageSeq: (views: readonly MessageView[]) => number | null;
}

// ---- 消息补齐失败态（P1-3） -------------------------------------------------- //
//
// 旧实现 `catch {}` 把首屏消息拉取失败吞掉：弱网时用户看到的是「空会话」，
// 没有任何提示，也不会重试。会话页通过下面这组模块级订阅读到失败态并渲染错误条。
// 选择模块级而不是给 SessionState 加字段：sessionModel/sessionStore 不在本轮文件
// 范围内，且失败态只需会话页这一处消费。

type MessagesErrorListener = () => void;

const messagesErrors = new Map<string, string>();
const messagesErrorListeners = new Set<MessagesErrorListener>();
/** 当前 store 实例的「重试」入口（createSessionHydration 时注册）。 */
let activeRetryHandler: ((sessionId: string) => Promise<boolean>) | null = null;

function emitMessagesError(): void {
  messagesErrorListeners.forEach((listener) => listener());
}

function setMessagesError(sessionId: string, message: string): void {
  if (messagesErrors.get(sessionId) === message) return;
  messagesErrors.set(sessionId, message);
  emitMessagesError();
}

function clearMessagesError(sessionId: string): void {
  if (!messagesErrors.has(sessionId)) return;
  messagesErrors.delete(sessionId);
  emitMessagesError();
}

/** 某会话首屏消息是否补齐失败；失败时返回给用户看的文案。 */
export function getMessagesError(sessionId: string | null | undefined): string | null {
  if (!sessionId) return null;
  return messagesErrors.get(sessionId) ?? null;
}

export function subscribeMessagesError(listener: MessagesErrorListener): () => void {
  messagesErrorListeners.add(listener);
  return () => {
    messagesErrorListeners.delete(listener);
  };
}

/**
 * 重新拉取当前会话最新一页消息（首屏失败后的「重试」按钮）。
 * 返回是否成功；失败文案会重新写入 getMessagesError。
 */
export async function retryHydrateMessages(sessionId: string): Promise<boolean> {
  if (!activeRetryHandler) return false;
  return activeRetryHandler(sessionId);
}

export function createSessionHydration(deps: SessionHydrationDeps) {
  const {
    set,
    get,
    capture,
    assertCurrent,
    pushWarning,
    clearWarningsMatching,
    mergeMessages,
    minMessageSeq,
  } = deps;
  void capture;

  // ---- 画布请求序号（P1-8） ---------------------------------------------- //
  // 版本单调只处理「响应比当前画布旧」；两个同版本请求乱序返回时，先到的旧响应
  // 仍可能把 canvasLoading 提前置 false / 覆盖投影。这里给每次 refreshCanvas 编号，
  // 只有最新一次请求有权写回画布与加载态。
  let latestCanvasRequestId = 0;

  // ---- 产品状态 / 画布 ---------------------------------------------------- //

  async function refreshCanvas(productVersion?: number): Promise<boolean> {
    const state = get();
    const sessionId = state.currentSessionId;
    if (!sessionId) return false;
    const captured: SessionGuard = { sessionId, generation: state.generation };
    const requestId = ++latestCanvasRequestId;
    const isLatestRequest = () => requestId === latestCanvasRequestId;
    // 版本 0 不是合法产品版本（服务端从 1 起），当成「未知」处理：否则会拼出
    // product_version=0 触发后端 400，画布重试永久失败（QA 第 5 轮 P1）。
    const pickVersion = (...candidates: Array<number | null | undefined>): number | undefined => {
      for (const candidate of candidates) {
        if (typeof candidate === "number" && Number.isFinite(candidate) && candidate > 0) {
          return candidate;
        }
      }
      return undefined;
    };
    const version = pickVersion(
      productVersion,
      state.productVersion,
      state.sessionView?.current_product_version,
    );

    set((current) => ({
      canvas: {
        projection: current.canvas?.projection ?? null,
        productVersion: current.canvas?.productVersion ?? null,
        status: "generating" as CanvasStatus,
        error: null,
      },
      canvasLoading: true,
      isGeneratingCanvas: true,
    }));

    try {
      const projection = await getCanvas(sessionId, version);
      if (!isLatestRequest()) return false;
      if (!assertCurrent(captured)) {
        // 过期请求：同会话（generation 变化）时复位加载态；跨会话交给新会话自己的加载流程
        if (get().currentSessionId === captured.sessionId && isLatestRequest()) {
          set({ canvasLoading: false, isGeneratingCanvas: false });
        }
        return false;
      }
      const previousVersion = get().canvas?.productVersion ?? 0;
      if (projection.product_version < previousVersion) {
        pushWarning(`丢弃旧画布版本 ${projection.product_version}（当前 ${previousVersion}）`);
        // 丢弃旧投影后必须退出 generating：否则 CanvasPanel 徽标永久停在「生成中」，重试入口也被隐藏（DX-03）
        set((current) => ({
          canvas: {
            projection: current.canvas?.projection ?? null,
            productVersion: current.canvas?.productVersion ?? null,
            status: current.canvas?.projection ? "stale" : "error",
            error: "画布版本落后于当前投影，已丢弃本次结果",
          },
          canvasLoading: false,
          isGeneratingCanvas: false,
        }));
        return false;
      }
      const nextCanvas: CanvasState = {
        projection,
        productVersion: projection.product_version,
        status: "latest",
        error: null,
      };
      set((current) => ({
        canvas: nextCanvas,
        canvases: { ...current.canvases, [sessionId]: nextCanvas },
        isGeneratingCanvas: false,
        canvasLoading: false,
      }));
      // 刷新成功：清掉与画布相关的旧告警，琥珀条不应继续挂旧错误（FE-05）
      clearWarningsMatching(
        (warning) =>
          warning.startsWith("丢弃旧画布版本") ||
          warning.startsWith("画布加载失败") ||
          warning.startsWith("忽略非法 product_version"),
      );
      return true;
    } catch (error) {
      if (!isLatestRequest()) return false;
      if (!assertCurrent(captured)) {
        // 过期请求：同会话时复位加载态，避免 loading 卡死
        if (get().currentSessionId === captured.sessionId && isLatestRequest()) {
          set({ canvasLoading: false, isGeneratingCanvas: false });
        }
        return false;
      }
      const message = errorMessage(error);
      set((current) => {
        const failedCanvas: CanvasState = {
          projection: current.canvas?.projection ?? null,
          productVersion: current.canvas?.productVersion ?? null,
          status: "error",
          error: message,
        };
        return {
          canvas: failedCanvas,
          canvases: { ...current.canvases, [sessionId]: failedCanvas },
          isGeneratingCanvas: false,
          canvasLoading: false,
        };
      });
      pushWarning(`画布加载失败：${message}`);
      return false;
    }
  }

  async function hydrateProductAndCanvas(
    sessionId: string,
    captured: SessionGuard,
    hints: { productVersion?: number; canvasVersion?: number } = {}
  ): Promise<void> {
    let productState: ProductState | null = null;
    try {
      productState = await getProductState(sessionId);
    } catch {
      // 产品状态可能是空的（新会话），不阻塞主流程
    }
    if (!assertCurrent(captured)) return;

    let canvasVersion = hints.canvasVersion ?? hints.productVersion;
    if (productState) {
      // 版本门限用「本会话基线」：切会话后全局 productVersion 已被重置，
      // 不能拿上一个会话的版本号把新会话的合法快照当旧版本丢弃。
      const baselineVersion = get().productStates[sessionId]?.version ?? 0;
      const acceptance = acceptProductVersion(baselineVersion, productState.version);
      if (acceptance.accepted) {
        set((state) => ({
          productState,
          productVersion: acceptance.version,
          productStates: { ...state.productStates, [sessionId]: productState as ProductState },
        }));
        canvasVersion = acceptance.version;
        clearWarningsMatching((warning) => warning.startsWith("丢弃旧版本 product_version"));
      } else {
        pushWarning(acceptance.warning);
      }
    }

    if (!shouldRefetchCanvas(get().canvas?.productVersion ?? null, Number(canvasVersion ?? 0))) {
      return;
    }
    await refreshCanvas(canvasVersion);
  }

  async function hydrateProductStateOnly(sessionId: string, version: number): Promise<void> {
    try {
      const state = await getProductState(sessionId, version);
      if (get().currentSessionId !== sessionId) return;
      const acceptance = acceptProductVersion(get().productVersion, state.version);
      if (!acceptance.accepted) {
        pushWarning(acceptance.warning);
        return;
      }
      set((current) => ({
        productState: state,
        productVersion: acceptance.version,
        productStates: { ...current.productStates, [sessionId]: state },
      }));
      clearWarningsMatching((warning) => warning.startsWith("丢弃旧版本 product_version"));
    } catch {
      // 产品状态刷新失败：保留版本号，画布徽标会提示重试
    }
  }

  async function hydrateMessages(sessionId: string, captured: SessionGuard): Promise<void> {
    try {
      const page = await listMessages(sessionId, { limit: 100 });
      if (!assertCurrent(captured)) return;
      mergeMessages(sessionId, page.items ?? []);
      if (!assertCurrent(captured)) return;
      set((state) => {
        const earliest = minMessageSeq(state.messagesBySession[sessionId] ?? []);
        const previous = state.messagePages[sessionId];
        const nextBefore = page.next_before_seq ?? null;
        // 刷新会重新拉最新一页：不能把已加载更早的游标推回最新页
        const beforeSeq =
          nextBefore === null
            ? previous?.beforeSeq ?? null
            : previous?.beforeSeq != null
              ? Math.min(previous.beforeSeq, nextBefore)
              : nextBefore;
        return {
          messagePages: {
            ...state.messagePages,
            [sessionId]: {
              hasEarlier: beforeSeq !== null && earliest !== null && earliest > 1,
              beforeSeq,
              earliestSeq: earliest,
            },
          },
        };
      });
      clearMessagesError(sessionId);
    } catch (error) {
      // 首屏消息拉取失败不再是静默空会话：记录可重试的失败态（P1-3），
      // 由会话页渲染错误条 + 「重试」，成功路径完全不变。
      if (get().currentSessionId === sessionId) {
        setMessagesError(sessionId, errorMessage(error) || "消息加载失败，请重试");
      }
    }
  }

  async function hydrateAudit(auditId: string, captured: SessionGuard): Promise<boolean> {
    if (!auditId) return false;
    try {
      const audit = await getAudit(auditId);
      if (!assertCurrent(captured)) return false;
      set((state) => ({
        audits: { ...state.audits, [audit.id]: audit },
        auditErrors: { ...state.auditErrors, [auditId]: null, [audit.id]: null },
      }));
      return true;
    } catch (error) {
      if (!assertCurrent(captured)) return false;
      set((state) => ({
        auditErrors: {
          ...state.auditErrors,
          [auditId]: {
            message: errorMessage(error),
            notFound: isApiError(error) && error.status === 404,
          },
        },
      }));
      return false;
    }
  }

  async function fetchLoop(loopId: string, captured: SessionGuard): Promise<boolean> {
    if (!loopId) return false;
    try {
      const snapshot = normalizeLoopSnapshot(await getLoop(loopId));
      if (!assertCurrent(captured)) return false;
      if (!snapshot) {
        set((state) => ({
          loopLoading: false,
          loopErrors: {
            ...state.loopErrors,
            [loopId]: { message: "闭环数据解析失败，请稍后重试", notFound: false },
          },
        }));
        return false;
      }
      get().hydrateLoop(snapshot);
      return true;
    } catch (error) {
      if (!assertCurrent(captured)) return false;
      set((state) => ({
        loopLoading: false,
        loopErrors: {
          ...state.loopErrors,
          [loopId]: {
            message: errorMessage(error),
            notFound: isApiError(error) && error.status === 404,
          },
        },
      }));
      return false;
    }
  }

  async function refreshMessage(messageId: string, sessionId: string): Promise<void> {
    try {
      const view = await apiGetMessage(messageId);
      if (get().currentSessionId !== sessionId) return;
      mergeMessages(sessionId, [view]);
    } catch {
      // 消息补拉失败：保留流式占位内容
    }
  }

  // 把本实例的「重试首屏消息」入口注册给会话页使用（模块级，避免改 store 类型）。
  registerMessagesRetryHandler(async (sessionId: string) => {
    if (!sessionId || get().currentSessionId !== sessionId) return false;
    await hydrateMessages(sessionId, capture());
    return getMessagesError(sessionId) === null;
  });

  return {
    refreshCanvas,
    hydrateProductAndCanvas,
    hydrateProductStateOnly,
    hydrateMessages,
    hydrateAudit,
    fetchLoop,
    refreshMessage,
  };
}

/** 注册当前 store 实例的「重试首屏消息」入口（createSessionHydration 内自动调用一次）。 */
export function registerMessagesRetryHandler(
  handler: ((sessionId: string) => Promise<boolean>) | null
): void {
  activeRetryHandler = handler;
}
