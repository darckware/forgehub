# Design system do ForgeHub

A identidade visual usa o conceito 04 do kit `docs/ForgeHub_Kit_Marketing_v2.2.zip`. Os SVGs horizontais com a assinatura “AI SOFTWARE ORCHESTRATION” para fundos claro e escuro ficam em `frontend/public/brand/`; o símbolo e os ícones PWA também correspondem aos arquivos do kit. As fontes Inter, Space Grotesk e JetBrains Mono são servidas pelo próprio frontend, com as respectivas licenças OFL.

## Fundos de login

O kit v2.2 inclui fundos SVG e PNG separados para os temas claro e escuro. Os SVGs não incluem formulário nem imagem raster incorporada; quando usados, devem preencher a área com `background-size: cover` e `background-position: center`. Em telas pequenas, o kit recomenda usar uma cor sólida. A tela atual ainda usa o fundo animado `ForgeBackdrop` de `frontend/src/pages/auth/LoginPage.tsx`.

O pacote também fornece tokens de cor, tipografia, espaçamento e componentes. As telas existentes continuam usando os tokens Tailwind/CSS já definidos em `frontend/src/index.css`; consulte o kit como referência visual, sem substituir esses tokens globalmente durante uma correção localizada.

## Padrão de busca na barra lateral das aplicações

Use um botão com ícone de lupa no cabeçalho, imediatamente antes do botão de recolher a barra lateral. O botão abre a busca já existente da aplicação. Reserve o campo de texto para a interface de busca aberta.

No celular, mantenha a lupa no cabeçalho do menu. Em uma barra já recolhida, mantenha um botão de lupa acessível na coluna de ícones. Use um nome acessível como **Buscar** e preserve o atalho de teclado já adotado pela aplicação.

Este padrão fica como referência para as aplicações. A implementação atual cobre a barra lateral compartilhada pelo ForgeHub.
