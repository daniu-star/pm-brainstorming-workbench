"""异常卫生纪律：禁止裸 except，禁止「纯吞」的宽泛 except。

为什么要有这层测试（R7 P2⑤）：生产代码里 `except Exception: pass` 会把
「快照上传失败 / 状态回放失败 / 用量账本写不进去」这类真问题吞成「什么都没发生」，
用户只看到界面异常或无反应，运维在日志里也查不到线索。这里用 AST 做静态约束：

1. 任何生产模块都不允许出现裸 `except:`（它连 KeyboardInterrupt 都吞）；
2. 不允许「纯吞」处理器 —— 处理器体内只有 `pass` / `continue` /
   `return`（无值或常量）且没有任何 logger 调用或 raise。这种分支既不留日志、
   也不把异常转成任何可观察的返回，等价于 `except: pass`。

3. 宽泛 `except Exception` 必须写明「为什么这里要兜底」——用
   `# noqa: BLE001 - <原因>` 标注（至少 6 个字符的原因）。理由：日志只说明
   「出过事」，注释才说明「为什么可以吞」；新加的兜底如果写不出原因，
   多半应该改成具体异常类型或让异常冒泡。

说明：把异常**捕获后转成可观察结果**（写 warnings、返回 failed outcome、
记录 last_error 后重试、把错误翻译成用户可读文案）不算纯吞，这是项目里
「尽力而为」的既有设计，测试不强行要求每种都打日志。
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".venv",
    "data",
    ".tmp_tests",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    "tests",
}

_BROAD = {None, "Exception", "BaseException"}

_LOG_METHODS = {
    "debug",
    "info",
    "warning",
    "warn",
    "error",
    "exception",
    "critical",
    "log",
}


def _production_modules() -> list[Path]:
    modules = []
    for path in sorted(BACKEND_ROOT.rglob("*.py")):
        if set(path.relative_to(BACKEND_ROOT).parts) & SKIP_DIRS:
            continue
        modules.append(path)
    return modules


def _is_log_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    while isinstance(func, ast.Attribute):
        if func.attr in _LOG_METHODS:
            return True
        func = func.value
    return False


def _handler_type_name(handler: ast.ExceptHandler) -> str | None:
    if handler.type is None:
        return None
    if isinstance(handler.type, ast.Name):
        return handler.type.id
    return "<complex>"


def _has_observable_effect(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(handler):
        if _is_log_call(node) or isinstance(node, ast.Raise):
            return True
    return False


def _is_pure_swallow(handler: ast.ExceptHandler) -> bool:
    """处理器体内只有 pass / continue / return (None|常量)，且不记日志不抛出。"""
    if _has_observable_effect(handler):
        return False
    for stmt in handler.body:
        if isinstance(stmt, (ast.Pass, ast.Continue)):
            continue
        if isinstance(stmt, ast.Return):
            value = stmt.value
            if value is None or isinstance(value, ast.Constant):
                continue
            return False
        return False
    return True


_JUSTIFICATION = re.compile(r"#\s*noqa:\s*BLE001\s*-\s*(?P<reason>\S.*)$")
_MIN_REASON_CHARS = 6


def _justification(line: str) -> str | None:
    match = _JUSTIFICATION.search(line)
    return match.group("reason").strip() if match else None


class ExceptionHygieneTests(unittest.TestCase):
    def test_no_bare_except_in_production_code(self):
        offenders: list[str] = []
        for path in _production_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    offenders.append(f"{path.relative_to(BACKEND_ROOT).as_posix()}:{node.lineno}")
        self.assertEqual(
            offenders,
            [],
            "裸 except 会吞掉 KeyboardInterrupt/SystemExit，请改成具体异常类型",
        )

    def test_no_pure_swallow_handler(self):
        offenders: list[str] = []
        for path in _production_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                if _handler_type_name(node) not in _BROAD:
                    continue
                if _is_pure_swallow(node):
                    offenders.append(f"{path.relative_to(BACKEND_ROOT).as_posix()}:{node.lineno}")
        self.assertEqual(
            offenders,
            [],
            "纯吞异常（pass/continue/return 常量且无日志）会让故障不可观测："
            "请补 logger 或把异常转成可观察的返回",
        )

    def test_broad_handler_carries_justification(self):
        """每个 `except Exception` 都要写清「为什么可以兜底」。"""

        offenders: list[str] = []
        for path in _production_modules():
            lines = path.read_text(encoding="utf-8").splitlines()
            tree = ast.parse("\n".join(lines))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                if _handler_type_name(node) != "Exception":
                    continue
                source = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
                reason = _justification(source)
                if reason is None or len(reason) < _MIN_REASON_CHARS:
                    rel = path.relative_to(BACKEND_ROOT).as_posix()
                    offenders.append(f"{rel}:{node.lineno}")
        self.assertEqual(
            offenders,
            [],
            "宽泛 except Exception 必须标注 `# noqa: BLE001 - <原因>`（原因不少于 6 个字符）；"
            "写不出原因说明这里应该改为具体异常类型，或让异常冒泡",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
