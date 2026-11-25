package com.doccheck.agent;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.doccheck.check.CheckContext;
import com.doccheck.check.CheckOutcome;
import com.doccheck.common.BizException;
import com.doccheck.config.AgentProperties;
import com.doccheck.config.ValidationProperties;
import com.doccheck.domain.entity.AgentRun;
import com.doccheck.domain.entity.AgentStep;
import com.doccheck.domain.enums.AgentRunStatus;
import com.doccheck.domain.enums.Severity;
import com.doccheck.domain.model.FormatDiff;
import com.doccheck.mapper.AgentRunMapper;
import com.doccheck.mapper.AgentStepMapper;
import com.doccheck.parser.model.DocumentMeta;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Agent 编排器：Planner 选工具 → 逐个执行 → 观察结果 → 失败重试/补跑 → 汇总。
 *
 * <p>与旧管线的区别：这里不再固定跑所有策略，而是按模板特征选择；
 * 每次工具调用都会落 agent_step，运行状态落 agent_run，可暂停等待人工审批。</p>
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AgentOrchestrator {

    private final AgentPlanner planner;
    private final AgentToolRegistry registry;
    private final AgentRunMapper runMapper;
    private final AgentStepMapper stepMapper;
    private final ObjectMapper objectMapper;
    private final AgentProperties properties;
    private final ValidationProperties validationProperties;

    public AgentResult run(CheckContext context, com.doccheck.check.ProgressCallback progress) {
        Long taskId = context.getTaskId();
        AgentRun run = ensureRun(taskId);
        AgentPlan plan = planner.plan(context);
        persistPlan(run, plan);
        progress.update(6, "Agent 规划完成 · " + plan.tools().size() + " 个工具");

        AgentToolContext toolContext = new AgentToolContext();
        toolContext.setTaskId(taskId);
        toolContext.setCheckContext(context);
        toolContext.setTargetMeta(context.getTargetMeta());
        toolContext.setSelectedTools(plan.tools());

        Map<String, Integer> attempts = new LinkedHashMap<>();
        Set<String> executed = new LinkedHashSet<>();
        List<AgentStep> steps = new ArrayList<>();
        int tokenUsed = 0;
        int seq = 0;
        int round = 0;
        boolean budgetExceeded = false;
        String lastObservation = "尚未执行工具";

        while (round < Math.max(1, properties.getMaxPlanRounds())) {
            List<String> pending = plan.tools().stream()
                    .filter(name -> !attempts.containsKey(name))
                    .toList();
            if (pending.isEmpty()) {
                pending = plan.tools().stream()
                        .filter(name -> attempts.getOrDefault(name, 0) == 1 && failed(steps, name))
                        .toList();
            }
            if (pending.isEmpty()) {
                break;
            }
            round++;
            for (String toolName : pending) {
                if (seq >= properties.getMaxSteps()) {
                    budgetExceeded = true;
                    break;
                }
                AgentTool tool = registry.get(toolName);
                if (tool == null) {
                    continue;
                }
                if (tokenUsed >= properties.getTokenBudget()) {
                    budgetExceeded = true;
                    break;
                }
                seq++;
                attempts.merge(toolName, 1, Integer::sum);
                executed.add(toolName);
                long start = System.currentTimeMillis();
                progress.update(Math.min(88, 10 + seq * 6), "执行工具：" + tool.title());
                AgentToolResult result;
                try {
                    result = tool.execute(toolContext);
                } catch (RuntimeException e) {
                    result = AgentToolResult.fail("工具异常: " + e.getMessage(), tool.title() + " 执行异常");
                }
                if (result == null) {
                    result = AgentToolResult.fail("工具返回空结果", tool.title() + " 返回空结果");
                }
                toolContext.addDiffs(result.getDiffs());
                tokenUsed += Math.max(1, result.getEstimatedTokens());
                if (result.getRawJson() != null) {
                    toolContext.setRawResultJson(result.getRawJson());
                }
                lastObservation = result.getObservation() == null ? tool.title() : result.getObservation();
                toolContext.observe(lastObservation);
                AgentStep step = saveStep(run, taskId, seq, tool, result,
                        System.currentTimeMillis() - start, lastObservation);
                steps.add(step);
                saveState(run, executed, lastObservation, toolContext.getDiffs().size(), tokenUsed, seq);
                if ("parse_document".equals(toolName) && toolContext.getTargetMeta() == null) {
                    throw new BizException(422, "待校验文档解析失败: " + result.getError());
                }
                if (tokenUsed > properties.getTokenBudget()) {
                    budgetExceeded = true;
                    break;
                }
            }
            if (budgetExceeded) {
                break;
            }
            // 观察阶段：必要时补跑模板批注策略（例如模板元数据晚到或首次计划漏选）。
            if (!attempts.containsKey("template-comment")
                    && context.getTemplateMeta() != null
                    && context.getTemplateMeta().getComments() != null
                    && !context.getTemplateMeta().getComments().isEmpty()) {
                plan = new AgentPlan(plan.rationale() + "；观察后发现模板批注，补跑批注策略",
                        append(plan.tools(), "template-comment"), plan.maxSteps(), plan.tokenBudget());
                persistPlan(run, plan);
            }
        }

        if (toolContext.getTargetMeta() == null) {
            throw new BizException(422, "待校验文档解析失败，Agent 无法继续");
        }

        List<FormatDiff> merged = AgentDiffNormalizer.normalize(toolContext.getDiffs(),
                validationProperties.getMaxDiffs());
        int high = count(merged, Severity.HIGH);
        int middle = count(merged, Severity.MIDDLE);
        int low = merged.size() - high - middle;
        String summary = "共发现 " + merged.size() + " 处格式差异，其中高危 " + high
                + " 处、中危 " + middle + " 处、低危 " + low + " 处。";
        if (budgetExceeded) {
            summary += "（Agent 预算/步数已耗尽，提前结束）";
        }
        if (steps.stream().anyMatch(s -> "dsh_compare".equals(s.getToolName()) && "FAILED".equals(s.getStatus()))) {
            summary += "（DSH 比对不可用，已保留本地规则结果）";
        }
        boolean approval = properties.isRequireApproval()
                && ((high > 0 && high >= properties.getApprovalHighThreshold())
                || (middle > 0 && middle >= properties.getApprovalMiddleThreshold()));
        String reason = approval
                ? "发现 " + high + " 处高危、" + middle + " 处中危差异，达到人工审批阈值，结果暂未入库。"
                : null;

        CheckOutcome outcome = CheckOutcome.builder()
                .targetMeta(toolContext.getTargetMeta())
                .diffs(merged)
                .summary(summary)
                .highCount(high)
                .middleCount(middle)
                .lowCount(low)
                .rawResultJson(toolContext.getRawResultJson())
                .build();

        AgentResult result = new AgentResult(run.getId(), outcome, plan, approval, reason, tokenUsed, seq);
        finishRun(run, result, budgetExceeded ? "预算或步数耗尽" : lastObservation);
        progress.update(approval ? 96 : 92, approval ? "等待人工审批" : "Agent 工具编排完成");
        return result;
    }

    public void fail(Long taskId, String message) {
        AgentRun run = findByTask(taskId);
        if (run == null || AgentRunStatus.COMPLETED.name().equals(run.getStatus())) {
            return;
        }
        run.setStatus(AgentRunStatus.FAILED.name());
        run.setErrorMessage(truncate(message, 1800));
        run.setFinishedAt(LocalDateTime.now());
        run.setUpdatedAt(LocalDateTime.now());
        runMapper.updateById(run);
    }

    private AgentRun ensureRun(Long taskId) {
        AgentRun existing = findByTask(taskId);
        if (existing != null) {
            stepMapper.delete(Wrappers.<AgentStep>lambdaQuery().eq(AgentStep::getRunId, existing.getId()));
            existing.setStatus(AgentRunStatus.RUNNING.name());
            existing.setApprovalStatus("NONE");
            existing.setApprovalReason(null);
            existing.setApprovalComment(null);
            existing.setPendingResultJson(null);
            existing.setErrorMessage(null);
            existing.setStepCount(0);
            existing.setTokenUsed(0);
            existing.setFinishedAt(null);
            existing.setUpdatedAt(LocalDateTime.now());
            runMapper.updateById(existing);
            return existing;
        }
        AgentRun run = new AgentRun();
        run.setTaskId(taskId);
        run.setStatus(AgentRunStatus.RUNNING.name());
        run.setApprovalStatus("NONE");
        run.setStepCount(0);
        run.setTokenUsed(0);
        run.setStartedAt(LocalDateTime.now());
        run.setCreatedAt(LocalDateTime.now());
        run.setUpdatedAt(LocalDateTime.now());
        runMapper.insert(run);
        return run;
    }

    private AgentRun findByTask(Long taskId) {
        return runMapper.selectOne(Wrappers.<AgentRun>lambdaQuery()
                .eq(AgentRun::getTaskId, taskId).last("limit 1"));
    }

    private void persistPlan(AgentRun run, AgentPlan plan) {
        try {
            run.setPlanJson(objectMapper.writeValueAsString(plan));
            run.setTokenBudget(plan.tokenBudget());
            run.setUpdatedAt(LocalDateTime.now());
            runMapper.updateById(run);
        } catch (Exception e) {
            log.warn("Agent 计划序列化失败: {}", e.getMessage());
        }
    }

    private AgentStep saveStep(AgentRun run, Long taskId, int seq, AgentTool tool,
                               AgentToolResult result, long durationMs, String observation) {
        AgentStep step = new AgentStep();
        step.setRunId(run.getId());
        step.setTaskId(taskId);
        step.setSeq(seq);
        step.setToolName(tool.name());
        step.setTitle(tool.title());
        step.setStatus(result.isSuccess() ? "SUCCESS" : "FAILED");
        step.setInputSummary(tool.title() + " · 目标文档元数据");
        step.setOutputSummary(truncate(result.isSuccess() ? observation : result.getError(), 1000));
        step.setDiffCount(result.getDiffs() == null ? 0 : result.getDiffs().size());
        step.setDurationMs(durationMs);
        step.setEstimatedTokens(result.getEstimatedTokens());
        step.setCreatedAt(LocalDateTime.now());
        stepMapper.insert(step);
        return step;
    }

    private void saveState(AgentRun run, Set<String> executed, String observation,
                           int diffCount, int tokenUsed, int stepCount) {
        try {
            Map<String, Object> state = new LinkedHashMap<>();
            state.put("executedTools", List.copyOf(executed));
            state.put("lastObservation", observation);
            state.put("diffCount", diffCount);
            state.put("tokenUsed", tokenUsed);
            run.setStateJson(objectMapper.writeValueAsString(state));
            run.setTokenUsed(tokenUsed);
            run.setStepCount(stepCount);
            run.setUpdatedAt(LocalDateTime.now());
            runMapper.updateById(run);
        } catch (Exception e) {
            log.debug("Agent 状态持久化失败: {}", e.getMessage());
        }
    }

    private void finishRun(AgentRun run, AgentResult result, String observation) {
        try {
            run.setStatus(result.approvalRequired()
                    ? AgentRunStatus.WAITING_APPROVAL.name() : AgentRunStatus.COMPLETED.name());
            run.setApprovalStatus(result.approvalRequired() ? "PENDING" : "NONE");
            run.setApprovalReason(result.approvalReason());
            run.setTokenUsed(result.tokenUsed());
            run.setStepCount(result.stepCount());
            run.setFinishedAt(LocalDateTime.now());
            run.setUpdatedAt(LocalDateTime.now());
            if (result.approvalRequired()) {
                run.setPendingResultJson(objectMapper.writeValueAsString(result.outcome()));
            }
            Map<String, Object> state = new LinkedHashMap<>();
            state.put("lastObservation", observation);
            state.put("diffCount", result.outcome().getDiffs() == null ? 0 : result.outcome().getDiffs().size());
            run.setStateJson(objectMapper.writeValueAsString(state));
            runMapper.updateById(run);
        } catch (Exception e) {
            throw new BizException(500, "Agent 结果持久化失败: " + e.getMessage(), e);
        }
    }

    private boolean failed(List<AgentStep> steps, String toolName) {
        return steps.stream().anyMatch(s -> toolName.equals(s.getToolName()) && "FAILED".equals(s.getStatus()));
    }

    private List<String> append(List<String> tools, String tool) {
        List<String> result = new ArrayList<>(tools);
        if (!result.contains(tool)) {
            result.add(result.size() - 1, tool);
        }
        return List.copyOf(result);
    }

    private int count(List<FormatDiff> diffs, String severity) {
        return (int) diffs.stream().filter(d -> severity.equals(d.getSeverity())).count();
    }

    private String truncate(String value, int max) {
        if (value == null) {
            return null;
        }
        return value.length() <= max ? value : value.substring(0, max);
    }
}
