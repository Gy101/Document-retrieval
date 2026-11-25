package com.doccheck.agent;

import com.doccheck.check.DiffSupport;
import com.doccheck.check.MetaIndex;
import com.doccheck.domain.model.FormatDiff;
import com.doccheck.parser.model.DocumentMeta;
import com.doccheck.parser.model.ParagraphMeta;
import com.doccheck.parser.model.TableMeta;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 工具结果归一化：与旧管线保持相同的去重、排序与编号规则。 */
public final class AgentDiffNormalizer {

    private AgentDiffNormalizer() {
    }

    public static List<FormatDiff> normalize(List<FormatDiff> diffs, int maxDiffs) {
        Map<String, FormatDiff> unique = new LinkedHashMap<>();
        if (diffs != null) {
            for (FormatDiff diff : diffs) {
                if (diff == null || diff.getDiffType() == null) {
                    continue;
                }
                if (diff.getAnchorPath() == null || diff.getAnchorPath().isBlank()) {
                    diff.setAnchorPath("body.p[0]");
                }
                unique.putIfAbsent(diff.dedupeKey(), diff);
            }
        }
        List<FormatDiff> result = new ArrayList<>(unique.values());
        result.sort(Comparator
                .comparingInt((FormatDiff d) -> anchorOrder(d.getAnchorPath()))
                .thenComparingInt(d -> severityRank(d.getSeverity()))
                .thenComparing(d -> d.getDiffType() == null ? "" : d.getDiffType()));
        if (result.size() > maxDiffs) {
            result = new ArrayList<>(result.subList(0, maxDiffs));
        }
        for (int i = 0; i < result.size(); i++) {
            FormatDiff diff = result.get(i);
            diff.setSeq(i + 1);
            if (diff.getDiffId() == null || diff.getDiffId().isBlank()) {
                diff.setDiffId(String.format("D%03d", i + 1));
            }
            if (diff.getLocation() == null || diff.getLocation().isBlank()) {
                diff.setLocation("第 " + (i + 1) + " 处");
            }
        }
        return result;
    }

    private static int severityRank(String severity) {
        if ("high".equals(severity)) {
            return 0;
        }
        if ("middle".equals(severity)) {
            return 1;
        }
        return 2;
    }

    private static int anchorOrder(String anchor) {
        if (anchor == null) {
            return 900000;
        }
        if (anchor.startsWith("header")) {
            return 500000;
        }
        if (anchor.startsWith("footer")) {
            return 600000;
        }
        if (anchor.contains(".table[")) {
            return 100000;
        }
        try {
            int start = anchor.indexOf("p[");
            int end = anchor.indexOf(']', start);
            if (start >= 0 && end > start) {
                return Integer.parseInt(anchor.substring(start + 2, end)) * 100;
            }
        } catch (RuntimeException ignored) {
            // 非标准锚点排在最后，交给稳定排序兜底。
        }
        return 90000;
    }
}
