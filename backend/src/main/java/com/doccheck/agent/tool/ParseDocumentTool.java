package com.doccheck.agent.tool;

import com.doccheck.agent.AgentTool;
import com.doccheck.agent.AgentToolContext;
import com.doccheck.agent.AgentToolResult;
import com.doccheck.parser.DocxParser;
import com.doccheck.parser.model.DocumentMeta;
import lombok.RequiredArgsConstructor;

import java.nio.file.Path;
import java.util.List;

/** 文档解析工具：已有缓存目标元数据时直接复用，避免 Agent 重跑解析。 */
@RequiredArgsConstructor
public class ParseDocumentTool implements AgentTool {

    private final DocxParser docxParser;

    @Override
    public String name() {
        return "parse_document";
    }

    @Override
    public String title() {
        return "解析 DOCX 元数据";
    }

    @Override
    public AgentToolResult execute(AgentToolContext context) {
        if (context.getTargetMeta() != null) {
            return AgentToolResult.ok(List.of(), "复用已有解析结果，跳过重复解析", 1);
        }
        try {
            DocumentMeta meta = docxParser.parse(Path.of(context.getCheckContext().getTargetFilePath()),
                    context.getCheckContext().getTargetFileName());
            context.setTargetMeta(meta);
            int paragraphs = meta.getSections() == null ? 0 : meta.getSections().stream()
                    .filter(s -> s.getBlocks() != null)
                    .mapToInt(s -> (int) s.getBlocks().stream().filter(b -> b.getParagraph() != null).count())
                    .sum();
            int tables = meta.getSections() == null ? 0 : meta.getSections().stream()
                    .filter(s -> s.getBlocks() != null)
                    .mapToInt(s -> (int) s.getBlocks().stream().filter(b -> b.getTable() != null).count())
                    .sum();
            return AgentToolResult.ok(List.of(),
                    "解析完成：%d 个节、%d 个段落、%d 个表格".formatted(
                            meta.getSections() == null ? 0 : meta.getSections().size(), paragraphs, tables), 200);
        } catch (Exception e) {
            return AgentToolResult.fail("文档解析失败: " + e.getMessage(), "解析工具异常，后续格式工具将无法执行");
        }
    }
}
