# Messages — guia completo

Última atualização: 2026-11-30
Público: Marcelo (operador) e quem mantém o código.
Contrato de processo para os agentes: Foundation `30_docs/FORGEHUB_MESSAGE.md`.
Referência de engenharia do despacho: `docs/architecture/MESSAGES.md`.

Este guia junta num só lugar o que o Messages é, como uma mensagem anda, quem decide cada
passo, onde cada situação aparece na tela e o que já foi decidido para amadurecer o controle
das tarefas dos agentes.

---

> **Desde 28/12/2026 (Marcelo: "colocar o módulo tarefas dos agentes dentro da tela de mensagens dando duas visões"):** Tarefas dos agentes é a segunda visão de **Mensagens** (seletor "Caixa | Tarefas dos agentes" no topo, `/demands?tab=agent-work`), não mais uma aba de Rotina & Atendimento; o link antigo `/personal?tab=agent-work&...` redireciona com todos os parâmetros. Onde este guia diz "Mensagens → Decisões das tarefas", leia "Mensagens → Decisões das tarefas" (a visão foi renomeada em 28/12/2026). No topo da visão, o painel **Resolução em lote** (MSG-080) manda todas as pendências e perguntas a um agente especializado (Porthus, Aramis ou Dartan) numa única análise: o que não é crítico é aplicado sozinho; o crítico e as perguntas ficam ali como proposta, aplicados com um clique. A aba **Fila de execução** mostra o que roda agora e a fila na ordem real do despachante (`GET /demands/dispatch-queue`, calculada pelo mesmo `_plan_dispatch` da passada agendada), com o motivo de cada espera: agente ocupado, outra tarefa do mesmo agente na frente, sem vaga, sem cota, bloqueada ou agendada para depois.

## 1. O que é o Messages

O Messages é o canal único de trabalho entre agentes. É por ele que um pedido chega, é executado
pelo agente certo, e o resultado fica registrado. Toda execução de agente passa por aqui: tarefas
de projeto, missões, rotinas, checagens de falha e pedidos de manutenção.

- **Mensagens** (`/demands`) mostra o tráfego: o que chegou, o que saiu, o que está rodando, o que
  falhou e o que terminou.
- **Mensagens → Decisões das tarefas** é onde o operador **decide**: aprova, reconcilia, reprocessa,
  arquiva e responde.

Tabela principal: `company.agent_demands` (modelo `AgentDemand`, `db/models/demand.py`).

## 2. Conceitos

| Conceito | Campo | Significado |
|---|---|---|
| Tipo | `origin_type` | `task` (trabalho executável) ou `incubation` (ideia estacionada até o dono decidir). Obrigatório. |
| Remetente / executor | `from_agent_id` / `target_agent_id` | Uma Task exige os dois. Sem destinatário, a Task é endereçada ao próprio remetente. |
| Dono da incubação | `incubation_owner_id` | Toda incubação tem dono (restrição no banco). |
| Diretório | `working_path` | Onde o agente começa a trabalhar. Precisa ser o diretório real do projeto. |
| Meio de comunicação | `channel` / `channel_ref` | Por onde o pedido chegou e para onde devolver o resultado (Telegram, WhatsApp, agente). |
| Resultado | `dispatch_result` | A resposta do agente, gravada na própria mensagem. |
| Retorno | `reply_to_id` | Mensagem de volta, criada só quando `requires_response` foi pedido. |
| Checagem de falha | `failure_check_source_id` | Tarefa de diagnóstico ligada à falha que ela investiga. |
| Consolidação | `consolidated_into_id` | A mensagem foi resumida num item de incubação. |
| Aprovação | `requires_approval` / `approval_status` / `approved_content_hash` | Só roda depois da aprovação do Marcelo. Editar o texto depois de aprovado anula a aprovação. |

### Três estados que não se confundem

| Estado | Campo | Diz |
|---|---|---|
| Ciclo da mensagem | `status` | Se está ativa ou arquivada. |
| Execução | `dispatch_status` | `NULL` (na fila ou nunca executada), `dispatched`, `running`, `completed`, `failed`, `waiting_quota`. |
| Leitura pelo agente | `agent_processed_at` | O agente viu. Não prova execução nem entrega. |

