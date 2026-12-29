import pytest
from app.core import authorization_review as review
from app.db.models.demand import AgentDemand

@pytest.mark.parametrize("text, reserved", [
    ("retomar o diagnóstico sem reiniciar produção", False),
    ("não reinicie o gateway", False),
    ("without any restart", False),
    ("evitar deploy", False),
    ("reiniciar o gateway", True),
    ("Never restart prod. Then deploy the fix", True),
    ("Sem ação. Reiniciar o serviço", True),
    ("não esqueça de fazer deploy", True),
    ("não deixe de reiniciar", True),
    ("não só reiniciar como apagar", True),
    ("sem reiniciar; depois faça deploy", True),
])
def test_a_forbidden_word_is_not_an_ask(text, reserved):
    demand = AgentDemand(subject="Revisar", outcome_note=text, body="", context_area=None)
    assert (review.owner_reason(demand, routine=True) is not None) is reserved
