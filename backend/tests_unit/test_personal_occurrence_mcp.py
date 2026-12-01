"""Maia's occurrence tools: present in the catalog, posted as occurrences, never as demands/suggestions."""
import json
import re
from pathlib import Path

from app.mcp import personal_contacts as pc
from app.mcp import personal_groups as pg

CHAT = '120363000000000123@g.us'
DEPLOY = Path(__file__).resolve().parents[2] / 'docs' / 'deployment' / 'maia-occurrences'
OCCURRENCE_TOOLS = {'personal_occurrence_from_contact', 'personal_occurrence_from_group'}


class _Catalog:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorate(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorate


def _maia_catalog(monkeypatch) -> dict:
    monkeypatch.setenv('FORGEHUB_AGENT_SLUG', 'maia')
    monkeypatch.setenv('FORGEHUB_PERSONAL_CONTACTS_AGENTS', 'maia')
    catalog = _Catalog()
    assert pc.register(catalog)
    return catalog.tools


def _groups(tmp_path, monkeypatch, enabled=(CHAT,), module=None):
    # The MCP loads personal_groups by path, so a registered tool has its own module globals.
    namespace = module if module is not None else vars(pg)
    monkeypatch.setitem(namespace, 'GRUPOS', tmp_path)
    monkeypatch.setitem(namespace, 'MONITORAMENTO', tmp_path / '_monitoramento.json')
    (tmp_path / '_monitoramento.json').write_text(json.dumps({'enabled': list(enabled)}))
    (tmp_path / '_grupos.json').write_text(json.dumps({CHAT: {'nome': 'SEMED Grupo fictício'}}))


def test_maia_catalog_exposes_both_occurrence_tools(monkeypatch):
    assert OCCURRENCE_TOOLS <= set(_maia_catalog(monkeypatch))


def test_profile_allowlist_and_skill_only_name_registered_tools(monkeypatch):
    """The skill and the profile's tools.include must never name a tool the MCP doesn't register."""
    registered = set(_maia_catalog(monkeypatch))
    included = set(re.findall(r'^\+\s+- (\w+)$', (DEPLOY / 'forgehub-tools.patch').read_text(), re.M))
    documented = set(re.findall(r'`(personal_occurrence_\w+)\(', (DEPLOY / 'forgehub-skill.patch').read_text()))
    assert included == OCCURRENCE_TOOLS
    assert documented == OCCURRENCE_TOOLS
    assert included <= registered and documented <= registered


def test_group_occurrence_posts_occurrence_with_group_and_reference(tmp_path, monkeypatch):
    _groups(tmp_path, monkeypatch)
    calls = []

    def api(method, path, body):
        calls.append((method, path, body))
        return {'id': '11111111-1111-4111-8111-111111111111', 'title': body['title']}

    first = pg.create_occurrence('SEMED Grupo', 'a' * 64, 'Bomba do bloco B', 'Alunos liberados', 'E.M. Fictícia',
                                 api_call=api)
    update = pg.create_occurrence(CHAT, 'b' * 64, 'Bomba do bloco B', 'Sem aulas', '',
                                  first['ocorrencia']['id'], api_call=api)
    assert first['ocorrencia']['id'] == update['ocorrencia']['id']
    assert calls == [
        ('POST', '/occurrences/reports', {'kind': 'group', 'group_id': CHAT, 'message_ref': 'a' * 64,
                                          'title': 'Bomba do bloco B', 'details': 'Alunos liberados',
                                          'unit': 'E.M. Fictícia'}),
        ('POST', '/occurrences/reports', {'kind': 'group', 'group_id': CHAT, 'message_ref': 'b' * 64,
                                          'title': 'Bomba do bloco B', 'details': 'Sem aulas', 'unit': '',
                                          'occurrence_id': '11111111-1111-4111-8111-111111111111'}),
    ]
    assert all(path not in ('/demands', '/groups/captures') for _, path, _ in calls)


def test_group_occurrence_refuses_unmonitored_group_before_calling_api(tmp_path, monkeypatch):
    import pytest

    _groups(tmp_path, monkeypatch, enabled=())
    with pytest.raises(pg.GroupError):
        pg.create_occurrence(CHAT, 'a' * 64, 'Título', 'Detalhes', api_call=lambda *a: pytest.fail('API called'))


async def test_group_occurrence_tool_reports_api_errors_as_failure(tmp_path, monkeypatch):
    tool = _maia_catalog(monkeypatch)['personal_occurrence_from_group']
    _groups(tmp_path, monkeypatch, module=tool.__globals__)

    def refuse(*_args, **_kwargs):
        raise pc.PersonalContactsError('A ocorrência indicada não está aberta nessa origem.')

    monkeypatch.setattr(pc, '_call', refuse)
    result = await tool(CHAT, 'a' * 64, 'Título', 'Detalhes', ocorrencia_id='11111111-1111-4111-8111-111111111111')
    assert result == {'success': False, 'error': 'A ocorrência indicada não está aberta nessa origem.'}


async def test_group_occurrence_tool_returns_success_with_occurrence_id(tmp_path, monkeypatch):
    tool = _maia_catalog(monkeypatch)['personal_occurrence_from_group']
    _groups(tmp_path, monkeypatch, module=tool.__globals__)
    monkeypatch.setattr(pc, '_call', lambda method, path, body=None, query=None: {'id': 'real-uuid', 'title': body['title']})
    result = await tool('SEMED Grupo', 'a' * 64, 'Título', 'Detalhes')
    assert result == {'success': True, 'ocorrencia': {'id': 'real-uuid', 'title': 'Título'}}
