"""Pessoal -> Regras de atendimento: SemVer version control, diff, rollback & SOUL.md for Lara/Maia."""
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core import service_rules as rules
from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.personal import AgentRuleRevision, AgentServiceRule
from app.db.models.user import User
from app.main import app

BASE = "/api/v1/personal/service-rules"


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def agent(tmp_path, monkeypatch):
    """A throwaway agent with SOUL, WhatsApp and site rules, profiles under tmp_path; rows removed after."""
    slug = f"test-{uuid.uuid4().hex[:8]}"
    (tmp_path / slug).mkdir()
    monkeypatch.setattr(settings, "SERVICE_RULES_PROFILES_ROOT", str(tmp_path))
    monkeypatch.setitem(rules.SERVICE_RULE_PAIRS, slug, ("soul", "whatsapp", "site"))
    yield slug
    async with AsyncSessionLocal() as db:
        await db.execute(delete(AgentRuleRevision).where(AgentRuleRevision.agent_slug == slug))
        await db.execute(delete(AgentServiceRule).where(AgentServiceRule.agent_slug == slug))
        for channel in ("soul", "whatsapp", "site"):
            await db.execute(
                delete(AuditEvent).where(
                    AuditEvent.entity_type == rules.AUDIT_ENTITY,
                    AuditEvent.entity_id == rules.entity_id(slug, channel),
                )
            )
        await db.commit()


def _item(items, slug, channel):
    return next(i for i in items if i["agent"] == slug and i["channel"] == channel)


@pytest.mark.asyncio
async def test_save_writes_profile_file_and_audits(client, admin_headers, agent, tmp_path):
    items = (await client.get(BASE, headers=admin_headers)).json()
    empty = _item(items, agent, "whatsapp")
    assert empty["content"] == "" and empty["content_hash"] is None and empty["file_state"] == "missing"
    assert empty["current_version"] is None and empty["revisions_count"] == 0
    assert empty["file_name"] == "ATENDIMENTO_WHATSAPP.md"
    assert empty["file_path"] == f"/root/.hermes/profiles/{agent}/ATENDIMENTO_WHATSAPP.md"

    r = await client.put(
        f"{BASE}/{agent}/whatsapp",
        headers=admin_headers,
        json={"content": "  Atenda com simpatia.\r\n", "expected_hash": None, "change_summary": "Versão inicial"},
    )
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["content"] == "Atenda com simpatia.\n" and saved["file_state"] == "in_sync"
    assert saved["current_version"] == "1.0.0" and saved["revisions_count"] == 1
    assert saved["last_change_summary"] == "Versão inicial"
    assert (tmp_path / agent / "ATENDIMENTO_WHATSAPP.md").read_text() == "Atenda com simpatia.\n"
    assert oct((tmp_path / agent / "ATENDIMENTO_WHATSAPP.md").stat().st_mode & 0o777) == "0o644"
    # the site channel is independent
    assert _item((await client.get(BASE, headers=admin_headers)).json(), agent, "site")["content"] == ""

    history = (await client.get(f"{BASE}/{agent}/whatsapp/history", headers=admin_headers)).json()
    assert len(history) == 1 and history[0]["previous_hash"] is None and history[0]["chars"] == 20
    assert history[0]["version"] == "1.0.0" and history[0]["bump_type"] == "baseline"

    # saving the same text again changes nothing and adds no history/revision
    r = await client.put(
        f"{BASE}/{agent}/whatsapp",
        headers=admin_headers,
        json={"content": "Atenda com simpatia.", "expected_hash": saved["content_hash"], "bump_type": "minor"},
    )
    assert r.status_code == 200
    assert r.json()["current_version"] == "1.0.0" and r.json()["revisions_count"] == 1
    assert len((await client.get(f"{BASE}/{agent}/whatsapp/history", headers=admin_headers)).json()) == 1


