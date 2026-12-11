# WhatsApp Webhook para Hermes Agent

Plugin de **entrada**. Recebe texto de um encaminhador WhatsApp, agrupa as mensagens pelo número e abre um turno no agente do perfil Hermes que recebe o webhook. O agente decide se responde e, se apropriado, chama o MCP PerfectHub configurado no próprio perfil. O plugin não usa credenciais PerfectHub, não chama MCP e não envia mensagens.

**Estado:** implementação revisada estaticamente a partir do código Hermes local; não instalada, ativada ou testada. Não use em produção sem validar o encaminhador, a API do perfil, o isolamento entre perfis e o comportamento do agente.

## Configuração por perfil

Requer Hermes em ambiente POSIX com `aiohttp` já disponível e suporte a plugins de plataforma, `/p/<perfil>/v1/runs` e continuidade via `X-Hermes-Session-Key`. Não requer outro processo Hermes ou um serviço de ponte. Para preparar um perfil **após** disponibilizar o repositório, os comandos de instalação e consentimento são:

```sh
hermes -p <perfil> plugins install https://github.com/12webmarketing/hermes-webbhook-canal --no-enable
hermes -p <perfil> plugins enable hermes-webbhook-canal
```

Omita `-p <perfil>` para usar o perfil ativo. O consentimento para carregar o plugin não ativa o canal; configure primeiro:

1. No Dashboard web, selecione o perfil e procure **Canais → WhatsApp Webhook**. O plugin registra a ficha nativa com o campo de segredo mascarado. Use exatamente oito caracteres alfanuméricos ASCII, aleatórios e diferentes em cada perfil. Se a ficha não estiver disponível, guarde `WHATSAPP_WEBHOOK_PATH_SECRET` no `.env` do perfil por um meio seguro. Não envie o valor em chat nem o inclua em comandos, arquivos versionados ou logs.
2. Reaproveite a API HTTP oficial do gateway Hermes. Guarde uma `API_SERVER_KEY` forte no `.env` desse mesmo perfil. Essa chave é distinta do segredo do webhook. O plugin usa somente a chave do arquivo do perfil, não a do processo nem a de outro perfil. Em multiplex, os perfis secundários usam a porta da API compartilhada e se autenticam com a respectiva chave; a API compartilhada também precisa estar operante. Mantenha a API privada.
3. Se necessário, ajuste as opções não secretas com `hermes -p <perfil> config set <chave> <valor>`:

   | Chave | Padrão | Efeito |
   |---|---:|---|
   | `platforms.whatsapp_webhook.extra.debounce_seconds` | `10` | Janela móvel por número, entre 0 e 60 s. `0` passa cada texto separadamente sem espera de agrupamento. |
   | `platforms.whatsapp_webhook.extra.host` | `127.0.0.1` | Bind do receptor próprio; deixe em loopback se o proxy o alcançar. |
   | `platforms.whatsapp_webhook.extra.port` | `8690` | Porta do receptor próprio; escolha portas distintas para gateways independentes na mesma máquina. |
   | `platforms.whatsapp_webhook.extra.api_port` | `8642` | Porta da API Hermes, acessada exclusivamente via `127.0.0.1`. |

4. No perfil, disponibilize só as ferramentas necessárias ao contexto e configure o MCP PerfectHub se o agente deve poder responder. O turno usa as ferramentas da superfície `api_server` do perfil, não as de uma conversa WhatsApp nativa. O plugin passa ao agente um objeto JSON com `sender` normalizado como `+<número>` e `messages` com os textos na ordem de admissão. As instruções do turno não são uma barreira de segurança: restrinja permissões no agente/MCP e nunca trate o número fornecido por um webhook como prova de identidade.
5. Ative **WhatsApp Webhook** em **Canais** ou defina `platforms.whatsapp_webhook.enabled` como `true` no perfil. Aplique a mudança no gateway pelo mecanismo da sua instalação. Abra o encaminhamento no provedor somente depois de validar a rota e o fluxo do perfil.

A ficha nativa declara segredo e ativação no contrato de registro do Hermes. O debounce, as portas e o bind são ajustados via configuração do perfil. Não há painel próprio, gerador/visualizador da URL ou extensão Hermes Desktop; a exibição da ficha genérica depende da versão e não foi verificada.

