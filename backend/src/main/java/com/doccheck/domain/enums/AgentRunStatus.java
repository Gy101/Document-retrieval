package com.doccheck.domain.enums;

/** Agent 运行状态，与任务状态解耦，便于单独展示轨迹与审批。 */
public enum AgentRunStatus {
    RUNNING,
    WAITING_APPROVAL,
    COMPLETED,
    FAILED
}
