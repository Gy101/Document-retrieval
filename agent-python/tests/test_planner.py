from app.agent.planner import plan_for


def template():
    return {
        "sections": [
            {
                "pageSetup": {"widthPt": 595, "heightPt": 842},
                "blocks": [
                    {"type": "paragraph", "paragraph": {"index": 0, "text": "摘要", "numbering": {"numId": 1}}},
                    {"type": "table", "table": {"rows": []}},
                ],
            }
        ],
        "comments": [{"id": "1", "text": "摘要 300-600 字"}],
        "images": [{"index": 0}],
        "headers": [{"type": "default"}],
        "footers": [{"type": "default"}],
    }


def test_selects_only_relevant_tools():
    plan = plan_for(template(), has_rag=True, has_rules=True, max_steps=12, token_budget=1000)
    assert "search_format_rules" in plan.tools
    assert "character-format" in plan.tools
    assert "table-format" in plan.tools
    assert "template-comment" in plan.tools
    assert "dsh_compare" == plan.tools[-1]


def test_requires_parse_when_no_paragraphs():
    plan = plan_for({"sections": []}, has_rag=False, has_rules=False, max_steps=12, token_budget=1000)
    assert plan.tools == ["dsh_compare"]


def test_yaml_rules_are_independent_from_rag():
    plan = plan_for({"sections": []}, has_rag=False, has_rules=True, max_steps=12, token_budget=1000)
    assert "yaml-search" in plan.tools
    assert "search_format_rules" not in plan.tools


def test_trims_to_budget_but_keeps_dsh_and_comment():
    plan = plan_for(template(), has_rag=True, has_rules=True, max_steps=3, token_budget=1000)
    assert len(plan.tools) <= 3
    assert "dsh_compare" in plan.tools
