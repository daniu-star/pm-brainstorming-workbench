"use client";

import { useEffect, useState } from "react";
import { toast } from "@/components/Toast";
import { errorMessage, isTransientFailure } from "@/lib/api";
import { clearBootstrapCache } from "@/lib/bootstrap";
import {
  deleteLlmConfig,
  getLlmConfig,
  saveLlmConfig,
  testLlmConfig,
  type LlmConfigView,
} from "@/lib/llmConfig";

const INPUT_CLASS =
  "v-field-line text-[15px]";

interface LlmConfigFormProps {
  /** 保存 / 清除成功后回调，调用方可以据此关闭强制弹窗。 */
  onSaved?: (view: LlmConfigView) => void;
}

export function LlmConfigForm({ onSaved }: LlmConfigFormProps) {
  const [view, setView] = useState<LlmConfigView | null>(null);
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [disableReasoning, setDisableReasoning] = useState(true);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // 读取次数：手动重试与「瞬时故障自动重试」都靠它触发下一次 effect。
  const [loadAttempt, setLoadAttempt] = useState(0);

  const retryLoad = (): void => {
    setLoadError(null);
    setBusy(true);
    setLoadAttempt((n) => n + 1);
  };

  useEffect(() => {
    let cancelled = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    getLlmConfig()
      .then((next) => {
        if (cancelled) return;
        setView(next);
        setBaseUrl(next.base_url || next.defaults.base_url);
        // 未配置过时用后端的默认值预填模型名：留空只有 placeholder，用户会以为已经填了。
        setModel(next.model || next.defaults.model || "");
        setDisableReasoning(next.disable_reasoning);
        setLoadError(null);
        setBusy(false);
      })
      .catch((err) => {
        if (cancelled) return;
        // 后端唤醒中 / 网关抖动：静默再试两次（2s、4s），都失败才把错误摆到用户眼前。
        if (loadAttempt < 2 && isTransientFailure(err)) {
          setStatus("后端可能正在唤醒，正在自动重试读取配置…");
          retryTimer = setTimeout(() => {
            if (!cancelled) setLoadAttempt((n) => n + 1);
          }, loadAttempt === 0 ? 2_000 : 4_000);
          return;
        }
        setStatus(null);
        setBusy(false);
        setLoadError(errorMessage(err));
      });

    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [loadAttempt]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    const trimmedKey = apiKey.trim();
    const trimmedModel = model.trim();
    // 服务端对空 model 只会回「请求参数有误」这种笼统提示，所以前端先拦住并说清是哪一项。
    if (!trimmedModel) {
      setStatus("请填写模型名称，例如 deepseek-flash（留空无法保存）");
      return;
    }
    if (!baseUrl.trim()) {
      setStatus("请填写接口地址，例如 https://api.deepseek.com/v1");
      return;
    }
    if (trimmedKey.length < 8) {
      setStatus("请粘贴完整的 API Key（至少 8 个字符）");
      return;
    }
    setBusy(true);
    setStatus("正在保存…");
    try {
      const saved = await saveLlmConfig({
        base_url: baseUrl.trim(),
        model: trimmedModel,
        api_key: trimmedKey,
        disable_reasoning: disableReasoning,
      });
      setView(saved);
      setApiKey("");
      // 保存成功即已变更服务端配置：先清缓存并通知闸门重新拉取，
      // 即使后面的连通性测试失败，也不能让闸门继续拿旧结果（评审 D2）。
      clearBootstrapCache();
      onSaved?.(saved);
      setStatus("已保存，正在用一次极小请求测试连通性…");
      const result = await testLlmConfig();
      setView(result.view);
      if (result.ok) {
        setStatus(
          `连通性正常：${result.model || saved.model} 回复「${result.reply || "ok"}」，耗时 ${result.elapsed_ms} ms`,
        );
        clearBootstrapCache();
        toast.success("模型配置已生效");
      } else {
        setStatus(`保存成功，但测试失败：${result.error || "未知错误"}`);
        toast.error("模型接口测试失败");
      }
    } catch (err) {
      setStatus(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    if (busy) return;
    if (!window.confirm("清除后需要重新填写才能继续使用，确定吗？")) return;
    setBusy(true);
    try {
      const next = await deleteLlmConfig();
      setView(next);
      setApiKey("");
      // 清除后配置已变回「未配置」，同样要通知闸门，下一次进入业务页会重新拦截。
      clearBootstrapCache();
      setStatus("已清除模型配置");
      onSaved?.(next);
    } catch (err) {
      setStatus(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  // 第 42 批：读取期间以前直接渲染空表单，用户会以为配置丢了并重新填写/覆盖保存。
  // 现在先出「正在读取配置」骨架，读完（成功或失败）才渲染表单。
  if (view === null && !loadError) {
    return (
      <div role="status" className="flex flex-col gap-3 rounded-lg border border-[color:var(--v-line)] bg-[var(--v-card)] p-4 text-sm text-[color:var(--v-t2)]">
        <p className="animate-pulse">正在读取模型配置…（后端唤醒时可能需要十几秒）</p>
        <p className="text-[13px] text-[color:var(--v-t3)]">
          读取完成前不要重新填写：页面会用服务端已保存的配置覆盖表单，避免误覆盖旧 Key。
        </p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="flex flex-col gap-3 rounded-lg border border-[rgba(196,87,74,0.3)] bg-[rgba(196,87,74,0.1)] p-3 text-sm text-[#e0a49c]">
        <p role="alert">读取模型配置失败：{loadError}</p>
        <p className="text-xs text-[color:var(--v-danger-soft)]">
          线上后端（Hugging Face Space）唤醒时偶发连接抖动，点击下面的按钮重试通常即可恢复。
        </p>
        <button type="button" onClick={retryLoad} disabled={busy} className="min-h-[44px] w-fit rounded-lg border border-[rgba(110,125,139,0.70)] px-4 py-2 text-sm text-[color:var(--v-t2)] transition-colors hover:border-[rgba(78,143,168,0.70)] hover:text-[color:var(--v-teal-lit)] disabled:opacity-60">
          {busy ? "正在重试…" : "重新读取配置"}
        </button>
      </div>
    );
  }

  const configured = Boolean(view?.configured);

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div className="grid gap-5">
        <label className="flex flex-col gap-1.5 text-[13px] text-[color:var(--v-t3)]">
          <span className="flex items-center gap-2"><span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">01</span>接口地址（base_url）</span>
          <input
            aria-label="模型接口地址"
            className={INPUT_CLASS}
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            placeholder={view?.defaults.base_url ?? "https://api.deepseek.com/v1"}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        <label className="flex flex-col gap-1.5 text-[13px] text-[color:var(--v-t3)]">
          <span className="flex items-center gap-2"><span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">02</span>模型名称（model）</span>
          <input
            aria-label="模型名称"
            className={INPUT_CLASS}
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder={view?.defaults.model ?? "deepseek-flash"}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
      </div>

      <label className="flex flex-col gap-1.5 text-[13px] text-[color:var(--v-t3)]">
        <span className="flex items-center gap-2"><span className="mono text-[13px] tabular-nums text-[color:var(--v-amber)]">03</span>API Key（只存密文，之后只显示末 4 位）</span>
        <input
          aria-label="模型 API Key"
          type="password"
          className={INPUT_CLASS}
          value={apiKey}
          onChange={(event) => setApiKey(event.target.value)}
          placeholder={configured ? `已保存 ${view?.key_hint ?? ""}，如需更换请重新粘贴` : "sk-…"}
          autoComplete="new-password"
          spellCheck={false}
        />
      </label>

      <label className="flex items-start gap-2.5 text-[13px] leading-[1.6] text-[color:var(--v-t3)]">
        <input
          aria-label="关闭推理模型的思考过程"
          type="checkbox"
          className="h-4 w-4 shrink-0 cursor-pointer accent-[var(--v-amber-2)]"
          checked={disableReasoning}
          onChange={(event) => setDisableReasoning(event.target.checked)}
        />
        关闭推理型模型的思考过程（DeepSeek 等推理模型建议勾选，否则结构化输出可能被思考内容挤断）
      </label>

      <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-[rgba(255,255,255,0.12)] pt-6">
        <button type="submit" disabled={busy || view === null} className="v-btn v-btn-paper min-h-11 rounded-[2px] px-6">
          {busy ? "处理中…" : "保存并测试"}
        </button>
        {configured && (
          <button type="button" onClick={() => void clear()} disabled={busy} className="min-h-11 px-1 text-[13px] text-[#e6b0a7] underline decoration-[rgba(230,176,167,0.45)] underline-offset-[6px] transition-colors hover:text-[#f5c9c2] disabled:opacity-60">
            清除配置
          </button>
        )}
        <span className="text-[13px] text-[color:var(--v-t3)]">
          {configured
            ? `当前：${view?.model || "未命名模型"} · ${view?.key_hint || "****"}${view?.last_verified_at ? ` · 已验证` : ""}`
            : "还没有配置，配置后才能创建会话并调用模型"}
        </span>
      </div>

      {status && (
        <p role="status" className="rounded-lg border border-[color:var(--v-line)] bg-[var(--v-card)] p-3 text-xs text-[color:var(--v-t2)]">
          {status}
        </p>
      )}

      {view?.last_error && (
        <p role="alert" className="rounded-lg border border-[rgba(136,82,22,0.40)] bg-[rgba(224,135,37,0.08)] p-3 text-xs text-[color:var(--v-amber)]">
          最近一次调用失败：{view.last_error}
        </p>
      )}
    </form>
  );
}
