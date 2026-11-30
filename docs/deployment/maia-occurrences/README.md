# Ativação de Minhas Ocorrências para a Maia

Checklist da entrega:

- [x] Registro privado e histórico de mensagens de origem, captura automática e ferramentas MCP.
- [x] Aba em Rotina & Atendimento, encaminhamento para agente e arquivamento reversível.
- [ ] Publicar a versão aprovada do ForgeHub com a migração e a release do MCP.
- [ ] Aplicar os patches do perfil e da skill da Maia pelo procedimento de configuração do Hermes.
- [ ] Conferir o catálogo da Maia e confirmar que as duas ferramentas aparecem depois de executar `/reload-mcp` em sessões abertas.
- [ ] Confirmar um relato de contato e um de grupo monitorado na aba, sem enviar mensagens de teste a terceiros.

Os patches são relativos, respectivamente, a `/root/.hermes/profiles/maia/config.yaml`
e `/root/.hermes/profiles/maia/skills/integrations/forgehub/SKILL.md`.
Confira ambos sobre os arquivos vigentes antes de aplicar. Use o fluxo de backup, validação e aceite do
guard de configuração. O MCP da Maia carrega a release em `/root/.forgehub/mcp/current`.

A captura automática reaproveita a análise de contatos e começa para grupos a partir da primeira
varredura após ativar o monitoramento. Relatos do mesmo grupo ou contato podem ser vinculados
ao caso existente. Gerar demanda é uma ação do titular.
