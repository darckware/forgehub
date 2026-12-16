# Central de Operações 3D do ForgeHub

Plano de implementação • 15 de dezembro de 2026

## Resultado esperado

Marcelo abre a central, reconhece os agentes pelos retratos, identifica quem responde por cada setor e acompanha uma tarefa viajando como carta entre agentes e aplicações. Ao selecionar a carta, consegue ler a mensagem ou consultar a execução e sua evidência. As três abas são **Mapa ao vivo**, **Mensagens** e **Rotinas e auditorias**. O período e o agente selecionados acompanham a navegação.

## Base disponível e decisões de dados

| Elemento | Ponto de partida no repositório | Trabalho necessário |
|---|---|---|
| Agentes e setores | O [modelo de agente](../../backend/app/db/models/agent.py) contém retrato, departamento, setor e referência hierárquica. | Confirmar a fonte de titularidade do setor e a de atribuição da tarefa. Hierarquia, remetente e executor são papéis distintos. Expor ao mapa apenas os campos de apresentação necessários. |
| Cartas entre agentes | [ActivityMessageEdgeOut](../../backend/app/api/schemas/agent_activity.py) contém identificador da mensagem, participantes, envio, resposta, tarefa opcional e caminho canônico. | Adaptar registros direcionados para a cena. Tratar participantes ausentes e registros anteriores à integração. |
| Aplicações | A topologia já relaciona projetos e recursos. Mensagens identificam agentes nas pontas. | Inventariar os IDs e ícones usados na Central de Sistemas e confrontá-los com os eventos. Documentar para cada integração quais eventos comprovam saída, destino, recebimento e resultado. Uma relação estática de infraestrutura não dispara carta. |
| Tempo e execução | As [rotas de atividade](../../backend/app/api/routes/agent_activity.py) oferecem snapshot, stream e timeline. A timeline inclui ocorrências, estado, referência de execução e mensagem quando disponíveis. | Verificar cobertura e retenção por fonte. Conciliar identificadores antes de unir mensagem, rotina e lote. Indicar lacunas de histórico. |
| Navegação | [Atividade](../../frontend/src/pages/agent-activity/index.tsx), [Mensagens](../../frontend/src/pages/demands/index.tsx) e [Operação](../../frontend/src/pages/operations/index.tsx) já oferecem visões especializadas. | Extrair os painéis reutilizáveis, manter os caminhos canônicos e aplicar no detalhe as mesmas permissões da origem. |

## Como ler a cena

- **Setor:** área delimitada no piso isométrico, com nome legível de frente. A placa mostra o retrato e o nome do responsável cadastrado. Exibir “Responsável a definir” quando faltar titular e “Sem setor” para agentes sem lotação.
- **Agente:** retrato original em um totem com nome e posição estável. Selecionar uma tarefa destaca o retrato do responsável atual com o rótulo “Responsável pela tarefa”. Transferir o destaque ao receber uma atribuição explícita.
- **Aplicação:** estação com o ícone e o nome do produto. Usar inicial e nome curto quando o cadastro não tiver imagem. Usar o mesmo ícone na estação, na carta e no histórico.
- **Carta:** origem à esquerda e destino à direita no detalhe. Entre agentes, mostrar os dois retratos. Entre agente e aplicação, usar retrato e ícone na ordem do trajeto. Entre aplicações, usar os dois ícones. Manter a seta visível em pausa. A animação representa o envio observado. Somente um evento de recebimento acende a estação de destino como entregue.
- **Processo em andamento:** um anel identifica uma rotina em execução. Ao terminar, o inspetor apresenta separadamente o estado da execução e os achados. Exemplo de leitura: “Concluída · 25 de 26 aprovadas · ECO-060”.
- **Movimento e seleção:** câmera ortográfica inclinada, rótulos voltados para a câmera e trajetos elevados sobre o piso. Cartas próximas no mesmo sentido podem formar uma pilha com contador. Selecionar a pilha abre os eventos individuais. Uma lista persistente permite recuperar qualquer carta depois que ela sair de cena.

## Número da tarefa na cena 3D

Toda carta vinculada a uma tarefa leva um rótulo permanente **Tarefa #1234** (número ilustrativo). O rótulo acompanha o movimento voltado para a câmera e permanece visível em pausa, sem exigir clique ou passagem do mouse. Durante a execução, o mesmo número aparece junto ao retrato do agente ou ao ícone da aplicação responsável. A lista histórica e o inspetor mantêm esse identificador até a conclusão.

Na etapa 1, resolver o vínculo da tarefa pelo ID e trazer o número público de [ProjectTask.number](../../backend/app/db/models/task.py) na resposta de atividade e na de reprodução, respeitando o acesso à tarefa. O número da mensagem, o lote de auditoria e a tentativa de execução têm rótulos próprios. Eventos sem vínculo usam “Sem tarefa vinculada” no detalhe. Ao agrupar cartas, empilhar somente as da mesma tarefa e do mesmo trajeto, preservando o número ao lado do contador. Para tarefas simultâneas distintas, escalonar os rótulos para manter cada número legível.

