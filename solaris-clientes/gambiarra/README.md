# Gambiarra do servidor sem hospedagem

O portal é um programa que precisa de uma máquina acordada. Com **todos** os aparelhos desligados, nada atende — isso não tem gambiarra. O que esta pasta faz é usar o seu próprio PC como servidor sem você precisar abrir nada manualmente.

## Como funciona

- `servidor_24h.py` inicia `server.py`, vigia o processo e reinicia se ele cair
- `instalar.ps1` registra duas tarefas no Windows:
  - subir o portal quando o Windows inicia
  - acordar o PC às 08:00 e subir o portal mesmo em suspensão
- `powercfg` habilita o despertar por timer na BIOS/Windows
- tudo é registrado em `data/server.log`

## Instalar

1. Na BIOS, habilite **RTC Wake** / **Wake on RTC** (o nome varia: "RTC Alarm", "Wake by RTC").
2. Execute **`instalar.bat`** como Administrador.
3. O portal passa a subir sozinho no login e às 08:00.

Para rodar agora, sem registrar tarefa: duplo clique em `servidor_24h.pyw` (ou `python gambiarra/servidor_24h.py`).

Para remover: `powershell -ExecutionPolicy Bypass -File desinstalar.ps1`.

## Acesso fora de casa

Sem site de hospedagem, o caminho é:

1. Crie um nome gratuito em um serviço de DNS dinâmico (No-IP, DuckDNS etc.)
2. No roteador, encaminhe a porta `8765` para o IP fixo do PC (` reserves DHCP` ou IP estático na placa de rede)
3. Configure o cliente do DNS dinâmico no PC para atualizar o nome quando o IP mudar
4. Acesso: `http://seu-nome.ddns.net:8765`

O PC precisa estar acordado na hora do acesso — é o que as tarefas agendadas garantem. O roteador precisa permitir port forwarding.

## Limites

- Se o roteador não permitir encaminhamento ou o provedor bloquear portas, não há como pular isso sem um host externo
- O endereço muda se o IP público mudar até o DNS dinâmico atualizar
- O estado fica em `data/`: se o disco falhar, os dados vão junto