## Endereços e proteção

- Gateway independente ou perfil que possui o receptor próprio: `https://<host>/whatsapp-webhook/<segredo>`.
- Perfil secundário sob o multiplex do Hermes: `https://<host>/p/<perfil>/whatsapp-webhook/<segredo>`. Nesse modo, o Hermes encaminha o caminho ao adaptador do perfil na escuta HTTP compartilhada; `host` e `port` do plugin não abrem uma segunda escuta para ele.

Use a entrada HTTPS existente. No proxy público, encaminhe **apenas** o caminho de webhook, não a API Hermes, e não registre a URL completa, corpos ou cabeçalhos. O receptor próprio desliga seu access log; na escuta compartilhada, suprima também o access log do Hermes/aiohttp para essas requisições. Aplique limite de requisições no proxy e, onde possível, restrição de origem no perímetro. O segredo de oito caracteres é uma credencial de posse, **sem HMAC ou verificação de quem enviou**: quem obtiver a URL pode forjar remetentes e iniciar turnos com os poderes do agente. Troque o segredo se ele vazar.

## Formatos e comportamento

- **PerfectHub:** envelope `event.type=whatsapp.message.received`, `event.version=1.0`, `data.resource` e `whatsapp.original_payload`. Para texto, a projeção `data.resource.attributes` é conferida com a mensagem Meta original. Não exige tenant, WABA, canal ou lista de números predefinidos.
- **WhatsApp Meta (JSON encaminhado):** `object=whatsapp_business_account`, `entry[].changes[]` com `field=messages` e `value.messages[]`. Lê `id`, `from` e `text.body` de itens `type=text`. Não implementa o handshake `GET hub.challenge` de cadastro direto na Meta nem valida assinatura Meta.
- Aceita mensagens de texto de qualquer número com formato internacional aceito pelo parser. Eventos de status, eco marcado e mídias não abrem turnos. Formatos não reconhecidos recebem `422`; JSON ou mensagens inválidas recebem `400`. Outros encaminhadores podem ser adicionados em `payloads.py` com um reconhecedor explícito e um parser próprio.
- `202` indica gravação na fila local, **não** execução do agente nem entrega WhatsApp. Duplicatas e notificações ignoradas recebem `200`; credencial de caminho incorreta recebe `404`; caminho correto sem `POST` recebe `405`. A fila está limitada a 1.000 entradas pendentes por perfil e volta `503` quando não há capacidade. Até 12 mensagens por turno; a janela não fica aberta mais de 60 s.
- A fila SQLite fica em `<home-do-perfil>/whatsapp_webhook/`. As entradas pendentes sobrevivem a reinício, e os IDs processados ficam deduplicados por sete dias. Texto e número são removidos do registro da fila quando ele termina; o histórico permanece no armazenamento Hermes conforme a política do perfil. Há uma conversa nomeada persistente por perfil/número, sem reset por inatividade imposto pelo plugin. Não compartilhe o mesmo diretório de configuração ou a mesma credencial de caminho entre perfis.
- Um lote por número é encaminhado de cada vez. A API recebe `POST /p/<perfil>/v1/runs` com `X-Hermes-Session-Key` estável; o plugin consulta o estado pelo ID do run por até 10 minutos e não solicita, aprova ou envia nada em nome do agente. Após uma tentativa ambígua, timeout depois de conectar, interrupção de um lote em curso ou falha da API, não há replay automático; o run anterior ainda pode estar ativo. O log indica o estado sem registrar o payload. Falhas de conexão antes de transmitir têm tentativas limitadas. Não há reprocessamento administrativo pelo plugin.
- O texto final da API não vira mensagem no WhatsApp. O plugin não chama o handler nativo de mensagens do gateway, então esse fluxo não usa `BasePlatformAdapter.send` para responder. Se outro recurso do Hermes chamar `send` neste canal, o adaptador não faz I/O de saída e retorna `SendResult(success=False, retryable=False)`, sem ID de mensagem. Só a ferramenta MCP chamada pelo agente pode efetuar o envio.

## Licença

Nenhuma licença de distribuição foi definida neste projeto.
