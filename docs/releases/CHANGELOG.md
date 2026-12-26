# Histórico de versões do ForgeHub

Este arquivo registra o **próprio ForgeHub**. Cada item deve explicar contexto e
impacto e apontar evidências. O registro não declara que uma versão foi implantada;
para isso, consulte a evidência operacional de deploy.

## [0.4.0] - 2026-12-25

### Implementações

- Integração SSO via ForgeAuth (OIDC Authorization Code + PKCE S256 + validação RS256 JWKS) com vínculo explícito company.users.forgeauth_identity_id, botão principal 'Entrar com ForgeAuth' e acesso local de emergência (break-glass) preservado.
- 2FA cumprido no ForgeAuth dispensa segundo TOTP no fluxo SSO; TOTP local e credenciais locais da lia-agente permanecem ativos e intactos. Regras de negócio atualizadas em docs/business_rules/01-identidade-acesso-governanca.md (IAM-001/IAM-011).

## [0.3.0] - 2026-12-25

### Implementações

- Novo módulo CVEs & Dependabot (/security-cves) com entrada dedicada na sidebar (Operações), badge de alertas abertos e RBAC (security_cves).
- Catálogo inicial de 10 aplicações monitoradas incluindo o Site Darckware (darckware/darckware) e excluindo Hermes, com descoberta de repositórios e cadastro manual.
- Integração exclusiva com ForgeVault (namespace GITHUB_/DEPENDABOT_/SECURITY_CVE_) para leitura/rotação do PAT do GitHub sem persistência no banco.
- Varredura automática semanal (168h) ajustável em Configurações do ForgeHub, histórico de execuções e notificações automáticas no sino para novos CVEs Críticos/Altos.

## [0.2.1] - 2026-12-25

### Segurança

- Remediação dos 12 alertas do GitHub Dependabot no frontend (overrides para css-what >=8.1.0, domutils >=4.1.0, es-toolkit >=1.53.1, katex >=0.18.2 e parse5 >=8.1.1; npm audit com 0 vulnerabilidades).

## [0.2.0] - 2026-12-25

### Implementações

- Padronização do Controle de Versões no ecossistema Darckware: script automatizado `scripts/bump_version.py` (`--check`, `patch`, `minor`, `major`), badge permanente `ForgeHub v0.2.0` no rodapé da barra lateral, paridade Backend vs Painel Web e exibição do histórico de releases na página `/version-control`.
- Endpoint `GET /api/v1/system/version` enriquecido de forma retrocompatível com `release_date` e `changelog` estruturado a partir de `docs/releases/CHANGELOG.md`, além de fallback automático para `VERSION`.
- Central 3D interativa de atividades, navegador controlado em pt-BR, abas organizadas em MCP Servers e Settings/Access, e melhorias de incubação em Messages.

## [0.1.0] - 2026-09-06

### Implementações

- Baseline inicial do ForgeHub com governança de agentes, missões, Kanban, auditoria, endpoint `/api/v1/system/version`, página `/version-control` e detecção automática de nova versão (`NewVersionBanner`).

## Não publicado

### Correções

- **Espera por cota dos agentes externos — aguardando integração/publicação.**
  Codex, Claude Code e agy passam a registrar `waiting_quota`, com executor e
  reset conhecido ou explicitamente não informado. A tarefa conserva resultado,
  identificador da tentativa e aprovações, sem virar falha, diagnóstico ou
  arquivamento automático. A fila aguarda o mesmo agente; retomadas protegidas
  exigem revisão dos efeitos e das autorizações. A interface apresenta o estado
  em Messages, Tarefas dos agentes e delegações do chat. Evidências em
  [homologação da espera por cota](../reports/2026-11-14-quota-wait-indicator.md).
- **Messages — preparada, aguardando integração/publicação.** A criação de diagnóstico
  arquivava automaticamente a tarefa original que falhou. O commit `3d88492`, branch
  `fix/messages-failure-preservation`, preserva falha, causa, run e evidências e mantém
  um único diagnóstico vinculado. Revisão independente sem achados; homologação do
  supervisor: 61 testes aprovados no banco isolado. Essa correção ainda não está
  integrada ao commit-base deste catálogo nem publicada em produção.
- **Acesso remoto e Auditor — preparados, aguardando integração/publicação.** O commit
  `5426991`, branch `feat/remote-session-exception-enforcement`, fecha revalidação de
  credenciais/grants, escopo da Task, ordem de locks e rastreio da autorização no
  backend colaborativo. Auditor passou a conferir integridade histórica dos vínculos
  e evidência real das rotinas. Dois HIGH encontrados em revisões independentes foram
  corrigidos e revistos; supervisor: 275 testes backend/SQL e 171 testes de operações
  aprovados, 19 testes da proteção de banco aprovados. API colaborativa permanece
  desligada; esse código não é requisito da exceção direta já publicada na Foundation.

### Modificações

- **Contexto:** agentes precisavam distinguir comportamento vigente, lacunas e planos
  antes de alterar o ForgeHub. **Mudança:** criado catálogo de regras de negócio com
  fontes e níveis de implementação. [Catálogo](../business_rules/README.md).
- **Contexto:** a documentação anterior não tinha um histórico central de releases do
  próprio ForgeHub. **Mudança:** registrada a política SemVer e o desenho da tela; a
  tela/API ainda não está implementada. [Proposta](../superpowers/specs/2026-11-14-forgehub-release-control-design.md).

### Implementações

- Nenhuma registrada.

## Releases publicadas

> Adicione versões somente quando houver tag/commit e evidência de publicação. Não
> preencha o passado por estimativa. Use o modelo abaixo para cada nova versão.

<!--
## [X.Y.Z] — AAAA-MM-DD

**Estado:** publicada  
**Commit/tag:** `...`  
**Contexto da release:** problema, objetivo ou decisão que explica este conjunto.
**Áreas afetadas:** módulos, regras ou jornadas impactadas.

### Correções
- [Contexto] comportamento corrigido; [Task/PR/commit](link).

### Modificações
- [Contexto] fluxo/regra existente alterado e efeito para usuário/agente; [ref](link).

### Implementações
- [Contexto] capacidade nova disponível e limites relevantes; [ref](link).

### Migração/compatibilidade
- Migrações, alterações incompatíveis, configuração ou `Nenhuma`.

### Publicação
- Aprovador, data e evidência/link operacional do deploy.
-->
