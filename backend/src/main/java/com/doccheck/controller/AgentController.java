package com.doccheck.controller;

import com.doccheck.common.ApiResponse;
import com.doccheck.domain.dto.AgentApprovalRequest;
import com.doccheck.domain.dto.AgentRunVO;
import com.doccheck.domain.dto.TaskVO;
import com.doccheck.service.AgentRunService;
import com.doccheck.service.TaskService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

/** Agent 轨迹与人工审批入口。 */
@RestController
@RequestMapping("/api/tasks/{taskId}/agent")
@RequiredArgsConstructor
public class AgentController {

    private final AgentRunService agentRunService;
    private final TaskService taskService;

    @GetMapping("/run")
    public ApiResponse<AgentRunVO> run(@PathVariable Long taskId) {
        return ApiResponse.ok(agentRunService.detail(taskId));
    }

    @PostMapping("/approve")
    public ApiResponse<TaskVO> approve(@PathVariable Long taskId,
                                       @RequestBody AgentApprovalRequest request) {
        boolean approved = request.getApproved() != null && request.getApproved();
        return ApiResponse.ok(taskService.approveAgent(taskId, approved, request.getComment()));
    }
}
