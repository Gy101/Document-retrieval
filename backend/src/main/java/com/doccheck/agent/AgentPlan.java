package com.doccheck.agent;

import java.util.List;

/** Planner 产出：工具列表 + 选择理由，持久化到 agent_run.plan_json 供前端解释。 */
public record AgentPlan(String rationale, List<String> tools, int maxSteps, int tokenBudget) {
}