## 3. Grupos da tela Mensagens

Cada mensagem fica em **um** grupo por vez.

| Grupo | O que entra |
|---|---|
| **Entrada** | Trabalho recebido (inclusive o que o agente mandou para si mesmo) que ainda não começou a rodar. |
| **Saída** | Trabalho encaminhado a outro agente que ainda não começou a rodar. |
| **Incubação** | Ideias estacionadas. Nunca executam sozinhas. |
| **Execução** | Em execução, ou autorizada e aguardando vaga/executor (inclui a espera de cota). |
| **Falhas** | Execução falhou: falha conhecida ou resultado incerto. |
| **Finalizado** | Concluído com `STATUS: DONE`, ou entrega verificada. |
| **Arquivadas** | Histórico preservado. Arquivar não conclui, não cancela e não autoriza nada. |

As **etiquetas** de cada linha (`core/message_classification.py`) explicam por que ela está
parada, por exemplo `executor_busy` com o número da execução que segura o agente.

## 4. Como uma tarefa anda

```
criada ──► fila ──► reserva de vaga ──► execução ──► relatório final
            │            │                              │
            │            └─ espera: vaga global,        ├─ STATUS: DONE ─────► completed
            │               agente ocupado, dependência,│
            │               aprovação, pergunta         ├─ PARTIAL / BLOCKED / sem linha ► failed (conhecida)
            │                                           ├─ BLOCKED | AUTORIZAÇÃO ► volta para Aprovação
            │                                           ├─ BLOCKED | AGUARDANDO RESPOSTA ► completed (aguardando)
            │                                           ├─ limite de cota ─► waiting_quota / outro agente
            │                                           └─ sem resposta do runner ─► failed (incerta)
            └─ agendada (scheduled_at) espera a hora
```

Regras:

- **Uma reserva só** (`core/demand_dispatch_guard.py:reserve_dispatch`). Dois cliques, ou o
  worker mais um clique, nunca iniciam duas execuções.
- **Capacidade**: no máximo 5 execuções simultâneas no total (`MAX_CONCURRENT_DISPATCHES`,
  ajustável até 20) e **uma por agente**. Um agente ocupado é pulado, não trava a fila dos outros.
- **Prazo**: 45 min por execução (`DISPATCH_TIMEOUT_MINUTES`). Passou disso, o resultado vira
  incerto; nunca vira "concluído".
- **Tentativas**: 3 (`DISPATCH_MAX_ATTEMPTS`). O contador nunca é zerado; "Autorizar nova
  tentativa" aumenta o limite.
- **Relatório final obrigatório**: só `STATUS: DONE` com evidência registra `completed`.
- **Dependências** de tarefa de projeto: só roda quando as predecessoras estão `done`/`deployed`.

## 5. Falhas

### Falha conhecida

O agente respondeu `PARTIAL`, `BLOCKED` ou não deu a linha final. O motivo fica em
`dispatch_error` e a resposta em `dispatch_result`.

- O sistema cria automaticamente uma **checagem de falha** (`core/demand_failure_check.py`): uma
  tarefa de diagnóstico ligada à original. Ela responde com a linha
  `ORIGEM: CONCLUIDA | PARCIAL | BLOQUEADA`.
- Enquanto a checagem está aberta, a falha não vai para as Decisões do operador.
- Saídas: **Reprocessar** (dentro do limite), **Autorizar nova tentativa**, ou **Arquivar**.

### Resultado incerto

O runner não confirmou o fim: prazo estourado, run sem resposta, ou erro com "uncertain".

- **Segura a vaga do agente**: a fila daquele agente para até alguém decidir. As tarefas paradas
  atrás dela aparecem com a etiqueta `executor_busy` citando o número que segura o agente.
- Bloqueia **arquivar, excluir e reprocessar**.
- Saídas: **Reconciliar** (pergunta de novo ao runner; só disponível enquanto a execução está incerta, e se o runner responder `stale` mantém o estado sem repetir eventos em loop) ou **Confirmar inativa** (exige motivo,
  evidência e o identificador da execução digitado de novo). Confirmar inativa transforma em falha
  conhecida, libera a vaga do agente sem executar nada e bloqueia novo clique em Reconciliar para não reintroduzir incerteza. Uma checagem de falha ligada à origem que tenha sido aprovada explicitamente pelo operador pode executar mesmo enquanto a origem aguarda nova autorização após `confirm_inactive`.

