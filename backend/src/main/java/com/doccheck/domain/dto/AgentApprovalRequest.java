package com.doccheck.domain.dto;

import lombok.Data;

/** 人工审批请求；approved=false 时 comment 建议填写拒绝原因。 */
@Data
public class AgentApprovalRequest {

    private Boolean approved;
    private String comment;
}
