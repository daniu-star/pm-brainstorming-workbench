"use client";

/**
 * Loop Studio 的五类产物视图：MVP 规格 / 特性表、验证、原型、测试报告、评分卡。
 *
 * 从 `components/loop/LoopViews.tsx` 抽出的后半部分；只负责渲染，判断仍在
 * `lib/loopView.ts` 的纯函数里。
 */

import type {
  LoopMvpSpec,
  LoopScoreCard,
  LoopTestCase,
  LoopTestReport,
  LoopValidation,
  MvpFeature,
  PrototypeSpec,
  ValidationCheck,
} from "@/lib/contracts.generated";
import {
  NOT_GENERATED,
  blockerList,
  checkResultLabel,
  checkResultTone,
  effortLabel,
  formatScore,
  priorityLabel,
  scoreCapNotice,
  scoreDimensionRows,
  testReportStats,
  verdictLabel,
  verdictTone,
  type Tone,
} from "@/lib/loopView";
import {
  Badge,
  EmptyHint,
  ProgressBar,
  StringList,
  TONE_TEXT,
} from "@/components/loop/LoopUiKit";

// --------------------------------------------------------------------------- //
// 五类产物
// --------------------------------------------------------------------------- //

export function FeatureTable({ features }: { features: MvpFeature[] }) {
  if (features.length === 0) return <EmptyHint text="MVP 规格里没有功能项" />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[12px]">
        <thead>
          <tr className="text-left text-[color:var(--v-t3)]">
            <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">功能</th>
            <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">优先级</th>
            <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">工作量</th>
            <th className="border-b border-[color:var(--v-line)] py-1.5 font-medium">验收标准</th>
          </tr>
        </thead>
        <tbody>
          {features.map((feature) => (
            <tr key={feature.id} className="align-top">
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2">
                <p className="font-medium text-[color:var(--v-t2)]">{feature.title}</p>
                {feature.description ? (
                  <p className="mt-0.5 text-[12px] leading-relaxed text-[color:var(--v-t3)]">{feature.description}</p>
                ) : null}
              </td>
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2 text-[color:var(--v-t2)]">
                {priorityLabel(feature.priority)}
              </td>
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2 whitespace-nowrap text-[color:var(--v-t2)]">
                {effortLabel(feature.effort)}
              </td>
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 text-[color:var(--v-t3)]">
                {feature.acceptance || NOT_GENERATED}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MvpSpecView({ spec }: { spec: LoopMvpSpec | null }) {
  if (!spec) return <EmptyHint text="MVP 规格尚未生成" />;
  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-semibold text-[color:var(--v-t1)]">{spec.title}</p>
        {spec.summary ? (
          <p className="mt-1 text-[12px] leading-relaxed text-[color:var(--v-t3)]">{spec.summary}</p>
        ) : null}
      </div>
      <FeatureTable features={spec.features} />
      <div>
        <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-t3)]">关键假设</p>
        {spec.assumptions.length === 0 ? (
          <EmptyHint text={NOT_GENERATED} />
        ) : (
          <ul className="space-y-1.5">
            {spec.assumptions.map((assumption) => (
              <li key={assumption.id} className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2">
                <p className="text-[12px] leading-relaxed text-[color:var(--v-t2)]">{assumption.statement}</p>
                {assumption.risk ? (
                  <p className="mt-0.5 text-[12px] text-[color:var(--v-amber-lit)]">风险：{assumption.risk}</p>
                ) : null}
                {assumption.verification ? (
                  <p className="mt-0.5 text-[12px] text-[color:var(--v-t3)]">验证：{assumption.verification}</p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
      {spec.not_in_scope.length > 0 ? (
        <div>
          <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-t3)]">明确不做</p>
          <div className="flex flex-wrap gap-1.5">
            {spec.not_in_scope.map((item) => (
              <Badge key={item} text={item} />
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function ChecksTable({ checks }: { checks: ValidationCheck[] }) {
  if (checks.length === 0) return <EmptyHint text="还没有检验项" />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[12px]">
        <thead>
          <tr className="text-left text-[color:var(--v-t3)]">
            <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">问题</th>
            <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">结果</th>
            <th className="border-b border-[color:var(--v-line)] py-1.5 font-medium">证据数</th>
          </tr>
        </thead>
        <tbody>
          {checks.map((check) => (
            <tr key={check.id} className="align-top">
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2 text-[color:var(--v-t2)]">
                <p>{check.question}</p>
                {check.notes ? <p className="mt-0.5 text-[12px] text-[color:var(--v-t3)]">{check.notes}</p> : null}
              </td>
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2">
                <Badge text={checkResultLabel(check.result)} tone={checkResultTone(check.result)} />
              </td>
              <td className="border-b border-[color:var(--v-line-soft)] py-1.5 text-[color:var(--v-t3)]">{check.evidence_refs.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ValidationView({ validation }: { validation: LoopValidation | null }) {
  if (!validation) return <EmptyHint text="假设检验尚未生成" />;
  return (
    <div className="space-y-3">
      <ChecksTable checks={validation.checks} />
      {validation.summary ? (
        <p className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-3 py-2 text-[12px] leading-relaxed text-[color:var(--v-t2)]">
          {validation.summary}
        </p>
      ) : null}
      <div>
        <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-t3)]">仍未知</p>
        <StringList items={validation.unknowns} emptyText="没有记录未知项" />
      </div>
    </div>
  );
}

export function PrototypeView({ prototype }: { prototype: PrototypeSpec | null }) {
  if (!prototype) return <EmptyHint text="原型代码尚未生成" />;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-semibold text-[color:var(--v-t1)]">{prototype.title}</p>
        {prototype.requires_human_build ? <Badge text="需人工落地" tone="amber" /> : null}
      </div>
      {prototype.summary ? (
        <p className="text-[12px] leading-relaxed text-[color:var(--v-t3)]">{prototype.summary}</p>
      ) : null}
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2">
          <p className="text-[12px] text-[color:var(--v-t3)]">入口文件</p>
          <p className="mt-0.5 break-all font-mono text-[12px] text-[color:var(--v-t2)]">
            {prototype.entry_file || NOT_GENERATED}
          </p>
        </div>
        <div className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2">
          <p className="text-[12px] text-[color:var(--v-t3)]">运行命令</p>
          <p className="mt-0.5 break-all font-mono text-[12px] text-[color:var(--v-t2)]">
            {prototype.run_command || NOT_GENERATED}
          </p>
        </div>
      </div>
      {prototype.requires_human_build ? (
        <p className="rounded-[12px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-[12px] leading-relaxed text-[color:var(--v-amber)]">
          原型代码由模型生成，未在真实环境构建运行；落地前需人工搭环境、补依赖并自测。
        </p>
      ) : null}
      {prototype.files.length === 0 ? (
        <EmptyHint text="没有原型文件" />
      ) : (
        <div className="space-y-2">
          {prototype.files.map((file) => (
            <div key={file.path} className="overflow-hidden rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.60)]">
              <div className="flex items-center gap-2 border-b border-[color:var(--v-line)] px-2.5 py-1.5">
                <span className="break-all font-mono text-[12px] text-[color:var(--v-t2)]">{file.path}</span>
                <span className="ml-auto text-[12px] text-[color:var(--v-t3)]">{file.language}</span>
              </div>
              {file.purpose ? (
                <p className="px-2.5 pt-1.5 text-[12px] text-[color:var(--v-t3)]">{file.purpose}</p>
              ) : null}
              <pre className="max-h-72 overflow-auto px-2.5 py-2 text-[12px] leading-relaxed text-[color:var(--v-t2)]">
                <code>{file.content}</code>
              </pre>
            </div>
          ))}
        </div>
      )}
      {prototype.limitations ? (
        <div>
          <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-t3)]">已知限制</p>
          <p className="text-[12px] leading-relaxed text-[color:var(--v-t3)]">{prototype.limitations}</p>
        </div>
      ) : null}
    </div>
  );
}

export function TestReportView({ report }: { report: LoopTestReport | null }) {
  if (!report) return <EmptyHint text="测试报告尚未生成" />;
  const stats = testReportStats(report);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[
          { label: "总数", value: stats.total, tone: "zinc" as Tone },
          { label: "通过", value: stats.passed, tone: "emerald" as Tone },
          { label: "失败", value: stats.failed, tone: "red" as Tone },
          { label: "跳过", value: stats.skipped, tone: "zinc" as Tone },
        ].map((item) => (
          <div key={item.label} className="rounded-lg border border-[color:var(--v-line)] bg-[rgba(12,17,22,0.40)] px-2.5 py-2">
            <p className="text-[12px] text-[color:var(--v-t3)]">{item.label}</p>
            <p className={`mt-0.5 text-sm font-semibold ${TONE_TEXT[item.tone]}`}>{item.value}</p>
          </div>
        ))}
      </div>
      {report.simulated ? (
        <p className="rounded-[12px] border border-[rgba(224,135,37,0.26)] bg-[rgba(224,135,37,0.08)] px-3 py-2 text-[12px] leading-relaxed text-[color:var(--v-amber)]">
          本报告为模拟执行结果（simulated），不等于真实构建/运行通过，交付前需人工复测。
        </p>
      ) : null}
      {report.cases.length === 0 ? (
        <EmptyHint text="没有测试用例" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-[12px]">
            <thead>
              <tr className="text-left text-[color:var(--v-t3)]">
                <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">用例</th>
                <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">结果</th>
                <th className="border-b border-[color:var(--v-line)] py-1.5 pr-2 font-medium">预期</th>
                <th className="border-b border-[color:var(--v-line)] py-1.5 font-medium">证据</th>
              </tr>
            </thead>
            <tbody>
              {report.cases.map((testCase: LoopTestCase) => (
                <tr key={testCase.id} className="align-top">
                  <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2 text-[color:var(--v-t2)]">
                    <p>{testCase.title}</p>
                    {testCase.steps.length > 0 ? (
                      <ol className="mt-0.5 list-decimal space-y-0.5 pl-3 text-[12px] text-[color:var(--v-t3)]">
                        {testCase.steps.map((step, stepIndex) => (
                          <li key={`${testCase.id}-${stepIndex}`}>{step}</li>
                        ))}
                      </ol>
                    ) : null}
                  </td>
                  <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2">
                    <Badge text={checkResultLabel(testCase.status === "passed" ? "pass" : testCase.status === "failed" ? "fail" : "unknown")} tone={checkResultTone(testCase.status === "passed" ? "pass" : testCase.status === "failed" ? "fail" : "unknown")} />
                  </td>
                  <td className="border-b border-[color:var(--v-line-soft)] py-1.5 pr-2 text-[color:var(--v-t3)]">{testCase.expected || NOT_GENERATED}</td>
                  <td className="border-b border-[color:var(--v-line-soft)] py-1.5 text-[color:var(--v-t3)]">{testCase.evidence || NOT_GENERATED}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report.notes ? (
        <p className="text-[12px] leading-relaxed text-[color:var(--v-t3)]">{report.notes}</p>
      ) : null}
    </div>
  );
}

export function ScorecardView({ card }: { card: LoopScoreCard | null }) {
  if (!card) return <EmptyHint text="评分卡尚未生成" />;
  const rows = scoreDimensionRows(card);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-lg font-semibold text-[color:var(--v-t1)]">{formatScore(card)}</span>
        <Badge text={verdictLabel(card.verdict)} tone={verdictTone(card.verdict)} />
        <span className="text-[12px] text-[color:var(--v-t3)]">
          生成方：{card.generated_by === "harness" ? "规则校验" : "模型"}
        </span>
        {card.hard_capped ? <Badge text="硬性封顶" tone="red" /> : null}
      </div>
      {scoreCapNotice(card) ? (
        <p className="text-[12px] leading-relaxed text-[rgba(237,179,107,0.90)]">{scoreCapNotice(card)}</p>
      ) : null}
      {rows.length === 0 ? (
        <EmptyHint text="没有维度评分" />
      ) : (
        <div className="space-y-2.5">
          {rows.map((row) => (
            <div key={row.key}>
              <div className="mb-1 flex items-center gap-2">
                <span className="text-[12px] text-[color:var(--v-t2)]">{row.label}</span>
                <span className="ml-auto text-[12px] text-[color:var(--v-t3)]">
                  {row.score}/{row.max}
                </span>
              </div>
              <ProgressBar
                percent={row.percent}
                tone={row.percent >= 80 ? "emerald" : row.percent >= 50 ? "amber" : "red"}
              />
              {row.reason ? (
                <p className="mt-1 text-[12px] leading-relaxed text-[color:var(--v-t3)]">{row.reason}</p>
              ) : null}
            </div>
          ))}
        </div>
      )}
      <div>
        <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-danger)]">阻塞项</p>
        <StringList items={blockerList(card.blockers)} emptyText="暂无阻塞项" />
      </div>
      <div>
        <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-sage)]">亮点</p>
        <StringList items={card.highlights} emptyText="暂无亮点记录" />
      </div>
      <div>
        <p className="mb-1.5 text-[12px] font-medium text-[color:var(--v-teal-lit)]">下一步建议</p>
        <StringList items={card.next_actions} emptyText="暂无下一步建议" />
      </div>
    </div>
  );
}

