package com.doccheck.domain.dto;

import com.doccheck.parser.model.DocumentMeta;

import java.util.List;

/**
 * Python Agent 调用 DSH 比对时的请求。
 */
public record InternalCompareRequest(
        DocumentMeta template,
        DocumentMeta target,
        String customRules,
        List<String> promptGuidance
) {
}
