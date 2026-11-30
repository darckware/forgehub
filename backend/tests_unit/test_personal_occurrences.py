from app.core.personal_occurrences import parse_occurrence


def test_follow_up_requires_an_offered_occurrence():
    candidate = "9bbdf727-bf7e-4f17-adc6-39f052ff7bb1"
    report = {"titulo": "Bomba com defeito", "detalhes": "Aulas da tarde ainda sem confirmação",
              "unidade": "Casa B", "ocorrencia_id": candidate}
    assert parse_occurrence(report, {candidate})["existing_id"] == candidate
    assert parse_occurrence(report, set())["existing_id"] is None
    assert parse_occurrence({"titulo": " ", "detalhes": "ok"}, set()) is None
    assert parse_occurrence(None, set()) is None


def test_group_records_respect_cursor_and_source(tmp_path):
    import json

    from app.mcp.personal_group_sources import message_reference, recent_records

    group = "123@g.us"
    old = {"chat": group, "ts": 1, "texto": "old"}
    report = {"chat": group, "ts": 2, "texto": "new"}
    other = {"chat": "456@g.us", "ts": 2, "texto": "another group"}
    future = {"chat": group, "ts": 5, "texto": "future"}
    (tmp_path / "123.jsonl").write_text(
        "\n".join(json.dumps(row) for row in [future, report, other, old]), encoding="utf-8"
    )
    ref = message_reference(group, report)
    assert recent_records(tmp_path, group, (1, message_reference(group, old)), 4, 5) == [(2, ref, report)]
    assert recent_records(tmp_path, group, (2, ref), 4, 5) == []


async def test_owner_actions_deny_agent_before_database_access():
    import pytest
    from fastapi import HTTPException

    from app.api.routes.personal_occurrences import ActionIn, apply_action, list_occurrences

    with pytest.raises(HTTPException) as error:
        await list_occurrences(actor="maia", db=None)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        await apply_action(ActionIn(action="archive", ids=["9bbdf727-bf7e-4f17-adc6-39f052ff7bb1"]), actor="maia", db=None)
    assert error.value.status_code == 403
