package com.doccheck.check;

import com.doccheck.domain.model.FormatDiff;
import com.doccheck.parser.model.DocumentMeta;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class CheckOutcome {

    private DocumentMeta targetMeta;
    private List<FormatDiff> diffs;
    private String summary;
    private int highCount;
    private int middleCount;
    private int lowCount;
    private String rawResultJson;
}
