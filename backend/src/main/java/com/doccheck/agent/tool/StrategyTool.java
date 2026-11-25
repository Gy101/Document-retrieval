package com.doccheck.agent.tool;

import com.doccheck.agent.AgentTool;
import com.doccheck.agent.AgentToolContext;
import com.doccheck.agent.AgentToolResult;
import com.doccheck.check.FormatCheckStrategy;
import com.doccheck.domain.model.FormatDiff;
import lombok.RequiredArgsConstructor;

import java.util.List;

/** 把现有 FormatCheckStrategy 包装成可被 Planner 选择的工具。 */
@RequiredArgsConstructor
public class StrategyTool implements AgentTool {

    private final FormatCheckStrategy strategy;

    @Override
    public String name() {
        return strategy.name();
    }

    @Override
    public String title() {
        return strategy.dimension();
    }

    @Override
    public AgentToolResult execute(AgentToolContext context) {
        if (context.getTargetMeta() == null) {
            return AgentToolResult.fail("目标文档尚未解析", "跳过 " + strategy.dimension());
        }
        try {
            List<FormatDiff> diffs = strategy.precheck(context.contextWithTarget());
            int count = diffs == null ? 0 : diffs.size();
            return AgentToolResult.ok(diffs,
                    "%s 发现 %d 条差异".formatted(strategy.dimension(), count),
                    40 + count * 20);
        } catch (RuntimeException e) {
            return AgentToolResult.fail("策略执行失败: " + e.getMessage(),
                    strategy.dimension() + " 工具异常，已记录并继续后续工具");
        }
    }
}
