package com.doccheck.domain.dto;

import com.doccheck.parser.model.DocumentMeta;

/**
 * Python Agent 调用单个格式策略时的请求。
 */
public record InternalStrategyRequest(
        String strategy,
        DocumentMeta template,
        DocumentMeta target,
        String customRules
) {
}
