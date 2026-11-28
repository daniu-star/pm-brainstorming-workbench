"""从 workflows/loop.py 抽出的常量与指令模板（第 53 批拆分）。

阶段提示词正文在 core/loop_prompts.py；本模块只保留 workflow 层的常量表、
阶段/结论标签与修复指令模板，供 loop_support / loop_stage / loop_round / loop_state 共用。
"""

from __future__ import annotations

from domain.contracts import (
    LoopArtifactKind,
    LoopMvpSpec,
    LoopScoreCard,
    LoopStage,
    LoopTestReport,
    LoopValidation,
    LoopVerdict,
    PrototypeSpec,
)


#: 五阶段 step 的 kind（与 runner 的粗粒度 step 区分开）。
LOOP_STEP_KIND = "loop_stage"


#: 每次结构修复最多一次（与契约 §5.3 一致）。
MAX_REPAIR_ROUNDS = 1


#: 一轮闭环的最小上游调用数（五阶段各一次）；不足直接失败，不浪费预算。
REQUIRED_UPSTREAM_CALLS = 5


#: 修复指令模板；``{error}`` 用 ``str.replace`` 填充（避免 format 与 JSON 大括号冲突）。
REPAIR_INSTRUCTION = (
    "上一次输出无法通过校验：{error}\n"
    "请**只**输出一个符合约定 JSON Schema 的 JSON 对象，不要写解释、不要加代码围栏；"
    "字段名必须与协议完全一致，不得出现协议外的字段；"
    "所有 id 必须唯一且引用本产物内存在的条目。"
)


#: 阶段 → step logical_key（固定，不可改）。
STAGE_KEYS: dict[LoopStage, str] = {
    stage: f"loop.stage.{stage.value}" for stage in LoopStage
}


#: 阶段 → 产物类型。
STAGE_ARTIFACT_KINDS: dict[LoopStage, LoopArtifactKind] = {
    LoopStage.ideate: LoopArtifactKind.mvp_spec,
    LoopStage.validate: LoopArtifactKind.validation,
    LoopStage.develop: LoopArtifactKind.prototype,
    LoopStage.test: LoopArtifactKind.test_report,
    LoopStage.evaluate: LoopArtifactKind.scorecard,
}


#: 产物标题（前端展示用）。
STAGE_ARTIFACT_TITLES: dict[LoopStage, str] = {
    LoopStage.ideate: "MVP 规格",
    LoopStage.validate: "验证记录",
    LoopStage.develop: "可运行原型",
    LoopStage.test: "测试报告",
    LoopStage.evaluate: "评分卡",
}


#: 阶段 → 结构化输出模型。
STAGE_MODELS: dict[LoopStage, type] = {
    LoopStage.ideate: LoopMvpSpec,
    LoopStage.validate: LoopValidation,
    LoopStage.develop: PrototypeSpec,
    LoopStage.test: LoopTestReport,
    LoopStage.evaluate: LoopScoreCard,
}


#: 阶段中文名；与提示词共用同一套叫法。
_STAGE_LABELS: dict[LoopStage, str] = {
    LoopStage.ideate: "方案构思",
    LoopStage.validate: "假设验证",
    LoopStage.develop: "原型开发",
    LoopStage.test: "测试执行",
    LoopStage.evaluate: "评分评审",
}


_VERDICT_LABELS: dict[LoopVerdict, str] = {
    LoopVerdict.pass_: "达标",
    LoopVerdict.iterate: "需要下一轮",
    LoopVerdict.blocked: "受阻",
    LoopVerdict.pending: "待评分",
}