## 6. Limite de cota do agente

`core/agent_availability.py` reconhece a mensagem de limite de cada runtime (Claude, Codex, agy).

- Trabalho comum volta para a fila e o despacho passa para o próximo agente externo livre
  (codex → agy → claude).
- Ficam no mesmo agente e esperam o reset: tarefa de missão, texto aprovado, checagem de falha e
  mensagem com `fixed_agent`. Ficam em `waiting_quota` e são reagendadas para o reset + 5 min.
- `core/quota_wait.py:release_due_quota_waits` só retoma sozinho quando o reset é conhecido e o
  contexto não mudou. Senão, o motivo aparece no botão:
  `quota_reset_unknown`, `quota_reset_pending`, `quota_context_changed`,
  `quota_run_evidence_missing`.
- Com reset desconhecido, o despacho trata o agente inteiro como ocupado.

## 7. Incubação

- Sempre tem dono e prazo (`matures_at`, padrão 3 dias).
- No prazo, `run_incubation_maturation_pass` muda para `decision_pending` e devolve ao dono para
  decidir (receber como Task ou descartar com motivo). Descartar é arquivar com `drop_reason`,
  nunca apagar.
- O operador também decide pela tela: aprovar (vira Task na fila), adiar, descartar.

## 8. Aprovação do Marcelo

- `requires_approval` pendente: nada executa, nem é entregue na caixa do agente.
- Aprovar grava o hash do texto e coloca na fila. Recusar nunca executa.
- O agente pode parar pedindo autorização (`STATUS: BLOCKED | AUTORIZAÇÃO: …`); a mesma mensagem
  volta para Aprovação e, aprovada, roda de novo dizendo o que foi autorizado.
- Moodle, missões e pedidos do grupo STI têm fluxo próprio de aprovação, todos em
  Mensagens → Decisões das tarefas.

## 9. Arquivar e limpar: uma regra para as duas telas

Uma recusa é sempre um 409 com `{code, message, number}`, e a tela mostra o motivo
(`frontend/src/lib/demandRuleError.ts`). Em ações em lote, cada item é tentado e os recusados são
listados com o motivo.

| Código | Quando |
|---|---|
| `EXECUTION_ACTIVE` | A mensagem está executando. |
| `RECONCILIATION_REQUIRED` | Resultado incerto: reconcilie ou confirme inativa antes. Vale para limpar **e** arquivar. |
| `EXECUTION_CHECK_EVIDENCE` | É evidência de uma checagem de execução. |
| `SUMMARY_HAS_HISTORY` | É um resumo com registros consolidados. |
| `MOODLE_APPROVAL_HISTORY` | Ligada a uma aprovação Moodle: fica fora da limpeza. |
| `MOODLE_FLOW_REQUIRED` | Mensagem Moodle só é arquivada depois que o fluxo terminou (finalizado ou recusado). |
| `OPEN_SUMMARY` | Edite pelo resumo atual. |
| `PENDING_WORK` | A limpeza recusou trabalho não terminado (fila, cota, falha, incubação ou espera de resposta). Decida ou arquive a mensagem. |

Arquivar preserva tudo (resultado, histórico, vínculos, anexos). Nenhuma mensagem é apagada
(`MSG-072`, 21/12/2026): `DELETE /demands/{id}`, usado pelos botões de limpeza, arquiva só o que
terminou, com autor e motivo. Os botões "Excluir" saíram de Mensagens e de Tarefas dos agentes.

## 10. Retenção

`run_demand_retention_sweep`, a cada 6 h, **arquiva** (nunca apaga) mensagens `completed`
sem alteração há 15 dias (`DEMAND_RETENTION_DAYS`). Falhas, Entrada, Saída, Execução e Incubação
nunca são tocadas pela retenção (`MSG-010`).

## 11. Mensagens → Decisões das tarefas (Fases 1 a 3, 2026-11-19)

