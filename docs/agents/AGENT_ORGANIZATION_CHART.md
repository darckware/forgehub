# Organograma Empresarial de Agentes

## Modelo organizacional

A organização opera exclusivamente com **Agentes principais** (identidades reais de runtime, auditáveis e cadastradas). Os antigos nomes de sub-agentes do Hermes foram **aposentados e removidos** em 2026-12-29 por decisão do Product Owner Marcelo — os agentes Hermes não mantêm mais sub-agentes nomeados. Qualquer quebra interna de execução dentro de um agente ocorre de forma anônima sob a responsabilidade direta do próprio Agente principal.

```text
ForgeHub Development Organization
└── Athos — Executive Orchestration [Agente principal · Hermes]
    ├── Atlas — Product & Planning [Agente principal · Hermes]
    ├── Daedalus — Engineering [Agente principal · Hermes]
    ├── Mnemosyne — Knowledge & Context [Agente principal · Hermes]
    ├── Scriba — Documentation [Agente principal · Hermes]
    ├── Themis — Governance & Compliance [Agente principal · Hermes]
    ├── Hephaestus — Platform & Operations [Agente principal · Hermes]
    └── Aegis — Security & Assurance [Agente principal · Hermes]
```

Os oito **Agentes principais** da espinha dorsal Hermes (`athos`, `atlas`, `daedalus`, `mnemosyne`, `scriba`, `themis`, `hephaestus` e `aegis`) formam a estrutura departamental técnica atual: Athos na raiz e sete responsáveis departamentais. Isso é uma baseline, não um teto.

## Agentes de runtime do ecossistema

| Categoria | Quem compõe | Identidade, plataformas e execução |
|---|---|---|
| **Agentes principais (espinha dorsal Hermes)** | `athos`, `atlas`, `daedalus`, `mnemosyne`, `scriba`, `themis`, `hephaestus`, `aegis` | Perfis Hermes persistentes em `/root/.hermes/profiles/`, responsáveis departamentais auditáveis; usam **ForgeRouter** |
| **Outros agentes Hermes** | `kairos` (Growth & Market Intelligence), `lara` (Business & Sales), `maia` (Assistente Pessoal) | Perfis Hermes ativos em `/root/.hermes/profiles/` fora da espinha dorsal técnica de 8 departamentos; usam **ForgeRouter** |
| **Agentes externos (fora do Hermes)** | **Plataformas e assistência:** `zeus` (Chatbot — Strategic & Technology Advisor), `mila` (OpenAI Dots — Executive Assistant), `lia` (Muse — Operations Assistant). **Execução de código:** `porthus` (Claude Code — análise, arquitetura, mudanças transversais e revisão), `aramis` (Codex — backend, repositórios e infra-as-code), `dartan` (Agy — frontend e UI) | Todos são agentes externos reais (sem perfil Hermes e **sem ForgeRouter**); apenas os executores de código (`porthus`, `aramis`, `dartan`) alteram repositórios (`vector`/OpenClaw foi aposentado em 2026-10-12) |

### Padrão obrigatório de novos agentes principais (2026-12-29)

- Todo novo agente principal deve possuir **nome**, **foto (avatar)** e cadastro completo no **ForgeHub**, **ForgeVault** e **ForgeAuth** (além do registro e contrato canônico na Foundation).
- O **ForgeRouter** é exclusivo para **agentes Hermes** — agentes externos executam em seus próprios runtimes/plataformas e nunca passam pelo ForgeRouter.
- Não existem sub-agentes nomeados no Hermes.

## Responsabilidade por departamento

