# Comparação e ampliação das rotinas

## Estado atual — continuidade de 08/11/2026

- **Coleta Terrestre Validada e Aprovada em Live Game (`approved_in_game: true`):**
  O ciclo completo autônomo foi comprovado em 08/11:
  1. Identificação geométrica e seleção do recurso (`Coriolus` / `Gather_Source_Food_L_lv1_02`).
  2. Aproximação terrestre via pulsos nativos de `AddMovementInput` (`movement_pulses: 8`).
  3. Chegada no raio de alcance e despacho da ação `Action` (`collect_commands: 1`).
  4. Acompanhamento do progresso e animação via HUD nativo até a conclusão (`hud_success`).
  5. Parada completa imediata confirmada (`stop_verified: true`, `stop_displacement: 0.0`).

A coleta do serviço usa confirmação pelo HUD sem consultar inventário/mochila,
cujas assinaturas estão desatualizadas no build atual. Publica `hud_success` sem
afirmar recebimento de item no inventário. A decolagem normal 1→5 está comprovada.
A navegação horizontal aérea permanece em análise; o ciclo terrestre agora está 100%
funcional e aprovado.

## Integração anterior com inventário — histórico

A política, o
adaptador, o painel e o movimento nativo já estão integrados. O observador de coleta
produz evidências de inventário/interação atribuídas ao recurso; o despacho exige
maestria, alcance, sessão e prompt correspondentes. A integração foi testada
localmente e ainda depende de validação no cliente real. Missões ainda não são
projetadas em alvos/comandos executáveis.

Foram acrescentados leitores de inventário (`inventory_records.py`,
`native_inventory.py`) com reconciliação bitmap/hash e sete assinaturas de
código. O domínio 1 foi classificado como mochila principal; capacidade e espaço
livre são conferidos por `native_bag.py` e `bag_inventory.py`. Os demais domínios
continuam sem nomes inferidos. Nenhuma captura é declarada atômica.

`native_interactions.py` lê a cadeia refletida e seu ciclo de vida somente
após conferir duas assinaturas recuperadas do perfil compilado autenticado.
O leitor reconfere o código antes de publicar; chave selecionada, resolvedor e
árvore do prompt também são conferidos antes do envio.

A confirmação da política exige progresso relacionado à ação; o adaptador
acompanha `GatherReceipt` e interrompe falhas/prazos sem reinício automático.
Cancelamento, sessão/personagem, revisão, idade e alvo são revalidados.
O HUD de coleta já participa do estado ocupado do observador.

A suíte passou com 487 testes, incluindo recebimento de item após o recurso desaparecer, continuação em outro recurso, mochila cheia, falha nativa e cancelamento durante reinício. O processo real com janela recusou leitura
com erro 5 do Windows; nenhuma ação foi executada nesta continuidade.
Consulte `STATUS.md` para a fila atual e os relatórios.

O despacho de coleta agora reconfere a chave completa do recurso, o prompt
visível/habilitado, a página ativa e o personagem antes do envio. Cancelamento
durante essa consulta e leituras demoradas impedem o comando. `GatherEvidence`
é produzido pelo observador integrado; falha nativa e outra encarnação da
interação interrompem a rotina sem repetição. A coleta não foi declarada validada no jogo.

## Histórico da reconstrução

Inspeção local em 07/11/2026. A pasta de referência foi somente lida:
`C:\Users\Paulinho7\Documents\KingAion2_26262663_20261029_184240`.
Ela contém `Aion2Bot.exe`, `native/runtime/Aion2Runtime.dll`, dependências e
arquivos de estado. Não foram encontrados arquivos `.py`, `.lua`, `.cpp` ou
`.h`. Não é possível portar as implementações apenas copiando configurações.

## Situação por função

| Função | Disponível na reconstrução | Falta para execução real |
|---|---|---|
| Ataque automático | Painel próprio, leitura e transporte nativo | Validação integrada de dano e duas eliminações, conforme STATUS.md |
| Coleta | Filtros nas configurações; nova política de aproximação e coleta | Identificação de recursos, disponibilidade, navegação, interação e confirmação de item recebido |
| Missões | Nova política de aceitar, executar objetivo de coleta/interação e entregar | Leitor do diário, objetivos e NPCs; comandos de diálogo, aceite e recompensa; integração de combate |
| Farm | Configurações e política de combate | Navegação por posições, retorno, limites e integração contínua |
| Penas | Configuração de ressonância | Identificação, rota e confirmação de aquisição |
| Habilidades e Daevanion | Configurações | Leitura de pontos/requisitos e comandos confirmados de distribuição |
| Suprimentos e saque | Configurações | Inventário, consumo, saque, compra e reposição confirmados |
| Rodízio | Configuração de nível | Leitura e troca confirmada de personagem/conta |
| Semi manual/evasão | Política e configurações parciais | Integração e validação dos comandos correspondentes |

`options.json` contém 25 opções em seis grupos. Não há opções de missões nesse
arquivo: a página de missões existente era apenas uma página de aviso.

## Código novo

`aion/activities.py` contém as decisões de coleta e missões sem acesso ao jogo.
Uma rotina emite uma ação por vez, aguarda confirmação de entrega e exige
observação posterior de progresso. Para se a sessão mudar, o personagem morrer
ou uma ação não tiver confirmação no prazo. Aguarda durante combate/interação
e com inventário cheio. Distâncias inválidas são rejeitadas.

