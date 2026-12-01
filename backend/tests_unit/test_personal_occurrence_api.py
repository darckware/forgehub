"""Group occurrences through the real route on the isolated test database.

Idempotent per group + mensagem_ref, a follow-up message joins the same case via occurrence_id,
and recording never creates a demand, a suggestion or a Messages task.
"""
import asyncio
import json
import os
import uuid

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes import personal_occurrences
from app.core.config import assert_test_database_target, settings
from app.core.deps import ActorPrincipal, get_actor_principal
from app.db.base import get_db
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.personal import (PersonalCaptureSuggestion, PersonalDemand, PersonalOccurrence,
                                    PersonalOccurrenceCursor, PersonalOccurrenceReport)
from app.mcp.personal_group_sources import message_reference

CHAT = '120363000000000456@g.us'
OTHER = '120363000000000789@g.us'
URL = '/api/v1/personal/occurrences/reports'
TABLES = [PersonalOccurrence.__table__, PersonalOccurrenceReport.__table__, PersonalOccurrenceCursor.__table__]


@pytest_asyncio.fixture
async def context(tmp_path, monkeypatch):
    assert settings.ENVIRONMENT == 'test', 'Isolated test environment required'
    assert_test_database_target(settings.POSTGRES_HOST, settings.POSTGRES_PORT, settings.POSTGRES_DB, settings.POSTGRES_USER)
    if os.environ.get('PERSONAL_CAPTURE_TEST_RESET') != '1':
        pytest.skip('clears synthetic personal occurrence fixtures: set PERSONAL_CAPTURE_TEST_RESET=1 to run')
    engine = create_async_engine(settings.DATABASE_URL)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    # The shared test database follows main's Alembic head; create only what this branch adds.
    async with engine.begin() as conn:
        existing = await conn.run_sync(lambda c: set(inspect(c).get_table_names(schema=settings.POSTGRES_SCHEMA)))
        created = [t for t in TABLES if t.name not in existing]
        await conn.run_sync(lambda c: [t.create(c) for t in created])
    records = [
        {'ts': 1000.0, 'chat': CHAT, 'autor': 'Instrutor fictício', 'texto': 'Alunos liberados, bomba do bloco B'},
        {'ts': 2260.0, 'chat': CHAT, 'autor': 'Instrutor fictício', 'texto': 'Atualização: unidade sem aulas'},
        {'ts': 1000.0, 'chat': OTHER, 'autor': 'Outra pessoa', 'texto': 'Outro grupo, outro caso'},
    ]
    (tmp_path / '_monitoramento.json').write_text(json.dumps({'enabled': [CHAT, OTHER]}))
    (tmp_path / '_grupos.json').write_text(json.dumps({CHAT: {'nome': 'Grupo fictício A', 'ultimo_ts': 2260},
                                                       OTHER: {'nome': 'Grupo fictício B', 'ultimo_ts': 1000}}))
    (tmp_path / '120363000000000456.jsonl').write_text('\n'.join(json.dumps(r) for r in records[:2]) + '\n')
    (tmp_path / '120363000000000789.jsonl').write_text(json.dumps(records[2]) + '\n')
    from app.core import personal_captures
    monkeypatch.setattr(personal_captures, 'GROUPS_ROOT', tmp_path)
    monkeypatch.setattr(settings, 'PERSONAL_AGENT_SLUGS', 'maia')
    async with sessions() as db:
        maia = Agent(name='Fixture Occurrence ' + str(uuid.uuid4()), profile_slug='maia')
        db.add(maia)
        await db.execute(delete(PersonalOccurrence).where(PersonalOccurrence.source_id.in_([CHAT, OTHER])))
        await db.commit()
        agent_id = maia.id
    app = FastAPI()
    app.include_router(personal_occurrences.router)

    async def actor():
        return ActorPrincipal('agent', agent_id, 'fixture-maia', False)

    async def database():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_actor_principal] = actor
    app.dependency_overrides[get_db] = database
    refs = [message_reference(r['chat'], r) for r in records]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url='http://fixture') as client:
            yield client, sessions, refs
    finally:
        async with sessions() as db:
            ids = (await db.scalars(select(PersonalOccurrence.id).where(PersonalOccurrence.source_id.in_([CHAT, OTHER])))).all()
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_type == 'personal_occurrence',
                                                      AuditEvent.entity_id.in_(ids)))
            await db.execute(delete(PersonalOccurrence).where(PersonalOccurrence.id.in_(ids)))
            await db.execute(delete(Agent).where(Agent.id == agent_id))
            await db.commit()
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: [t.drop(c) for t in reversed(created)])
        await engine.dispose()


async def _counts(sessions):
    async with sessions() as db:
        return tuple([await db.scalar(select(func.count()).select_from(m)) for m in
                      (AgentDemand, PersonalDemand, PersonalCaptureSuggestion)])


@pytest.mark.asyncio
async def test_group_occurrence_is_idempotent_and_updates_same_case(context):
    client, sessions, (first_ref, update_ref, other_ref) = context
    before = await _counts(sessions)
    first = {'kind': 'group', 'group_id': CHAT, 'message_ref': first_ref, 'title': 'Bomba do bloco B',
             'details': 'Alunos liberados às 9h', 'unit': 'E.M. Fictícia'}
    replies = await asyncio.gather(*[client.post(URL, json=first) for _ in range(3)])
    assert all(r.status_code == 200 for r in replies), [r.text for r in replies]
    occurrence_id = replies[0].json()['id']
    assert {r.json()['id'] for r in replies} == {occurrence_id}

    update = {**first, 'message_ref': update_ref, 'details': 'Unidade sem aulas', 'unit': '',
              'occurrence_id': occurrence_id}
    for _ in range(2):
        again = await client.post(URL, json=update)
        assert again.status_code == 200, again.text
        assert again.json()['id'] == occurrence_id

    # Same message_ref in another group is a different source; it can't join the first group's case.
    crossed = await client.post(URL, json={**first, 'group_id': OTHER, 'message_ref': other_ref,
                                           'occurrence_id': occurrence_id})
    assert crossed.status_code == 409, crossed.text
    unknown = await client.post(URL, json={**first, 'message_ref': '0' * 64})
    assert unknown.status_code == 422, unknown.text

    async with sessions() as db:
        cases = (await db.scalars(select(PersonalOccurrence).where(PersonalOccurrence.source_id == CHAT))).all()
        assert [str(c.id) for c in cases] == [occurrence_id]
        assert cases[0].unit == 'E.M. Fictícia' and cases[0].demand_id is None
        reports = (await db.scalars(select(PersonalOccurrenceReport).where(
            PersonalOccurrenceReport.occurrence_id == cases[0].id).order_by(PersonalOccurrenceReport.reported_at))).all()
        assert [(r.message_ref, r.details, r.author) for r in reports] == [
            (first_ref, 'Alunos liberados às 9h', 'Instrutor fictício'),
            (update_ref, 'Unidade sem aulas', 'Instrutor fictício'),
        ]
        assert await db.scalar(select(func.count()).select_from(PersonalOccurrence).where(
            PersonalOccurrence.source_id == OTHER)) == 0
    assert await _counts(sessions) == before
