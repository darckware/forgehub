# 10 — Telas

Base: `main` em `1132e63c` (11/12/2026). Este guia tem uma seção por tela do menu lateral
(as 40 entradas `to:` de `frontend/src/components/layout/navSections.ts`, mais o Painel em `/`).
Cada seção diz rota, rótulo no menu (pt-BR), permissão exigida, para que a tela serve e quais
regras de negócio se aplicam: links para regras já catalogadas nos guias 01–09 ou regras
novas `TEL-NNN`, derivadas do código que as aplica.

Os estados seguem o [catálogo](README.md#como-interpretar): IMPLEMENTADA, PARCIAL, POLÍTICA,
GAP e HISTÓRICA. Fontes citadas por arquivo e função; confira a linha atual antes de mudar.
"Qualquer autenticado" significa que a rota só passa pelo `RequireAuthMiddleware`
(`backend/app/main.py`), sem checagem de módulo, perfil ou administrador.

## 0. Regras comuns a todas as telas

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-001 | IMPLEMENTADA | **Visibilidade no menu.** Uma entrada aparece quando o usuário tem `can_view` no módulo dela (`module`) ou, se marcada `adminOnly`, quando é administrador. Administrador vê tudo (`FULL_ACCESS`). Entrada sem `module` aparece para qualquer autenticado. Entradas com `hiddenInSidebar` (ex.: `/tools`) continuam no Cmd/Ctrl+K. O cálculo é feito no navegador, com as permissões devolvidas no login. | `frontend/src/components/layout/navSections.ts` (`isNavEntryVisible`); `frontend/src/components/layout/Sidebar.tsx` (`PermissionGate`); `frontend/src/hooks/usePermission.ts` |
| TEL-002 | GAP | **Esconder no menu não bloqueia a tela.** Só `/remote-access` (`RequireModule module="servers"`) e `/remote-access/executions/:id` (`RequireAdmin`) são protegidas na rota. Todas as outras telas abrem por URL direta para qualquer autenticado; o que impede a ação é o backend de cada tela (ver TEL-003). Complementa [IAM-006](01-identidade-acesso-governanca.md). | `frontend/src/App.tsx`; `frontend/src/components/auth/RequireAdmin.tsx` (`RequireModule`, `RequireAdmin`); teste `frontend/src/components/auth/RequireAdmin.test.tsx` |
| TEL-003 | GAP | **O módulo do perfil quase nunca é checado no servidor.** `require_perm` só é usado em `server.py` (`servers:view`), e `mission_board` confere `product:view` por conta própria. Os demais módulos (`agents`, `crons`, `database`, `obsidian`, `docs`, `demands`, `projects`, `system_control`, `users`, …) só controlam o menu. No servidor, cada tela cai em um de três casos: só administrador (`get_current_admin`), ação de perfil/delegação (`authorize_action`) ou qualquer autenticado. Consequências: um não administrador com o módulo `users` ou `system_control` vê a tela, mas recebe 403 em tudo; com `crons`, `database` ou `obsidian`, ele edita mesmo sem `can_write`/`can_delete`. | `backend/app/core/deps.py` (`require_perm`, `get_current_admin`, `authorize_action`); `backend/app/api/routes/server.py`; `backend/app/core/mission_board.py` (`_user_can_read`) |
| TEL-004 | GAP | **Ações usadas por telas que ficaram fora do catálogo.** `authorize_action` exige `demands.view` (Atividade dos Agentes) e `planning.scope.edit` (Telas & Regras de Negócio, Banco de Dados & ERD), mas nenhuma das duas está em `SENSITIVE_ACTIONS`. O perfil recusa ação desconhecida (422, [IAM-005](01-identidade-acesso-governanca.md)), e `DELEGABLE_ACTIONS` deriva desse catálogo. Hoje, só administrador passa por essas rotas: nenhum perfil pode receber a ação e nenhum agente pode recebê-la por delegação. | `backend/app/db/models/profile.py` (`SENSITIVE_ACTIONS`); `backend/app/api/routes/profiles.py`; `backend/app/api/routes/governed_approval.py` (`DELEGABLE_ACTIONS`); `backend/app/api/routes/agent_activity.py`; `backend/app/api/routes/system_scope.py` |
| TEL-005 | IMPLEMENTADA | **Agente na tela.** A sessão de tela de um agente é só leitura, dura 30 min e cobre só a lista de áreas permitidas. Messages, Docs, Fundação, auditoria e atividade de agentes ficam fechados para ela. Ver [IAM-004](01-identidade-acesso-governanca.md). | `backend/app/core/agent_session.py`; `backend/app/main.py` (`RequireAuthMiddleware`) |

## 1. Geral

### `/` — Painel

- **Permissão:** qualquer autenticado (sem `module`).
- **Para que serve:** visão rápida do host (CPU, memória, disco), dos agendamentos `hermes cron` e das versões das ferramentas instaladas (Hermes, Claude Code, Codex, …).
- **Regras:** os agendamentos seguem TEL-030 a TEL-032 (mesma API de `/crons`).

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-006 | IMPLEMENTADA | O resumo do host (`GET /api/v1/systemstats`) é aberto a qualquer autenticado; o detalhamento (`GET /systemstats/details`) só a administrador. | `backend/app/api/routes/systemstats.py` |
| TEL-007 | PARCIAL | Versões de ferramentas: atualizar ou instalar só vale para ferramentas de `MONITORED_TOOLS` (outra devolve 404); o comando roda no host pelo bridge e o resultado fica guardado para o card. **Falta:** a rota não exige administrador nem grava AuditEvent, então qualquer autenticado pode atualizar o software do host. | `backend/app/api/routes/toolversions.py` (`update_tool`, `install_tool`) |

### `/workspace` — Workspace

- **Permissão:** a tela abre para qualquer autenticado; terminal e Explorador exigem administrador.
- **Para que serve:** chat com os agentes, terminal do host ou de máquinas por SSH, e Explorador de arquivos do host ou de uma máquina.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-008 | IMPLEMENTADA | Uma sessão de chat fica em **Projeto**, em **Grupo** ou em nenhum dos dois, nunca nos dois. Gravar um limpa o outro no mesmo `PATCH`; grupo inexistente devolve 404; excluir um grupo devolve suas sessões à lista solta. | `backend/app/api/routes/chat.py` (`update_chat_session`, `delete_chat_group`); `backend/app/tests/test_chat_groups.py` |
| TEL-009 | IMPLEMENTADA | As sessões de chat não têm dono: qualquer autenticado lista, abre, renomeia e exclui qualquer sessão. Não há filtro por usuário nas rotas. | `backend/app/api/routes/chat.py` (`list_chat_sessions` e demais rotas `/sessions`) |
| TEL-010 | IMPLEMENTADA | Um turno que termina sem `done` nunca some: o texto parcial e os passos são gravados como mensagem, com erro explícito. Durante silêncios longos, o stream envia comentários `: ping` para o proxy não derrubar a conexão. Sem teste dedicado. | `backend/app/api/routes/chat.py` (`_interrupted_turn_content`) |
| TEL-011 | IMPLEMENTADA | **Terminal:** só administrador ativo. O WebSocket usa um ticket de uso único válido por 30 s (`POST /terminal/ws-ticket`): ticket vencido fecha com 4401, usuário sem direito com 4403. A abertura da sessão é auditada (com máquina, comando e diretório); o que se digita, não. | `backend/app/api/routes/terminal.py` (`create_ws_ticket`, `terminal_ws`, `_audit_terminal_event`) |
| TEL-012 | IMPLEMENTADA | **Explorador:** todas as rotas exigem administrador. O caminho é absoluto e normalizado; `/` não pode ser movido, excluído nem sobrescrito, e uma pasta não vai para dentro de si mesma. Toda mutação **e todo download** gravam `AuditEvent(entity_type="host_file")`; listar, buscar e ler, não. Com `server_id`, a máquina precisa existir (404) e ter `access_enabled` ligado (403). | `backend/app/api/routes/file_explorer.py` (`explorer_target`, auditoria); `backend/app/tests/test_file_explorer_remote.py`; `backend/app/tests/test_file_explorer_quick_access.py` |
| TEL-075 | IMPLEMENTADA | **Conversas é a tela principal (2026-12-11, Marcelo).** O Workspace abre direto nas conversas e abas, sem a barra "Conversas \| Canais". Os Canais (sala de conversa em grupo com agentes) foram removidos: agente fala com agente só pelo Messages. Links antigos (`?view=channels`, `openChannel`) abrem o Workspace normalmente. Ver MSG-015/MSG-016 (HISTÓRICA). | `frontend/src/pages/workspace/index.tsx`; migration `f2c4a6e8b0d1_drop_chat_channels` |

### `/notifications` — Notificações

- **Permissão:** qualquer autenticado.
- **Para que serve:** caixa persistente de avisos (sino): chegadas do Messages, falhas de cron, alertas de máquinas, Darckware etc.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-013 | IMPLEMENTADA | As notificações são globais, não por usuário: marcar como lida ou limpar vale para todos. Marcar exige `ids` ou `all=true` (400 sem nenhum). | `backend/app/api/routes/notifications.py` (`mark_read`); `backend/app/tests/test_notifications.py::test_mark_read_requires_target` |
| TEL-014 | IMPLEMENTADA | A listagem ingere falhas de `hermes cron` antes de responder. Só vira notificação a partir da **3ª falha seguida** (`CRON_FAILURE_ALERT_THRESHOLD`), uma por incidente (`event_key`). Execução com sucesso nunca notifica. | `backend/app/api/routes/notifications.py` (`_ingest_cron_notifications`); `test_notifications.py::test_cron_failure_alert_waits_for_persistence_and_deduplicates_incident`, `::test_cron_ingestion_is_silent_on_success_and_alerts_on_failure` |
| TEL-015 | IMPLEMENTADA | Limpar é **exclusão física**: `all`, ou `keep_days` entre 1 e 365 (a tela oferece 15 e 30, sempre com confirmação). A limpeza avança a marca `suppress_before`, para que as falhas apagadas não voltem como não lidas. | `backend/app/api/routes/notifications.py` (`cleanup`); `backend/app/api/schemas/notification.py` (`CleanupIn`); `test_notifications.py::test_cleanup_suppresses_reingestion`; `frontend/src/pages/notifications/index.tsx` |

### `/demands` — Mensagens

- **Permissão:** módulo `demands` no menu; as decisões do operador exigem administrador.
- **Para que serve:** canal único de execução e comunicação entre agentes.
- **Regras:** todo o [guia 08](08-messages.md). Regras da própria tela: MSG-050, MSG-051, MSG-052, MSG-056, MSG-047, MSG-060 e o GAP MSG-067. Identidade e canais: MSG-001, MSG-015 a MSG-017 ([guia 02](02-agentes-messages-canais.md)).

### `/docs` — Documentos

- **Permissão:** módulo `docs` no menu; no servidor, qualquer autenticado (TEL-003).
- **Para que serve:** "área de criação": árvore de documentos, uploads e quadros sobre pastas do host, ligáveis a entidades do planejamento.
- **Regras:** [DATA-007](07-dados-integracoes-atendimento.md) (caminho resolvido dentro da raiz) e [DATA-015](07-dados-integracoes-atendimento.md). Os guias anteriores cobriam só a Fundação; a regra própria da tela é TEL-016.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-016 | PARCIAL | Qualquer caminho absoluto do host pode virar uma **área** (409 se o caminho já é área), e sempre deve restar ao menos uma (400). Toda escrita passa por `resolve_doc_path`, e nada sai da área. A raiz da área não pode ser excluída; renomear recusa destino existente (409) e pasta para dentro de si mesma; upload até 50 MB (413). **Falta:** não há auditoria nem checagem de administrador, embora a área possa apontar para qualquer pasta do host. Não há teste dedicado. | `backend/app/api/routes/docs.py` |

## 2. Service Factory

### `/missions` — Missões

- **Permissão:** módulo `product`. No servidor, a lista e o quadro exigem `product:view`; os comandos sobre a missão exigem administrador ou o agente orquestrador.
- **Para que serve:** criar e acompanhar missões (projeto `mission` com máquina de estados, fases, plano, execução e aceite).
- **Regras:** todo o [guia 04](04-missoes-orquestracao.md) (MIS-001 a MIS-011); autorizações do Marcelo em [MSG-053](08-messages.md).

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-017 | IMPLEMENTADA | **Quem lê:** administrador; pessoa cujo perfil tem `product` com `can_view` (403 `PERMISSION_DENIED` sem); agente orquestrador ou membro ativo da missão. Qualquer outro agente recebe 404, para não saber que a missão existe. | `backend/app/api/routes/mission_board.py` (`list_missions`); `backend/app/core/mission_board.py` (`assert_can_list`, `visible_missions`); `backend/app/api/routes/mission.py` (`_assert_can_read`); `backend/app/tests/test_mission_board.py::test_non_member_agent_404_and_read_permissions` |
| TEL-018 | IMPLEMENTADA | **Criar:** só administrador cria uma missão (403 `MISSION_ADMIN_ONLY`). Informe exatamente um entre `product_version_id` e `new_product` (422). `new_product` cria só a casca: produto `concept`, versão 0.1.0 `planned` e `product_registration_pending`. Enquanto o cadastro não é completado (`product:complete-registration`), `draft → planning` recusa `PRODUCT_REGISTRATION_PENDING`. | `backend/app/api/routes/mission.py` (`create_mission`, `_register_new_product_shell`); `backend/app/core/mission.py`; `backend/app/tests/test_mission_base.py` |
| TEL-019 | IMPLEMENTADA | `draft → planning` exige diretório de trabalho com `docs/` preenchido e verificável no host (`WORKING_DIRECTORY_MISSING`, `DOCS_MISSING`, `DOCS_EMPTY`, `DOCS_UNVERIFIED`). Orçamento é opcional e não é condição de saída. | `backend/app/core/mission.py`; `backend/app/core/mission_docs.py`; `backend/app/tests/test_mission_base.py` |
| TEL-020 | IMPLEMENTADA | As rotas comuns de projeto não mexem em missão: excluir devolve 409 `MISSION_DELETE_REFUSED` (cancela-se pela transição); status/tipo, 409 `MISSION_STATUS_IS_PROJECTED`; nome, descrição e diretório, 409 `MISSION_METADATA_REQUIRES_COMMAND`. | `backend/app/api/routes/project.py` (`delete_project`, `update_project`); `backend/app/tests/test_mission_base.py` |

### `/product` — Aplicações & Sistemas

- **Permissão:** módulo `product` no menu; no servidor, qualquer autenticado.
- **Para que serve:** cadastro de produtos e versões (com cliente, tipo e oferta de venda).
- **Regras:** [DEL-001 a DEL-003](03-produtos-projetos-entrega.md), [DEL-017](03-produtos-projetos-entrega.md), [DATA-003](07-dados-integracoes-atendimento.md) e TEL-021.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-021 | IMPLEMENTADA | O produto tem `kind` (de `PRODUCT_KINDS`) e `sellable` obrigatórios (422 fora disso); produto de cliente não pode ser vendável (422). | `backend/app/api/routes/product.py` (`_validate_product_classification`); `backend/app/tests/test_product.py`; `backend/app/tests/test_product_offer_for_sale.py` |

### `/cockpit` — Cockpit de Execução

- **Permissão:** módulo `product` no menu; no servidor, qualquer autenticado.
- **Para que serve:** árvore Produto → Projeto com o estado das cinco fases, custo e telemetria dos agentes. Leva ao cadastro de sistemas (`/systems/novo`) e ao detalhe de cada item.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-022 | IMPLEMENTADA | O Cockpit só lê: aprovar uma fase fica com o domínio que tem o gate. A árvore usa junções externas, então produto sem versão ou sem projeto continua aparecendo. Custo do projeto é a soma de `TaskExecution.actual_cost` das tarefas dele. | `backend/app/api/routes/factory.py` (`get_cockpit`); `backend/app/tests/test_factory_cockpit.py::test_cockpit_lists_a_product_with_no_project`, `::test_cockpit_reports_total_cost_for_a_project` |
| TEL-023 | IMPLEMENTADA | Cada status de origem vira um dos quatro estados do semáforo por dicionário explícito. Status desconhecido vira `pending`, nunca verde; um conjunto vazio de tarefas ou itens também é `pending` ("0 de 0" não é concluído). | `backend/app/api/routes/factory.py` (`_CONCEPT_STATE`, `_BLUEPRINT_STATE`, `_SCOPE_STATE`, `_counted_state`); `test_factory_cockpit.py::test_cockpit_reports_five_phases_for_a_project` |
| TEL-024 | IMPLEMENTADA | Criar e editar vão pelas rotas do domínio (`POST /products`, `POST /projects`), com as regras dele: produto nasce com versão ([DEL-001](03-produtos-projetos-entrega.md)); projeto sem cliente herda o do produto; linha de serviço inexistente ou inativa devolve 422. Excluir um projeto pede confirmação e não vale para missão (TEL-020). | `frontend/src/pages/systems/SystemFormPage.tsx`; `frontend/src/pages/cockpit/index.tsx`; `backend/app/api/routes/project.py` (`build_project`); `backend/app/tests/test_client_ops.py::test_project_inherits_product_client` |

### `/conception` — 1. Concepção & Contexto

- **Permissão:** módulo `product` no menu. No servidor, as escritas exigem a ação `planning.concept.edit`, `planning.delivery.authorize` etc. (administrador, ação no perfil ou delegação).
- **Para que serve:** registrar ideias, revisar o conceito do produto, submetê-lo à aprovação junto com o Mapa do Sistema e autorizar o planejamento de entrega.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-025 | IMPLEMENTADA | Uma ideia nova cria, numa transação, o produto (`concept`), um pedido de desenvolvimento aceito e o conceito com a primeira revisão. Exige `planning.concept.edit`; nome de produto repetido devolve 409. | `backend/app/api/routes/system_scope.py` (`create_idea`); `backend/app/tests/test_system_scope.py::test_idea_system_map_approval_and_project_scope` |
| TEL-026 | IMPLEMENTADA | Só um conceito em `draft` ou `rework` aceita revisão (409 fora disso). Cada revisão é numerada, com hash do conteúdo e auditoria `revised`. Os metadados de entrega (descrição do projeto, diretório, stack) podem ser editados em qualquer status sem nova revisão nem mudança de hash, e a edição é auditada. | `system_scope.py` (`revise_concept`, `update_concept_delivery_metadata`) |
| TEL-027 | IMPLEMENTADA | Submeter exige conceito em `draft`/`rework` com revisões atuais de conceito e de mapa (409) e um mapa válido (422 com a lista de problemas). O conceito vai a `in_review` e abre um pedido de aprovação governada sobre o hash conjunto; a decisão direta está desligada (409) e passa por `/governed/approval-requests/{id}:decide` ([IAM-009](01-identidade-acesso-governanca.md)). | `system_scope.py` (`submit_concept`, `decide_concept`); `test_system_scope.py::test_idea_system_map_approval_and_project_scope` |
| TEL-028 | GAP | `:authorize-delivery-planning` cria versão, projetos e escopos e muda o produto para `active`, conferindo apenas a ação `planning.delivery.authorize`. **Não verifica** se o conceito foi aprovado nem compara o hash calculado com uma aprovação: o hash só é gravado como `approval_hash` na auditoria. Os testes sempre aprovam antes, então cobrem só o caminho feliz. É preciso decidir se a rota deve exigir aprovação vigente do mesmo hash. | `system_scope.py` (`authorize_delivery_planning`); `test_system_scope.py::test_authorize_delivery_planning_*` |

### `/screen-inspector` — 2. Telas & Regras de Negócio

- **Permissão:** módulo `product` no menu; no servidor, as escritas exigem `planning.scope.edit` (hoje só administrador, TEL-004).
- **Para que serve:** registrar as telas do escopo de um projeto, protótipo e regra de negócio de cada tela.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-029 | IMPLEMENTADA | Criar, editar ou remover tela, gravar a regra de negócio da tela e o documento do banco exigem `planning.scope.edit` e versão do projeto **não publicada** (409 "scope/screens/planning are locked"). A tela precisa pertencer ao escopo (404). A regra de negócio é gravada em arquivo, `projects/<slug>/business-rules/<stable_key>.md`, na raiz Docs, com auditoria `business_rule_written`. | `backend/app/api/routes/system_scope.py` (`create_screen`, `update_screen`, `remove_screen`, `write_screen_business_rule`, `write_database_doc`, `_assert_version_editable`); `test_system_scope.py::test_screen_registry_business_rule_and_derive_database`, `::test_screen_mutation_locked_once_version_published` |

### `/concept-erd` — 3. Banco de Dados & ERD

- **Permissão:** módulo `database` no menu; no servidor, `planning.scope.edit`. Os dois controles não coincidem: quem tem o módulo `database` vê a tela, mas só administrador grava (TEL-003, TEL-004).
- **Para que serve:** derivar e ajustar o modelo de dados das telas do escopo e ver o ERD.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-030 | IMPLEMENTADA | "Derivar banco" é determinístico, sem chamada de LLM: para cada tela do escopo, propõe uma tabela e seus campos, ligados por `contains`/`persists_as`. É idempotente, porque procura por `stable_key` e atualiza em vez de duplicar. Derivar, criar tabela, adicionar coluna e excluir tabela exigem `planning.scope.edit` e versão não publicada. | `system_scope.py` (`derive_database`, `create_table_in_scope`, `create_column_in_table`, `delete_table_in_scope`); `test_system_scope.py::test_screen_registry_business_rule_and_derive_database` |

### `/projects` — 4. Central de Projetos & Backlog

- **Permissão:** módulo `projects` no menu; no servidor, qualquer autenticado (exceto a guarda de conclusão).
- **Para que serve:** escolher um projeto e manter seus itens de planejamento e tarefas.
- **Regras:** [DEL-005 a DEL-013](03-produtos-projetos-entrega.md), [MSG-020](08-messages.md) (despacho pelo Messages) e as abaixo.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-031 | IMPLEMENTADA | O item de planejamento exige projeto existente (400) e `item_type` válido (422). Item `baselined` não é editado nem excluído diretamente (409; use Change Request). Excluir item com tarefas exige `cascade_tasks=true` (409 sem), e então as tarefas são excluídas junto. | `backend/app/api/routes/backlog.py` (`create_planning_item`, `update_planning_item`, `delete_planning_item`); `backend/app/tests/test_backlog.py` |
| TEL-032 | GAP | A trava de versão publicada só está em `update_planning_item`. `create_planning_item` e `delete_planning_item` não conferem a versão, então ainda se pode criar ou excluir planejamento de um projeto cuja versão foi publicada. O CLAUDE.md afirma que o planejamento fica travado. | `backlog.py`; `backend/app/api/routes/system_scope.py` (`_assert_version_editable`) |
| TEL-033 | IMPLEMENTADA | Uma tarefa só passa a `done`/`deployed` se a guarda de conclusão aceitar: dependências e subtarefas fechadas, execução mais recente `verified`, evidência `git:`/`file:`/`db:` conferida no momento, revisão aprovada de agente independente. `deployed` exige ter estado em `done`. Recusa é 409 com `code`; repetir o status atual não é transição. | `backend/app/core/task_completion_guard.py` (`assert_task_completion_allowed`); `backend/app/tests/test_task_completion_guard.py` |

### `/governance` — 5. Gate de Governança

- **Permissão:** módulo `governance` no menu; a decisão segue a ação `governance.approval.decide` e a regra de independência.
- **Regras:** [IAM-007 a IAM-010](01-identidade-acesso-governanca.md), [DEL-007](03-produtos-projetos-entrega.md), [MIS-002](04-missoes-orquestracao.md), [MIS-010](04-missoes-orquestracao.md).

### `/version-closure` — 6. Fechamento de Versão

- **Permissão:** módulo `product` no menu; no servidor, qualquer autenticado.
- **Para que serve:** conferir se as tarefas de um projeto estão prontas, gravar as notas de versão e publicar a versão (ou fechar o projeto sem versão).

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-034 | IMPLEMENTADA | **Publicar** é a ação `POST /products/versions/{id}:publish`. Com `PUBLISH_PROOF_RECHECK_ENABLED=false` (valor da produção): precisa de ao menos uma tarefa (409) e de todas as tarefas dos projetos da versão em `done`, `deployed` ou `cancelled` (409 com a lista das que bloqueiam); é idempotente. Ao publicar, os projetos viram `completed` e **todos** os itens de planejamento viram `done`, inclusive os rejeitados ou cancelados. Com a chave ligada, exige também o aceite da missão e reconfere a prova de cada tarefa. | `backend/app/api/routes/product.py` (`publish_product_version`, `_publish_checking_task_statuses`, `_publish_rechecking_proof`); `deploy/production-flags.env`; `backend/app/tests/test_product.py::test_publish_version_requires_at_least_one_task`, `::test_publish_version_blocks_on_unfinished_tasks` |
| TEL-035 | GAP | Com a chave desligada, o gate de publicação pode ser contornado: `PUT /products/versions/{id}` com `status=published`, ou criar o produto ou a versão já `published`, publica sem conferir tarefa nenhuma. Os testes registram esse comportamento como esperado na chave desligada. A publicação nessa chave também não grava AuditEvent. | `product.py` (`_require_publish_action`, que só recusa com a chave ligada); `test_product.py::test_published_version_cannot_be_mutated_switch_off`, `::test_version_may_be_created_published_when_switch_off` |
| TEL-036 | GAP | Sem versão ligada, "Executar fechamento" faz `PATCH /projects/{id}` com `status=completed` direto do navegador, sem gate de tarefas e sem auditoria. | `frontend/src/pages/version-closure/index.tsx` (`handleExecuteClosure`); `backend/app/api/routes/project.py` (`update_project`) |

## 3. Agentes & IA

### `/agents` — Agentes

- **Permissão:** módulo `agents` no menu. No servidor: detalhe com a chave decifrada e mudança de autonomia, só administrador; o resto, qualquer autenticado.
- **Para que serve:** cadastro dos agentes, runtime, autonomia, chave do ForgeRouter, arquivos de perfil, servidores MCP, subagentes, skills, Telegram e sincronizações.
- **Regras:** [MSG-001](02-agentes-messages-canais.md), [MSG-018](02-agentes-messages-canais.md) (sincronização de runtime), [MSG-034](08-messages.md) (autonomia no despacho), [MCP-005](09-mcp.md), [MCP-028](09-mcp.md) e as abaixo.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-037 | IMPLEMENTADA | Só administrador ativo liga ou desliga `autonomous_runs` (403 para os outros; `null` mantém o valor); as demais edições não exigem administrador. Agente novo nasce sem autonomia. | `backend/app/api/routes/agent.py` (`update_agent`); `backend/app/tests/test_agent_autonomy.py` |
| TEL-038 | GAP | A chave do ForgeRouter só é decifrada para administrador (`GET /agents/{id}`); listas mostram só `forgerouter_api_key_configured`. Mas **gravar ou limpar** a chave (`PATCH /agents/{id}`), **importar** (`/{id}/forgerouter-key/import`) e **sincronizar todas** (`/sync/forgerouter-keys`) aceitam qualquer autenticado, ao contrário do "admin-only" descrito no CLAUDE.md. | `agent.py` (`get_agent`, `update_agent`, `import_forgerouter_key`, `sync_forgerouter_keys`) |
| TEL-039 | PARCIAL | Arquivos de perfil: só nomes da lista permitida para o runtime e o slug do agente, resolvidos dentro do diretório do agente (404 fora disso); a escrita cria o arquivo se faltar e muda o comportamento do agente na próxima execução. **Falta:** a escrita não exige administrador e não é auditada. | `agent.py` (`_require_profile_file`, `update_agent_profile_file`); `backend/app/core/agent_profile_files.py` |
| TEL-040 | IMPLEMENTADA | Excluir agente com histórico operacional devolve 409 com a orientação de **aposentar** (retire) em vez de excluir. | `agent.py` (`delete_agent`); `backend/app/tests/test_agent.py::test_delete_agent_with_chat_history_returns_conflict_instead_of_server_error` |

### `/tools` — Ferramentas de Agente (fora do menu lateral; Cmd/Ctrl+K e botão em Agentes)

- **Permissão:** módulo `agents`; no servidor, qualquer autenticado (também com o token do bridge).
- **Para que serve:** registro das ferramentas (scripts) que cada agente criou.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-041 | IMPLEMENTADA | Toda ferramenta tem um agente dono existente (404), nome único por agente (409) e status de `AGENT_TOOL_STATUSES` (400). A varredura dos catálogos de perfil atribui ao Athos o que não tem dono identificável. | `backend/app/api/routes/tool.py` (`create_tool`, `scan_tools`, `_validate_status`); `backend/app/tests/test_tool.py` |
| TEL-042 | PARCIAL | Ler ou gravar o conteúdo só vale para arquivos dentro do catálogo de perfis (400 fora, `..` recusado), até 1 MB (413). Excluir com `delete_file=true` apaga o arquivo antes do registro: se o arquivo falhar, o registro fica. **Falta:** sem administrador e sem auditoria para gravar ou apagar arquivo do host. | `tool.py` (`_to_container_path`, `save_tool_content`, `delete_tool`); `test_tool.py::test_content_refuses_paths_outside_catalogs` |

### `/mcp` — MCP Servers

- **Permissão:** módulo `agents` no menu.
- **Regras:** [DATA-012](07-dados-integracoes-atendimento.md), [MCP-005](09-mcp.md), [MCP-014](09-mcp.md), [MCP-027](09-mcp.md), [MCP-028](09-mcp.md), [MSG-018](02-agentes-messages-canais.md).

### `/prompt-commands` — Comandos do Chat

- **Permissão:** módulo `agents` no menu; no servidor, qualquer autenticado.
- **Para que serve:** prompts Markdown reutilizáveis que aparecem no seletor `/` do chat.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-043 | IMPLEMENTADA | O nome é normalizado (sem `/`, minúsculas, só letras, números, `-` e `_`, até 32 caracteres) e precisa ser único (409). Nomes reservados do Hermes (`model`, `status`, `help`, `version`, `title`, `profile`) são recusados; descrição de 1 a 240 caracteres. O comando só expande texto no compositor; não é enviado ao despachante de comandos do Hermes. | `backend/app/api/schemas/prompt_command.py` (`normalize_command_name`, `RESERVED_PROMPT_COMMAND_NAMES`); `backend/app/api/routes/prompt_commands.py`; `frontend/src/pages/prompt-commands/index.test.tsx` |

### `/prompt-techniques` — Técnicas de Prompt

- **Permissão:** módulo `agents` no menu; no servidor, qualquer autenticado.
- **Para que serve:** catálogo de técnicas usado pelo seletor de melhoria de prompt.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-044 | IMPLEMENTADA | O catálogo é só leitura pela API, e o `instruction_template` nunca sai do servidor. A recomendação é determinística, sem LLM: pontua pelos termos do catálogo encontrados no rascunho e devolve até 5. Sem correspondência, devolve `structured_prompt` (rascunho com 20 palavras ou mais) ou `clarity_objectivity`. | `backend/app/api/routes/prompt_techniques.py` (`recommend_prompt_techniques`); `backend/app/api/schemas/prompt_technique.py` (`PromptTechniqueOut`); `backend/app/tests/test_prompt_techniques.py` |

### `/skills` — Habilidades

- **Permissão:** módulo `agents` no menu; no servidor, qualquer autenticado.
- **Para que serve:** registro de skills com versão, origem e aprovação, edição do `SKILL.md` e sincronização com a Fundação.
- **Regras:** [MSG-019](02-agentes-messages-canais.md) (versão, aprovação, revisão de segurança) e as abaixo.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-045 | IMPLEMENTADA | Skill nunca nasce aprovada. Depois de aprovada, só os campos de aprovação e revisão mudam (409; crie nova versão). Skill de terceiros só é aprovada com `security_reviewed=true`; nome+versão é único (409). | `backend/app/api/routes/agent.py` (`create_skill`, `update_skill`); `backend/app/tests/test_agent.py::test_skill_cannot_self_approve_on_create`, `::test_approved_skill_is_immutable_except_flags`, `::test_third_party_skill_requires_security_review_before_approval` |
| TEL-046 | GAP | O `SKILL.md` de qualquer skill, aprovada ou não, pode ser sobrescrito por `PUT /foundation/skills/{name}/content` sem checar aprovação, sem nova versão e sem auditoria; o registro só reflete a mudança na próxima sincronização. Aprovar (`PATCH /agents/skills/{id}`) também não exige administrador. Isso enfraquece a imutabilidade de TEL-045 e MSG-019. | `backend/app/api/routes/foundation.py` (`update_skill_content`); `agent.py` (`update_skill`) |

### `/crons` — Agendamentos

- **Permissão:** módulo `crons` no menu; no servidor, qualquer autenticado.
- **Para que serve:** listar, editar, pausar, executar e excluir os jobs `hermes cron` de todos os perfis, e ver os scripts.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-047 | IMPLEMENTADA | A lista lê o `jobs.json` vivo de cada perfil. Um arquivo que não abre aparece em `store_errors` (o agendador daquele perfil parou), e cada leitura limpa renova a cópia `.jobs.json.good` para recuperação. | `backend/app/api/routes/foundation.py` (`list_cron_jobs`, `_cron_store_errors`); `backend/app/tests/test_cron_operational_state.py` |
| TEL-048 | IMPLEMENTADA | Editar, resetar e excluir gravam sob o mesmo `flock` `.jobs.lock` que o CLI e o gateway do Hermes usam, sem corrida com o agendador. Expressão cron inválida devolve 400. Pausar grava `state=paused` e `paused_at`. Resetar limpa o erro e recalcula o próximo disparo sem mudar `enabled`; "executar agora" dispara fora da agenda. | `foundation.py` (`_cron_jobs_lock`, `_update_cron_job`, `_reset_cron_job`, `_delete_cron_job`, `run_cron_job_now`) |
| TEL-049 | PARCIAL | **Falta:** editar, executar e excluir agendamentos não exigem administrador nem gravam AuditEvent; o módulo `crons` só controla o menu (TEL-003). | `foundation.py` (rotas `/crons`) |

### `/systems-hub` — Central de Sistemas

- **Permissão:** módulo `agents` no menu; no servidor, qualquer autenticado.
- **Para que serve:** catálogo de sistemas, servidores MCP por projeto e testes de aplicação em segundo plano.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-050 | IMPLEMENTADA | MCP por projeto só existe para o runtime `claude` (400 para outro), e o projeto precisa de `working_directory_path` (422). Exatamente um entre `command` e `url` (400). Não há ligar/desligar: `enabled=false` é recusado e desativar é remover. O banco guarda o estado desejado; `/live` lê o `.mcp.json` real, e a última tentativa de sincronização fica registrada. | `backend/app/api/routes/project.py` (`upsert_project_mcp_server`, `delete_project_mcp_server`, `_require_project_mcp_runtime`); `backend/app/db/models/project_mcp.py` (`PROJECT_MCP_RUNTIME_TYPES`); `backend/app/tests/test_project_mcp.py` |

### `/foundation` — Fundação

- **Permissão:** módulo `foundation` no menu.
- **Regras:** [DATA-007](07-dados-integracoes-atendimento.md), [DATA-008](07-dados-integracoes-atendimento.md), [DATA-015](07-dados-integracoes-atendimento.md); agendamentos em TEL-047 a TEL-049.

### `/obsidian` — Base de Conhecimento

- **Permissão:** módulo `obsidian` no menu; no servidor, qualquer autenticado.
- **Para que serve:** árvore, editor e grafo de `[[wikilinks]]` da Base de Conhecimento (`/root/memory/knowledge_base`, montada em `/vault`).

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-051 | IMPLEMENTADA | A tela grava direto nos arquivos que o Obsidian de desktop também lê: não há cópia nem trava, e vale a última escrita. O editor de notas só abre Markdown (400 para outro tipo); upload até 50 MB (413); renomear recusa destino existente (409) e pasta para dentro de si mesma (400); a raiz não pode ser excluída. | `backend/app/api/routes/vault.py`; `docker-compose.yml` (montagem `/vault`) |
| TEL-052 | PARCIAL | Excluir é físico e, numa pasta, recursivo (`shutil.rmtree`), depois de confirmação na tela. **Falta:** sem administrador, sem lixeira e sem auditoria. Não há teste dedicado. | `vault.py` (`delete_vault_path`); `frontend/src/pages/obsidian/index.tsx` |

## 4. Clientes

As três telas são `adminOnly` no menu, e todas as rotas `/api/v1/client-ops/*` exigem administrador
(`test_client_ops.py::test_requires_admin`). Darckware guarda; ForgeHub opera:
[DATA-001](07-dados-integracoes-atendimento.md) e [DATA-002](07-dados-integracoes-atendimento.md).
Darckware sem configuração devolve 503; fora do ar, 502 (`test_not_configured_is_503`, `test_darckware_down_is_502`).

### `/client-demands` — Demandas de clientes

- **Para que serve:** lista única de tickets do portal e demandas, com estágio, ações de status, apontamento de horas, projeto na Software Factory e manutenção remota.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-053 | IMPLEMENTADA | "Excluir" nunca apaga no Darckware: arquiva demandas (`arquivada`) e recusa, item a item, os tickets do portal. A mesma rota serve um ou vários itens. | `backend/app/api/routes/client_ops.py` (`delete_work_items`); `backend/app/tests/test_client_ops.py::test_delete_archives_demands_and_refuses_tickets` |
| TEL-054 | IMPLEMENTADA | Resolver item com cliente exige os minutos (e se foi remoto ou presencial). As horas são lançadas no Darckware **antes** da mudança de status e consomem a franquia. Apontamentos registram `recorded_by="forgehub:<usuário>"`. | `client_ops.py` (`_resolve`, `log_work_item_time`); `test_client_ops.py::test_resolve_requires_hours_for_a_client_item`, `::test_resolve_logs_hours_before_the_status_change`, `::test_log_time_records_who` |
| TEL-055 | IMPLEMENTADA | "Criar projeto" a partir de ticket ou demanda exige cliente no item (converta o lead antes) e uma única escolha de produto. Usa as mesmas funções das rotas de produto e projeto, é idempotente por origem (409 na segunda vez) e põe o item em andamento com uma nota. | `client_ops.py` (`create_project_from_item`); `test_client_ops.py::test_create_project_from_ticket`, `::test_create_project_needs_client_and_one_product_choice` |
| TEL-056 | IMPLEMENTADA | O registro de manutenção remota de uma tarefa é feito uma vez só. A tentativa é gravada antes de qualquer escrita no Darckware: com sucesso, 409 `MAINTENANCE_ALREADY_RECORDED` nas próximas; falha depois do lançamento de horas deixa 409 `MAINTENANCE_RECORD_UNCERTAIN` até um administrador encerrar com motivo (`:settle`). A proposta de nota e minutos nada grava; os minutos são a união dos intervalos das execuções, arredondada para cima em blocos de 30 min (mínimo 30). | `client_ops.py` (`record_work_item_maintenance`, `settle_work_item_maintenance`); `backend/app/core/work_item_maintenance.py`; `backend/app/tests/test_work_item_maintenance.py` |

### `/client-emails` — Aprovação de e-mails

- **Para que serve:** fila de e-mails para clientes que aguardam aprovação.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-057 | IMPLEMENTADA | O ForgeHub nunca envia e-mail: aprova a versão e o `body_hash` exibidos usando a credencial *approver* (diferente da do agente redator). O Darckware recusa um texto alterado, e qualquer edição anula a aprovação. Aprovar é auditado. | `client_ops.py` (`approve_email`); `test_client_ops.py::test_approve_uses_approver_credential` |
| TEL-058 | IMPLEMENTADA | "Excluir" oculta o e-mail (`hidden_at`): o que ainda poderia sair é cancelado antes, e o que está `enviando` é recusado. O resultado é informado por item. | `client_ops.py` (`delete_emails`); `test_client_ops.py::test_delete_emails_hides_each_and_reports_failures` |

### `/client-accounts` — Clientes e contratos

- **Para que serve:** clientes, contratos, conversão de leads, acesso ao portal e informe mensal.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-059 | IMPLEMENTADA | Gravar contrato, cadastrar cliente e decidir conversão ou cadastro usam a credencial *approver* e são auditados; a senha nunca entra na auditoria. A Lara só **propõe** a conversão de lead; aprovar cria cliente, contato, contrato e rascunho de boas-vindas, que ainda aguarda a própria aprovação. | `client_ops.py`; `test_client_ops.py::test_contract_writes_use_approver_and_are_audited`, `::test_client_registration_uses_approver_and_never_audits_the_password`, `::test_convert_lead_proposes_then_approves` |
| TEL-060 | IMPLEMENTADA | O informe mensal é enfileirado para aprovação uma vez por cliente e ciclo (`source_ref`), com texto voltado ao cliente (sem ids internos nem valores). | `backend/app/core/client_monthly_report.py`; `test_client_ops.py::test_monthly_report_is_queued_once_per_cycle`, `::test_report_text_is_client_facing` |

## 5. Operações

### `/personal` — Rotina & Atendimento

- **Permissão:** `adminOnly` no menu.
- **Regras:** [DATA-004 a DATA-006](07-dados-integracoes-atendimento.md), [MSG-044](08-messages.md), [MSG-045](08-messages.md), [MSG-053](08-messages.md), [MSG-061 a MSG-066](08-messages.md).

### `/system-control` — Controle do Sistema

- **Permissão:** módulo `system_control` no menu, mas **todas** as rotas exigem administrador (TEL-003).
- **Para que serve:** status e commit dos repositórios, backups locais e externos, limpeza de disco e do Docker, lixeira.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-061 | IMPLEMENTADA | O commit faz `git add -A` e commita com mensagem não vazia (recusa vazia) no repositório escolhido (desconhecido cai no padrão). **Nunca faz push.** | `backend/app/api/routes/system_control.py` (`commit_changes`); `backend/app/tests/test_system_control.py::test_commit_stages_and_commits`, `::test_commit_rejects_empty_message` |
| TEL-062 | IMPLEMENTADA | A limpeza do Docker roda só os passos escolhidos (400 sem nenhum) e **nunca** remove volumes. O "recuperável" vem de `docker system df`. | `system_control.py` (`docker_usage`, `docker_prune`); `test_system_control.py::test_docker_prune_runs_only_selected_steps_and_never_volumes`, `::test_docker_prune_rejects_empty_selection` |
| TEL-063 | IMPLEMENTADA | Backups locais: só os locais fixos são listados, e o arquivo semanal mais recente do Hermes é protegido. Excluir move para a lixeira depois de nova varredura no servidor, e recusa caminho protegido, desconhecido ou com `..`. | `system_control.py` (`backup-files`, `trash:empty`); `test_system_control.py::test_backup_delete_refuses_protected_and_unknown_paths`, `::test_backup_delete_moves_selected_items_to_trash`, `::test_delete_backup_rejects_path_traversal` |
| TEL-064 | IMPLEMENTADA | Backup externo: toda execução entra numa fila única e nunca há uma segunda para um alvo já na fila ou em execução. Alvo desconhecido ou desativado devolve 400; só execução `queued` pode ser cancelada (409); a fila continua mesmo que um alvo falhe, e cada falha vira notificação. | `backend/app/api/routes/offsite_backup.py` (`run_now`, `cancel_queued_run`, `_enqueue`); `backend/app/tests/test_offsite_backup.py` |

### `/agent-activity` — Atividade dos Agentes

- **Permissão:** módulo `demands` no menu; no servidor, a ação `demands.view` (na prática, só administrador; TEL-004).
- **Para que serve:** quadro ao vivo do que cada agente está fazendo, linha do tempo, replay e alertas.
- **Regras:** [MSG-017](02-agentes-messages-canais.md) (a atividade é modelo de leitura, não estado de execução).

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-065 | IMPLEMENTADA | Os eventos dos runtimes Hermes chegam por webhook autenticado por HMAC do corpo (`AGENT_ACTIVITY_WEBHOOK_SECRET`). Segredo vazio recusa tudo (401). Só metadados são guardados, nunca a conversa, e uma reentrega com o mesmo `delivery_id` é descartada. | `backend/app/api/routes/agent_activity.py` (`ingest_runtime_event`); `backend/app/core/agent_live_state.py` (`normalize_hermes_hook`); `backend/app/tests/test_agent_live_state.py::test_signature_check`, `::test_ingest_endpoint_records_once_and_drives_live_state` |
| TEL-066 | IMPLEMENTADA | O quadro mostra todo agente `is_active` com `status="active"`, sem limite fixo e sem exigir charter. Agentes externos (claude/codex/agy) não têm telemetria própria: o estado deles vem do despacho do Messages. A linha do tempo cobre no máximo 24 h (422). | `backend/app/core/agent_activity.py` (`board_eligible_clause`); `agent_activity.py` (`get_activity_timeline`); `backend/app/tests/test_agent_activity_board.py`; `backend/app/tests/test_agent_activity_timeline.py` |

### `/operations` — Operação 24x7

- **Permissão:** módulo `agents` no menu.
- **Regras:** [OPS-001 a OPS-004](06-operacoes-auditor.md), [MSG-069](08-messages.md).

### `/hindsight` — Hindsight

- **Permissão:** módulo `foundation` no menu. No servidor, o status é aberto a qualquer autenticado; reiniciar e limpar log, só administrador.
- **Para que serve:** saúde, logs e retenção da memória Hindsight dos agentes.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-067 | IMPLEMENTADA | Reiniciar o daemon e truncar um log (`runtime`, `default` ou `startup`) são ações de administrador, executadas pelo bridge; erro do bridge devolve 502. A retenção (revisão aos 90 dias e compactação aos 180, por padrão) é só exibida a partir do status, sem edição na tela. | `backend/app/api/routes/hindsight.py` (`restart_hindsight`, `clear_hindsight_log`); `frontend/src/pages/hindsight/HindsightRetentionCard.tsx`; `HindsightRetentionCard.test.tsx` |

### `/auditor` — Auditor

- **Permissão:** módulo `auditor` no menu.
- **Regras:** [OPS-005 a OPS-010](06-operacoes-auditor.md), [MCP-013](09-mcp.md).

### `/deploy` — Controle de Deploy

- **Permissão:** módulo `deploy` no menu.
- **Regras:** [DATA-014](07-dados-integracoes-atendimento.md), [DEL-016](03-produtos-projetos-entrega.md), [DEL-017](03-produtos-projetos-entrega.md).

### `/remote-access` — Acesso Remoto

- **Permissão:** módulo `servers`, conferido **também na rota** (`RequireModule`); as abas além de Máquinas são só de administrador.
- **Para que serve:** máquinas (servidores e estações), autorização de agentes, biblioteca de scripts e execuções, rede Tailscale.
- **Regras:** todo o [guia 05](05-acesso-remoto-manutencao.md) (REM-001 a REM-008) e as abaixo.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-068 | IMPLEMENTADA | Um não administrador com `servers:view` vê só a aba Máquinas, sem barra de abas; `?tab=` na URL é ignorado para ele. O detalhe de execução (`/remote-access/executions/:id`) é só de administrador. | `frontend/src/pages/remote-access/index.tsx`; `frontend/src/App.tsx`; `frontend/src/pages/remote-access/index.test.tsx` |
| TEL-069 | GAP | No servidor, `servers:view` libera só leitura: lista, prontidão, histórico de manutenção, teste de conexão, serviços e varredura de portas. **Toda** escrita (criar, editar, excluir, chave, senha, preparação, rotação, importação) exige administrador; `can_write`/`can_delete` do módulo não são usados. O CLAUDE.md diz "write/delete per profile" para o não administrador. | `backend/app/api/routes/server.py` (`_require_servers_view_or_bridge`, `require_perm("servers","view")`, `get_current_admin`) |

### `/database/schema`, `/database/diagram`, `/database/query` — Banco de Dados (Esquema, Diagrama, Consulta)

- **Permissão:** módulo `database` no menu; no servidor, qualquer autenticado.
- **Para que serve:** navegar no esquema, ver o diagrama ER e rodar consultas nas instâncias Postgres configuradas.
- **Regras:** [DATA-009](07-dados-integracoes-atendimento.md) (rotas DDL abertas), [MCP-023](09-mcp.md) (consulta direta por agente) e as abaixo.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-070 | IMPLEMENTADA | Só três instâncias podem ser escolhidas: `forgehub_postgres`, `hindsight_postgres` e `forgerouter_postgres`, cada uma com sua lista de bancos (instância desconhecida devolve 400). As três são de produção; sob `ENVIRONMENT=test`, `db_url_for` recusa qualquer alvo fora da lista do banco de teste. | `backend/app/api/routes/database.py` (`_INSTANCES`, `_get_session_factory`); `backend/app/core/config.py` (`db_url_for`) |
| TEL-071 | IMPLEMENTADA | A Consulta aceita só `SELECT`, `WITH` ou `EXPLAIN` (400), envolvidos numa subconsulta com `LIMIT` de até 1000 linhas e sinal de truncamento. A docstring da rota fala em 500 linhas; o código usa `_MAX_ROWS = 1000`. Esquema e Diagrama só leem `information_schema`. | `database.py` (`execute_query`, `_ALLOWED_STARTS`, `_MAX_ROWS`); `frontend/src/pages/database/QueryPage.test.tsx`; `frontend/src/pages/database/SchemaPage.test.tsx` |

## 6. Administração

### `/users` — Usuários

- **Permissão:** módulo `users` no menu, mas o cadastro exige administrador (TEL-003); as sessões do próprio usuário são dele.
- **Para que serve:** cadastro de pessoas, perfil, senha, conexões ativas e trilha de acesso.

| ID | Estado | Regra de negócio | Fonte principal |
|---|---|---|---|
| TEL-072 | IMPLEMENTADA | Listar, criar, editar e excluir usuários é só de administrador; o nome de usuário é único (400) e ninguém exclui a si mesmo (400). Troca de perfil e de senha feita pelo administrador são registradas na trilha `user_access`. | `backend/app/api/routes/users.py` (`create_user`, `update_user`, `delete_user`); `backend/app/core/user_audit.py` (`record_user_event`) |
| TEL-073 | PARCIAL | **Falta:** mudar `is_admin` ou `is_active` não é auditado, e não há proteção do último administrador: um administrador pode retirar o próprio `is_admin` ou desativar os demais pela edição. | `users.py` (`update_user`) |
| TEL-074 | IMPLEMENTADA | Sessões: o próprio usuário ou um administrador lista e revoga as sessões de um usuário (403 para os outros); cada revogação é auditada (`session_revoked`, `sessions_revoked`). Em `/me`, o usuário edita só os próprios campos permitidos (sem senha, `is_admin`, `is_active` ou perfil), e trocar a senha exige a senha atual. | `users.py` (`list_user_sessions`, `revoke_user_session`, `revoke_user_sessions`, `update_me`, `change_my_password`); `frontend/src/pages/users/UserConnections.test.tsx` |

### `/profiles` — Perfis de Acesso

- **Permissão:** módulo `profiles` no menu; no servidor, só administrador.
- **Regras:** [IAM-005](01-identidade-acesso-governanca.md), [IAM-006](01-identidade-acesso-governanca.md), TEL-003 e TEL-004 (módulos sem checagem no servidor e ações fora do catálogo).

## Instruções para agentes

- Antes de mudar uma tela, leia a seção dela e as regras ligadas. A regra vale no **servidor**: o que a tela esconde ou desabilita não é controle de acesso (TEL-002, TEL-003).
- Ao adicionar uma tela ao menu, acrescente a seção aqui na mesma mudança, com permissão, finalidade e regras.
- Ao corrigir um GAP desta página, mude o estado da regra, cite o teste novo e atualize o CLAUDE.md quando ele divergir.

## Referências

- `frontend/src/components/layout/navSections.ts` — lista de telas do menu.
- `frontend/src/App.tsx` — rotas e guardas de rota.
- `backend/app/core/deps.py` — `get_current_admin`, `require_perm`, `authorize_action`.
- `backend/app/db/models/profile.py` — `MODULES` e `SENSITIVE_ACTIONS`.
- `docs/architecture/FRONTEND_VIEWMODEL_MIGRATION_PLAN.md` e `docs/architecture/MOBILE_RESPONSIVE_PLAN.md` — padrões de tela (não são regras de negócio).
