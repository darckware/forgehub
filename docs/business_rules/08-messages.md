# 08 — Messages

Base: `main` em `7e2c2cd6` (30/11/2026), incluindo a auditoria de controle entre telas e
aprovações Moodle (`MSG-064` a `MSG-067`). Este guia reúne as regras de negócio do Messages,
o canal único de execução e de comunicação entre agentes do ForgeHub (rota `/demands`,
domínio `demand`, tabela `company.agent_demands`). As regras MSG-002 a MSG-014 vieram do
guia [02](02-agentes-messages-canais.md), com os mesmos IDs; MSG-001 e MSG-015 a MSG-019
continuam lá (identidade, runtime, skills e canais).

Os estados seguem o [catálogo](README.md#como-interpretar): IMPLEMENTADA, PARCIAL,
POLÍTICA, GAP e HISTÓRICA. Fontes citadas por função; confira a linha atual antes de mudar.

## 1. O que é uma mensagem

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-054 | POLÍTICA | **Objetivo do Messages** (Marcelo, 14/11/2026): comunicação entre os agentes, envio de arquivos, envio de tarefas e envio do feedback quando solicitado. O que é só comunicação e não deve executar nada entra como **Incubação** (demanda sem execução); só uma **Task** executa. Um aviso nunca é criado como Task: uma Task cujo único desfecho possível é `BLOCKED` vira falha, checagem de falha e decisão do operador sem que haja trabalho algum. | Decisão do Marcelo; `backend/app/db/models/demand.py` (`DEMAND_ORIGIN_TYPES`) |
| MSG-020 | IMPLEMENTADA | Toda execução de Task passa pelo Messages (Marcelo, 2026-07-26). `POST /tasks/{id}/dispatch` cria a mensagem ligada à ProjectTask (`origin_type="task"`, `origin_id`) e usa o mesmo `_execute_dispatch`; não existe um segundo executor. | `backend/app/api/routes/task.py` (`dispatch_task`); `backend/app/api/routes/demand.py` (`_execute_dispatch`) |
| MSG-005 | IMPLEMENTADA | Uma mensagem tem três eixos independentes: **status** (`new`, `read`, `converted`, `archived`), **dispatch** (`NULL`, `dispatched`, `running`, `completed`, `failed`, `waiting_quota`) e **acknowledgment** (`agent_processed_at`). Nenhum eixo é inferido de outro, nem do aceite da ProjectTask. `NULL` no dispatch significa que nada começou; `pending` foi retirado. | `backend/app/db/models/demand.py` (`DEMAND_STATUSES`, `DEMAND_DISPATCH_STATUSES`) |
| MSG-021 | IMPLEMENTADA | O **meio de comunicação** (`channel`) diz por onde o pedido chegou e para onde o resultado volta: `workspace`, `assistant`, `factory`, `agent`, `telegram`, `whatsapp_group`. `channel_ref` é o endereço concreto. Não confundir com `origin_type` (o Tipo). | `backend/app/db/models/demand.py` (`DEMAND_CHANNELS`) |
| MSG-022 | IMPLEMENTADA | Cada mensagem tem número sequencial (`#número`) usado por agentes, MCP e tela. Mensagens arquivadas continuam no banco; nada é apagado por fluxo de negócio. | `backend/app/db/models/demand.py` (`AgentDemand.number`) |

## 2. Tipo e criação

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-006 | IMPLEMENTADA | O Tipo (`origin_type`) é obrigatório e tem dois valores: `task` (trabalho a executar) e `incubation` (pensamento estacionado). Tipo ausente vira `incubation`. Uma Task precisa de **remetente e destinatário**; se faltar um deles, ela é rebaixada para `incubation` (com `origin_id` limpo), nunca recusada. Destino em branco na criação aponta para o próprio remetente. | `backend/app/api/routes/demand.py` (`_reconcile_task_origin`, `create_demand_and_notify`, `update_demand`) |
| MSG-023 | IMPLEMENTADA | Só `task` carrega `origin_id` (o vínculo com a ProjectTask). `incubation` é classificação, nunca vínculo. | `backend/app/db/models/demand.py` (`DEMAND_LINKED_ORIGIN_TYPES`); `_resolve_origin` |
| MSG-024 | IMPLEMENTADA | Uma Task com destinatário e sem `scheduled_at` recebe `scheduled_at = agora` uma única vez e acorda o despachante na hora; o ciclo de 30 s fica só como contingência. Edição posterior não reagenda. | `backend/app/api/routes/demand.py` (`create_demand_and_notify`); `backend/app/core/dispatch_signal.py` |
| MSG-025 | IMPLEMENTADA | Toda mensagem nova cria uma notificação persistente (sino), para que nenhuma chegada passe despercebida. | `backend/app/api/routes/demand.py` (`create_demand_and_notify`) |
| MSG-026 | IMPLEMENTADA | Agentes criam, leem, editam e arquivam as **próprias** mensagens pelo MCP com o token de bridge (`send_agent_message`, `update_agent_message`, `archive_agent_message`); a mensagem de outro agente devolve 403. | `backend/app/api/routes/demand.py` (`update_demand_as_agent`, arquivamento por agente); `backend/app/tests/test_demand_agent_crud.py` |

## 3. Incubação

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-027 | IMPLEMENTADA | Toda incubação tem **dono** (`incubation_owner_id`: destinatário, senão remetente; sem nenhum dos dois a escrita é recusada), **estado** (`incubating` → `decision_pending` → `promoted` ou `dropped`) e **prazo** (`matures_at`, padrão 3 dias). As três são `CheckConstraint` no banco. | `backend/app/db/models/demand.py` (`INCUBATION_STATES`, `INCUBATION_DEFAULT_MATURATION_DAYS`, listener `before_insert/before_update`) |
| MSG-028 | IMPLEMENTADA | Uma incubação nunca é despachada. Vencido o prazo, o ciclo de maturação (5 min) passa para `decision_pending`, zera `agent_processed_at` (ela volta à caixa do dono) e avisa. É idempotente por estado. | `backend/app/api/routes/demand.py` (`run_incubation_maturation_pass`, `reserve_dispatch` recusa incubação); `backend/app/tests/test_incubation_maturation.py` |
| MSG-029 | IMPLEMENTADA | Só o dono decide: receber (vira Task) ou descartar **com motivo**. Descarte é `status=archived`, nunca DELETE. Outro agente recebe 403; decidir duas vezes, 409. | `backend/app/api/routes/demand.py` (`receive_incubation`, `drop_incubation`); `backend/app/tests/test_incubation_decision.py` |

## 4. Fila e despacho

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-008 | IMPLEMENTADA | Despachar exige: aprovações e workflow liberados, dependências concluídas, executor elegível, vaga livre e diretório de trabalho absoluto. Item na fila não prova que o runner começou. | `backend/app/core/demand_dispatch_guard.py` (`reserve_dispatch`); `backend/app/tests/test_demand_dispatch.py` |
| MSG-030 | IMPLEMENTADA | **Reserva única:** todo caminho até o runner passa por `reserve_dispatch`, numa transação com lock consultivo que relê a linha, confere tudo e grava `agent_run_id` **antes** de chamar o bridge. Dois cliques, ou o ciclo e um clique, iniciam no máximo um run. | `backend/app/core/demand_dispatch_guard.py` (`reserve_dispatch`) |
| MSG-031 | IMPLEMENTADA | **Capacidade:** no máximo `MAX_CONCURRENT_DISPATCHES` runs em voo (padrão 5, ajustável até 20) e **um por agente**. O teto conta o que já está em voo; um agente ocupado é pulado, sem bloquear a fila. | `backend/app/core/config.py`; `backend/app/api/routes/demand.py` (`_dispatch_slots`, `_agents_already_running`) |
| MSG-032 | IMPLEMENTADA | A ordem da fila não é configurada: o Tipo decide se entra, `scheduled_at` decide a posição. Reprocessar é um novo lançamento e vai para o fim. | `backend/app/api/routes/demand.py` (`run_scheduled_dispatch_pass`) |
| MSG-033 | IMPLEMENTADA | O diretório de trabalho do run vem de `working_path` da mensagem, senão do padrão do runtime; um caminho relativo é recusado. | `backend/app/api/routes/demand.py` (`AgentDemand.working_path`); `reserve_dispatch` |
| MSG-034 | IMPLEMENTADA | Claude Code, Codex e agy rodam com login e modelo próprios, nunca pelo ForgeRouter. Com `autonomous_runs` ligado, rodam sem pedir permissão; o modo plano continua só leitura. | `host-bridge/app.py` (`_agent_run_command`); `backend/app/db/models/agent.py` (`autonomous_runs`) |
| MSG-035 | IMPLEMENTADA | Uma Task de missão ou de ProjectTask só roda como o baseline atual a congelou, e só se a dependência anterior estiver `done`/`deployed`. A recusa deixa o item na fila sem gastar tentativa. | `backend/app/core/task_baseline_guard.py`; `_ensure_demand_dependencies_satisfied` |

## 5. Execução e conclusão

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-002 | IMPLEMENTADA | A resposta só conta se corresponder ao dispatch, tarefa, agente e `run_id` esperados. Uma resposta atrasada não conclui outra tentativa. | `backend/app/api/routes/demand.py` (`_finalize_dispatch`); `backend/app/tests/test_messages_execution_guards.py` |
| MSG-003 | IMPLEMENTADA | Todo prompt de dispatch termina com o contrato de conclusão. Só a última linha `STATUS: DONE` vira `completed`; `PARTIAL`, `BLOCKED` ou linha ausente viram `failed`, com o motivo em `dispatch_error` e o resultado preservado. Código de saída 0 não é conclusão. As duas exceções rotuladas estão em MSG-058 e MSG-059. | `backend/app/core/completion_report.py`; `_finalize_dispatch` |
| MSG-058 | IMPLEMENTADA | **Pedido de autorização não é falha** (Marcelo, 16/11/2026, ECO-054 5a). A última linha `STATUS: BLOCKED \| AUTORIZAÇÃO: <o que precisa>` devolve a mensagem para **Aprovação** (Pessoal → Tarefas dos agentes): dispatch volta a `NULL`, `requires_approval` pendente, `dispatch_outcome=awaiting_authorization`, `outcome_note` com o pedido, notificação de aviso e a tentativa preservada no histórico. Aprovar enfileira a **mesma** mensagem, e o prompt da nova execução diz o que foi autorizado (`authorized`); recusar marca `authorization_refused` e devolve ao remetente. Só vale para Task comum com remetente, executor e diretório absoluto. Execução de tarefa/missão, checagem de falha, ação de agente, grupo de WhatsApp e Moodle continuam como falha, porque têm fluxo próprio. Sem o rótulo exato, `BLOCKED` continua falha: nunca se deduz pelo texto. | `backend/app/core/completion_report.py` (`blocked_outcome`); `backend/app/api/routes/demand.py` (`_request_authorization`); `backend/app/core/demand_workflow.py`; `backend/app/core/demand_thread.py` |
| MSG-059 | IMPLEMENTADA | **Esperar resposta não é falha** (Marcelo, 16/11/2026, ECO-054 5b). A última linha `STATUS: BLOCKED \| AGUARDANDO RESPOSTA: <o que falta e de quem>` termina como `completed` com `dispatch_outcome=waiting_reply`, estado "aguardando" em Tarefas dos agentes. No grupo de WhatsApp, a próxima mensagem da mesma conversa limpa a espera. As instruções da Maia continuam pedindo `DONE` ao perguntar o que falta. Não vale para execução de tarefa/missão. | `backend/app/core/completion_report.py`; `backend/app/core/demand_management.py`; `backend/app/api/routes/personal_groups.py` |
| MSG-036 | IMPLEMENTADA | **Prazo:** todo dispatch tem `dispatch_deadline_at` = início + 45 min (acima dos 30 min do bridge). O ciclo de timeout marca como falha o que passar do prazo, inclusive se o bridge tiver caído. | `backend/app/db/models/demand.py` (`DISPATCH_TIMEOUT_MINUTES`); `run_dispatch_timeout_pass` |
| MSG-004 | IMPLEMENTADA | Timeout, 404 ou falta de registro no runner não provam que o trabalho parou. Um run incerto continua ocupando a vaga do agente e bloqueia nova tentativa e arquivamento até o operador reconciliar com evidência do mesmo run. | `backend/app/core/demand_workflow.py` (`requires_reconciliation`, `decide_demand`) |
| MSG-037 | IMPLEMENTADA | Reconciliar: `POST /demands/{id}/reconcile` só vale enquanto `requires_reconciliation(demand)` for verdadeiro; quando o runner devolve `stale`, a incerteza permanece sem repetir `_finalize_dispatch` em loop e nunca sobrescreve um `confirm_inactive` já registrado. `record_investigation` só acrescenta evidência; `confirm_inactive` exige motivo, evidência e o `run_id` digitado de volta, e transforma o caso em falha conhecida sem executar nada. | `backend/app/core/demand_workflow.py` (`decide_demand`); `backend/app/api/routes/demand.py` (`reconcile_message`, `run_dispatch_completion_pass`) |

## 6. Falhas, tentativas e reprocessamento

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-038 | IMPLEMENTADA | **Toda falha notifica**, por um único `_fail_dispatch` usado por todos os caminhos. Falhas transitórias de início ou resposta vazia do runtime sem trabalho executado (`⚠️ No reply: ... didn't produce a reply`, desde que sem efeitos externos — no Moodle, apenas `state='approved'`, `claimed_at IS NULL` e `expires_at` válido após o atraso) voltam à fila com espera de 60 s e 300 s; esgotado `retry_limit`, viram falha terminal. | `backend/app/api/routes/demand.py` (`_fail_dispatch`, `_finalize_dispatch`); `backend/app/core/transient_retry.py`; `backend/app/db/models/demand.py` (`DISPATCH_TRANSIENT_RETRY_DELAYS_SECONDS`) |
| MSG-009 | IMPLEMENTADA | Reprocessar é **manual** e limitado a `retry_limit` (padrão 3, contando a primeira). `dispatch_attempts` nunca é zerado. Passar do limite exige `authorize_retry` com motivo e evidência, que só aumenta o limite e devolve à fila. Reprocessar nunca despacha direto: devolve à fila, que respeita o teto. | `backend/app/api/routes/demand.py` (`reprocess_demand`); `backend/app/core/demand_workflow.py` |
| MSG-057 | IMPLEMENTADA | **"Analisar e encaminhar" é conselheira** (Marcelo, 2026-11-15). Com `MESSAGE_ANALYSIS_ON_DEMAND_ENABLED`, o botão analisa as tarefas quando clicado e grava resumo e recomendação em cada uma, mas nada depende dela: nenhuma execução exige análise, não há análise automática em segundo plano, e um "queue" do modelo fica só como recomendação. Só as ações provadas sem IA (entrega verificada, aviso de retorno) arquivam sozinhas. O desenho completo, com portão no despacho e análise contínua, fica em `MESSAGE_TRIAGE_ENABLED`, desligado: na única vez que rodou (2026-11-09) a análise falhou em 3 de 5 tentativas, e com o portão a fila pararia junto. A tela consulta `GET /demands/agent-work/triage-settings` e diz quando a análise das tarefas está desligada; uma análise antiga aparece só como histórico datado. | `backend/app/core/message_triage.py` (`analysis_enabled`, `advisory_only`, `_apply`, `message_triage_loop`); `backend/app/api/routes/message_triage.py`; `backend/app/tests/test_message_triage.py` |
| MSG-013 | GAP | A checagem automática de falha exclui grupos, incubação, execução incerta, itens arquivados/consolidados, falhas antigas e tarefas de missão. A arquitetura descreve elegibilidade mais ampla; não crie demanda diagnóstica fora dos critérios implementados. | `backend/app/core/demand_failure_check.py`; `docs/architecture/MESSAGES.md` |

## 7. Espera por cota e troca de executor

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-039 | IMPLEMENTADA | Limite de uso reconhecido de Codex, Claude Code ou agy é espera de capacidade, não falha do trabalho: a mensagem entra em `waiting_quota` (não terminal, "Aguardando reset da cota"), guarda o horário de reset informado pelo provedor (`quota_reset_at`) e conserva agente, `run_id`, saída e histórico. Não gera falha, diagnóstico, conclusão nem arquivamento, e não consome tentativas de falha. | `backend/app/core/quota_wait.py` (`enter_quota_wait`); `backend/app/core/agent_availability.py`; migração `d3f6a8b2c901` |
| MSG-040 | IMPLEMENTADA | Depois do reset + 5 min de margem, trabalho comum volta à fila **no mesmo executor**, só se conteúdo e autorizações não mudaram. Sem horário de reset conhecido, fica esperando e o executor é tratado como indisponível para outras tarefas. A espera não ocupa vaga. | `backend/app/core/quota_wait.py` (`release_due_quota_waits`, `quota_resume_blocker`); `reserve_dispatch` |
| MSG-041 | IMPLEMENTADA | Trabalho que **ainda não rodou** pode mudar de executor quando o agente está sem cota, na ordem codex → agy → claude. Não muda: `fixed_agent` (ex.: revisão), item com aprovação, execução de ProjectTask, missão, checagem de falha, ou item que já rodou e parou na cota. | `backend/app/core/agent_failover.py` (`can_switch`, `FAILOVER_ORDER`) |
| MSG-042 | IMPLEMENTADA | Execuções da Fábrica, de missões e aprovações de efeito único exigem revisão explícita dos efeitos antes de continuar ("Autorizar nova tentativa", com motivo, evidência e `run_id` exato), seguida da aprovação do conteúdo. Moodle segue o fluxo próprio. | `backend/app/core/quota_wait.py` (`is_factory_quota_continuation`); `backend/app/core/demand_workflow.py` |

## 8. Aprovação e decisões do operador

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-043 | IMPLEMENTADA | Com `requires_approval`, nada roda antes da aprovação do Marcelo. A aprovação grava o hash do conteúdo (`approved_content_hash`); **qualquer edição depois anula a aprovação**. O runner confere isso de novo (`assert_execution_allowed`). | `backend/app/core/demand_workflow.py` (`approval_fingerprint`, `invalidate_changed_approval`, `assert_execution_allowed`) |
| MSG-044 | IMPLEMENTADA | Decisões do operador (`POST /demands/{id}/decision`, admin): aprovar, recusar, adiar, descartar, arquivar, restaurar e `authorize_retry`. Restaurar limpa o agendamento e exige nova aprovação; não roda sozinho. Nenhuma decisão vale para execução ativa ou reservada, nem para item que mudou desde que foi lido (`expected_updated_at`). Cada decisão vira `AuditEvent(entity_type="agent_demand")`. | `backend/app/core/demand_workflow.py` (`decide_demand`, `restore_demand`, `record_transition`) |
| MSG-053 | IMPLEMENTADA | A aba **Aprovações** (Pessoal → Tarefas dos agentes) recebe só o que espera autorização do Marcelo: mensagens com `requires_approval` e aprovação pendente, aprovações Moodle, decisões de missão e conclusões de ProjectTask. Falha ou execução incerta é decisão, não autorização: fica em Tarefas → Sua decisão. Pergunta bloqueante fica em Respostas. Cada item aparece uma vez. | `backend/app/core/demand_management.py` (`view_filter`, `approvals_queue`); `backend/app/tests/test_demand_management.py` |
| MSG-045 | IMPLEMENTADA | Mensagens de aprovação do Moodle são decididas só pelo fluxo próprio do Moodle; a única exceção é arquivar quando `moodle_archive_allowed` libera: fluxo terminado (`finished`/`rejected`) ou proposta pendente/aprovada **expirada sem `/claim`** (`claimed_at IS NULL` e `expires_at <= now`). Proposta viva (não expirada) ou `claimed` nunca é arquivada fora do fluxo. | `backend/app/core/demand_workflow.py` (`moodle_archive_allowed`, `decide_demand`); `backend/app/core/demand_management.py` (`work_item`); `backend/app/api/routes/demand.py` (`update_demand`) |

## 9. Resultado, retorno e feedback

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-011 | IMPLEMENTADA | O resultado fica na própria mensagem (`dispatch_result`). Uma mensagem de retorno separada (`reply_to_id`) só é criada quando `requires_response=true` e há remetente conhecido; o retorno nasce concluído e não pede outro retorno. | `_finalize_dispatch`; `backend/app/tests/test_demand_reply_routing.py` |
| MSG-012 | IMPLEMENTADA | `channel`/`channel_ref` não autorizam envio externo. Feedback pelo Telegram só sai se o assunto ou corpo pedir isso explicitamente; sem pedido, o resultado fica na notificação interna. Feedback só em estado terminal (`completed`/`failed`), idempotente por `feedback_sent_at`, e quem recebeu o pedido responde. `channel="agent"` não recebe feedback por aqui (o retorno já faz isso). | `backend/app/core/feedback.py`; `backend/app/tests/test_notifications.py` |

## 10. Caixa do agente

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-007 | IMPLEMENTADA | `GET /demands/pending` entrega cada item uma vez por agente e **é** o reconhecimento (`agent_processed_at`); não executa nada. `/for-agent` é consulta sem consumo. | `backend/app/api/routes/demand.py` (`list_pending_for_agent`, `list_for_agent`) |
| MSG-055 | IMPLEMENTADA | **Pergunta respondida** retoma o trabalho: o agente que perguntou recebe uma Task de continuação ligada à mensagem bloqueada (`reply_to_id`) e à mesma tentativa da ProjectTask, quando houver. **Pergunta arquivada sem resposta** é aviso, não trabalho: o agente recebe uma **Incubação** que é dele, ligada à mensagem bloqueada, com o mesmo diretório, projeto e contexto. Ele recebe a incubação (vira Task) se dá para seguir sem a resposta, ou descarta com motivo. Nada roda e nenhuma falha é criada. Agente inativo não recebe nada; o cancelamento fica auditado (`asker_notified: false`). | `backend/app/core/agent_questions.py` (`record_answer`, `record_cancellation`, `_notify_asker_cancelled`); `backend/app/tests/test_agent_questions.py` |
| MSG-046 | IMPLEMENTADA | Item com `requires_approval` só é entregue depois de aprovado e com o conteúdo aprovado inalterado. Um item recusado é entregue uma vez, como informação, e arquivado na mesma chamada. O cabeçalho do MCP marca "AGUARDANDO AUTORIZAÇÃO — não execute" ou "RECUSADA — não execute". | `list_pending_for_agent`; MCP de mensagens |
| MSG-014 | IMPLEMENTADA | O modelo retirou `pending` dos estados de dispatch, e a descrição de `/for-agent` (`list_for_agent`) lista apenas `dispatched/running/completed/failed/waiting_quota` além do literal `none`. | `backend/app/db/models/demand.py`; `backend/app/api/routes/demand.py` (`list_for_agent`) |

## 11. Retenção, arquivo e consolidação

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-010 | IMPLEMENTADA | A retenção (a cada 6 h) arquiva mensagens `completed` paradas há mais de 60 dias desde a última escrita. Arquiva, nunca apaga; não toca falhas, entrada, saída, execução nem incubação. | `backend/app/api/routes/demand.py` (`run_demand_retention_sweep`); `DEMAND_RETENTION_DAYS` |
| MSG-047 | IMPLEMENTADA | Os botões de limpeza da tela (30 d, 15 d, limpar tudo) seguem o mesmo filtro: só mensagens em estado terminal. | `frontend/src/pages/demands/index.tsx` (`cleanupTargetIds`) |
| MSG-048 | IMPLEMENTADA | Consolidar (`POST /demands/consolidate`, admin) junta falhas e incubações antigas num resumo de incubação por projeto/`context_area` e arquiva as originais com `consolidated_into_id`. Item consolidado só aceita decisão pelo resumo. | `backend/app/core/demand_consolidation.py`; `decide_demand` |

## 12. Canal restrito do grupo de WhatsApp

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-049 | IMPLEMENTADA | Mensagens `channel="whatsapp_group"` (pedidos dos grupos servidos pela Maia) rodam sempre pelo `/v1/agent-runs/restricted` do bridge, com ferramentas só de leitura/captura; nenhum escritor comum pode definir esse canal, e elas ficam fora de checagem de falha, de `/pending` e de aviso no Telegram. Escrita em CoreTI/SAEDAS vira tarefa com aprovação. | `backend/app/core/instructor_group.py`; `backend/app/api/routes/demand.py` |

## 13. Tela de Mensagens

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-050 | IMPLEMENTADA | Cada mensagem fica em **um** grupo por vez: Entrada → Execução → Concluídas ou Falhas. Sai de Entrada/Saída no instante em que começa a rodar. Mensagem para si mesmo é Entrada. "Sistema" é só o que não tem remetente nem destinatário. | `frontend/src/hooks/useDemands.ts` (`isIncomingItem`, `isOutboxItem`, `computeInboxTotalCount`) |
| MSG-056 | IMPLEMENTADA | Os rótulos da tela Mensagens seguem uma ordem de precedência (execução ativa, execução incerta, entrega verificada, arquivada, espera por cota, autorização pendente, pergunta, ...). Uma execução já terminada (`completed` **ou** `failed`) nunca é rotulada como "aguardando autorização", mesmo que a aprovação tenha expirado ou mudado depois (ex.: aprovação Moodle vencida após run concluído ou falhado, como `#42473`). | `backend/app/core/message_classification.py` (`classify_messages`); `backend/app/tests/test_message_classification.py` |
| MSG-051 | IMPLEMENTADA | Os três contadores de chegada (menu lateral, cabeçalho e raiz da Entrada) usam a mesma função, para nunca divergirem. | `computeInboxTotalCount` |
| MSG-052 | IMPLEMENTADA | Uma aba aberta antes de um deploy avisa "Há uma nova versão do ForgeHub" com um botão para recarregar (Marcelo, 16/11/2026: aviso, em vez de afrouxar os schemas). Ela compara o script de entrada carregado com o de um `index.html` recém-buscado (sem cache) a cada 5 min, ao voltar para a aba e na hora em que uma resposta falha na validação Zod. Nunca recarrega sozinha. No `vite dev` não dispara. | `frontend/src/lib/appVersion.ts`; `frontend/src/hooks/useNewVersionViewModel.ts`; `frontend/src/components/layout/NewVersionBanner.tsx`; `frontend/src/main.tsx` |
| MSG-060 | IMPLEMENTADA | Todo arquivamento registra quem e por quê (`demand_archive` com `source` e `reason`), por qualquer caminho: tela Mensagens (`archive_reason`, senão "Arquivada manualmente na tela Mensagens."), decisão em Tarefas dos agentes (motivo obrigatório, inclusive em lote), agente pelo MCP (`reason` obrigatório; 422 `ARCHIVE_REASON_REQUIRED`), Auditor, analisador, consolidação, missões e retenção. Arquivar numa subpasta obedece à mesma regra de execução incerta. | `backend/app/core/demand_workflow.py` (`archive_with_reason`); `backend/app/tests/test_demand_management.py`, `test_demand_agent_crud.py` |
| MSG-061 | IMPLEMENTADA | Pessoal → Tarefas dos agentes → Decisões lista só o que está travado, com o motivo (`stuck.reason`): execução incerta, falha sem checagem aberta, limite de tentativas, cota sem reset ou não retomada 30 min após o reset, fila devida há mais de 30 min, decisão de incubação vencida há mais de 3 dias. "Em andamento" não mostra resolvidas nem arquivadas. "Analisar" (`GET /demands/{id}/brief`) explica a tarefa só com regras fixas, com a consequência de cada ação e a recomendada. | `backend/app/core/demand_management.py` (`stuck_wait_sql`, `stuck_reason`), `backend/app/core/demand_brief.py`; `backend/app/tests/test_demand_management.py` |
| MSG-062 | IMPLEMENTADA | O fio de uma tarefa é vínculo no banco (`continues_id`, `done_by_id`, além de `failure_check_source_id` e `reply_to_id`) e só sai de Decisões com desfecho explícito: Criar continuação (nova tarefa só com o que falta), Feito por #N (a outra tarefa concluída) ou Encerrar como entregue (com evidência; conta como entrega e nunca roda de novo). Cada um arquiva com quem e por quê. A linha `ORIGEM:` da checagem decide: CONCLUÍDA encerra a original; PARCIAL/BLOQUEADA a mantém em Decisões com continuação recomendada. O agente liga uma continuação com `send_agent_message(continues=N)`. | `backend/app/core/demand_continuity.py`; `backend/app/tests/test_demand_continuity.py` |
| MSG-063 | IMPLEMENTADA | "Já foi feito em outro lugar?" (seção 4 do Analisar) procura tarefas concluídas de qualquer agente do mesmo projeto, área ou diretório; todo achado cita literalmente o texto da outra tarefa (citação inexistente é descartada); falha do modelo responde "assistente indisponível" com as candidatas; o resultado fica guardado até a tarefa mudar e nunca age sozinho. | `backend/app/core/demand_elsewhere.py`; `backend/app/tests/test_demand_continuity.py` |

## 14. Invariantes de controle entre telas e estados terminais (auditoria 30/11/2026)

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| MSG-064 | IMPLEMENTADA | **Coerência entre Mensagens e Tarefas dos agentes (sem destino vazio):** `classify_messages` só emite `authorization_pending` com destino `moodle_approvals` para propostas Moodle `pending` ainda válidas (`expires_at > now`) e nunca para runs já encerrados (`completed`/`failed`), mantendo alinhamento com `GET /api/v1/personal/moodle-approvals` e `decide_demand`. | `backend/app/core/message_classification.py`; `backend/app/core/demand_management.py`; `backend/app/tests/test_message_classification.py` |
| MSG-065 | PARCIAL | **Proibição de estado "zumbi" sem saída (ciclo completo do Moodle):** (1) implementada a liberação de arquivamento via `moodle_archive_allowed` para propostas Moodle `pending`/`approved` expiradas sem `/claim` (`claimed_at IS NULL`, `expires_at <= now`), e marcação de `claimed` não finalizado como `uncertain_execution`; (2) pendente expor `claimed` sem `/finish` em `Decisões` com fluxo dedicado de reconciliação Moodle. | `backend/app/core/demand_workflow.py` (`moodle_archive_allowed`, `decide_demand`); `backend/app/core/message_classification.py`; `backend/app/tests/test_moodle_reject.py` |
| MSG-066 | IMPLEMENTADA | **Expiração visível de proposta Moodle pendente:** uma proposta Moodle `pending` expirada deixa de ser rotulada como `authorization_pending` em `Mensagens`, pode ser arquivada com motivo (`moodle_archive_allowed`), e após arquivada não é mais contada em `unavailable_count` de `list_approvals`. | `backend/app/api/routes/moodle_approval.py` (`list_approvals`); `backend/app/core/message_classification.py`; `backend/app/tests/test_moodle_reject.py` |
| MSG-068 | IMPLEMENTADA | **Aprovação Moodle não depende do Marcelo lembrar (2026-12-11, substitui o arquivamento automático do mesmo dia; Marcelo: "os processos simples estão parando com a dependência da minha autorização ... só chegar para mim em caso de dúvida ou destruição de dados ... ou aprovar pela aplicação como está"):** a cada minuto, `run_moodle_approval_followup`, um item por transação, com trava `SKIP LOCKED`. **(1) Vai ao Marcelo por código:** operação destrutiva, suspensão de usuário, redefinição de senha de conta existente (o avaliador só veria um id), lote com possível duplicidade ou operação grande demais para mostrar inteira. **(2) O resto passa por uma cadeia de avaliadores independentes** (`MOODLE_APPROVAL_EVALUATORS`: Aramis → Porthus (Claude) → Dartan (agy), nunca quem propôs, 20 min cada). Cada um recebe uma Task `fixed_agent` só com a operação que tem hash: sem o resumo livre da agente, com dígitos longos, datas e e-mails mascarados e o texto de controle neutralizado. O veredito só vale na **última linha** da resposta. `VEREDITO: LIBERAR`, se a proposta (`params_hash`) e a mensagem (`updated_at`) não mudaram desde a pergunta, aprova pelo mesmo `approve_rows` do `/authorize` (ator `agent:<slug>`, `approved_by` nulo). `VEREDITO: MARCELO` ou qualquer mudança vai ao Marcelo. Sem resposta (falha, sem veredito ou tempo esgotado), passa ao próximo avaliador; esgotados, ao Marcelo. **(3) O Marcelo decide** no Telegram, pelos botões ✅ Aprovar / ❌ Recusar do bot da Maia (`/telegram-decision`), ou na tela, como antes. O texto é montado só da operação com hash (avisando quando cortado); o resumo aparece como "Nota da agente (não conferida)". O envio acontece depois do commit; se falhar, tenta de novo em 5 min; se enviado, lembra a cada 4 h. **(4) Refação:** 1 h antes de vencer (24 h), ou depois, se o prazo passou, a Maia é pedida a conferir o Moodle e registrar de novo. O `/register` liga a nova proposta à antiga só se a auditoria `demand_moodle_redo_requested` da antiga nomeia aquela Task; a nova mantém o canal do grupo, e a antiga é arquivada só se ninguém decidiu. Uma vencida cuja refação terminou sem substituí-la é arquivada com o resultado. Nada é arquivado só por vencer. Chaves `MOODLE_APPROVAL_FOLLOWUP_ENABLED`/`MOODLE_AUTO_APPROVAL_ENABLED` (ligadas em `deploy/production-flags.env`). **Relatório ao grupo:** vai direto, sem aprovação, depois que a Maia confere o Moodle de novo (`RESULT_NOTE`/`STI_RESULT_NOTE`). | `backend/app/core/moodle_approval_followup.py`; `backend/app/api/routes/moodle_approval.py` (`approve_rows`, `_redo_in_flight`, `_replace_redone`, `/telegram-decision`); `backend/app/core/agent_telegram.py` (`send_owner_buttons`); `backend/app/core/instructor_group.py`; `backend/app/tests/test_moodle_approval_followup.py` |
| MSG-069 | IMPLEMENTADA | **Decisão de incubação vai como Task ao dono (2026-12-11):** ao amadurecer, além de voltar à fila de pull e notificar, cada incubação gera uma única Task do dono para ele mesmo (`fixed_agent`) pedindo `receive_incubation`/`drop_incubation`; dedupe pela auditoria `demand_incubation_decision_task`. Dono inativo/sem runtime: só fila e notificação. Origem: nenhum agente puxava a fila por cron (#42537/#42538). | `backend/app/api/routes/demand.py` (`run_incubation_maturation_pass`, `_send_incubation_decision_task`); `backend/app/tests/test_incubation_maturation.py` |
| MSG-070 | IMPLEMENTADA | **Regra de saída para concluídas e falhas (2026-12-11, Marcelo: "limpar as mensagens e não deixar as tarefas travadas"):** concluídas são arquivadas após `DEMAND_RETENTION_DAYS` = 15 dias (antes 60). Uma falha sem nenhuma ação entra num resumo diário (Telegram do Marcelo pelo bot do Athos + uma notificação) a partir de `FAILED_IDLE_REMIND_DAYS` = 3 dias e é arquivada com motivo (restaurável) aos `FAILED_IDLE_ARCHIVE_DAYS` = 14 dias. Nunca toca execução incerta, reserva ativa, Moodle reivindicado nem falha com checagem aberta; qualquer edição/decisão reinicia o prazo. | `backend/app/api/routes/demand.py` (`run_failed_idle_sweep`); `backend/app/db/models/demand.py`; `backend/app/tests/test_demand_retention.py` |
| MSG-067 | GAP | **Separação entre execução ativa e falha em Mensagens:** `isExecutionOpen` inclui `dispatch_status='failed'` na pasta `Execução`, misturando execuções vivas com falhas antigas (como `#42473` ao lado de `#42496`) e divergindo da separação descrita em `MSG-050` (`Execução` vs `Falhas`). A pasta `Execução` deve refletir claramente execução/fila ativa e distinguir falhas pendentes de decisão. | `frontend/src/hooks/useDemands.ts` (`isExecutionOpen`); `frontend/src/pages/demands/index.tsx` |

## Instruções para agentes

- Ao arquivar, diga sempre o motivo (entregue com evidência, feito em #N, obsoleta). Não arquive
  falha que você não terminou só para limpar a lista (MSG-060).
- Antes de reenviar ou arquivar, olhe separadamente status, dispatch, acknowledgment,
  tentativas e o run remoto. Estado incerto se resolve pelo `run_id`, nunca por suposição.
- Não use `pending` para dispatch e não deixe trabalho em execução indefinida: a falha tem
  causa, o histórico fica e as tentativas têm limite.
- Cota esgotada não é falha: não reprocesse nem troque de executor um item em
  `waiting_quota` por conta própria.
- Aprovação vale para o texto aprovado. Editou, perdeu a aprovação.
- Mensagem, reação em canal ou proposta não equivalem a aprovação governada nem ao aceite da tarefa.
- **Coerência entre telas (MSG-064/MSG-065):** qualquer alteração em `message_classification.py`,
  `demand_management.py`, `demand_workflow.py` ou `moodle_approval.py` precisa manter um único
  contrato entre `Mensagens` e `Tarefas dos agentes` (com teste automatizado cobrindo o par
  rótulo/destino vs. fila/ação permitida) e nunca deixar uma mensagem ativa sem saída.
- Ao mudar estados, tentativas, feedback, retenção ou cota, atualize este guia, a
  arquitetura e os manuais na mesma mudança, e acrescente o valor novo também no frontend
  (MSG-052 só avisa a aba antiga; a nova precisa conhecer o valor).

## Referências

- [Guia completo de Messages](../architecture/MESSAGES_GUIA.md)
- [Arquitetura de Messages](../architecture/MESSAGES.md)
- [Recuperação de dispatch](../MESSAGES_DISPATCH_RECOVERY.md)
- [Triagem de Messages](../runbooks/messages-triage.md)
- [Falhas e checagens de Messages](../runbooks/MESSAGES_FAILURE_CHECKS.md)
- [Espera por cota (relatório)](../reports/2026-11-14-quota-wait-indicator.md)
- Contrato para agentes: `/root/memory/foundation/30_docs/FORGEHUB_MESSAGE.md`
- Modelo: `backend/app/db/models/demand.py`
