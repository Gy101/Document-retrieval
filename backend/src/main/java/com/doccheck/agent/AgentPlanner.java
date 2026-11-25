package com.doccheck.agent;

import com.doccheck.check.CheckContext;
import com.doccheck.check.MetaIndex;
import com.doccheck.config.AgentProperties;
import com.doccheck.parser.model.DocumentMeta;
import com.doccheck.parser.model.SectionMeta;
import com.doccheck.service.SearchRuleService;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * 轻量 Planner：根据模板特征选择工具，而不是像旧管线一样无条件跑满所有策略。
 *
 * <p>设计取舍：这里使用可解释的规则规划，而不是把控制权交给另一个 LLM。
 * 规则规划延迟低、可测试、不会因模型幻觉漏掉法务规则；DSH 仍负责语义比对。
 * 后续若接入真正的 LLM Planner，只需替换本类，工具协议不变。</p>
 */
@Component
@RequiredArgsConstructor
public class AgentPlanner {

    private final AgentToolRegistry registry;
    private final SearchRuleService searchRuleService;
    private final AgentProperties properties;

    public AgentPlan plan(CheckContext context) {
        DocumentMeta template = context.getTemplateMeta();
        Set<String> tools = new LinkedHashSet<>();
        List<String> reasons = new ArrayList<>();

        if (context.getTargetMeta() == null) {
            tools.add("parse_document");
            reasons.add("目标文档尚无解析缓存，先解析 DOCX");
        }

        if (template == null) {
            tools.addAll(registry.strategyNames());
            reasons.add("模板元数据缺失，保守执行全部格式策略");
        } else {
            List<com.doccheck.parser.model.ParagraphMeta> paragraphs = MetaIndex.paragraphs(template);
            if (!paragraphs.isEmpty()) {
                tools.add("character-format");
                tools.add("paragraph-format");
                reasons.add("模板包含正文段落，检查字符与段落格式");
            }
            if (paragraphs.stream().anyMatch(p -> p.getNumbering() != null)) {
                tools.add("numbering-format");
                reasons.add("检测到多级编号，检查编号层级");
            }
            if (!MetaIndex.tables(template).isEmpty()) {
                tools.add("table-format");
                reasons.add("模板包含表格，检查表格版式");
            }
            if (template.getImages() != null && !template.getImages().isEmpty()) {
                tools.add("image-format");
                reasons.add("模板包含图片，检查图片尺寸与环绕");
            }
            if (MetaIndex.sections(template).stream().anyMatch(s -> s.getPageSetup() != null)) {
                tools.add("page-layout");
                reasons.add("存在页面设置，检查纸张与页边距");
            }
            if ((template.getHeaders() != null && !template.getHeaders().isEmpty())
                    || (template.getFooters() != null && !template.getFooters().isEmpty())) {
                tools.add("header-footer");
                reasons.add("存在页眉页脚，检查页码与页眉文字");
            }
            if (template.getComments() != null && !template.getComments().isEmpty()) {
                tools.add("template-comment");
                reasons.add("模板包含 " + template.getComments().size() + " 条批注，纳入硬性要求");
            }
        }

        if (!searchRuleService.activeRules().isEmpty()) {
            tools.add("yaml-search");
            reasons.add("检测到 " + searchRuleService.activeRules().size() + " 条启用的 YAML 检索规则");
        }

        if (tools.isEmpty()) {
            tools.addAll(registry.strategyNames());
            reasons.add("模板特征不足，回退到全部格式策略");
        }
        tools.add("dsh_compare");
        reasons.add("最后调用 DSH 做语义对齐与全量差异判断");

        List<String> ordered = new ArrayList<>(tools);
        int max = Math.max(2, properties.getMaxSteps());
        while (ordered.size() > max) {
            // 保留最后的 dsh_compare，从第二靠后的低优先级工具开始裁剪。
            ordered.remove(ordered.size() - 2);
        }
        if (ordered.size() > 1 && !"dsh_compare".equals(ordered.get(ordered.size() - 1))) {
            ordered.remove("dsh_compare");
            ordered.add("dsh_compare");
        }
        return new AgentPlan(String.join("；", reasons) + "。", List.copyOf(ordered),
                properties.getMaxSteps(), properties.getTokenBudget());
    }
}