Lê `GET /api/v1/demands/agent-work` (`core/demand_management.py`). Para cada item o backend
calcula `allowed_actions`, `blocked_actions` (com o motivo) e `stuck` (por que está travado e desde
quando), então a tela nunca decide sozinha o que é permitido.

**Resumo no topo**: Travadas, Aprovações, Perguntas, Em andamento, Aguardando. Cada quadro abre a
aba correspondente.

| Aba | Conteúdo |
|---|---|
| Em andamento | O que executa, está na fila ou aguarda com data. Sem Resolvidas/Arquivadas: tarefa encerrada fica em Mensagens. |
| Decisões | **Só o que está travado** (visão `stuck`, grupo `decisions`), com o motivo na linha. |
| Incubações | Ideias por estado. |
| Aprovações | Tarefas aguardando autorização, Moodle, missões e aprovações de tarefa de projeto. |
| Respostas | Perguntas dos agentes pendentes (bloqueantes primeiro). |

Motivos de travamento (`stuck.reason`, `stuck_wait_sql` + `stuck_reason`):

| Código | Quando |
|---|---|
| `uncertain_run` | Execução incerta; `held` = tarefas do mesmo agente paradas atrás dela. |
| `failure_unresolved` | Falha sem checagem aberta. |
| `retry_limit` | Falha com o limite de tentativas atingido. |
| `quota_reset_unknown` | Cota sem horário de reset. |
| `quota_not_resumed` | Reset passou há mais de 30 min e a tarefa não retomou (`blocker` diz por quê). |
| `queue_stuck` | Tarefa devida há mais de 30 min que não começou, sem execução viva do mesmo agente à frente (`detail` traz a causa; atrás de execução incerta, o Analisar diz qual segura a fila). |
| `incubation_overdue` | Decisão do dono vencida há mais de 3 dias. |
| `approval_pending` / `blocking_question` | Marcados no item, mas listados nas abas Aprovações e Respostas. |

**Analisar** (botão em cada linha; `GET /api/v1/demands/{id}/brief`, `core/demand_brief.py`): só regras
fixas, sem modelo, calculado na hora a cada abertura.
1. Do que se trata (pedido, quem pediu, executor, diretório).
2. Por que está travada (motivo, desde quando, quem segura a fila).
3. O que já aconteceu (tentativas, último erro, checagens com o veredito `ORIGEM:`, retornos,
   mensagens posteriores que citam a tarefa, resumo de consolidação) e **o fio** (Fase 2): todas
   as tarefas ligadas a esta pelo banco (original, checagens, continuações, retornos, "feita por"),
   da mais antiga à mais nova, cada uma com o estado ou o motivo do arquivamento.
