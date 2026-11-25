package com.doccheck.domain.dto;

import lombok.Data;

import java.time.LocalDateTime;

/** 单次 Agent 工具调用的可观测轨迹。 */
@Data
public class AgentStepVO {

    private Integer seq;
    private String toolName;
    private String title;
    private String status;
    private String inputSummary;
    private String outputSummary;
    private Integer diffCount;
    private Long durationMs;
    private Integer estimatedTokens;
    private LocalDateTime createdAt;
}
