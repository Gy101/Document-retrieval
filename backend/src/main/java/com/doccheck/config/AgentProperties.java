package com.doccheck.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Agent 编排配置。
 *
 * <p>预算用于限制一次任务的工具调用次数与估算 token，避免 Planner 无限扩展；
 * 审批阈值只统计最终合并后的差异，默认阈值较高，不会让普通任务频繁停在审批。</p>
 */
@Data
@ConfigurationProperties(prefix = "check.agent")
public class AgentProperties {

    /** 关闭后退回原有固定模板方法管线，便于灰度与故障回滚。 */
    private boolean enabled = true;

    /** 单次任务最多执行多少个工具步骤。 */
    private int maxSteps = 12;

    /** 估算 token 预算（按 JSON 字符数 / 4 估算）。 */
    private int tokenBudget = 120000;

    /** 是否启用人工审批门。 */
    private boolean requireApproval = true;

    /** 高危差异达到该数量时暂停并请求人工确认。 */
    private int approvalHighThreshold = 10;

    /** 中危差异达到该数量时暂停并请求人工确认。 */
    private int approvalMiddleThreshold = 50;

    /** 同一任务最多进行几轮计划（首轮 + 基于观察的补跑）。 */
    private int maxPlanRounds = 2;
}
