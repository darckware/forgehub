# Assinatura da Maia no WhatsApp

O rodapé deve aparecer uma vez por mensagem escrita pela Maia.

```text
Maia | Personal Assistant
by Marcelo Darck
```

Aplicar em conjunto com a versão do ForgeHub e do MCP que contém `backend/app/mcp/maia_signature.py`.
Copiar esse módulo para `/root/.hermes/profiles/maia/plugins/maia_whatsapp_recados/maia_signature.py`
antes de aplicar `recados.patch`. Os demais patches são relativos à raiz do perfil da Maia. Fazer
backup dos arquivos antes de aplicar. O relatório diário agendado já termina com as duas linhas exatas.

Atualizar **Rotina & Atendimento → Regras de atendimento → Maia / WhatsApp**, que espelha
`ATENDIMENTO_WHATSAPP.md`. A assinatura vale para respostas particulares, respostas em grupo e
comunicados. A orientação de manter o texto ditado se aplica ao corpo, seguido da assinatura. A
assinatura não muda o conteúdo aprovado para rascunhos existentes. Se for preciso trocar a assinatura
de um rascunho anterior, preparar outro para revisão.

No Hermes, carregar os patches dos plugins mediante o procedimento do gateway. A transformação
só roda em respostas de WhatsApp, e é aplicada pelo Hermes antes de persistir e entregar o texto final.
A skill não altera a identificação da primeira interação no corpo da mensagem. Telegram, áudio sem
texto e mensagens operacionais da plataforma não são assinados por esta transformação.

O MCP rejeita os padrões em terceira pessoa que provocaram os rascunhos recusados, antes de
criar um rascunho ou abrir a confirmação. Para aplicar ao perfil, confira quais alterações de
skills já estão em vigor antes de usar os arquivos de patch. No catálogo da Maia, carregue
`maia-forgehub` para as ferramentas pessoais e `forgehub` para o manual geral compartilhado.