@pytest.mark.asyncio
async def test_semver_bumps_revisions_diff_and_rollback(client, admin_headers, agent, tmp_path):
    # v1.0.0 baseline
    r1 = await client.put(
        f"{BASE}/{agent}/soul",
        headers=admin_headers,
        json={
            "content": "# SOUL\nLinha A\nLinha B",
            "expected_hash": None,
            "change_summary": "Baseline SOUL",
        },
    )
    assert r1.status_code == 200
    s1 = r1.json()
    assert s1["current_version"] == "1.0.0"
    assert s1["file_name"] == "SOUL.md"
    assert s1["max_chars"] == rules.SOUL_MAX_CHARS
    assert (tmp_path / agent / "SOUL.md").read_text() == "# SOUL\nLinha A\nLinha B\n"

    # v1.0.1 patch
    r2 = await client.put(
        f"{BASE}/{agent}/soul",
        headers=admin_headers,
        json={
            "content": "# SOUL\nLinha A\nLinha B corrigida",
            "expected_hash": s1["content_hash"],
            "bump_type": "patch",
            "change_summary": "Ajuste ortográfico",
        },
    )
    assert r2.status_code == 200 and r2.json()["current_version"] == "1.0.1"

    # v1.1.0 minor
    r3 = await client.put(
        f"{BASE}/{agent}/soul",
        headers=admin_headers,
        json={
            "content": "# SOUL\nLinha A\nLinha B corrigida\nDarckware Blueprint",
            "expected_hash": r2.json()["content_hash"],
            "bump_type": "minor",
            "change_summary": "Novo produto Blueprint",
        },
    )
    assert r3.status_code == 200 and r3.json()["current_version"] == "1.1.0"

    # v2.0.0 major
    r4 = await client.put(
        f"{BASE}/{agent}/soul",
        headers=admin_headers,
        json={
            "content": "# SOUL v2\nNova postura",
            "expected_hash": r3.json()["content_hash"],
            "bump_type": "major",
            "change_summary": "Mudança comportamental",
        },
    )
    assert r4.status_code == 200 and r4.json()["current_version"] == "2.0.0"
    assert r4.json()["revisions_count"] == 4

    revs = (await client.get(f"{BASE}/{agent}/soul/revisions", headers=admin_headers)).json()
    assert [rv["version"] for rv in revs] == ["2.0.0", "1.1.0", "1.0.1", "1.0.0"]
    rev_100 = revs[-1]
    rev_110 = revs[1]

    # Diff v1.1.0 against previous (v1.0.1)
    diff_prev = (
        await client.get(f"{BASE}/{agent}/soul/revisions/{rev_110['id']}/diff", headers=admin_headers)
    ).json()
    assert diff_prev["from_label"] == "v1.0.1" and diff_prev["to_label"] == "v1.1.0"
    assert diff_prev["added_lines"] == 1 and diff_prev["removed_lines"] == 0
    assert any(l["kind"] == "added" and l["text"] == "Darckware Blueprint" for l in diff_prev["lines"])

    # Diff v1.0.0 against current (v2.0.0)
    diff_curr = (
        await client.get(
            f"{BASE}/{agent}/soul/revisions/{rev_100['id']}/diff?compare_to=current",
            headers=admin_headers,
        )
    ).json()
    assert diff_curr["from_label"] == "v1.0.0" and "v2.0.0" in diff_curr["to_label"]
    assert diff_curr["added_lines"] >= 2 and diff_curr["removed_lines"] >= 2

    # Cross-channel IDOR check: asking for soul revision through whatsapp route must 404
    idor = await client.get(f"{BASE}/{agent}/whatsapp/revisions/{rev_100['id']}/diff", headers=admin_headers)
    assert idor.status_code == 404

    # Stale expected_hash on rollback must 409
    stale_rb = await client.post(
        f"{BASE}/{agent}/soul/rollback",
        headers=admin_headers,
        json={"target_revision_id": rev_100["id"], "expected_hash": s1["content_hash"]},
    )
    assert stale_rb.status_code == 409

    # Valid rollback to v1.0.0 creates v2.0.1 (bump_type='rollback'), restores file, preserves history
    rb = await client.post(
        f"{BASE}/{agent}/soul/rollback",
        headers=admin_headers,
        json={
            "target_revision_id": rev_100["id"],
            "expected_hash": r4.json()["content_hash"],
            "change_summary": "Voltando para baseline",
        },
    )
    assert rb.status_code == 200, rb.text
    rb_data = rb.json()
    assert rb_data["current_version"] == "2.0.1"
    assert rb_data["revisions_count"] == 5
    assert rb_data["content"] == "# SOUL\nLinha A\nLinha B\n"
    assert (tmp_path / agent / "SOUL.md").read_text() == "# SOUL\nLinha A\nLinha B\n"

    revs_after = (await client.get(f"{BASE}/{agent}/soul/revisions", headers=admin_headers)).json()
    assert revs_after[0]["version"] == "2.0.1"
    assert revs_after[0]["bump_type"] == "rollback"
    assert revs_after[0]["rolled_back_from_version"] == "1.0.0"

    # Rolling back with a stale expected_hash returns 409 even when target content matches current
    stale_dup_rb = await client.post(
        f"{BASE}/{agent}/soul/rollback",
        headers=admin_headers,
        json={"target_revision_id": rev_100["id"], "expected_hash": r4.json()["content_hash"]},
    )
    assert stale_dup_rb.status_code == 409

    # Rolling back to identical content with current expected_hash returns 422
    dup_rb = await client.post(
        f"{BASE}/{agent}/soul/rollback",
        headers=admin_headers,
        json={"target_revision_id": rev_100["id"], "expected_hash": rb_data["content_hash"]},
    )
    assert dup_rb.status_code == 422


