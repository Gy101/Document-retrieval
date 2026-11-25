package com.doccheck.service;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.doccheck.common.BizException;
import com.doccheck.domain.dto.AgentRunVO;
import com.doccheck.domain.dto.AgentStepVO;
import com.doccheck.domain.entity.AgentRun;
import com.doccheck.domain.entity.AgentStep;
import com.doccheck.mapper.AgentRunMapper;
import com.doccheck.mapper.AgentStepMapper;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.util.List;

/** Agent 运行轨迹查询；审批动作在 TaskService 中完成，避免权限判断分散。 */
@Service
@RequiredArgsConstructor
public class AgentRunService {

    private final TaskService taskService;
    private final AgentRunMapper runMapper;
    private final AgentStepMapper stepMapper;
    private final ObjectMapper objectMapper;

    public AgentRunVO detail(Long taskId) {
        taskService.requireOwned(taskId);
        AgentRun run = runMapper.selectOne(Wrappers.<AgentRun>lambdaQuery()
                .eq(AgentRun::getTaskId, taskId).last("limit 1"));
        if (run == null) {
            throw new BizException(404, "该任务没有 Agent 运行记录");
        }
        AgentRunVO vo = new AgentRunVO();
        vo.setId(run.getId());
        vo.setTaskId(run.getTaskId());
        vo.setStatus(run.getStatus());
        vo.setStepCount(run.getStepCount());
        vo.setTokenBudget(run.getTokenBudget());
        vo.setTokenUsed(run.getTokenUsed());
        vo.setApprovalStatus(run.getApprovalStatus());
        vo.setApprovalReason(run.getApprovalReason());
        vo.setApprovalComment(run.getApprovalComment());
        vo.setErrorMessage(run.getErrorMessage());
        vo.setStartedAt(run.getStartedAt());
        vo.setFinishedAt(run.getFinishedAt());
        vo.setPlan(readJson(run.getPlanJson()));
        vo.setState(readJson(run.getStateJson()));
        List<AgentStep> steps = stepMapper.selectList(Wrappers.<AgentStep>lambdaQuery()
                .eq(AgentStep::getRunId, run.getId())
                .orderByAsc(AgentStep::getSeq));
        vo.setSteps(steps.stream().map(this::toStep).toList());
        return vo;
    }

    private AgentStepVO toStep(AgentStep step) {
        AgentStepVO vo = new AgentStepVO();
        vo.setSeq(step.getSeq());
        vo.setToolName(step.getToolName());
        vo.setTitle(step.getTitle());
        vo.setStatus(step.getStatus());
        vo.setInputSummary(step.getInputSummary());
        vo.setOutputSummary(step.getOutputSummary());
        vo.setDiffCount(step.getDiffCount());
        vo.setDurationMs(step.getDurationMs());
        vo.setEstimatedTokens(step.getEstimatedTokens());
        vo.setCreatedAt(step.getCreatedAt());
        return vo;
    }

    private JsonNode readJson(String value) {
        if (!StringUtils.hasText(value)) {
            return null;
        }
        try {
            return objectMapper.readTree(value);
        } catch (Exception e) {
            return null;
        }
    }
}
