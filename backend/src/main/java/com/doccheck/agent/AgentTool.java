package com.doccheck.agent;

/** Agent 可调用工具。实现类由 AgentToolRegistry 统一注册，Planner 只认识工具名。 */
public interface AgentTool {

    String name();

    String title();

    AgentToolResult execute(AgentToolContext context);
}
