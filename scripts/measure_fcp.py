"""冷启动首屏性能测量（真 Chrome + CDP，零额外依赖）。

用法：
    python scripts/measure_fcp.py                       # 线上首页（默认 3 次）
    python scripts/measure_fcp.py --url http://127.0.0.1:3001/ --runs 3

输出每次的 TTFB / FCP / LCP / DCL / load（毫秒）与中位数，供「首屏是否 >2s」这类
验收口径使用；判定标准默认 FCP 中位数 ≤ 2000ms（可用 ``--budget`` 调整）。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent / "browser_e2e"))

from cdp import Browser  # noqa: E402

MEASURE_JS = """
(async () => {
  await new Promise((resolve) => setTimeout(resolve, 1200));
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const paints = Object.fromEntries(
    performance.getEntriesByType('paint').map((entry) => [entry.name, entry.startTime]),
  );
  let lcp = null;
  try {
    const entries = performance.getEntriesByType('largest-contentful-paint');
    if (entries.length) lcp = entries[entries.length - 1].startTime;
  } catch (error) {
    lcp = null;
  }
  return {
    ttfb: Math.round(nav.responseStart ?? 0),
    fcp: Math.round(paints['first-contentful-paint'] ?? 0),
    lcp: lcp === null ? null : Math.round(lcp),
    dcl: Math.round(nav.domContentLoadedEventEnd ?? 0),
    load: Math.round(nav.loadEventEnd ?? 0),
    transfer: Math.round((nav.transferSize ?? 0) / 1024),
  };
})()
"""


def measure(url: str, runs: int) -> list[dict[str, float]]:
    samples: list[dict[str, float]] = []
    with Browser(window_size="1440,960") as browser:
        page = browser.new_page()
        for index in range(runs):
            page._send("Network.enable")  # noqa: SLF001 - 复用同一 CDP 会话
            page._send("Network.setCacheDisabled", {"cacheDisabled": True})  # noqa: SLF001
            page.goto(url, timeout=60)
            payload = page.eval(MEASURE_JS, timeout=30)
            if isinstance(payload, str):
                payload = json.loads(payload)
            samples.append(payload)
            print(f"run {index + 1}: {json.dumps(payload, ensure_ascii=False)}")
    return samples


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="冷启动首屏性能测量")
    parser.add_argument("--url", default="https://www.brainstorming.top/")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--budget", type=int, default=2000, help="FCP 中位数预算（毫秒）")
    args = parser.parse_args(argv)

    samples = measure(args.url, max(1, args.runs))
    fcp = statistics.median(sample["fcp"] for sample in samples)
    lcp_values = [sample["lcp"] for sample in samples if sample.get("lcp")]
    lcp = statistics.median(lcp_values) if lcp_values else None
    print(f"--url {args.url}  FCP 中位数={fcp:.0f}ms  LCP 中位数={'-' if lcp is None else round(lcp)}ms")
    if fcp <= args.budget:
        print(f"FCP_OK {fcp:.0f}ms <= {args.budget}ms")
        return 0
    print(f"FCP_SLOW {fcp:.0f}ms > {args.budget}ms")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
