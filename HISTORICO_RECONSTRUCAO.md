# Reconstrução independente — estado em 2026-11-04

O projeto ainda não substitui todas as funções do original nem implementa combate automático contínuo. O original foi preservado. Os botões de execução permanecem desabilitados. Os testes nativos controlados estão descritos abaixo.

## Verificado no cliente real

- Cliente Steam build 26429009, imagem virtual de 427.864.064 bytes.
- Três âncoras de metadados reencontradas por instruções com operandos relativos; prefixo de cinco nomes e registro de objetos validados. O perfil antigo completo de gameplay continua rejeitado.
- Cadeia AionGameInstance → AionCharSession → AionObjectManager → jogador local confirmada, com identidade, classes, ancestralidade e referências fracas verificadas.
- Duas coleções do gerenciador lidas: na observação registrada, nove e 27 objetos resolvidos. Há sobreposição e aparecem jogadores, NPCs, ambiente e pet. Essas contagens não representam inimigos elegíveis.
- Coordenadas do jogador e de objetos confirmadas por propriedades refletidas e comparação com o transform em cache. O Level e o World também são verificados. As distâncias são reportadas em unidades do motor; nenhum centro de farm precisa ser marcado.
- O leitor usa somente consulta e leitura de memória. Separadamente, um componente próprio foi carregado por hook da thread para validar transporte e identidades; essa validação não chamou funções de gameplay. Não foi executado ataque automático.

## Código implementado

Interface com 12 páginas, incluindo Ataque automático, 25 opções recuperadas e preferências separadas com gravação atômica. A interface ainda não incorpora o leitor como provedor de combate.

Política/coordenador de combate testados com provedor sintético: candidatos hostis vivos, confirmação da seleção, exclusão de identidade incompatível, cooldown/alcance, perda de foco e mudança de sessão. O caminho físico exige primeiro plano; o caminho em segundo plano exige capacidade explícita do provedor. A descrição inicial do macro como alternância ainda não foi confirmada: os bindings nativos encontrados têm eventos Started (2) e Completed (16). Não se deve inferir estado ligado/desligado somente pelo envio da tecla.

Leitura de metadados, registro, jogador, coleções e coordenadas implementada e observada no cliente real. O parser do mapa de recursos de 84 bytes e a interpretação inteira de HP/MP foram reconstruídos e testados. Isso ainda não confirma a localização desse mapa em um ator da versão atual.

A primeira busca pela assinatura completa de recursos retornou zero candidatos e foi rejeitada. A análise separada identificou uma referência absoluta à tabela de seleção que também precisava acompanhar a relocação. Após validar seus sete destinos, as instruções de conversão, as quatro chamadas convergentes e o corpo do lookup, o offset privado atual foi confirmado em 10040 (container interno +176). Nenhum offset foi escolhido por diferença de tamanho de classe.

A consulta real retornou jogador com HP 19670/19670 e MP 4155/4155; três NPCs retornaram HP 26600/26600, 120000/120000 e 80000000/80000000. São observações daquele momento. Mana ausente em NPCs é reportada como indisponível. Esses valores não provam hostilidade ou elegibilidade para ataque.

## Pendências

| Área | Estado |
|---|---|
| Jogador, objetos alcançáveis e coordenadas | Leitura real confirmada |
| HP/MP | Layout atual e valores reais de jogador/NPCs confirmados |
| Alvo selecionado e visibilidade do painel | Leitura real confirmada; código nativo validado |
| Definição de NPC, tipo e indicação de atacável | Metadados, enums e registros reais confirmados |
| Hostilidade dinâmica e estado atual de atacável | Ainda não confirmados |
| Skills e estado inicial do macro | Não validados |
| Seleção, comandos e confirmação no jogo | Probes de Macro e próximo alvo implementados; integração contínua pendente |
| Ataque automático e semi manual | Política testada; sem execução real |
| Missões, navegação/farm, coleta e penas | Não implementados |
| Builds, aprendizagem, Daevanion e evasão | Não implementados |
| Inventário, poções, compra e reposição | Não implementados |
| Rodízio de contas/personagens | Não implementado |

