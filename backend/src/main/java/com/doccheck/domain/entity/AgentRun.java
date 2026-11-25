package com.doccheck.domain.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 一次校验任务的 Agent 运行记录。pendingResultJson 只在等待审批时保存完整结果。 */
@Data
@TableName("agent_run")
public class AgentRun {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long taskId;

    /** RUNNING / WAITING_APPROVAL / COMPLETED / FAILED */
    private String status;

    private String planJson;

    private String stateJson;

    private String pendingResultJson;

    private Integer stepCount;

    private Integer tokenBudget;

    private Integer tokenUsed;

    /** NONE / PENDING / APPROVED / REJECTED */
    private String approvalStatus;

    private String approvalReason;

    private String approvalComment;

    private String errorMessage;

    private LocalDateTime startedAt;

    private LocalDateTime finishedAt;

    private LocalDateTime createdAt;

    private LocalDateTime updatedAt;
}
