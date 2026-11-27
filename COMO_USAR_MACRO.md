# Ataque automático

1. Abra o AION 2 e entre no personagem, perto dos inimigos.
2. Deixe o combo configurado no macro do próprio jogo, acionado por **ç**.
3. Nesta pasta, abra **Iniciar.cmd** e clique em **Iniciar ataque**.
4. Se o Windows solicitar, autorize a conexão como administrador.

O painel confirma o alvo, mantém o macro e procura outro inimigo após a morte do atual. As habilidades e a ordem do combo são as configuradas no jogo. A busca usa a seleção de inimigos próximos do cliente.

Você pode deixar o jogo ao fundo e usar outros aplicativos. Para encerrar, clique em **Parar** e aguarde a confirmação no painel. Fechar o painel também solicita a parada.

O projeto original permanece separado. Esta entrada abre o painel da cópia recriada.

## Missões automáticas

1. Deixe o rastreador de missões visível no jogo.
2. No painel **Missões**, clique em **Conectar** e depois em **Atualizar lista**.
3. Marque as missões que deseja executar e clique em **Iniciar missões**.

O painel acompanha o deslocamento e combate inimigos ligados ao objetivo. A entrega da missão é manual. O campo **Janela do jogo** indica se o cliente está em primeiro ou segundo plano. Para testar o ataque em segundo plano, alterne para outro aplicativo e mantenha a janela do jogo aberta.

## Diagnóstico

Os detalhes de erros de conexão ficam em `data/last_error.log` e `data/combat_launcher.log`. Os resultados de testes locais e reais ficam em `native_analysis`.

O teste completo com duas eliminações ainda está em validação; consulte `STATUS.md` para o resultado mais recente.
