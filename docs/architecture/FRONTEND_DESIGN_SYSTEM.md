# Design system do ForgeHub

A identidade visual usa o conceito 04 do kit `docs/ForgeHub_Kit_Marketing_v2.0.zip`, com o símbolo corrigido na revisão 2.0. As versões do logotipo com a assinatura “AI SOFTWARE ORCHESTRATION” para fundo claro e escuro ficam em `frontend/public/brand/`. O símbolo também é usado no favicon, e os ícones de aplicativo fornecidos pelo kit são usados na PWA. As fontes Inter, Space Grotesk e JetBrains Mono são servidas pelo próprio frontend, com as respectivas licenças OFL.

## Padrão de busca na barra lateral das aplicações

Use um botão com ícone de lupa no cabeçalho, imediatamente antes do botão de recolher a barra lateral. O botão abre a busca já existente da aplicação. Reserve o campo de texto para a interface de busca aberta.

No celular, mantenha a lupa no cabeçalho do menu. Em uma barra já recolhida, mantenha um botão de lupa acessível na coluna de ícones. Use um nome acessível como **Buscar** e preserve o atalho de teclado já adotado pela aplicação.

Este padrão fica como referência para as aplicações. A implementação atual cobre a barra lateral compartilhada pelo ForgeHub.
