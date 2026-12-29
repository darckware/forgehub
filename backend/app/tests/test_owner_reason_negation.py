import pytest
from app.core import authorization_review as review
from app.db.models.demand import AgentDemand

@pytest.mark.parametrize("text, reserved", [
    ("retomar o diagnóstico sem reiniciar o gateway", False),
    ("retomar o diagnóstico sem reiniciar produção", True),  # "produção" is reserved too
    ("não reinicie o gateway", False),
    ("without any restart", False),
    ("evitar deploy", True),
    ("reiniciar o gateway", True),
    ("Never restart prod. Then deploy the fix", True),
    ("Sem ação. Reiniciar o serviço", True),
    ("não esqueça de fazer deploy", True),
    ("não deixe de reiniciar", True),
    ("não só reiniciar como apagar", True),
    ("sem reiniciar; depois faça deploy", True),
    ("não fazer deploy", True),
    # independent review, 28/12/2026: a negation of something else must not disarm the command
    ("sem demora, reinicie o servidor", True),
    ("sem pressa reinicie", True),
    ("sem problemas reiniciar", True),
    ("sem backup, deploy", True),
    ("não apague, reinicie", True),
    ("nunca mais, reinicie", True),
    ("evite atrasos reinicie", True),
    ("no problem restart it now", True),
    ("no objection delete it", True),
    ("not now drop table x", True),
    ("don't worry, restart", True),
    ("não o reinicie", False),
    ("do not restart", False),
    ("never restart it", False),
])
def test_a_forbidden_word_is_not_an_ask(text, reserved):
    demand = AgentDemand(subject="Revisar", outcome_note=text, body="", context_area=None)
    assert (review.owner_reason(demand, routine=True) is not None) is reserved
