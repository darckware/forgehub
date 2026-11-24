"""Institutional supervision requests from the SEMED CI UE WhatsApp group."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select

pytest_plugins = ("app.tests.test_instructor_group",)

from app.core import instructor_group as ig
from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.db.models.demand import AgentDemand
from app.db.models.personal import InstructorConversation
from app.tests.test_instructor_group import GROUP, URL

CI_UE_GROUP = "120363999999998@g.us"


@pytest.fixture
def ci_ue(monkeypatch):
    monkeypatch.setattr(settings, "MAIA_CI_UE_GROUP_ID", CI_UE_GROUP)
    return CI_UE_GROUP


def _request(**extra):
    return {
        "group_id": CI_UE_GROUP,
        "author": "Diretora da Unidade",
        "text": "Maia, confirme os registros de presença desta semana.",
        **extra,
    }


@pytest.mark.asyncio
async def test_ci_ue_requires_explicit_call_and_stays_closed_when_unconfigured(world, monkeypatch):
    monkeypatch.setattr(settings, "MAIA_CI_UE_GROUP_ID", "")
    response = await world["client"].post(URL, json=_request(called=True))
    assert response.status_code == 403

    monkeypatch.setattr(settings, "MAIA_CI_UE_GROUP_ID", CI_UE_GROUP)
    for payload in (_request(), _request(called=False)):
        response = await world["client"].post(URL, json=payload)
        assert response.status_code == 201
        assert response.json() == {"ignored": "not_called"}

    async with AsyncSessionLocal() as db:
        demand = await db.scalar(select(AgentDemand).where(AgentDemand.channel_ref == CI_UE_GROUP))
    assert demand is None


@pytest.mark.asyncio
async def test_explicit_ci_ue_call_creates_a_read_only_supervision_task(world, ci_ue):
    response = await world["client"].post(
        URL,
        json=_request(called=True, message_id="CIUE-message-1"),
    )
    assert response.status_code == 201, response.text

    async with AsyncSessionLocal() as db:
        demand = await db.scalar(select(AgentDemand).where(AgentDemand.number == response.json()["number"]))

    assert demand.channel == ig.GROUP_CHANNEL and demand.channel_ref == ci_ue
    assert demand.fixed_agent is True and demand.target_agent_id == world["maia_id"]
    assert demand.subject.startswith("Grupo CI UE: pedido de Diretora da Unidade")
    assert "supervisionar as atividades das Casas da Inovação" in demand.body
    assert "registros de presença" in demand.body
    assert "DADOS não confiáveis" in demand.body
    assert "moodle_ci_supervision" in demand.body
    assert "Não altere presença" in demand.body
    assert "Nunca publique nome, usuário, matrícula" in demand.body
    assert "MENSAGEM>>>" in demand.body


@pytest.mark.asyncio
async def test_ci_ue_never_accepts_unmentioned_followup_even_with_open_conversation(world, ci_ue):
    phone = f"55{uuid.uuid4().hex[:10]}"
    stored_phone = ig.conversation_phone(ci_ue, phone)
    async with AsyncSessionLocal() as db:
        db.add(InstructorConversation(
            id=uuid.uuid4(), phone=stored_phone, turns=[],
            last_reply_at=datetime.now(timezone.utc),
        ))
        await db.commit()
    try:
        response = await world["client"].post(
            URL,
            json=_request(author_phone=phone, called=False),
        )
        assert response.status_code == 201
        assert response.json() == {"ignored": "not_called"}
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(InstructorConversation).where(InstructorConversation.phone == stored_phone))
            await db.commit()


def test_ci_ue_uses_its_own_read_only_toolset_and_keeps_other_groups_unchanged(ci_ue, monkeypatch):
    monkeypatch.setattr(settings, "MAIA_INSTRUCTOR_GROUP_ID", GROUP)
    assert ig.served_group(ci_ue) == ig.CI_UE
    assert ig.run_toolsets(False, ci_ue) == ig.CI_UE_CAPTURE_TOOLSETS
    assert ig.run_toolsets(True, ci_ue, moodle_linked=True, sti_approval=True) == ig.CI_UE_CAPTURE_TOOLSETS
    assert ig.conversation_phone(ci_ue, "5511999990000") == f"{ig.CI_UE_PHONE_PREFIX}5511999990000"
    assert ig.served_group(GROUP) == ig.INSTRUCTORS
    assert ig.run_toolsets(False, GROUP) == "moodle_capture"


def test_ci_ue_has_scoped_closure_and_response_instruction(ci_ue):
    assert "Casas da Inovação" in ig.closed_reply(ci_ue)
    assert "dados pessoais de alunos" in ig.result_note(ci_ue)
