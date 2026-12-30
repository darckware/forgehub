# Hermes Foundation — Agent Organization

Este documento resume a estrutura organizacional canônica mantida na Hermes Foundation (`14_agents/ECOSYSTEM_AGENTS.md`, `14_agents/AGENT_RUNTIME_MATRIX.md` e `36_governance/AGENT_CONFIGURATION_GUIDE.md`); o ForgeHub projeta esses dados em departamentos, setores, projetos e execuções.

## Estrutura canônica

### Espinha dorsal técnica (8 agentes principais · Hermes)
- **Athos:** Executive Orchestration; raiz do organograma.
- **Atlas:** responsável por Product & Planning.
- **Daedalus:** responsável por Engineering (especifica e valida sem codificar diretamente).
- **Mnemosyne:** responsável por Knowledge & Context.
- **Scriba:** responsável por Documentation.
- **Themis:** responsável por Governance & Compliance.
- **Hephaestus:** responsável por Platform & Operations.
- **Aegis:** responsável por Security & Assurance.

### Demais agentes Hermes (3 perfis ativos fora da espinha dorsal técnica)
- **Kairos:** Growth, Marketing & Market Intelligence.
- **Lara:** Business & Sales (canal comercial Darckware).
- **Maia:** Personal Assistant (assistente pessoal do Marcelo).

### Agentes externos (6 agentes fora do Hermes — sem ForgeRouter)
- **Execução de código (únicos autorizados a alterar repositórios):** `Porthus` (Claude Code), `Aramis` (Codex) e `Dartan` (Agy).
- **Plataformas e assistência:** `Zeus` (Chatbot — Strategic & Technology Advisor), `Mila` (OpenAI Dots — Executive Assistant) e `Lia` (Muse — Operations Assistant).

### Sub-agentes nomeados (aposentados em 2026-12-29)
Todos os antigos nomes de sub-agentes do Hermes foram aposentados por decisão de Marcelo (`47_migrations/2026-12-29-external-agents-and-hermes-ux-retirement.md`). Os agentes principais respondem diretamente por seus domínios sem sub-agentes nomeados.

## Contrato obrigatório de cada agente principal

Todo novo agente principal exige aprovação explícita de Marcelo e deve possuir:
- **Nome** oficial e **foto (avatar)** homologada;
- Registro canônico na Foundation (`14_agents/ECOSYSTEM_AGENTS.md` + contrato `14_agents/<NAME>.md`);
- Cadastro completo no **ForgeHub**, **ForgeVault** (ServiceAccount + credenciais isoladas por menor privilégio) e **ForgeAuth** (`user_type='agent'`, responsável humano vinculado);
- Chave individual no **ForgeRouter** **exclusivamente para agentes Hermes** (agentes externos nunca usam ForgeRouter).

API keys e credenciais nunca pertencem a documentos ou repositórios Git; permanecem protegidas no ForgeVault ou em credenciais cifradas do host.

## Crescimento

A baseline técnica atual é Athos + sete responsáveis departamentais, não um limite. `Kairos` e `Lara` já operam comercial/mercado fora da espinha dorsal técnica; qualquer expansão departamental ou criação de novo agente principal exige aprovação de Marcelo e atualização prévia da Foundation.

## Fonte operacional detalhada

Ver `docs/agents/AGENT_ORGANIZATION_CHART.md`, `docs/agents/AGENT_ECOSYSTEM_ASSESSMENT.md` e `docs/architecture/AGENT_CLI_DEVELOPMENT_PROTOCOL.md` no ForgeHub.
