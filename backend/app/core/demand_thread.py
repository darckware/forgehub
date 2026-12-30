"""Builds the CLI prompt for an Inbox dispatch (api/routes/demand.py's
/dispatch).

Each host-bridge agent-run is a fresh, stateless process (`claude` runs with
`--no-session-persistence`) -- there is no session to resume, so the prompt
is just this message's own body plus Marcelo's command_text when he's the
one initiating/forwarding. There is no more multi-turn thread to walk here
(2026-07-28): the old origin_type=="demand" reply chain this used to
traverse back to its root was retired along with that Tipo value -- an
auto-generated return message never itself gets dispatched, so a dispatch
prompt never has one to walk through.
"""
from app.db.models.demand import AgentDemand


def build_thread_prompt(demand: AgentDemand, command_text: str | None, *, interrupted: bool = False,
                        approver: str = "o Marcelo") -> str:
    """The prompt sent to the target agent's CLI: this message's own body,
    plus Marcelo's command_text when he's the one initiating/forwarding."""
    parts = [demand.body]
    from app.core.proven_end import was_interrupted
    interrupted = interrupted or was_interrupted(demand)
    outcome = getattr(demand, "dispatch_outcome", None)
    if demand.outcome_note and (outcome == "authorized" or (
            interrupted and demand.requires_approval and demand.approval_status == "approved")):
        # 2026-11-16 (ECO-054 5a): the previous attempt stopped asking for this
        # authorization and Marcelo approved the message in Aprovação.
        note = f"\nAutorização: na tentativa anterior você pediu \"{demand.outcome_note}\" e {approver} aprovou."
        if demand.decision_reason:
            note += f" Observação: {demand.decision_reason}"
        parts.append(note)
    if interrupted:
        parts.append("\nAtenção: a tentativa anterior desta mesma tarefa foi interrompida no meio e pode ter feito "
                     "parte do trabalho. Antes de agir, verifique o que já existe (arquivos, commits, registros, "
                     "mensagens enviadas); faça só o que falta e não repita nada já feito.")
    if command_text:
        parts.append(f"\nInstruction: {command_text}")
    return "\n".join(parts)
