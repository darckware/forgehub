"""Small, deterministic signals and change proposals for agent routines.

The retrospective may suggest only changes whose previous state can be
restored exactly. Higher-risk proposals remain subject to Marcelo's approval.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class ExecutionSignals:
    duration_ms: int | None
    cost_usd: Decimal | None
    evidence_received: bool
    no_action: bool


@dataclass(frozen=True)
class RoutineChangeProposal:
    summary: str
    rationale: str
    autonomy_level: str
    metric_name: str
    previous_state: dict[str, Any]
    new_state: dict[str, Any]


# The evidence section as agents actually write it (29/12/2026). A "#" heading or a whole bold/italic
# line may carry more title ("## Evidências coletadas"); a plain line needs a colon, a dash or "coletada/registrada ...", so prose
# ("a evidência ficou para amanhã", "**Evidências** não coletadas.") is never proof. Matched per line.
_EVIDENCE_TITLE = re.compile(r"#{1,6}[ \t]*[*_]{0,2}evid[eê]ncias?\b([^\n:]*)(?::(.*))?$", re.IGNORECASE)
_EVIDENCE_BOLD = re.compile(r"(?:[-•*][ \t]+)?([*_]{1,2})evid[eê]ncias?\b[^*_:\n]*\1$", re.IGNORECASE)
_EVIDENCE_LABEL = re.compile(
    r"(?:(?:[-•*]|\d{1,2}[.)])[ \t]+)?[*_]{0,2}evid[eê]ncias?"
    r"(?:(?: (?!(?:não|nao|sem|ficou|ficaram|falta|faltam|pendentes?)\b)[^:\n]{1,60})?[*_]{0,2}[ \t]?:"
    r"|(?: \([^)\n]{1,60}\))?[*_]{0,2} [—–-] )(.*)$", re.IGNORECASE)
# "Evidência coletada via ...", "Evidências listadas na seção 3": the line itself says where the proof is.
_EVIDENCE_STATED = re.compile(
    r"(?:[-•*][ \t]+)?evid[eê]ncias? (?:completas? )?(?:coletad|verificad|registrad|listad|documentad|anexad)[ao]s?\b(?=.*\w{3})(.*)$",
    re.IGNORECASE)
_EVIDENCE_BARE = re.compile(r"evid[eê]ncias?$", re.IGNORECASE)


def has_evidence(result: str) -> bool:
    """Whether the result has an evidence section with something written in it."""
    lines = [line.strip() for line in result.splitlines()]
    for index, line in enumerate(lines):
        if len(line) > 2000 or "evid" not in line[:40].lower():
            continue
        title, label = _EVIDENCE_TITLE.match(line), _EVIDENCE_LABEL.match(line) or _EVIDENCE_STATED.match(line)
        if not (title or label or _EVIDENCE_BOLD.match(line) or _EVIDENCE_BARE.match(line)):
            continue
        inline = (title.group(2) if title else label.group(1) if label else None) or ""
        if inline.strip("*_ \t") or any(lines[index + 1:]):
            return True
    return False


_NO_ACTION = re.compile(r"\bnada a fazer\b|\bsem (?:ação|acao|alterações|alteracoes)\b", re.IGNORECASE)
_EVIDENCE_INSTRUCTION = "\n\nAo concluir, inclua uma seção 'Evidência' com o que foi verificado e o resultado concreto."


def execution_signals(demand: Any) -> ExecutionSignals:
    result = demand.dispatch_result or ""
    started = demand.dispatched_at
    finished = demand.task_execution_at
    duration = max(0, round((finished - started).total_seconds() * 1000)) if started and finished else None
    return ExecutionSignals(
        duration_ms=duration,
        # The bridge does not persist ForgeRouter usage for a Messages run.
        # Unknown cost must remain unknown, never silently become $0.
        cost_usd=None,
        evidence_received=has_evidence(result),
        no_action=bool(_NO_ACTION.search(result)),
    )


def suggest_routine_change(routine: Any, recent_runs: list[Any]) -> RoutineChangeProposal | None:
    """Runs are newest first; only a current, consecutive pattern qualifies."""
    if not routine.enabled or len(recent_runs) < 3:
        return None
    latest = recent_runs[:3]
    if all(run.status == "failed" for run in latest):
        return RoutineChangeProposal(
            summary="Pausar rotina após três falhas seguidas",
            rationale="Três execuções consecutivas falharam; evitar repetição até diagnóstico do dono.",
            autonomy_level="A0", metric_name="failed_runs",
            previous_state={"enabled": True}, new_state={"enabled": False},
        )
    if all(run.status == "completed" and run.evidence_received is False for run in latest):
        if _EVIDENCE_INSTRUCTION.strip() in routine.instructions:
            return None
        return RoutineChangeProposal(
            summary="Reforçar evidência na instrução da rotina",
            rationale="Três resultados completos chegaram sem seção de evidência verificável.",
            autonomy_level="A1", metric_name="evidence_rate",
            previous_state={"instructions": routine.instructions},
            new_state={"instructions": routine.instructions.rstrip() + _EVIDENCE_INSTRUCTION},
        )
    return None
