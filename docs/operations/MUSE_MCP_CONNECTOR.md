# Conector MCP do ForgeHub para Meta Muse

> **Status:** Ativo (`docs/operations/MUSE_MCP_CONNECTOR.md`) — versão 1.0.0, 13/12/2026.\
> **Versão do documento:** 1.0.0 — 13/12/2026\
> **Escopo:** Integração do agente pessoal **Meta Muse** (e clientes MCP externos) ao **ForgeHub** via Streamable HTTP (`/api/mcp`), conforme o padrão Darckware (`/root/project/web-app/docs/MCP_CONNECTOR_STANDARD.md`).\
> **Aprovado por:** Marcelo Darck (Darckware)

---

## Controle de versões

| Versão | Data | Autor | Descrição |
| --- | --- | --- | --- |
| 1.0.0 | 13/12/2026 | Dartan | Documentação operacional do conector MCP remoto do ForgeHub (`/api/mcp`) para Meta Muse, alinhada ao `MCP_CONNECTOR_STANDARD.md` v1.0.0. |

---

## 1. Visão geral e arquitetura

O **ForgeHub** expõe um endpoint **MCP Streamable HTTP** dedicado em `https://forgehub.darckware.net/api/mcp` (`backend/app/api/routes/muse_mcp.py`). A rota usa `/api/mcp` para **não colidir** com a página web `/mcp` da SPA e aproveitar o proxy `location /api/` do `frontend/nginx.conf` (que já opera com `proxy_buffering off` e `proxy_read_timeout 1d`), respondendo diretamente sem redirect `307`.

```mermaid
flowchart LR
    Muse["Meta Muse (Custom Connector)"] -->|"HTTPS POST /api/mcp<br/>Authorization: Bearer agt_..."| Nginx["forgehub-frontend (Nginx)<br/>location /api/ (buffering off)"]
    Nginx -->|"HTTP/1.1"| Api["forgehub-backend (FastAPI :8000)<br/>POST /api/mcp (get_actor_principal)"]
    Api -->|"Toolset seguro + AuditEvent"| Pg["PostgreSQL (forgehub)"]
```

---

## 2. Provisionamento e conexão passo a passo

### 2.1. No ForgeHub
1. Crie ou selecione o agente correspondente ao Meta Muse (ex.: `muse`) em **Agents**.
2. Emita uma **`AgentServiceCredential`** (`POST /api/v1/agent-credentials`, prefixo `agt_...`) para esse agente e copie o token exibido uma única vez.

### 2.2. No Meta Muse
1. Em **Settings → Connectors** (ou pelo chat do Meta Muse):
   > *"Create a custom connector named ForgeHub for a remote streamable HTTP MCP server at `https://forgehub.darckware.net/api/mcp` using Bearer token authentication."*
2. Informe os parâmetros:
   - **Endpoint URL:** `https://forgehub.darckware.net/api/mcp`
   - **Transport:** Streamable HTTP (MCP)
   - **Authentication:** Bearer Token / API Key → cole o token `agt_...` no prompt seguro.

---

## 3. Catálogo de tools MCP expostas (curadoria segura)

| Tool | Tipo | Comportamento |
| --- | --- | --- |
| `get_system_status` | Leitura | Resumo de saúde e contagens (projetos, tarefas, agentes ativos). |
| `list_projects` | Leitura | Lista projetos (filtro opcional por `status`). |
| `get_project_context` | Leitura | Detalhes e tarefas recentes de um `project_id`. |
| `list_project_tasks` | Leitura | Lista tarefas de um `project_id` (filtro opcional por `status`). |
| `list_agents` | Leitura | Lista agentes ativos (somente metadados — nunca credenciais). |
| `check_agent_inbox` | Leitura | Lista mensagens `new` endereçadas exclusivamente ao agente autenticado. |
| `list_agent_messages` | Leitura | Lista mensagens enviadas ou recebidas pelo agente autenticado (nunca de terceiros). |
| `send_agent_message` | Escrita | Envia mensagem/demanda ao Inbox do ForgeHub (opcionalmente direcionada a um agente por nome), com registro em `AuditEvent`. |

### Tools propositalmente bloqueadas no MCP remoto público
Conforme o padrão Darckware (`MCP_CONNECTOR_STANDARD.md §4`), tools críticas de infraestrutura (`run_remote_command`, `execute_database_query`, `run_maintenance_script`, `issue_agent_credential`, `revoke_agent_credential`) **não são expostas** em `/api/mcp` e permanecem exclusivas do servidor MCP local (`stdio`).

---

## 4. Segurança, rotação e validação

- **Headers aplicados:** `Cache-Control: no-store, no-cache`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- **Revogação imediata:** revogue a `AgentServiceCredential` ou desative o agente no ForgeHub para bloquear o conector na requisição seguinte.
- **Teste rápido de conectividade (`initialize`):**
```bash
curl -s -i -X POST https://forgehub.darckware.net/api/mcp \
  -H "Authorization: Bearer <AGENT_TOKEN_AGT>" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"verify","version":"1.0"}}}'
```
Resposta esperada: `HTTP/1.1 200 OK` com `serverInfo.name = "ForgeHub"`. Sem token: `HTTP/1.1 401 Unauthorized`.
