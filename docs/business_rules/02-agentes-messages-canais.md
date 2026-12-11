# 02 — Agentes, Messages e canais

Base: `main` em `43a6a7f`. Confirme a identidade do agente, o vínculo da execução e
o estado persistido; uma resposta isolada não prova conclusão.

**As regras do Messages (MSG-002 a MSG-014 e as novas MSG-020 em diante) estão no guia
[08 — Messages](08-messages.md)** desde 14/11/2026. Aqui ficam identidade, runtime, skills e (histórico) canais.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-001 | IMPLEMENTADA | O agente autenticado é identificado pela credencial ativa; nome/modelo exibido não concede identidade nem autorização. | `backend/app/core/deps.py`; `backend/app/db/models/agent.py`; `backend/app/tests/test_auth.py` |
| MSG-015 | HISTÓRICA | **Removida em 2026-12-11 (Marcelo: "remover Canais que era a função de conversação com os agentes no mesmo grupo"); os Canais e suas tabelas saíram (migration `f2c4a6e8b0d1`). Texto anterior:** Canais têm membros humanos/agentes configurados, mas código/testes acordam agentes não silenciados quando a mensagem não nomeia agente. Isso diverge do guia `mention_only`; siga o comportamento verificado e registre o conflito antes de alterar. Participação não dá autoridade de aprovação. | (removidos: `channel.py`, `test_channel.py`; histórico em `git log`) |
| MSG-016 | HISTÓRICA | **Removida em 2026-12-11 (Marcelo), com os Canais. Texto anterior:** Aprovação em canal usa fluxo governado, identidade autorizada e trilha; papel de membro, menção ou capacidade de mensagem não substitui aprovação. Proposta sem resposta explícita não é aprovada por silêncio/timeout. | (removidos: `channel.py`, `test_channel.py`; histórico em `git log`) |
| MSG-017 | IMPLEMENTADA | Messages é handoff ponto a ponto e resultado, e desde 2026-12-11 (Marcelo) o único meio de comunicação entre agentes; as Conversas do Workspace seguem como contexto do operador com os agentes (os Canais, sala de grupo entre agentes, foram removidos). Agent Activity é read model dos eventos e não estado de execução próprio. | `backend/app/core/agent_activity.py:836`; `backend/app/api/routes/agent_activity.py:179` |
| MSG-018 | IMPLEMENTADA | Runtime registrado é separado da identidade do agente. Sync preenche metadado ausente e aponta divergência, sem criar agente ou sobrescrever runtime existente. | `backend/app/db/models/agent.py:51`; `backend/app/core/agent_runtime_sync.py:20`; `backend/app/api/routes/demand.py:1554` |
| MSG-019 | IMPLEMENTADA | Skill deve declarar versão, origem, risco e permissões; não pode ser autoaprovada na criação. Mudança descritiva após aprovação cria nova versão; concessão a subagente requer skill elegível possuída pelo agente pai. | `backend/app/db/models/agent.py:293`; `backend/app/api/routes/agent.py:941,1631`; `backend/app/tests/test_agent.py` |

## Instruções para agentes

- Antes de reenviar ou arquivar, inspecione separadamente demanda, dispatch,
  acknowledgment, tentativa e execução remota. Reconcile estados incertos por run ID.
- Não use `pending` para dispatch nem deixe trabalho em execução indefinida. Marque
  falha com causa, mantenha histórico e limite tentativas.
- Checagem automática de falha tem exclusões; confira `demand_failure_check.py` antes
  de generalizar o handoff diagnóstico. Arquivamento não é forma de esconder falha.
- Mensagem ou proposta não equivalem a aprovação governada nem ao aceite de tarefa.
- Atualize este catálogo, documentação de arquitetura e manuais operacionais juntos
  ao alterar estados, retry, feedback ou retenção.

## Referências

- [Arquitetura de Messages](../architecture/MESSAGES.md)
- [Recuperação de dispatch](../MESSAGES_DISPATCH_RECOVERY.md)
- [Triagem de Messages](../runbooks/messages-triage.md)
- [Falhas e checagens de Messages](../runbooks/MESSAGES_FAILURE_CHECKS.md)
- Modelos: `backend/app/db/models/demand.py`, `agent.py`.