O adaptador futuro precisa fornecer identidades estáveis, distância/alcance,
estado dos recursos, missões, inventário e revisão de progresso. Essa revisão
deve representar mudança relevante confirmada, nunca apenas uma nova consulta.
Ele também precisa validar novamente sessão e alvo antes de enviar cada ação,
gerenciar cancelamento e impedir concorrência com o controlador de combate.

Não há adaptador de coleta/missões conectado ao transporte nativo. Portanto,
os novos comandos não são enviados ao cliente e não há botão funcional dessas
rotinas. Objetivos de matar inimigos aguardam integração de combate.

## Validação

Nove testes de `tests/test_activities.py` cobrem navegação seguida de coleta,
aceite/objetivo/entrega, confirmação de progresso, ausência de repetição,
prazos, filtros, condições do personagem e troca de sessão. São testes locais
com observações sintéticas, não validação dentro do jogo.

O usuário confirmou que não possui os fontes e autorizou engenharia reversa.
A continuidade será pela reconstrução dos leitores e comandos, começando por
navegação e interação, dependências comuns de coleta e missões.

## Engenharia reversa iniciada

`analyze_activity_binary.py` faz análise estática dos dois binários sem
executá-los. O inventário salvo em
`native_analysis/activity_binary_inventory.json` contém hashes, seções PE,
435 registros candidatos de módulos e constantes textuais de seis módulos.
Os registros seguem nome qualificado e tamanho delimitado do bloco; os textos
são candidatos extraídos, não o código-fonte nem uma decodificação completa
dos tipos/valores Nuitka. Endereços são RVAs da versão original, não offsets
que possam ser aplicados automaticamente à versão atual do jogo.

Evidências localizadas:

| Componente | RVA do registro | Pistas recuperadas |
|---|---|---|
| core.contextual_interaction | 70051264 | Alcance, resolvedor contextual, identidade do prompt e guardas de interação |
| core.gather | 70223932 | Gatherer, FieldGather, reconciliação de interação/progresso/ganho de itens |
| core.gather_requirements | 70232831 | Maestria, capacidade da mochila, bloqueios e contexto das missões |
| core.gather_sources | 70236914 | Fontes de coleta para objetivos de missão |
| core.quest_state | 70509786 | QuestRecord, catálogo, leitura estável e projeção de objetivos |
| steam_host.retail_field_gather | 72526814 | Patrulha, âncoras, aproximação, escopo de sessão e resultado explícito |

Também há registros de `core.quest_native`, `core.quest_npc`,
`steam_host.retail_quest_records_probe`, `steam_host.retail_quest_rewards`,
`steam_host.retail_scene_interaction` e `steam_host.internal_movement`.
Isso localiza as próximas áreas de investigação; os corpos nativos dessas
rotinas ainda não foram reconstruídos.

`aion/gather_receipt.py` reconstrói de forma independente a confirmação de
extração indicada pelos textos de `core.gather`: interação atribuída ao mesmo
recurso, progresso observado e ganho de itens em inventário estável após o
fim da interação. Oito testes adicionais passaram. Esse verificador ainda
precisa ser conectado ao futuro adaptador nativo.

Validação desta alteração: 309 testes da suíte completa passaram (`verify_project.py`) e as 12 páginas de `app.py --check-ui` foram construídas.
Além do decodificador de blobs de constantes (`aion/constant_blob.py`), foram reconstruídos e testados:
- `aion/quest_records.py` e `aion/native_quests.py`: leitura verificada dos registros de missão no `QuestSystem` (`index_key`, `state_byte`, `stage_index`, `progress`, `definition_id`, `step_id`).
- `aion/native_u32_table.py` e `aion/native_gather_sources.py`: leitura verificada das tabelas `GatherSourceTableItem` e `EnvObjTableItem`, mapeamento de profissões (`EGatherSourceType`), verificação do requisito de maestria (`AionCharSession + 5336`) e identificação dos atores coletáveis (`AionEnvObj`) com coordenadas, distância e alcance de interação (`InteractRange`), confirmada em `native_analysis/gather_targets_live.json`.
- `aion/native_gather_progress.py`: leitura somente leitura do progresso de coleta no HUD (`HUD_Layer_C.GatherProgress`), animações de conclusão (`Anim_CompleteSuccess`, `Anim_CompleteFail` via `UserWidget.ActiveSequencePlayers`) e `GatherResultTracker`.
- `aion/activity_adapter.py`: adaptador (`ActivityAdapter`, `LiveActivityObserver`, `LiveActivityDispatcher`) que conecta `ActivityPolicy` às leituras verificadas, calcula direção planar (`planar_direction`), incrementa revisão somente em mudanças confirmadas (`ActivityRevisionTracker`) e revalida sessão/alvo/combate antes de cada comando.
- `aion/native_movement.py`, `native/movement_cycle.cpp`, `native/movement_fingerprints.h` e `native/movement_cycle_f4e83f2f603d.dll`: protocolo fechado e DLL compilada de pulso de movimento terrestre (`Pawn.AddMovementInput`) na thread do jogo, registrado em `native/probe_build.json` e conectado a `MacroTransport`, `MacroService`, `combat_server.py` e `app_macro.py` (`Coleta` e `Missões`).
