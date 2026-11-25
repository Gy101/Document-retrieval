package com.doccheck.agent;

import com.doccheck.check.CheckContext;
import com.doccheck.config.AgentProperties;
import com.doccheck.parser.model.BlockMeta;
import com.doccheck.parser.model.DocumentMeta;
import com.doccheck.parser.model.ParagraphMeta;
import com.doccheck.parser.model.SectionMeta;
import com.doccheck.service.SearchRuleService;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** Planner 的规则规划行为：按模板特征选工具、复用缓存、保留 DSH 收口。 */
class AgentPlannerTest {

    private final AgentToolRegistry registry = mock(AgentToolRegistry.class);
    private final SearchRuleService searchRuleService = mock(SearchRuleService.class);

    @Test
    void shouldSkipParsingWhenTargetMetadataIsCached() {
        when(registry.strategyNames()).thenReturn(List.of("character-format", "paragraph-format"));
        when(searchRuleService.activeRules()).thenReturn(List.of());

        ParagraphMeta paragraph = ParagraphMeta.builder().index(0).text("正文").build();
        BlockMeta block = BlockMeta.builder().type("paragraph").paragraph(paragraph).build();
        SectionMeta section = mock(SectionMeta.class);
        when(section.getBlocks()).thenReturn(List.of(block));
        DocumentMeta template = mock(DocumentMeta.class);
        when(template.getSections()).thenReturn(List.of(section));

        CheckContext context = CheckContext.builder()
                .templateMeta(template)
                .targetMeta(DocumentMeta.builder().metadataVersion(6).build())
                .build();

        AgentPlan plan = new AgentPlanner(registry, searchRuleService, properties(12)).plan(context);

        assertThat(plan.tools()).doesNotContain("parse_document");
        assertThat(plan.tools()).contains("character-format", "paragraph-format");
        assertThat(plan.tools()).last().isEqualTo("dsh_compare");
    }

    @Test
    void shouldParseFirstWhenTargetMetadataIsMissing() {
        when(registry.strategyNames()).thenReturn(List.of("character-format"));
        when(searchRuleService.activeRules()).thenReturn(List.of());

        DocumentMeta template = mock(DocumentMeta.class);
        when(template.getSections()).thenReturn(List.of());
        CheckContext context = CheckContext.builder().templateMeta(template).build();

        AgentPlan plan = new AgentPlanner(registry, searchRuleService, properties(12)).plan(context);

        assertThat(plan.tools()).first().isEqualTo("parse_document");
        assertThat(plan.tools()).last().isEqualTo("dsh_compare");
    }

    @Test
    void shouldKeepDshWhenStepBudgetTrimsPlan() {
        when(registry.strategyNames()).thenReturn(List.of("character-format", "paragraph-format", "table-format"));
        when(searchRuleService.activeRules()).thenReturn(List.of());

        ParagraphMeta paragraph = ParagraphMeta.builder().index(0).text("正文").build();
        BlockMeta block = BlockMeta.builder().type("paragraph").paragraph(paragraph).build();
        SectionMeta section = mock(SectionMeta.class);
        when(section.getBlocks()).thenReturn(List.of(block));
        DocumentMeta template = mock(DocumentMeta.class);
        when(template.getSections()).thenReturn(List.of(section));

        AgentPlan plan = new AgentPlanner(registry, searchRuleService, properties(3))
                .plan(CheckContext.builder().templateMeta(template).targetMeta(DocumentMeta.builder().build()).build());

        assertThat(plan.tools()).hasSize(3);
        assertThat(plan.tools()).last().isEqualTo("dsh_compare");
    }

    private AgentProperties properties(int maxSteps) {
        AgentProperties properties = new AgentProperties();
        properties.setMaxSteps(maxSteps);
        properties.setTokenBudget(1000);
        return properties;
    }
}
