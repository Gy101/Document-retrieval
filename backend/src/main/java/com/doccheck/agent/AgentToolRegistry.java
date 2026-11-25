package com.doccheck.agent;

import com.doccheck.agent.tool.DshCompareTool;
import com.doccheck.agent.tool.ParseDocumentTool;
import com.doccheck.agent.tool.StrategyTool;
import com.doccheck.check.FormatCheckStrategy;
import com.doccheck.dsh.DshClient;
import com.doccheck.parser.DocxParser;
import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 工具注册表：把现有策略、解析器和 DSH 统一成 Agent 能按名字选择的工具。 */
@Component
public class AgentToolRegistry {

    private final Map<String, AgentTool> tools = new LinkedHashMap<>();
    private final Map<String, FormatCheckStrategy> strategies = new LinkedHashMap<>();

    public AgentToolRegistry(DocxParser docxParser, List<FormatCheckStrategy> strategyBeans, DshClient dshClient) {
        tools.put("parse_document", new ParseDocumentTool(docxParser));
        for (FormatCheckStrategy strategy : strategyBeans) {
            strategies.put(strategy.name(), strategy);
            tools.put(strategy.name(), new StrategyTool(strategy));
        }
        tools.put("dsh_compare", new DshCompareTool(dshClient, strategyBeans));
    }

    public AgentTool get(String name) {
        return tools.get(name);
    }

    public FormatCheckStrategy strategy(String name) {
        return strategies.get(name);
    }

    public List<String> allToolNames() {
        return List.copyOf(tools.keySet());
    }

    public List<String> strategyNames() {
        return List.copyOf(strategies.keySet());
    }

    public List<FormatCheckStrategy> strategiesFor(List<String> names) {
        if (names == null) {
            return List.of();
        }
        return names.stream().map(strategies::get).filter(java.util.Objects::nonNull).toList();
    }
}
