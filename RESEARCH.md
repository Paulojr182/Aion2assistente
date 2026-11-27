# Integração de observação — avaliação inicial

Referências consultadas em 2026-11-03:

- https://github.com/Carchutin19/Aion-2-Helper — documenta observação passiva de HP/MP, alvo e cooldowns, com recursos experimentais e dependência de Npcap. O README informa que o código principal não recebeu licença open-source; não foi copiado para a aplicação nova. A consulta não demonstrou uma API pronta que satisfaça `GameProvider`.
- https://github.com/benhighlanderr/Aion2-Hidden-Cube-Radar — radar passivo de cubos; não equivale a uma integração de automação de missões, combate e inventário.
- https://github.com/SkeeveAN/Aion-DPS-Meter — referência adicional de protocolo mencionada pelo Helper; requer avaliação própria antes de eventual adoção.
- https://github.com/axsddlr/aion2_api — API de informações públicas e personagens; não demonstra controle de seleção/combate dentro da sessão do cliente.

Nenhum desses projetos foi executado. Não foram instalados drivers, capturados pacotes nem enviados comandos ao jogo. O checkout de referência utilizado para leitura ficou fora da distribuição da aplicação nova.

O requisito que permanece em aberto é leitura atual e validada da sessão local e envio confirmado de ações. A existência de um projeto público ou de um radar não demonstra que todas as funções do bot antigo possam ser substituídas automaticamente.
