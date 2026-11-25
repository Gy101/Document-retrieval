package com.doccheck.agent;

import com.doccheck.check.CheckOutcome;

/** Agent 执行结果：CheckOutcome 交给 TaskService 持久化，审批门只暂停落库。 */
public record AgentResult(
        Long runId,
        CheckOutcome outcome,
        AgentPlan plan,
        boolean approvalRequired,
        String approvalReason,
        int tokenUsed,
        int stepCount
) {
}
