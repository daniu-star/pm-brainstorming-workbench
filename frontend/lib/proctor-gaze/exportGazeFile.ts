import type { GazeSample, ProctorEvent } from "./types";

/** B086：导出文件首行元数据。 */
export type GazeExportMeta = {
  exportedAt: string;
  sampleCount: number;
  eventCount: number;
};

function buildJsonlBlob(meta: GazeExportMeta, rows: readonly unknown[]): Blob {
  const lines = [JSON.stringify({ _meta: meta })];
  for (const row of rows) lines.push(JSON.stringify(row));
  return new Blob([lines.join("\n") + "\n"], {
    type: "application/x-ndjson",
  });
}

/**
 * Build a JSONL blob: first line is {"_meta":{exportedAt,sampleCount,eventCount}},
 * followed by one GazeSample per line.
 */
export function exportGazeFile(
  samples: readonly GazeSample[],
  options?: { eventCount?: number },
): Blob {
  return buildJsonlBlob(
    {
      exportedAt: new Date().toISOString(),
      sampleCount: samples.length,
      eventCount: options?.eventCount ?? 0,
    },
    samples,
  );
}

/** Build a JSONL blob of proctor events（同样带 _meta 首行）。 */
export function exportEvents(
  events: readonly ProctorEvent[],
  options?: { sampleCount?: number },
): Blob {
  return buildJsonlBlob(
    {
      exportedAt: new Date().toISOString(),
      sampleCount: options?.sampleCount ?? 0,
      eventCount: events.length,
    },
    events,
  );
}

/**
 * Trigger a browser download for a Blob.
 *
 * 两个必须这样写的细节（都踩过）：
 * 1. 锚点要临时挂进 DOM 再点——脱离文档的 <a download> 在部分浏览器不触发；
 * 2. **不能立刻 revoke**：blob 的读取是异步的，紧跟 a.click() 的 revoke 会让
 *    下载在提交前被取消（无头 Chrome 实测 state:"canceled"，文件 0 字节落地失败）。
 *    实测数据：2,119 B 的 Markdown 报告在立即 revoke 时 100% 取消，延后 1s 正常。
 */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
