# Agent Ecosystem Assessment

## Estrutura recomendada

O ecossistema opera como uma empresa organizada exclusivamente por **Agentes principais** (sem sub-agentes nomeados no Hermes), com participação seletiva por projeto:

1. **Athos — Orquestrador (Hermes):** recebe o objetivo, classifica a demanda, coordena o plano, monta a equipe e controla gates e evidências.
2. **Sete responsáveis departamentais (espinha dorsal Hermes):** Daedalus (engenharia), Atlas (produto e planejamento), Mnemosyne (contexto e handoff), Scriba (documentação), Themis (privacidade e conformidade), Hephaestus (plataforma e operações) e Aegis (segurança e garantia de qualidade).
3. **Demais agentes Hermes (fora da espinha dorsal técnica):** Kairos (mercado e crescimento), Lara (atendimento comercial e vendas) e Maia (assistente pessoal).
4. **Agentes externos (fora do Hermes, sem ForgeRouter):**
   - **Execução de código (únicos autorizados a alterar repositórios):** Porthus (Claude Code — arquitetura, mudanças transversais e revisão), Aramis (Codex — backend, repositórios e infra-as-code) e Dartan (Agy — frontend e UI).
   - **Plataformas e assistência:** Zeus (Chatbot — Strategic & Technology Advisor), Mila (OpenAI Dots — Executive Assistant) e Lia (Muse — Operations Assistant).

Os antigos nomes legados de sub-agentes do Hermes (antigos perfis Tier B arquivados) foram **aposentados em 2026-12-29** por decisão do Product Owner Marcelo. Qualquer quebra interna de execução ocorre de forma anônima sob responsabilidade direta do Agente principal.

## Avaliação de necessidade por agente

| Agente | Runtime / Plataforma | Necessidade | Regra de acionamento |
|---|---|---|---|
| Athos | Hermes (ForgeRouter) | permanente | todo Product/Project e toda mudança de escopo |
| Atlas | Hermes (ForgeRouter) | permanente no planejamento | discovery, backlog, regras de negócio, dependências e formação da linha de produção |
| Daedalus | Hermes (ForgeRouter) | permanente na engenharia | arquitetura técnica, especificação de Tasks de código, validação e regressão |
| Mnemosyne | Hermes (ForgeRouter) | permanente em trabalhos longos | passagem entre fases/agentes, curadoria de memória/conhecimento e conflitos de contexto |
| Scriba | Hermes (ForgeRouter) | permanente nos gates documentais | APR/PRD/SPEC/ADR/runbook/release notes |
| Themis | Hermes (ForgeRouter) | condicional por risco (responsável permanente) | dados pessoais, retenção, auditoria ou exigência regulatória |
| Hephaestus | Hermes (ForgeRouter) | permanente da integração ao deploy | CI/CD, infraestrutura, automação, observabilidade, custos, backup e rollback |
| Aegis | Hermes (ForgeRouter) | permanente nos gates de segurança | auth, secrets, qualidade independente, auditoria de MCP/skills, hardening e incidentes |
| Kairos | Hermes (ForgeRouter) | sob demanda / rotina de mercado | oportunidades, inteligência competitiva, ofertas e campanhas |
| Lara | Hermes (ForgeRouter) | permanente no canal comercial | site Darckware, WhatsApp comercial e atendimento/vendas |
| Maia | Hermes (ForgeRouter) | permanente no canal pessoal | WhatsApp pessoal, contatos, agenda e recados do Marcelo |
| Porthus | Externo (Claude Code) | sob demanda / revisão obrigatória | arquitetura, refatorações transversais, segurança e revisão de entregas de código |
| Aramis | Externo (Codex) | sob demanda de engenharia | backend, APIs, migrations, scripts e infra-as-code |
| Dartan | Externo (Agy) | sob demanda de engenharia | frontend, componentes, i18n e validação responsiva (`390px` e `1440px`) |
| Zeus | Externo (Chatbot · OpenAI) | sob demanda / Quality Gates | consultoria estratégica e tecnológica, arquitetura e revisão técnica independente |
| Mila | Externo (OpenAI Dots) | permanente executiva | coordenação executiva, prioridades, controle de qualidade e acompanhamento |
| Lia | Externo (Muse) | sob demanda operacional | execução, acompanhamento e validação de processos operacionais com evidência |

## Fronteiras que precisam permanecer separadas

- **Athos × Atlas:** Athos decide, prioriza e orquestra; Atlas decompõe demanda, regras e dependências.
- **Daedalus × Agentes externos de código (`Porthus`, `Aramis`, `Dartan`):** Daedalus diagnostica, especifica e valida sem alterar código diretamente; apenas os agentes externos de código alteram repositórios.
- **Produção × Revisão (`Aegis`, `Porthus`, `Zeus`):** quem escreve o código ou produz o artefato não aprova o próprio trabalho quando o gate exige independência.
- **Hermes × Externos (ForgeRouter):** apenas agentes Hermes utilizam o **ForgeRouter**; agentes externos operam em seus próprios runtimes/plataformas.

## Regra função–skill e padrão de cadastro

Todo Agent principal precisa possuir:
- **Nome**, **foto (avatar)** e cadastro completo no **ForgeHub**, **ForgeVault** e **ForgeAuth** (além do registro canônico na Foundation).
- Chave individual no **ForgeRouter** exclusivamente quando for agente **Hermes**.
- Pelo menos uma **Skill** versionada e aprovada que cubra sua função quando aplicável. A Task declara `required_skills`; descrição, cargo ou departamento não substituem Skill. Skills críticas ou de terceiros continuam sujeitas aos gates de governança e revisão de segurança.

Conclusão: a estrutura enxuta baseada em **17 agentes principais** (11 perfis Hermes + 6 agentes externos) elimina o ruído de sub-agentes nomeados, reduz custo e latência de coordenação e mantém responsabilidade auditável clara. Novas criações de agentes principais dependem sempre de aprovação explícita de Marcelo e aderência completa ao padrão de cadastro (nome, foto, ForgeHub, ForgeVault, ForgeAuth e — se Hermes — ForgeRouter).
