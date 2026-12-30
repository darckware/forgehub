"""MSG-071: send_agent_message(notice=True) never files a runnable task by mistake."""
import asyncio

import pytest

from test_messages_mcp_identity import load


@pytest.fixture
def mcp(monkeypatch):
    module, calls = load(), []

    async def call(method, path, **kwargs):
        calls.append(kwargs["json"])
        return {"number": 7, "id": "x", "is_notice": module.answer_is_notice}
    module.answer_is_notice = True
    monkeypatch.setattr(module, "_call", call)
    return module, calls


def send(module, **values):
    tool = getattr(module.send_agent_message, "fn", module.send_agent_message)
    return asyncio.run(tool(subject="s", body="b", from_agent="porthus", **values))


def test_a_notice_carries_no_schedule(mcp):
    module, calls = mcp
    assert "nothing runs" in send(module, to_agent="athos", notice=True, about=5)
    assert calls == [{"from_agent": "porthus", "target_agent_slug": "athos", "subject": "s", "body": "b",
                      "origin_type": "task", "notice": True, "about_number": 5}]


@pytest.mark.parametrize("values", [
    {"notice": True}, {"notice": True, "to_agent": "porthus"}, {"notice": True, "to_agent": "athos", "requires_response": True},
    {"notice": True, "to_agent": "athos", "continues": 3}, {"to_agent": "athos", "about": 5}])
def test_a_contradictory_call_sends_nothing(mcp, values):
    module, calls = mcp
    assert send(module, **values).startswith("Nothing sent") and calls == []


def test_an_older_forgehub_is_reported(mcp):
    module, _ = mcp
    module.answer_is_notice = False
    assert send(module, to_agent="athos", notice=True).startswith("Warning")


def test_an_ordinary_task_is_unchanged(mcp):
    module, calls = mcp
    send(module, to_agent="athos")
    assert "notice" not in calls[0] and calls[0]["scheduled_at"]