## Como conferir

`Iniciar.cmd` abre a interface, usando a instalação local de Python 3.12. Preferências novas ficam em data/profile.json, sem alterar as originais.

`IniciarLeitor.cmd`, iniciado como administrador pelo usuário, mantém um leitor por até 30 minutos, 64 solicitações e 64 MiB de leitura. O canal é local, restrito ao usuário e SYSTEM, com tarefas fixas; não recebe endereços, caminhos, shell ou código. Não modifica UAC.

Consultas: status, metadata, metadata_wide, player, scene, positions, resource_layout, resources, npc_schema, npcs, target e stop. Observações isoladas não promovem automaticamente um perfil completo de combate.

A suíte completa passou com 222 testes. Os testes de IPC precisam de acesso ao namespace local de pipes fora do sandbox; não precisam de administrador nem acessam o jogo. Os testes sintéticos não equivalem a combate testado no jogo.

## Alvo e NPCs — validação adicional

A cadeia AionGameInstance.UISystem → LoadedDialogMap → AionDialog.RootWidget → HUD → HpUpdater foi lida no cliente. A metaclasse WidgetBlueprintGeneratedClass é aceita somente com a ancestralidade exata ancorada na BlueprintGeneratedClass do jogador atual. O mapa de diálogos, propriedades, getters e registros são reverificados.

O corpo nativo de visibilidade e o getter de Slate coincidiram. A vtable do atualizador aponta para tick, wrapper e getter de recursos cujos corpos foram comparados; seus 11 acessos privados coincidem com o offset de recursos validado. O primeiro teste rejeitou painéis ocultos e chaves antigas. Uma consulta posterior confirmou painel de boss visível, uma única identidade alcançável e seleção atual válida, sem enviar comandos.

O usuário informou um monstro selecionado e forneceu uma imagem. Os relatórios refletem a seleção no momento de cada consulta, não garantem que a imagem ou o alvo permaneçam iguais.

A declaração NpcDataTableItem atual foi localizada no índice 18128 e seus 16 campos e seis enums foram validados. O índice observado serve apenas como pista: nome, classe, extensões e campos continuam obrigatórios em cada uso. Foi corrigida uma falha no primeiro buscador que podia confundir orçamento de nomes esgotado com ausência de resultado. As buscas anteriores à correção são inconclusivas.

O código nativo do cache de NPC confirmou os membros de informação e cache por operandos repetidos. IDs, referência compartilhada, getters nativos de ID/nome e campos dos registros reais foram conferidos. O boss de chave 39237 apareceu como M_PD_DeusCenter_Atiel_01_001_Grade3, nível 60, HeroMonster, RelationshipEntity::Monster e definição atacável. Entidades auxiliares próximas retornaram definição não atacável e foram excluídas desse critério. Uma definição base não equivale a uma avaliação completa da relação dinâmica entre jogador e ator.

Ainda não foi implementado o provedor contínuo de comandos, leitura confirmada do estado do macro ou das habilidades; os botões de execução continuam desabilitados. Os testes de callbacks abaixo não comprovam dano ou execução de combo.

## Transporte e bindings do macro

A configuração nativa do cliente contém C_Cedille → Macro. Semicolon corresponde a ChangeControlMode e não pode substituir ç. Foram observados dois delegates de Macro, ação 184, eventos 2 e 16, mesmo destino GamePlayerInput, com corpos nativos e referências ao registro conferidos.

O transporte próprio passou no processo oculto de teste, incluindo rejeição de identidade incorreta e limpeza dos recursos. No cliente real, a validação dos objetos, bindings e código na thread do jogo retornou sucesso, sem chamar os callbacks de gameplay. Isso não equivale a ataque em segundo plano funcionando.