@pytest.mark.asyncio
async def test_import_from_disk_creates_baseline_without_rewriting_file(client, admin_headers, agent, tmp_path):
    disk_file = tmp_path / agent / "SOUL.md"
    # CRLF + no trailing newline: import stays read-only on disk AND file_state reports in_sync
    raw_bytes = b"# SOUL existente no disco\r\nLinha 2"
    disk_file.write_bytes(raw_bytes)

    before = _item((await client.get(BASE, headers=admin_headers)).json(), agent, "soul")
    assert before["file_state"] == "differs" and before["current_version"] is None

    imp = await client.post(f"{BASE}/{agent}/soul/import-disk", headers=admin_headers, json={})
    assert imp.status_code == 200, imp.text
    imported = imp.json()
    assert imported["current_version"] == "1.0.0"
    assert imported["revisions_count"] == 1
    assert imported["file_state"] == "in_sync"
    assert imported["content"] == "# SOUL existente no disco\nLinha 2\n"
    assert disk_file.read_bytes() == raw_bytes

    # Missing file on disk returns 404
    missing = await client.post(f"{BASE}/{agent}/site/import-disk", headers=admin_headers, json={})
    assert missing.status_code == 404

    # Non-UTF-8 file on disk returns file_state='unknown' (no 500) and import returns 422
    (tmp_path / agent / "ATENDIMENTO_SITE.md").write_bytes(b"\xff\xfe\x00invalid-utf8")
    after_bad = _item((await client.get(BASE, headers=admin_headers)).json(), agent, "site")
    assert after_bad["file_state"] == "unknown"
    bad_imp = await client.post(f"{BASE}/{agent}/site/import-disk", headers=admin_headers, json={})
    assert bad_imp.status_code == 422


@pytest.mark.asyncio
async def test_stale_edit_is_refused(client, admin_headers, agent):
    first = (
        await client.put(f"{BASE}/{agent}/site", headers=admin_headers, json={"content": "v1", "expected_hash": None})
    ).json()
    second = await client.put(
        f"{BASE}/{agent}/site", headers=admin_headers, json={"content": "v2", "expected_hash": first["content_hash"]}
    )
    assert second.status_code == 200
    stale = await client.put(
        f"{BASE}/{agent}/site", headers=admin_headers, json={"content": "v3", "expected_hash": first["content_hash"]}
    )
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "SERVICE_RULE_CHANGED"
    assert stale.json()["detail"]["current_hash"] == second.json()["content_hash"]


