package com.doccheck.agent.tool;

import com.doccheck.agent.AgentTool;
import com.doccheck.agent.AgentToolContext;
import com.doccheck.agent.AgentToolResult;
import com.doccheck.check.FormatCheckStrategy;
import com.doccheck.dsh.DshClient;
import com.doccheck.dsh.DshCompareRequest;
import com.doccheck.dsh.DshCompareResult;
import com.doccheck.parser.model.DocumentMeta;
import lombok.RequiredArgsConstructor;

import java.util.List;

/** 大模型语义比对工具；guidance 只取本轮计划中已选择策略的提示词。 */
@RequiredArgsConstructor
public class DshCompareTool implements AgentTool {

    private final DshClient dshClient;
    private final List<FormatCheckStrategy> strategies;

    @Override
    public String name() {
        return "dsh_compare";
    }

    @Override
    public String title() {
        return "DSH 语义比对";
    }

    @Override
    public AgentToolResult execute(AgentToolContext context) {
        DocumentMeta targetMeta = context.getTargetMeta();
        if (targetMeta == null) {
            return AgentToolResult.fail("目标文档尚未解析", "跳过 DSH 比对");
        }
        List<String> selected = context.getSelectedTools() == null ? List.of() : context.getSelectedTools();
        List<String> guidance = strategies.stream()
                .filter(s -> selected.contains(s.name()))
                .map(s -> "【" + s.dimension() + "】" + s.promptGuidance())
                .toList();
        if (guidance.isEmpty()) {
            guidance = strategies.stream()
                    .map(s -> "【" + s.dimension() + "】" + s.promptGuidance())
                    .toList();
        }
        try {
            DshCompareResult result = dshClient.compare(new DshCompareRequest(
                    context.getCheckContext().getTemplateMeta(), targetMeta,
                    context.getCheckContext().getCustomRules(), guidance));
            if (result == null) {
                return AgentToolResult.fail("DSH 返回空结果", "模型工具返回空结果，保留本地规则结果");
            }
            context.setRawResultJson(result.getRawJson());
            int count = result.getDiffs() == null ? 0 : result.getDiffs().size();
            int estimate = Math.max(500, (result.getRawJson() == null ? 0 : result.getRawJson().length()) / 4);
            AgentToolResult toolResult = AgentToolResult.ok(result.getDiffs(),
                    "DSH 比对返回 %d 条差异".formatted(count), estimate);
            toolResult.setRawJson(result.getRawJson());
            return toolResult;
        } catch (RuntimeException e) {
            return AgentToolResult.fail("DSH 调用失败: " + e.getMessage(),
                    "模型工具异常，保留本地规则结果并进入观察阶段");
        }
    }
}
