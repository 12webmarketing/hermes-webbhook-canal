# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [0.2.0] - em desenvolvimento (branch `dev`)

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
