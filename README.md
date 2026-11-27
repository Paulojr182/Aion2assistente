# AION 2 Assistente

Painel para ataque automático, combo de habilidades, coleta, missões e sincronização com a versão do jogo.

## Como executar

1. Baixe em **Code > Download ZIP** e extraia a pasta inteira.
2. Instale **Python 3.12 de 64 bits** pelo instalador oficial do Python para Windows, incluindo Tcl/Tk (Tkinter) e o Python Launcher.
3. Para usar **Missões** e **Coleta**, instale o Pillow no mesmo Python com `py -3.12 -m pip install "Pillow>=11.2.1"`.
4. Abra o AION 2 e entre no personagem.
5. Execute `Iniciar.cmd`, clique em **Conectar** e aceite a permissão de administrador do Windows.
6. Configure a rotina desejada e clique em **Iniciar**. Na aba **Missões**, use **Atualizar lista** e marque as missões no rastreador.

O Python e o Pillow são instalados separadamente. As demais dependências de execução estão nesta pasta.
As configuracoes de cada pessoa sao criadas automaticamente em `data/`.

## Coleta

Não é preciso instalar nenhum driver. O assistente usa as funções normais do Windows.

- Para **Importar zona** (rotas com todos os pontos de um recurso, por exemplo Verteron · Odyle), é preciso o
  catálogo público de pontos `markers.json`. O assistente procura primeiro em `data/questlog/markers.json` e
  depois na pasta de cache do Gatherion (`%LOCALAPPDATA%\Programs\Gatherion\questlog\markers.json`). Se você não
  tem o Gatherion, coloque uma cópia do `markers.json` em `data/questlog/`.
- Execute como **administrador** e deixe o jogo **visível** durante a coleta: para ir até um recurso ele abre o
  mapa (M), clica com o botão direito no destino e fecha; o próprio jogo leva o personagem e a subida final é feita
  voando.
- O passo a passo de cada coleta fica em `data/gather_log.txt` (útil para relatar problemas).

## Depois de uma atualizacao do jogo

Com o jogo aberto, clique em **Sincronizar versao do jogo**, aceite a permissao do Windows e conecte novamente.
Se aparecer que a versao mudou demais, envie `data/sync_result.json` ao mantenedor para atualizacao.

## Conteudo

Esta distribuicao inclui apenas os arquivos de execucao, bibliotecas nativas e assinaturas necessarias para sincronizacao. Nao inclui configuracoes pessoais, testes de desenvolvimento, compilador ou historico de diagnosticos.
Os arquivos `probe_axis_pulse.py` e `probe_pathfind.py` sao dependencias importadas pela execucao; mantenha-os na pasta.

O combo de skills ainda precisa de validacao no jogo. A sincronizacao depende de assinaturas reconheciveis e pode exigir manutencao apos atualizacoes.
