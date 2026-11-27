# Notas da reconstrução nativa

## Registro e referências

Referências fracas exigem índice e serial correspondente não nulo. Ponteiros fortes/classes podem ter serial zero, mas precisam de identidade no registro, flags válidas, classe/metaclasse e reverificação. A correção foi testada e depois confirmada na cadeia real do jogador.

Referências primárias: https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/CoreUObject/FUObjectArray/GetSerialNumber e https://dev.epicgames.com/documentation/en-us/unreal-engine/API/Runtime/CoreUObject/FUObjectArray/AllocateSerialNumber . Nenhuma serialização é alocada pelo leitor.

## Cliente observado

Build Steam 26429009; imagem virtual 427.864.064 bytes. As três âncoras de metadados mudaram de endereço. Os cinco nomes iniciais foram confirmados. O deslocamento do guard da tabela de nomes mudou; o perfil antigo completo continua não promovido.

A cadeia de jogador confirmou classes AionGameInstance, AionCharSession, AionObjectManager e BPCh_PcBase_C/AionCharacter. Endereços, índices e seriais observados são dinâmicos e não foram transformados em constantes de configuração.

## Coleções e coordenadas

As coleções manager+400 e manager+720 usam chaves semânticas, referências fracas e hash Jenkins. A tradução do hash foi comparada com 256 vetores aritméticos da implementação nativa, sem executá-la. Há verificação de ciclos, duplicatas, buckets e mudanças durante a leitura.

As posições usam Actor.RootComponent refletido em 448, SceneComponent.RelativeLocation em 328 e comparação independente com a translação em cache em 656. O descritor de StructProperty foi confirmado em 112; Vector tem três DoubleProperty nos offsets 0/8/16. Ator, Level, World, propriedade, acessores sem implementação e identidade do componente são verificados. Componentes anexados são reportados como não suportados, sem produzir uma coordenada mundial falsa. Leituras reais de jogador e NPCs passaram. Distâncias ainda são expressas em engine_units.

## Recursos

O formato recuperado do mapa tem cabeçalho de 84 bytes, entradas de 24 bytes, bitset de ocupação e buckets com chaves byte. O parser rejeita sobreposição, contagens inválidas, duplicatas, ciclos, entradas livres/alheias à cadeia, orçamento excedido e mudança de dados durante a captura. HP usa chaves 1/9 como signed64 não negativo; mana usa 2/10 como low_signed32 não negativo. Valores exatos não passam por float.

O offset privado antigo 9928 não foi aceito para a versão atual. O tamanho atual de AionCharacter é 14528, diferente do original; uma diferença de tamanho não prova o deslocamento de um membro. A primeira busca não encontrou a âncora completa. A comparação identificou uma referência absoluta à tabela de seleção no operando +54: a LEA anterior precisa apontar para a base da imagem, a referência absoluta precisa apontar para source+498 e os sete destinos da tabela precisam acompanhar a relocação exata. Só esse operando e as referências relativas revisadas variam; os demais bytes continuam exatos.

As duas leituras de HP e duas de MP convergiram para o mesmo lookup, cujo corpo completo também coincidiu. O acesso nativo à estrutura privada confirmou offset 10040 e container interno +176. A leitura real validou HP/MP do jogador e HP de três NPCs. A identidade do ator, o ponteiro privado e o container são reverificados. As validações posteriores de alvo e entrada estão descritas abaixo; hostilidade dinâmica não é inferida apenas desses valores.

## Alvo e classificação

O HUD é encontrado por GameInstance.UISystem, LoadedDialogMap e RootWidget. Os painéis normal/boss só confirmam seleção quando o predicado nativo de visibilidade, o atualizador de HP e a chave semântica coincidem com uma única identidade alcançável da cena. Painéis ocultos com chaves antigas são rejeitados.

A classificação aceita NPCs cuja definição validada indique Monster, RelationshipEntity::Monster, TargetAble::Able e CanBeAttacked. Jogadores, NPCs amigáveis e outros objetos não são promovidos a inimigos. Esse é um critério de definição base; o próprio cliente continua responsável pelas permissões atuais de ataque.

## Macro e transporte próprio

O asset Macro tem ação 184 e bindings Started=2 / Completed=16. C_Cedille é sua configuração de tecla observada. Combat_NextTarget tem ação 67 e evento 1. O delegate resolve GamePlayerInput por referência fraca; binding, array, owner, objeto local e corpos nativos são reverificados antes da chamada.

A rota Macro foi seguida pelo mapa de definições e pela tabela de rotas até controle 199, par de handlers em GamePlayerInput. O início escreve PlayerActionSystem+1496 e a parada limpa o mesmo campo. As assinaturas completas dos handlers e seus operandos relativos constam em macro_state_templates.json. O ciclo real confirmou false/true/false em segundo plano; nenhum estado foi inferido de uma tecla enviada.

O componente independente usa WH_GETMESSAGE somente na thread da janela do jogo e mensagens registradas próprias. Os pacotes têm nonce, prazo, PID, nascimento, base/tamanho da imagem e referências verificadas. Não usa o runtime licenciado do programa original e não altera suas verificações.

Protocolo Macro v2: 832 bytes. Modos fechados: 0 validar/ler, 1 ciclo curto, 2 validar próximo alvo, 3 selecionar próximo alvo, 4 iniciar período mantido, 5 renovar, 6 parar período e 7 parar Macro atual. O canal da interface não aceita esses pacotes nem endereços: recebe somente status/start/stop/shutdown e o backend constrói os frames a partir da leitura atual.

O período começa com duração de 500 ms; confirmações válidas o estendem sem repetir Started. Timer a cada 100 ms encerra o macro quando a validade termina. Uma confirmação posterior ao prazo é rejeitada. A liberação exige o mesmo PlayerActionSystem e a mesma identidade de entrada; não chama o handler em outro personagem após mudança de sessão.

O módulo próprio é fixado em memória até a saída do jogo quando um período é iniciado, para que o callback do timer continue válido mesmo se o host cair. O hook, as vistas e os handles do host são liberados ao concluir; o módulo remoto não é declarado descarregado. Não há instalação de serviço, driver ou alteração de UAC.

O painel usa um worker elevado separado, pipe local com ACL de usuário/SYSTEM e rejeição de clientes remotos. O diagnóstico anterior permanece somente leitura em outro namespace. O worker para a rotina se perder o contato do painel por três segundos e encerra após doze segundos sem cliente.

## Validação atual

O teste real de ciclo e o período programado de 500 ms passaram em segundo plano. A renovação e o fluxo integrado têm testes locais, incluindo um executável próprio do watchdog e a simulação de duas mortes consecutivas. O teste integrado real ainda depende do jogo aberto; consultar STATUS.md e native_analysis/verification_local.json.
