package com.doccheck.agent;

import com.doccheck.check.CheckContext;
import com.doccheck.domain.model.FormatDiff;
import com.doccheck.parser.model.DocumentMeta;
import lombok.Data;

import java.util.ArrayList;
import java.util.List;

/** 工具执行期间的可变上下文；只存在于单次任务线程内，不跨任务共享。 */
@Data
public class AgentToolContext {

    private Long taskId;
    private CheckContext checkContext;
    private DocumentMeta targetMeta;
    private List<FormatDiff> diffs = new ArrayList<>();
    private List<String> observations = new ArrayList<>();
    private List<String> selectedTools = List.of();
    private String rawResultJson;

    public void addDiffs(List<FormatDiff> items) {
        if (items != null) {
            diffs.addAll(items);
        }
    }

    public void observe(String message) {
        if (message != null && !message.isBlank()) {
            observations.add(message);
        }
    }

    public CheckContext contextWithTarget() {
        CheckContext source = checkContext;
        return CheckContext.builder()
                .taskId(source.getTaskId())
                .template(source.getTemplate())
                .templateMeta(source.getTemplateMeta())
                .targetMeta(targetMeta)
                .targetFilePath(source.getTargetFilePath())
                .targetFileName(source.getTargetFileName())
                .customRules(source.getCustomRules())
                .build();
    }
}
