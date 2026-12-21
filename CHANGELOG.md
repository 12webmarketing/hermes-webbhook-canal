# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [0.4.0] - em desenvolvimento (branch `dev`)

### Adicionado
- **Transcrição de áudio**: o agente recebe `[Áudio recebido] <texto>`, na ordem original do lote. O plugin localiza o arquivo na API PerfectHub pelo ID da mensagem, baixa de `/storage/whatsapp-attachments/` para uma pasta temporária privada, transcreve com o STT nativo do Hermes (primeiro o Whisper local instalado; se falhar, o provedor da configuração `stt` do perfil) e apaga o arquivo. Em qualquer falha: `[Áudio recebido] (não foi possível transcrever)`.
- Campo **Chave da API PerfectHub (áudios)** no card; se vazio, usa a chave do MCP PerfectHub do perfil.
- Aba: linha **Transcrição de áudio** com a origem da chave, provedor e idioma do STT.

### Alterado
- A fila ganhou a coluna `media` (ID da mensagem de áudio até o lote terminar), criada automaticamente.

## [0.3.0] - branch `dev`, não publicada na `main`

### Adicionado
- Classificação de cada mensagem recebida por tipo. Texto segue como antes; **áudio** chega ao agente como `[Áudio recebido]` para ele pedir que a pessoa escreva (sem transcrição nesta versão); imagem, vídeo, documento, figurinha, localização, contato, respostas interativas, pedido e tipos desconhecidos chegam como `[<Tipo> recebido — só aceitamos texto e áudio]`, com a legenda quando houver. Reações e eventos de sistema só são registrados.
- Contador por tipo e estrutura sanitizada do último áudio e do último POST recusado, na aba **WhatsApp Webhook** e no log (sem número, ID, link ou conteúdo).
- Instruções do turno explicam os avisos ao agente.

### Alterado
- `TextMessage` virou `InboundMessage` (com `kind` e `deliver`); o nome antigo continua como alias.
- A fila ganhou as tabelas `received` e `shapes`, criadas automaticamente na primeira execução.

## [0.2.0] - branch `dev`, não publicada na `main`

### Adicionado
- Endereço do webhook no card **Canais → WhatsApp Webhook**, com o segredo mascarado (`••••••••`) e o prefixo `/p/<perfil>` quando o perfil é servido pelo multiplex.
- Campo **Domínio público do webhook** (`WHATSAPP_WEBHOOK_PUBLIC_URL`) no card, para mostrar a URL completa. Aceita só a origem HTTPS e recusa caminho, segredo, parâmetros e credenciais.
- Campo **Tempo de agrupamento (segundos)** (`WHATSAPP_WEBHOOK_DEBOUNCE_SECONDS`) no card, de 0 a 60. Tem prioridade sobre `platforms.whatsapp_webhook.extra.debounce_seconds`.
- Aba **WhatsApp Webhook** no dashboard (`dashboard/`): estado do canal, URL mascarada, botão **Copiar URL do webhook** (copia a URL completa com o segredo, sem exibi-lo), tempo de agrupamento em vigor e sua origem, e modo de operação.
- Sessões do Hermes recebem o número do participante como título (`+5511999999999`), visível na lista de Sessões. Uma conversa reiniciada para o mesmo número recebe a data como sufixo.
- Guia `docs/dominio-webhook.md` para publicar o domínio do webhook (Easypanel, Nginx, Cloudflare Tunnel) e validar a rota.
- Testes unitários em `tests/`, que rodam sem o Hermes: `python3 -m unittest discover -s tests`.

### Alterado
- Constantes de configuração passaram para `settings.py`.

## [0.1.0] - 2026-12-11

### Adicionado
- Versão inicial: receptor de webhook para PerfectHub e JSON Meta, fila SQLite com debounce e deduplicação, e encaminhamento para `/p/<perfil>/v1/runs`.
