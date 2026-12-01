# Ativação de Minhas Ocorrências para a Maia

Checklist da entrega:

- [x] Registro privado e histórico de mensagens de origem, captura automática e ferramentas MCP.
- [x] Aba em Rotina & Atendimento, encaminhamento para agente e arquivamento reversível.
- [x] Publicar a versão aprovada do ForgeHub com a migração e a release do MCP.
- [x] Aplicar os patches do perfil e da skill da Maia pelo procedimento de configuração do Hermes.
- [x] Conferir o catálogo da Maia e confirmar que as duas ferramentas aparecem depois de executar `/reload-mcp` em sessões abertas.
- [ ] Confirmar um relato de contato e um de grupo monitorado na aba, sem enviar mensagens de teste a terceiros.

Os patches são relativos, respectivamente, a `/root/.hermes/profiles/maia/config.yaml`
e `/root/.hermes/profiles/maia/skills/integrations/maia-forgehub/SKILL.md` (skill `maia-forgehub`).
Não confunda com `skills/forgehub`, que é um link para a skill compartilhada
`/root/.hermes/shared-skills/forgehub` e não descreve as ferramentas pessoais da Maia.
Confira ambos sobre os arquivos vigentes antes de aplicar. Use o fluxo de backup, validação e aceite do
guard de configuração. O MCP da Maia carrega a release em `/root/.forgehub/mcp/current`.

O gateway do Hermes lê `tools.include` e conecta o MCP só ao iniciar ou em `/reload-mcp`. Em
30/11/2026 o gateway subiu às 13:10 (54 ferramentas), o perfil e a skill mudaram às 13:14, e a
Maia continuou sem as duas ferramentas enquanto a skill já as descrevia. Depois de aplicar os
patches, mande `/reload-mcp` no chat da Maia e confirme, ou reinicie `hermes-gateway.service`, e
confira no `logs/agent.log` do perfil a linha `MCP server 'forgehub' (stdio): registered 56 tool(s)`
com `personal_occurrence_from_group`. Conferido em 01/12/2026 07:00 e 07:30: 56 ferramentas, as duas incluídas.
`tests_unit/test_personal_occurrence_mcp.py` falha se um
dos patches nomear uma ferramenta que o MCP não registra.

A captura automática reaproveita a análise de contatos e começa para grupos a partir da primeira
varredura após ativar o monitoramento. Relatos do mesmo grupo ou contato podem ser vinculados
ao caso existente. Gerar demanda é uma ação do titular.
