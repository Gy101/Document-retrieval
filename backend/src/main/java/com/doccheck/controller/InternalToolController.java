package com.doccheck.controller;

import com.doccheck.check.CheckContext;
import com.doccheck.check.FormatCheckStrategy;
import com.doccheck.common.BizException;
import com.doccheck.domain.dto.InternalCompareRequest;
import com.doccheck.domain.dto.InternalStrategyRequest;
import com.doccheck.domain.model.FormatDiff;
import com.doccheck.dsh.DshClient;
import com.doccheck.dsh.DshCompareRequest;
import com.doccheck.dsh.DshCompareResult;
import com.doccheck.parser.DocxParser;
import com.doccheck.parser.model.DocumentMeta;
import com.doccheck.service.DocxSecurityValidator;
import com.doccheck.service.SearchRuleService;
import com.doccheck.service.TemplateService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 供 Python Agent Harness / MCP Server 调用的内部工具接口。
 *
 * <p>该接口不经过用户 Token 拦截器，必须携带内部令牌。生产环境建议只监听内网，
 * 并由网关限制来源 IP。</p>
 */
@Slf4j
@RestController
@RequestMapping("/api/internal/tools")
@RequiredArgsConstructor
public class InternalToolController {

    private final DocxParser docxParser;
    private final DocxSecurityValidator securityValidator;
    private final TemplateService templateService;
    private final SearchRuleService searchRuleService;
    private final DshClient dshClient;
    private final List<FormatCheckStrategy> strategies;

    @Value("${check.agent.internal-token:dev-internal-token}")
    private String internalToken;

    @PostMapping(value = "/parse", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public DocumentMeta parse(@RequestHeader(value = "X-Internal-Token", required = false) String token,
                              @RequestPart("file") MultipartFile file) {
        verify(token);
        securityValidator.validate(file);
        String name = StringUtils.hasText(file.getOriginalFilename())
                ? file.getOriginalFilename() : "document.docx";
        try {
            return docxParser.parse(file.getInputStream(), name);
        } catch (IOException e) {
            throw new BizException(400, "DOCX 解析失败: " + e.getMessage(), e);
        }
    }

    @GetMapping("/templates/{id}/metadata")
    public Object templateMetadata(@RequestHeader(value = "X-Internal-Token", required = false) String token,
                                   @PathVariable Long id) {
        verify(token);
        return templateService.metadataForAgent(id);
    }

    /**
     * 返回模板批注、YAML 规则和元数据，供 Python 侧构建 RAG 语料。
     */
    @GetMapping("/templates/{id}/knowledge")
    public Map<String, Object> templateKnowledge(@RequestHeader(value = "X-Internal-Token", required = false) String token,
                                                 @PathVariable Long id) {
        verify(token);
        SearchRuleService.Snapshot snapshot = searchRuleService.current();
        List<Object> rules = snapshot.enabled()
                ? snapshot.rules().stream().map(SearchRuleService.CompiledRule::rule).map(r -> (Object) r).toList()
                : List.of();
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("metadata", templateService.metadataForAgent(id));
        result.put("rules", rules);
        result.put("rulesSource", snapshot.source());
        return result;
    }

    @PostMapping("/strategies")
    public Map<String, Object> runStrategy(@RequestHeader(value = "X-Internal-Token", required = false) String token,
                                           @RequestBody InternalStrategyRequest request) {
        verify(token);
        FormatCheckStrategy strategy = strategies.stream()
                .filter(item -> item.name().equals(request.strategy()))
                .findFirst()
                .orElseThrow(() -> new BizException(404, "未知校验策略: " + request.strategy()));
        CheckContext context = CheckContext.builder()
                .templateMeta(request.template())
                .targetMeta(request.target())
                .customRules(request.customRules())
                .build();
        List<FormatDiff> diffs = strategy.precheck(context);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("strategy", strategy.name());
        result.put("dimension", strategy.dimension());
        result.put("guidance", strategy.promptGuidance());
        result.put("diffs", diffs == null ? List.of() : diffs);
        return result;
    }

    @PostMapping("/compare")
    public DshCompareResult compare(@RequestHeader(value = "X-Internal-Token", required = false) String token,
                                    @RequestBody InternalCompareRequest request) {
        verify(token);
        List<String> guidance = request.promptGuidance() == null
                ? new ArrayList<>() : new ArrayList<>(request.promptGuidance());
        return dshClient.compare(new DshCompareRequest(
                request.template(), request.target(), request.customRules(), guidance));
    }

    private void verify(String token) {
        if (!StringUtils.hasText(internalToken) || !internalToken.equals(token)) {
            throw new BizException(403, "内部工具令牌无效");
        }
    }
}