Existe um probe separado para um ciclo controlado de início/término, com verificação de sessão, objetos, código e prazo. O primeiro teste condicionado a segundo plano foi cancelado antes do envio porque o jogo permaneceu em primeiro plano. A execução de produção, a confirmação do estado do macro e o watchdog continuam pendentes. O construtor de pacotes rejeita inteiros fora do limite antes da conversão ctypes, evitando truncamento de endereços, seriais, offsets e tamanho de captura.

### Ciclo controlado realizado

O ciclo posterior, sem exigir segundo plano, retornou resultado 0 e três chamadas nativas: Completed, Started, Completed. O jogo permaneceu em primeiro plano e a janela de foco não mudou; nenhum evento de teclado/mouse foi enviado. Os offsets 1344, 1376 e 1380 do GamePlayerInput mudaram durante Started e retornaram exatamente aos valores anteriores após Completed. Esses bytes são candidatos de estado de entrada, não uma confirmação de macro contínuo ou combo. A limpeza do hook e dos recursos do host foi confirmada. Ainda não foi demonstrado combate nem execução em segundo plano.

`analyze_macro_dispatch.py` permite analisar somente leitura o dispatcher observado e seus callees imediatos. O código nesta região não está disponível nos bytes em disco do executável protegido; a análise atual usa leitura do cliente carregado com identidade de processo verificada, sem alterar sua memória.

Os bytes alterados no ciclo pertencem à ocupação e à lista livre de um mapa esparso, não a um booleano direto de macro ativo. O novo leitor de mapas u8/u8 valida limites, ocupação, encadeamentos, hashes, chaves duplicadas e releitura consistente. Uma observação real identificou pelo código do handler os mapas em +1328 e +1408 do GamePlayerInput, validou suas entradas e reencontrou os mesmos objetos/bindings após a leitura. No primeiro mapa apareceram as entradas 80→93 e 184→199; o segundo estava vazio. Esses são dados brutos daquele instante, sem interpretação como estado de gameplay.

Os relatórios do probe agora recebem identificador e horários, publicam o estado em andamento antes de esperar e são substituídos atomicamente ao terminar. Falhas anteriores à tentativa de transporte são marcadas como não enviadas; resultados incertos após entrar no transporte continuam incertos. O processo retorna código de erro quando o teste falha.

### Próximo alvo

Foi observado um binding Combat_NextTarget com ação 67, evento 1, usando os mesmos corpos revisados do dispatcher/delegate. O protocolo aceita separadamente validação ou disparo único dessa ação, com nome do asset, ID, evento, objetos, sessão, código e presença única no array verificados na thread do cliente. Os modos Macro e próximo alvo não aceitam os bindings um do outro.

A validação nativa retornou 0, sem chamadas. O teste de disparo único retornou 0 e uma chamada, sem teclado/mouse ou mudança de foco. A leitura do HUD antes/depois confirmou a mesma identidade de boss (423683/2257790); portanto a troca de alvo não foi demonstrada nesse teste. A janela do jogo estava em primeiro plano. Não foi promovida a capacidade de seleção contínua ou em segundo plano.

### Investigação do estado do macro

O leitor de mapas também suporta os valores de 32 bytes dos registros de callbacks, com entradas de 48 bytes e encadeamento/hash nos offsets próprios. O getter chamado pelo dispatcher indicou o mapa em +496 de AionInputSystem; a forma das instruções, os limites da classe e a integridade do mapa foram conferidos. O registro da ação 184 existia, mas sua lista de callbacks estava vazia na observação. Isso não confirma nem refuta macro ativo: o dispatcher também percorre outros caminhos nativos.

O inventário completo dos campos da sessão foi salvo em session_fields_current.json. Ainda não foi identificado um indicador confirmado de execução do macro. Não foi criado um teste que mantivesse Started entre frames, pois a semântica de alternância relatada pelo usuário ainda precisa ser conciliada com os eventos nativos Started/Completed antes de tratar Completed como garantia de desligamento.