| Departamento | Responsável (Agente principal) | Entrega e autoridade |
|---|---|---|
| Executive Orchestration | Athos | portfólio, priorização, composição da equipe, classificação ForgeRouter, gates, arquitetura/decisão de escalonamento e aceite baseado em evidências |
| Product & Planning | Atlas | discovery, requisitos, regras de negócio, backlog, decomposição, dependências e planejamento da linha de produção |
| Engineering | Daedalus | arquitetura executável, design técnico, modelagem de dados, especificação de Tasks de código para os agentes externos (`Porthus`, `Aramis`, `Dartan`), integração, regressão e validação técnica |
| Knowledge & Context | Mnemosyne | pacotes de contexto, handoffs, ingestão/retrieval de conhecimento, memória governada e resolução de conflito de contexto |
| Documentation | Scriba | APR, PRD, SPEC, ADR, runbooks, índices e notas de release |
| Governance & Compliance | Themis | privacidade, retenção, auditoria, políticas e risco de integrações externas |
| Platform & Operations | Hephaestus | CI/CD, ambientes, automação, deploy, observabilidade, custos/FinOps, feature flags, backup, DR e rollback |
| Security & Assurance | Aegis | segurança, qualidade independente, auditoria de plugins/MCP/skills e revisão baseada em evidências |

## Grupos, funções e skills

- Departamento define responsabilidade empresarial.
- Setor define especialidade operacional.
- Agent define o responsável auditável (perfil Hermes ou agente externo registrado).
- Skill define o que o executor está autorizado e preparado para fazer.
- RuntimeProfile define CLI/runtime e classe ForgeRouter (exclusivo para agentes Hermes).
- ProjectMembership autoriza participação no projeto.
- TaskAssignment define responsabilidade concreta.

Uma função só está operacionalmente completa quando possui pelo menos uma Skill versionada e aprovada. O organograma sinaliza ausência de cobertura. Tasks devem declarar skills requeridas; descrição, departamento ou tier não concedem capacidade automaticamente.

## Regras de funcionamento

1. Athos nunca substitui o responsável departamental na execução; coordena e cobra evidência.
2. Um projeto não recebe todos os Agents automaticamente. Athos monta a equipe mínima conforme pipeline, riscos e tipo de desenvolvimento.
3. Todo Planning Item possui um departamento responsável; Tasks podem envolver setores diferentes, sempre atribuídas a um Agent principal registrado.
4. Produção e revisão usam Agents distintos quando o gate exigir independência. Somente agentes externos de código (`Porthus`, `Aramis`, `Dartan`) alteram código; agentes Hermes diagnosticam, especificam, coordenam e validam.
5. Cada execução de agente Hermes usa a API key individual do Agent no **ForgeRouter** (que é exclusivo para agentes Hermes). Agentes externos utilizam seus próprios runtimes/plataformas e credenciais nativas.
6. Todo novo Agent principal exige aprovação de Marcelo, **nome**, **foto (avatar)** e cadastro no **ForgeHub**, **ForgeVault** e **ForgeAuth** antes de entrar em operação.
7. Não há sub-agentes nomeados no Hermes; execuções internas efêmeras não possuem identidade própria e jamais aprovam acima da autoridade do Agent responsável.
8. Athos é o operador padrão do ForgeHub: conduz planejamento e libera execução somente dentro da delegação do usuário e das Policies vigentes.
9. Athos não assume automaticamente a implementação atribuída a outro Agent e não aprova o próprio trabalho.

## Críticas e melhorias aplicadas

### Problemas anteriores

- `layer` era usado simultaneamente como tecnologia, grupo e hierarquia. Isso tornava impossível saber quem respondia por quem.
- Antigos especialistas e nomes de sub-agentes apareciam misturados aos Agents principais, escondendo a estrutura real de responsáveis auditáveis.
- Função era texto livre sem visibilidade da cobertura por Skills.
- A key ForgeRouter era configurada por projeto, reduzindo identidade, cota e auditoria individual.
- Qualidade aparecia como grupo técnico sem um responsável principal explícito.

### Decisões adotadas

