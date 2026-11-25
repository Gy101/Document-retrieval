package com.doccheck.domain.dto;

import lombok.Data;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/** Agent 运行详情：计划、轨迹、预算与审批状态。 */
@Data
public class AgentRunVO {

    private Long id;
    private Long taskId;
    private String status;
    private Integer stepCount;
    private Integer tokenBudget;
    private Integer tokenUsed;
    private String approvalStatus;
    private String approvalReason;
    private String approvalComment;
    private String errorMessage;
    private LocalDateTime startedAt;
    private LocalDateTime finishedAt;
    /** Planner 原始 JSON，前端用于展示计划依据与工具顺序。 */
    private Object plan;
    private Object state;
    private List<AgentStepVO> steps = new ArrayList<>();
}