@pytest.mark.asyncio
async def test_size_empty_and_unknown_pair(client, admin_headers, agent):
    too_big = "x" * (rules.SERVICE_RULE_MAX_CHARS + 1)
    assert (
        await client.put(
            f"{BASE}/{agent}/whatsapp", headers=admin_headers, json={"content": too_big, "expected_hash": None}
        )
    ).status_code == 422
    # SOUL accepts >9000 chars up to 30000
    ok_soul = "x" * (rules.SERVICE_RULE_MAX_CHARS + 500)
    assert (
        await client.put(
            f"{BASE}/{agent}/soul", headers=admin_headers, json={"content": ok_soul, "expected_hash": None}
        )
    ).status_code == 200
    assert (
        await client.put(
            f"{BASE}/{agent}/whatsapp", headers=admin_headers, json={"content": "   ", "expected_hash": None}
        )
    ).status_code == 422
    assert (
        await client.put(
            f"{BASE}/{agent}/email", headers=admin_headers, json={"content": "x", "expected_hash": None}
        )
    ).status_code == 404
    assert (await client.get(f"{BASE}/nobody/whatsapp/history", headers=admin_headers)).status_code == 404


@pytest.mark.asyncio
async def test_unwritable_profile_saves_nothing(client, admin_headers, agent, tmp_path):
    (tmp_path / agent).rmdir()
    r = await client.put(
        f"{BASE}/{agent}/whatsapp", headers=admin_headers, json={"content": "regras", "expected_hash": None}
    )
    assert r.status_code == 502 and r.json()["detail"]["code"] == "SERVICE_RULE_FILE_NOT_WRITTEN"
    item = _item((await client.get(BASE, headers=admin_headers)).json(), agent, "whatsapp")
    assert item["content_hash"] is None and item["file_state"] == "unknown"


@pytest.mark.asyncio
async def test_file_edited_outside_forgehub_reads_as_differs(client, admin_headers, agent, tmp_path):
    await client.put(f"{BASE}/{agent}/whatsapp", headers=admin_headers, json={"content": "a", "expected_hash": None})
    (tmp_path / agent / "ATENDIMENTO_WHATSAPP.md").write_text("editado à mão\n")
    assert _item((await client.get(BASE, headers=admin_headers)).json(), agent, "whatsapp")["file_state"] == "differs"


@pytest.mark.asyncio
async def test_only_marcelo_manages_rules(client):
    username = f"test-op-{uuid.uuid4().hex[:8]}"
    async with AsyncSessionLocal() as db:
        db.add(User(username=username, hashed_password=hash_password(uuid.uuid4().hex), is_admin=False))
        await db.commit()
    try:
        headers = {"Authorization": f"Bearer {create_access_token(username)}"}
        assert (await client.get(BASE, headers=headers)).status_code == 403
        assert (
            await client.put(f"{BASE}/lara/soul", headers=headers, json={"content": "x", "expected_hash": None})
        ).status_code == 403
        assert (await client.get(f"{BASE}/lara/soul/revisions", headers=headers)).status_code == 403
        assert (
            await client.get(f"{BASE}/lara/soul/revisions/{uuid.uuid4()}/diff", headers=headers)
        ).status_code == 403
        assert (await client.post(f"{BASE}/lara/soul/import-disk", headers=headers, json={})).status_code == 403
        assert (
            await client.post(
                f"{BASE}/lara/soul/rollback",
                headers=headers,
                json={"target_revision_id": str(uuid.uuid4())},
            )
        ).status_code == 403
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username == username))
            await db.commit()