- `department`, `sector` e `reports_to_profile_slug` representam a estrutura empresarial separadamente de `layer`.
- Athos é a raiz; os sete demais Agentes principais da espinha dorsal Hermes lideram departamentos; todos os nomes legados de sub-agentes do Hermes foram aposentados em 2026-12-29 (conforme `14_agents/ECOSYSTEM_AGENTS.md` e `47_migrations/2026-12-29-external-agents-and-hermes-ux-retirement.md`).
- Qualidade e auditoria de integrações/skills foram consolidadas sob Aegis para manter independência em relação à produção de engenharia de Daedalus. É uma escolha pragmática; se o volume crescer, recomenda-se criar uma liderança própria para Quality Engineering.
- Skills aprovadas são exibidas por Agent e agentes sem cobertura são sinalizados.
- Credenciais ForgeRouter dos agentes Hermes são individuais, criptografadas e write-only (agentes externos nunca usam ForgeRouter).

## Pontos que ainda exigem governança

1. A estrutura organizacional canônica pertence ao Hermes Foundation (`14_agents/ECOSYSTEM_AGENTS.md`, `14_agents/AGENT_RUNTIME_MATRIX.md` e `36_governance/AGENT_CONFIGURATION_GUIDE.md`); o ForgeHub mantém a projeção operacional sincronizada por `profile_slug`.
2. Mudança de departamento, setor, criação de novo Agent principal ou alteração de reporte deve passar por aprovação de Marcelo, revisão de Athos e atualização prévia do documento canônico na Foundation.
3. Deve ser definida uma matriz mínima de Skills por função, incluindo versões e riscos esperados.
4. O sistema deve garantir que todo novo Agent principal possua nome, foto (avatar), cadastro no ForgeHub, ForgeVault e ForgeAuth, Skill aprovada e — quando Hermes — key individual no ForgeRouter.
5. Métricas devem medir fila, custo, retrabalho e taxa de aprovação por departamento/setor antes de criar novos Agents.

## Crescimento futuro: Growth & Market

Comercial e Redes Sociais são necessidades legítimas, mas não devem entrar automaticamente no pipeline técnico de todos os projetos (atualmente `Kairos` e `Lara` já operam como agentes Hermes dedicados a mercado/crescimento e atendimento/vendas fora da espinha dorsal técnica de 8 departamentos). A evolução de governança departamental permanece gradual:

### Estágio 0 — responsabilidade coordenada

Athos registra demandas comerciais e de comunicação como Planning Items próprios, ligados ao Product. A execução pode continuar humana ou em agentes dedicados, com templates e policies, sem acoplar automaticamente o pipeline técnico.

### Estágio 1 — setores sob demanda

Quando houver demanda recorrente integrada ao pipeline, estruturar o departamento **Growth & Market** com setores:

- Commercial Strategy & Sales: proposta de valor, qualificação, ofertas, CRM e feedback do mercado;
- Social Media & Content Distribution: calendário editorial, adaptação por canal, publicação e métricas;
- Brand & Product Marketing: posicionamento, campanhas, lançamentos e consistência de marca;
- Customer Success & Partnerships: onboarding, retenção, suporte estratégico e parcerias.

Essas entregas devem usar artifacts próprios — market brief, campaign plan, content package, sales proposal e performance report — sem editar diretamente PRD/SPEC aprovados. Feedback de mercado retorna ao Product por Demand/Change Request.

### Estágio 2 — consolidação na espinha dorsal departamental

Promover a estrutura de Growth & Market a departamento formal da espinha dorsal somente quando pelo menos dois sinais persistirem: fila recorrente, múltiplos canais/produtos, necessidade de aprovação de marca, volume comercial mensurável, conflitos de prioridade ou risco reputacional. Nesse momento, a baseline departamental passa naturalmente de 7 para 8 responsáveis departamentais sob Athos, sem alterar o papel de Athos.

### Controles necessários

- Social Media sempre exige aprovação humana antes de publicação externa.
- Comercial não promete prazo, feature ou preço sem consultar Product/Planning e Governance.
- Conteúdo não expõe segredo, dado pessoal ou informação de projeto não liberada.
- Métricas de crescimento não substituem critérios de qualidade do produto.
- Agents de Growth seguem o mesmo padrão de governança (nome, foto, ForgeHub, ForgeVault, ForgeAuth, skills específicas e — quando Hermes — key individual no ForgeRouter).
