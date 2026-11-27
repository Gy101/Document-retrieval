from app.agent.normalize import normalize_diffs


def test_deduplicates_and_sorts_high_first():
    raw = [
        {"anchorPath": "body.p[2]", "diffType": "字体", "severity": "low", "templateFormat": "宋体", "actualFormat": "仿宋"},
        {"anchorPath": "body.p[1]", "diffType": "字号", "severity": "high", "templateFormat": "22pt", "actualFormat": "18pt"},
        {"anchorPath": "body.p[2]", "diffType": "字体", "severity": "low", "templateFormat": "宋体", "actualFormat": "仿宋"},
    ]
    diffs = normalize_diffs(raw)
    assert len(diffs) == 2
    assert diffs[0]["severity"] == "high"
    assert diffs[0]["diffNo"] == "D001"
    assert diffs[1]["seq"] == 2


def test_unknown_severity_defaults_middle():
    diffs = normalize_diffs([{"anchor": "body.p[0]", "severity": "notice"}])
    assert diffs[0]["severity"] == "middle"
    assert diffs[0]["anchorPath"] == "body.p[0]"