@pytest.mark.asyncio
async def test_maia_assistant_settings_reads_and_writes_the_whatsapp_rule(client, admin_headers, tmp_path, monkeypatch):
    (tmp_path / "maia").mkdir()
    monkeypatch.setattr(settings, "SERVICE_RULES_PROFILES_ROOT", str(tmp_path))
    async with AsyncSessionLocal() as db:
        previous = await rules.get_rule(db, "maia", "whatsapp")
        backup = (
            previous.content,
            previous.content_hash,
            previous.current_version,
            previous.last_change_summary,
            previous.updated_by,
        ) if previous else None
        prev_rev_ids = [r.id for r in await rules.list_revisions(db, "maia", "whatsapp", limit=200)]
    try:
        r = await client.put(
            "/api/v1/personal/assistant-settings",
            headers=admin_headers,
            json={"instructions": "Regras da Maia de teste"},
        )
        assert r.status_code == 200 and r.json()["instructions"] == "Regras da Maia de teste\n"
        assert (tmp_path / "maia" / "ATENDIMENTO_WHATSAPP.md").read_text() == "Regras da Maia de teste\n"
        got = (await client.get("/api/v1/personal/assistant-settings", headers=admin_headers)).json()
        assert got["instructions"] == "Regras da Maia de teste\n"
        item = _item((await client.get(BASE, headers=admin_headers)).json(), "maia", "whatsapp")
        assert item["file_state"] == "in_sync"
    finally:
        async with AsyncSessionLocal() as db:
            row = await rules.get_rule(db, "maia", "whatsapp")
            if backup is None and row is not None:
                await db.delete(row)
            elif row is not None:
                (
                    row.content,
                    row.content_hash,
                    row.current_version,
                    row.last_change_summary,
                    row.updated_by,
                ) = backup
            if prev_rev_ids:
                await db.execute(
                    delete(AgentRuleRevision).where(
                        AgentRuleRevision.agent_slug == "maia",
                        AgentRuleRevision.channel == "whatsapp",
                        AgentRuleRevision.id.notin_(prev_rev_ids),
                    )
                )
            else:
                await db.execute(
                    delete(AgentRuleRevision).where(
                        AgentRuleRevision.agent_slug == "maia",
                        AgentRuleRevision.channel == "whatsapp",
                    )
                )
            await db.execute(
                delete(AuditEvent).where(
                    AuditEvent.entity_type == rules.AUDIT_ENTITY,
                    AuditEvent.entity_id == rules.entity_id("maia", "whatsapp"),
                    AuditEvent.payload["content_hash"].astext == rules.content_hash("Regras da Maia de teste\n"),
                )
            )
            await db.commit()


@pytest.mark.asyncio
async def test_two_first_saves_at_once_leave_file_and_db_agreeing(client, admin_headers, agent, tmp_path):
    import asyncio

    first, second = await asyncio.gather(
        client.put(f"{BASE}/{agent}/site", headers=admin_headers, json={"content": "A", "expected_hash": None}),
        client.put(f"{BASE}/{agent}/site", headers=admin_headers, json={"content": "B", "expected_hash": None}),
    )
    codes = sorted([first.status_code, second.status_code])
    assert codes == [200, 409], (first.text, second.text)
    item = _item((await client.get(BASE, headers=admin_headers)).json(), agent, "site")
    assert item["file_state"] == "in_sync"
    assert (tmp_path / agent / "ATENDIMENTO_SITE.md").read_text() == item["content"]


@pytest.mark.asyncio
async def test_restore_file_undoes_a_write_whose_commit_failed(agent, tmp_path):
    rules.write_file(agent, "site", "novo\n")
    rules.restore_file(agent, "site", "antigo\n")
    assert (tmp_path / agent / "ATENDIMENTO_SITE.md").read_text() == "antigo\n"
    rules.restore_file(agent, "site", None)
    assert not (tmp_path / agent / "ATENDIMENTO_SITE.md").exists()


@pytest.mark.asyncio
async def test_flush_failure_restores_profile_file(agent, tmp_path, monkeypatch):
    disk_file = tmp_path / agent / "ATENDIMENTO_SITE.md"
    disk_file.write_text("conteudo original\n", encoding="utf-8")

    async with AsyncSessionLocal() as db:
        async def broken_flush(*_args, **_kwargs):
            raise RuntimeError("simulated flush failure")

        monkeypatch.setattr(db, "flush", broken_flush)
        with pytest.raises(RuntimeError, match="simulated flush failure"):
            await rules.save_rule(db, agent, "site", "conteudo sobrescrito", "marcelo", check_expected=False)
        await db.rollback()

    assert disk_file.read_text(encoding="utf-8") == "conteudo original\n"


@pytest.mark.asyncio
async def test_an_agent_changing_rules_notifies_marcelo(agent):
    from sqlalchemy import select
    from app.db.models.notification import Notification

    async with AsyncSessionLocal() as db:
        result = await rules.save_rule(
            db, agent, "whatsapp", "regra trocada pelo agente", "maia", check_expected=False
        )
        await db.commit()
        rows = (
            await db.execute(
                select(Notification).where(Notification.event_key.like(f"service-rule:{agent}:whatsapp:%"))
            )
        ).scalars().all()
        assert len(rows) == 1 and "maia" in rows[0].title and rows[0].severity == "warning"
        assert result.previous_content is None
        await db.execute(delete(Notification).where(Notification.event_key.like(f"service-rule:{agent}:%")))
        await db.commit()
