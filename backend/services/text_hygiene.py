"""正文卫生：把模型写进发言里的内部标识清掉。

模型的上下文里带着产品条目的完整 ID（``[option.id]`` 之类），它有时会把这串
32 位十六进制原样抄进正文，读者看到就是一堆无意义字符。这里在落库前统一清洗：

- 括号包裹的 32 位十六进制（全角/半角括号都对）整段删除；
- 裸出现的 32 位十六进制单独删除；
- 清理后留下的重复空格与空行收拢。

只做文本替换，不改结构，也不碰 URL（URL 里的 32 位串极少且会被前面的括号规则
之外的裸规则误伤，所以裸规则要求前后不是 ``/``）。
"""

from __future__ import annotations

import re

_HEX_ID = r"[0-9a-fA-F]{32}"

# 括号包裹：（）与 () 都算，内部允许首尾空白
_PAREN_ID = re.compile(rf"[\s]*[（(]\s*{_HEX_ID}\s*[）)][\s]*")
# 裸 ID：前后不能是字母数字或斜杠，避免切到 URL / 哈希片段
_BARE_ID = re.compile(rf"(?<![0-9a-zA-Z/]){_HEX_ID}(?![0-9a-zA-Z/])")

_SPACE_RUN = re.compile(r"[ \t]{2,}")
_BLANK_LINES = re.compile(r"\n{3,}")


def strip_internal_ids(text: str) -> str:
    """删掉正文里的 32 位十六进制内部标识，返回清洗后的文本。"""
    if not text:
        return text
    cleaned = _PAREN_ID.sub("", text)
    cleaned = _BARE_ID.sub("", cleaned)
    cleaned = _SPACE_RUN.sub(" ", cleaned)
    cleaned = _BLANK_LINES.sub("\n\n", cleaned)
    return cleaned.strip()