Aceite nas etapas 2 a 6: em 390 px e 1440 px, acompanhar duas tarefas distintas entre os mesmos participantes e ler o número correto no envio, em trânsito, em pausa, em execução e no histórico. Conferir os números com os registros de origem e repetir em modo de movimento reduzido.

## Sequência de implementação

| Etapa | Entrega | Critério para avançar |
|---|---|---|
| 1. Contrato das fontes | Matriz com tipo de evento, ID estável, horário, origem, destino, tarefa, atribuição, evidência, ícone e campos opcionais. Verificar a titularidade do setor e a procedência das diretrizes. | Conseguir reconstruir uma troca entre agentes e identificar uma integração com aplicação que tenha direção comprovada. Para cada lacuna, registrar a instrumentação mínima ou a representação parcial. |
| 2. Protótipo navegável | Cena isolada com dois setores, dois agentes e uma aplicação, usando dados de demonstração identificados. Prototipar piso e estações em CSS 3D, retratos em HTML, trajetórias projetadas e movimento com Framer Motion, já disponível no frontend. | Em 390 px e 1440 px, distinguir por inspeção visual quem enviou, quem recebeu e quem responde pela tarefa. Avaliar oclusão, legibilidade e fluidez antes de decidir se a cena exige WebGL. |
| 3. Mapa com dados reais | Adaptar a constelação e o inspetor. Carregar estado inicial, aplicar atualizações e reconciliar após reconexão. Animar uma vez por evento de envio, distinguindo resposta e mudança de estado. | Atualizar, reconectar ou receber o mesmo evento duas vezes preserva uma única carta no histórico. Evento sem destino conhecido aparece na lista com os dados disponíveis. |
| 4. Abas e evidências | Compartilhar filtros por URL. Abrir conversa, diretriz, próxima manutenção, execução ou lote a partir da seleção. Exibir responsável, agenda, instrução aplicável, resultado e vínculo com a evidência. | Abrir a mensagem da retrospectiva e o lote de uma auditoria com falha parcial. Voltar ao mesmo agente, período e instante de reprodução. Exibir a ausência de vínculo quando o registro for incompleto. |
| 5. Reprodução e preferências | Separar relógio ao vivo e histórico, com pausa, avanço e velocidade. Oferecer filtro por setor, aplicações visíveis, agentes fixados, janela temporal e movimento reduzido. Salvar preferências por usuário. | Eventos ao vivo recebidos durante a reprodução não alteram o trecho em análise. Voltar ao vivo atualiza a cena. Preferências sobrevivem à reabertura. |
| 6. Validação e disponibilização | Disponibilizar a nova visão como opção na página de atividade, preservando o acesso às visões atuais. | Executar os cenários abaixo, registrar capturas e resolver falhas de direção, identidade, evidência ou acessibilidade antes de propor ativação padrão. |

Etapas 1 e 2 podem começar juntas com dados de demonstração. A etapa 3 depende de ambas. A primeira entrega utilizável reúne as etapas 1 a 4 com o mapa ao vivo. A reprodução histórica e as preferências ampliam essa entrega na etapa 5.

## Validação prevista

1. **Papéis distintos.** Montar um caso em que titular do setor, remetente e responsável pela tarefa sejam três pessoas diferentes. Conferir os três retratos e testar transferência de responsabilidade.
2. **Direção e entrega.** Cobrir agente → aplicação, aplicação → agente, aplicação → aplicação e agente → agente. Testar envio sem confirmação, resposta, ícone ausente e várias cartas simultâneas nos dois sentidos.
3. **Manutenção e auditoria.** Usar fixtures equivalentes à retrospectiva vinculada à mensagem #42588 e à execução com achado ECO-060. Conferir diretriz, horário, estado, resultado e link. Testar também registro antigo sem evidência.
4. **Resiliência.** Testar silêncio no período, fonte indisponível, eventos fora de ordem e reconexão. Deduplicar por identidade do evento e preservar a sequência registrada no histórico.
5. **Interface.** Em 1440 px, verificar o mapa com inspetor aberto. Em 390 px, verificar foco em um setor, abertura do detalhe e acesso à lista. Testar teclado, movimento reduzido, retrato ausente e nomes longos. Medir a animação com a quantidade de agentes e o volume de eventos identificados na etapa 1.
6. **Regressão.** Executar os testes de atividade, Mensagens e Operação afetados, Vitest e build do frontend. Quando houver alteração de API, executar pytest no ambiente isolado. Verificar os links diretos já existentes.

## Referências de interação

A passagem do mapa agregado para um registro individual segue o padrão do [Grafana Service Graph](https://grafana.com/docs/grafana/latest/datasources/tempo/service-graph/). A alternância entre relações agregadas e a sequência de uma execução se inspira no [Langfuse Agent Graphs](https://langfuse.com/docs/observability/features/agent-graphs).