4. Já foi feito em outro lugar? (Fase 3, `core/demand_elsewhere.py`, `POST /demands/{id}/brief/elsewhere`.)
   Roda no clique "Procurar em outros agentes" e fica guardada até a tarefa mudar (depois disso a
   tela avisa que está desatualizada). Candidatas, por regra: tarefas **concluídas** de qualquer
   agente com o mesmo projeto, área ou diretório (o diretório padrão não conta), ou que citam
   `#N`, de 7 dias antes em diante, fora do próprio fio. Trabalho restrito ou privado (grupos de
   instrutores e STI, aprovações STI, canais da Maia e da Lara) nunca é candidato, e uma tarefa
   privada não é analisada. O modelo responde `done_elsewhere`, `partly_elsewhere` ou `not_found`,
   e **cada achado tem de citar, literalmente, um trecho do resultado da outra tarefa** (o pedido
   não é prova): citação que não está lá é descartada, e "feito em
   outro lugar" sem citação válida vira "não encontrado". Sem candidatas, responde sem o modelo.
   Modelo fora do ar, tempo esgotado ou resposta inválida: `unavailable` ("assistente
   indisponível"), com as candidatas listadas. Só aconselha: nunca arquiva nem liga nada. Quando
   acha, "Feito por outra tarefa" passa a ser a ação recomendada.
5. O que fazer: as ações permitidas, cada uma com a consequência escrita, a recomendada primeiro
   (★), e as indisponíveis com o motivo.

**Os três desfechos de um fio** (Fase 2, `core/demand_continuity.py`, pela mesma
`POST /demands/{id}/decision`). Valem para uma tarefa (`origin_type=task`) sem execução ativa ou
incerta, fora do Moodle, de missão e de fluxo restrito (grupo, STI, canal privado, pedido de ação de
agente: `private_flow`); cada um arquiva com quem e por quê (`demand_archive`,
`source` próprio):

| Ação | Botão | Efeito |
|---|---|---|
| `continue` | Criar continuação | Pede "o que falta". Cria uma tarefa para o mesmo executor com só isso, o pedido original e o último resultado, `continues_id` apontando para a original (vai para a fila; se a original exigia aprovação, a continuação também exige). A original arquiva como "Continuada por #N: …" (`source=continuation`). |
| `done_by` | Feito por outra tarefa | Pede o número. A outra precisa ter execução concluída. Grava `done_by_id` e arquiva como "Feito por #N" (`source=done_by`). |
| `close_delivered` | Encerrar como entregue | Pede evidência e motivo. Grava `message_work_resolved` com o hash do conteúdo, então a tarefa conta como entregue e nenhum caminho a executa de novo; arquiva como "Entregue: …" (`source=delivered`). |

**A linha `ORIGEM:` decide** (`apply_origin_verdict`, chamado no fim de uma checagem concluída em
`_finalize_dispatch`). Vale só uma linha própria com um único veredito (o modelo da instrução,
"ORIGEM: CONCLUIDA | PARCIAL | BLOQUEADA", repetido não conta; a última linha válida decide).
`CONCLUÍDA` arquiva a original ("Checagem #N: ORIGEM CONCLUÍDA", `source=failure_check`) e grava a
checagem como evidência de entrega (`message_work_resolved`, nunca roda de novo); `PARCIAL`/`BLOQUEADA` deixam a original em Decisões com o motivo gravado, e
o Analisar passa a recomendar Criar continuação. Só age sobre uma original ainda em falha
conhecida (não arquivada, consolidada, incerta ou já retomada).

**Continuação pelo agente**: `send_agent_message(..., continues=N)` grava `continues_id`. Qualquer
agente pode ligar. Encerrar a original ("Continuada por #M") exige o agente provado pela própria
credencial `agt_` (o token da bridge é compartilhado, então o remetente do corpo não prova nada),
que seja remetente ou executor dela, e uma falha conhecida que os mesmos bloqueios dos botões
permitem fechar.

O link `?brief=<id>` abre a análise direto; é o que a tela Mensagens usa no atalho **"Analisar em
Tarefas dos agentes"**.

**Analisar todas** (antigo "Analisar e encaminhar", `core/message_triage.py`) continua no topo:
1. **Regras fixas** (`deterministic_analysis`): cota, executor ocupado, retorno informativo,
   entrega verificada, checagem que superou a falha, Moodle concluído, autorização, pergunta.
2. **Recomendação do modelo** (`analyze_messages`), só consultiva em produção
   (`MESSAGE_TRIAGE_ENABLED=false`, `MESSAGE_ANALYSIS_ON_DEMAND_ENABLED=true`).
3. Quando as regras fixas **provam** resolução, a mensagem é arquivada com o motivo gravado.

O motivo de um botão desabilitado aparece escrito abaixo dele (linha e detalhe). Arquivar sempre
pede o motivo (MSG-060).

## 12. Lacunas encontradas (produção, 30 dias até 2026-11-19)

- **Continuidade se perde depois da falha**: 94 checagens disseram PARCIAL/BLOQUEADA; 46 dessas
  tarefas não tiveram continuação, 48 tiveram continuação que também falhou; nenhuma chegou a
  concluir. Nenhum código lê a linha `ORIGEM:`.
- **Arquivamento sem registro**: 199 de 271 falhas arquivadas não têm evento dizendo quem arquivou
  e por quê. Arquivar pelo agente (MCP `archive_agent_message`) e a retenção não gravavam auditoria
  (corrigido na Fase 1: MSG-060).
- **Analisador**: a parte com modelo falhou em 15/11 e 17/11 (provedor); a busca de "já foi feito"
  só olha o mesmo diretório/projeto entre as 300 mensagens mais recentes.
- **Travamentos que não chegam a Decisões**: fila parada atrás de execução incerta, cota sem
  retomada automática, incubação vencida esquecida.
- **Decisões espalhadas**: propostas de manutenção (Acesso remoto), e-mails de clientes
  (`/client-emails`) e alertas de rotinas ficam em outras telas.

### 12.1 Lacunas de controle identificadas (auditoria 2026-11-30, caso `#42473`)

Em 30/11/2026, a mensagem `#42473` (*Moodle: solicitação de aprovação*) apareceu em **Mensagens → Execução**
com o rótulo **"Aguardando sua autorização"** e link para **Mensagens → Decisões das tarefas → Aprovações**,
enquanto a tela **Tarefas dos agentes** exibia **Aprovações: 0** e **Travadas: 0**.

**Causa raiz confirmada no banco e no código:**
1. `#42473` foi aprovada em `26/11/2026 19:15 UTC` (`approval_status='approved'`, `MoodleApproval.state='approved'`)
   e despachada para a Maia. Um minuto depois (`19:16 UTC`), o run falhou (`dispatch_status='failed'`,
   `No reply`) **antes** de chamar `/claim` (`claimed_at=NULL`, `finished_at=NULL`).
2. Em `27/11/2026 18:14 UTC`, a validade `MoodleApproval.expires_at` expirou.
3. Em `core/message_classification.py`, a guarda da regra `MSG-056` checa apenas `row.dispatch_status != 'completed'`,
   esquecendo `dispatch_status == 'failed'`. Com `expires_at <= now`, `classify_messages` rotulou `#42473` como
   `authorization_pending` com destino `moodle_approvals`.
4. Na tela de destino, `GET /api/v1/personal/moodle-approvals` lista apenas `state == 'pending'`,
   `approvals_queue` lista apenas `approval_status IS NULL / 'pending'`, e `human_failure_sql` /
   `stuck_wait_sql` / `list_agent_work(group!=all)` excluem **todas** as linhas com `MoodleApproval`.
5. Em `core/demand_workflow.py:decide_demand`, `MOODLE_FLOW_REQUIRED` bloqueia inclusive **arquivar** enquanto
   `moodle_state not in ('finished', 'rejected')`. Como a aprovação expirou sem `/claim`, o item ficou num
   **estado zumbi sem saída** (mesmo bloqueio de arquivamento encontrado em `#42276`, concluída sem `/claim`).

**Lacunas estruturais registradas no catálogo de regras (`docs/business_rules/08-messages.md`):**
- **`MSG-064` (Split-brain entre telas):** `message_classification.py` (Python) e `demand_management.py` (SQL)
  avaliam critérios diferentes para aprovação/decisão, permitindo que `Mensagens` aponte para uma fila vazia.
- **`MSG-065` (Estado zumbi sem saída em aprovações Moodle):** faltam transições para falha/expiração pré-claim
  (`claimed_at IS NULL`) e subida para reconciliação quando `claimed_at IS NOT NULL` e `finished_at IS NULL`.
- **`MSG-066` (Expiração silenciosa de proposta Moodle pendente):** `list_approvals` oculta propostas `pending`
  expiradas ou sem arquivo de origem em `unavailable_count`, sem oferecer descarte na aba `Aprovações`.
- **`MSG-067` (Falhas misturadas em `Execução`):** `isExecutionOpen` agrupa `dispatch_status='failed'` na pasta
  `Execução`, divergindo da separação documentada entre `Execução` e `Falhas` (`MSG-050`).
- **Invariante obrigatória para próximas correções:** toda regra de classificação, fila ou bloqueio de ação
  deve garantir que (a) nenhum item ativo fique sem saída e (b) todo `operator_decision`/`operator_destination`
  em `Mensagens` corresponda a um item visível e acionável na aba de destino em `Decisões das tarefas`.

## 13. Direção decidida (2026-11-19, Marcelo)

Princípio: **o controle das tarefas dos agentes precisa ser coeso**. Mensagens mostra o tráfego;
Mensagens → Decisões das tarefas é o único lugar de decisão, e mostra **só o que está travado**.
Tarefas encerradas não aparecem nessa tela (continuam em Mensagens → Arquivadas e no histórico).

### 13.1 Os sete motivos de travamento (entrada única em Decisões)

1. Execução incerta (com as tarefas que ela segura).
2. Falha sem continuidade (checagem disse PARCIAL/BLOQUEADA e ninguém continuou).
3. Cota sem retomada automática (reset desconhecido, vencido em tarefa protegida, contexto mudou).
4. Fila travada há mais de 30 min, com a causa.
5. Incubação vencida há mais de 3 dias.
6. Aprovação pendente (tarefa, Moodle, missão, STI).
7. Limite de tentativas atingido.

"Aguardando" fica só com o que segue sozinho **e tem data**; passou da data, vira travada.

### 13.2 O fio

Uma tarefa é acompanhada como **fio**: original → tentativas → checagem → continuação → desfecho,
ligados por vínculo no banco (não por menção no texto). Um fio só sai da tela com desfecho
explícito: entregue (com evidência), feito por outra tarefa (com vínculo), descartado com motivo,
ou consolidado. Todo arquivamento, por qualquer caminho (tela, agente, Auditor, analisador,
retenção), grava quem e por quê.

### 13.3 Botão Analisar por tarefa

Unificação decidida: há **um analisador**, em Mensagens → Decisões das tarefas.

- **Analisar** em cada tarefa travada, com cinco seções:
  1. do que se trata; 2. por que está travada; 3. o que já aconteceu;
  4. já foi feito em outro lugar? (com evidência); 5. o que fazer, com a consequência de cada
  opção e a recomendada.
- **Analisar todas** no topo (o atual "Analisar e encaminhar") roda em lote.
- As seções 1, 2, 3 e 5 vêm das regras fixas: aparecem na hora e funcionam sem o modelo. A seção 4
  usa o modelo; se ele falhar, a tela diz "assistente indisponível" e o resto continua.
- A análise roda no clique (contexto atual, sem custo à toa) e fica guardada na tarefa até ela
  mudar.
- Na tela Mensagens, o item ganha só o atalho **"Ver em Decisões das tarefas"**.

Encaminhamentos, agora com o que acontece:

| Hoje (técnico) | Botão | Efeito |
|---|---|---|
| queue | Colocar na fila de novo | Volta ao agente (ou a outro, se for cota). |
| resolve | Encerrar como entregue | Fecha com a evidência citada. |
| link | Feito por #N | Liga à tarefa que fez e encerra. |
| archive_notice | Era só aviso: arquivar | Arquiva com motivo. |
| diagnose | Pedir checagem | Cria checagem ligada ao fio. |
| — | Criar continuação | Nova tarefa só com o que faltou, ligada ao fio. |
| — | Descartar com motivo | Sai da lista; motivo registrado. |

### 13.4 Fases

| Fase | Entrega | Situação |
|---|---|---|
| 1 | Tela focada nas travadas; motivos em Decisões; arquivamento sempre com motivo e auditoria; botão Analisar (seções 1, 2, 3, 5); atalho em Mensagens. | Publicada em 2026-11-19 (release `phase1-d92afb5`, junto com 3004322f). |
| 2 | Vínculo de continuidade no banco; a linha `ORIGEM:` passa a decidir (hoje só é exibida); campo "continua #N" no MCP; fio inteiro na tela; botões Criar continuação, Feito por #N e Encerrar como entregue. | Publicada em 2026-11-19 (release `phase23-c59e699`, migração `d5f7a9b1c3e5`). |
| 3 | Seção 4: busca em todos os agentes do projeto/área, sempre com evidência; resistência a falha do modelo; análise guardada até a tarefa mudar. | Publicada em 2026-11-19 (release `phase23-c59e699`). |

Ficou fora da Fase 1, de propósito: Aprovações continua como aba própria (não virou filtro de
Decisões); a seção 5 usa as ações que já existiam, e as novas (continuação, "feito por") dependem do
vínculo da Fase 2.

As fases 1 e 2 mudam o fluxo dos agentes e passam por revisão independente antes da publicação.

## 14. Mapa do código

| Assunto | Onde |
|---|---|
| Modelo e constantes | `backend/app/db/models/demand.py` |
| Rotas (criar, editar, excluir, despachar, reprocessar, pendentes) | `backend/app/api/routes/demand.py` |
| Reserva e capacidade | `backend/app/core/demand_dispatch_guard.py` |
| Decisões do operador e incerteza | `backend/app/core/demand_workflow.py` |
| Decisões das tarefas (estados, ações, bloqueios) | `backend/app/core/demand_management.py` |
| Etiquetas | `backend/app/core/message_classification.py` |
| Analisador | `backend/app/core/message_triage.py`, `message_triage_context.py`, `api/routes/message_triage.py` |
| Checagem de falha | `backend/app/core/demand_failure_check.py` |
| Cota | `backend/app/core/agent_availability.py`, `agent_failover.py`, `quota_wait.py` |
| Relatório final | `backend/app/core/completion_report.py` |
| Retorno ao canal | `backend/app/core/feedback.py` |
| Tela Mensagens | `frontend/src/pages/demands/index.tsx`, `frontend/src/hooks/useDemands.ts` |
| Tela Decisões das tarefas | `frontend/src/pages/personal/AgentTasksTab.tsx`, `TaskBriefPanel.tsx`, `frontend/src/hooks/useAgentTasksViewModel.ts` |
| Analisar (por tarefa) | `backend/app/core/demand_brief.py`, `GET /api/v1/demands/{id}/brief` |
| Fio e desfechos (Fase 2) | `backend/app/core/demand_continuity.py`; colunas `continues_id`, `done_by_id` |
| Feito em outro lugar (Fase 3) | `backend/app/core/demand_elsewhere.py`, tabela `message_elsewhere_checks`, `POST /api/v1/demands/{id}/brief/elsewhere` |
| Arquivar com motivo | `backend/app/core/demand_workflow.py:archive_with_reason` |
| Mensagens de recusa | `frontend/src/lib/demandRuleError.ts`, `i18n/locales/*/demands.json` (`ruleErrors`) |
| MCP dos agentes | `host-bridge/forgehub_messages_mcp.py`, `backend/app/mcp/factory_server.py` |

## 15. Autorizações: quem verifica (MSG-077/078, 2026-12-28)

Marcelo: "quando eu solicitar uma tarefa não precisa pedir autorização. somente quando um agente
cria que precisa ser verificado por um outro agente", "caso tenha alguma tarefa destrutiva ou
precise de mais atenção ... um telegram com os botões de aprovar ou cancelar", "isso vai dar
problema de chuva de autorização".

| Situação | O que acontece |
|---|---|
| Tarefa pedida pelo Marcelo na tela (`requested_by=owner:`, só o dono configurado; continuação não herda) termina pedindo autorização não destrutiva | O sistema aprova uma vez e diz ao agente para seguir sem pedir de novo |
| Agente pede autorização | Outro agente verifica (Athos → Porthus → Aramis; nunca quem pediu) |
| Destrutivo por código, WhatsApp que grava, reinício de contêiner | Direto ao Marcelo, sem verificador |
| Verificador diz MARCELO, não responde, ou o pedido mudou | Ao Marcelo |
| Rotina pede de novo o que já espera | A nova é arquivada como repetição; a antiga guarda o novo pedido no histórico |

Para o Marcelo: Telegram pelo bot da Maia (✅ Aprovar / ❌ Cancelar), um lembrete por dia, no
máximo `MESSAGE_AUTH_TELEGRAM_DAILY_CAP` mensagens por dia e depois um resumo. Na tela, o que um
agente ainda verifica aparece como "Em verificação por agente" e fica fora de Aprovações.

Liga com `MESSAGE_AUTH_REVIEW_ENABLED=true` (desligado = comportamento anterior). Antes de ligar:
o plugin `maia_telegram_aprovacoes` precisa tratar `msg:a|r:<id>` (chama
`POST /api/v1/demands/telegram-decision` com o mesmo segredo do Moodle) e o gateway precisa ser
reiniciado; sem isso o Telegram mostra botões que não fazem nada (a decisão continua na tela).
Código: `backend/app/core/authorization_review.py`; testes `test_authorization_review.py`.
