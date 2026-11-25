package com.doccheck.agent;

import com.doccheck.domain.model.FormatDiff;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

/** 单个 Agent 工具的返回。失败是观察结果，不直接等于任务失败，由编排器决定重试/降级。 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class AgentToolResult {

    private boolean success;
    private List<FormatDiff> diffs;
    private String observation;
    private String error;
    private int estimatedTokens;
    private String rawJson;

    public static AgentToolResult ok(List<FormatDiff> diffs, String observation, int estimatedTokens) {
        return AgentToolResult.builder()
                .success(true)
                .diffs(diffs == null ? List.of() : diffs)
                .observation(observation)
                .estimatedTokens(Math.max(1, estimatedTokens))
                .build();
    }

    public static AgentToolResult fail(String error, String observation) {
        return AgentToolResult.builder()
                .success(false)
                .diffs(List.of())
                .error(error)
                .observation(observation)
                .estimatedTokens(1)
                .build();
    }
}
