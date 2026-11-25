package com.doccheck.domain.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 单次工具调用轨迹，供前端时间线与问题排查。 */
@Data
@TableName("agent_step")
public class AgentStep {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long runId;

    private Long taskId;

    private Integer seq;

    private String toolName;

    private String title;

    /** SUCCESS / FAILED / SKIPPED */
    private String status;

    private String inputSummary;

    private String outputSummary;

    private Integer diffCount;

    private Long durationMs;

    private Integer estimatedTokens;

    private LocalDateTime createdAt;
}
