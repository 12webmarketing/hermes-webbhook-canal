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

1. No Dashboard web, selecione o perfil e procure **Canais → WhatsApp Webhook**. A ficha tem três campos, todos gravados no `.env` do perfil:

   | Campo | Variável | Obrigatório | Efeito |
   |---|---|:---:|---|
   | Segredo da URL do webhook | `WHATSAPP_WEBHOOK_PATH_SECRET` | sim | Oito caracteres alfanuméricos ASCII, aleatórios e diferentes em cada perfil. Não envie o valor em chat nem o inclua em comandos, arquivos versionados ou logs. |
   | Domínio público do webhook | `WHATSAPP_WEBHOOK_PUBLIC_URL` | não | Origem HTTPS pública, sem caminho (ex. `https://webhook.exemplo.com`). Serve só para o card mostrar a URL completa. |
   | Tempo de agrupamento (segundos) | `WHATSAPP_WEBHOOK_DEBOUNCE_SECONDS` | não | Janela móvel por número, de 0 a 60 s (padrão 10). `0` passa cada texto separadamente. |

   Valores inválidos são recusados ao salvar. Uma mudança só vale depois que o canal reconecta: o dashboard reaplica o canal ao salvar, ou reinicie o gateway.
2. Reaproveite a API HTTP oficial do gateway Hermes. Guarde uma `API_SERVER_KEY` forte no `.env` desse mesmo perfil. Essa chave é distinta do segredo do webhook. O plugin usa somente a chave do arquivo do perfil, não a do processo nem a de outro perfil. Em multiplex, os perfis secundários usam a porta da API compartilhada e se autenticam com a respectiva chave; a API compartilhada também precisa estar operante. Mantenha a API privada.
3. Se necessário, ajuste as opções de rede com `hermes -p <perfil> config set <chave> <valor>`:

   | Chave | Padrão | Efeito |
   |---|---:|---|
   | `platforms.whatsapp_webhook.extra.debounce_seconds` | `10` | Alternativa ao campo do card; o valor do card tem prioridade. |
   | `platforms.whatsapp_webhook.extra.host` | `127.0.0.1` | Bind do receptor próprio; deixe em loopback se o proxy o alcançar. |
   | `platforms.whatsapp_webhook.extra.port` | `8690` | Porta do receptor próprio; escolha portas distintas para gateways independentes na mesma máquina. |
   | `platforms.whatsapp_webhook.extra.api_port` | `8642` | Porta da API Hermes, acessada exclusivamente via `127.0.0.1`. |

4. No perfil, disponibilize só as ferramentas necessárias ao contexto e configure o MCP PerfectHub se o agente deve poder responder. O turno usa as ferramentas da superfície `api_server` do perfil, não as de uma conversa WhatsApp nativa. O plugin passa ao agente um objeto JSON com `sender` normalizado como `+<número>` e `messages` com os textos na ordem de admissão. As instruções do turno não são uma barreira de segurança: restrinja permissões no agente/MCP e nunca trate o número fornecido por um webhook como prova de identidade.
5. Ative **WhatsApp Webhook** em **Canais** ou defina `platforms.whatsapp_webhook.enabled` como `true` no perfil. Aplique a mudança no gateway pelo mecanismo da sua instalação. Abra o encaminhamento no provedor somente depois de validar a rota e o fluxo do perfil.

Com o canal conectado, o card mostra o endereço do webhook com o segredo mascarado (`••••••••`), já com o prefixo `/p/<perfil>` quando o perfil é servido pelo multiplex. Sem o domínio público preenchido, aparece só o caminho. Portas e bind continuam na configuração do perfil.

### Aba WhatsApp Webhook no dashboard

O plugin adiciona a aba **WhatsApp Webhook** no menu do dashboard, logo depois de **Canais**. Ela vale para o perfil selecionado no dashboard e mostra:

- estado do canal no perfil e a última mensagem de erro;
- a URL do webhook com o segredo mascarado;
- o botão **Copiar URL do webhook**, que copia a URL **completa, com o segredo real**, pronta para colar no PerfectHub. O segredo nunca aparece na tela: a aba pede a URL ao backend do plugin (`POST`, sem cache) só no clique e a grava direto na área de transferência;
- o tempo de agrupamento em vigor e de onde ele vem (card, `config.yaml` ou padrão);
- o modo de operação (multiplex na porta 8642 ou gateway próprio na 8690).

A aba só aparece com o plugin habilitado no perfil (`hermes -p <perfil> plugins enable hermes-webbhook-canal`). Quem acessa o dashboard consegue copiar o segredo, então mantenha o dashboard protegido por login.

## Endereços e proteção

- Gateway independente ou perfil que possui o receptor próprio: `https://<host>/whatsapp-webhook/<segredo>`.
- Perfil secundário sob o multiplex do Hermes: `https://<host>/p/<perfil>/whatsapp-webhook/<segredo>`. Nesse modo, o Hermes encaminha o caminho ao adaptador do perfil na escuta HTTP compartilhada; `host` e `port` do plugin não abrem uma segunda escuta para ele.

O passo a passo para publicar o domínio no Easypanel, Nginx ou Cloudflare Tunnel, e para validar a rota, está em [docs/dominio-webhook.md](docs/dominio-webhook.md).

Use a entrada HTTPS existente. No proxy público, encaminhe **apenas** o caminho de webhook, não a API Hermes, e não registre a URL completa, corpos ou cabeçalhos. O receptor próprio desliga seu access log; na escuta compartilhada, suprima também o access log do Hermes/aiohttp para essas requisições. Aplique limite de requisições no proxy e, onde possível, restrição de origem no perímetro. O segredo de oito caracteres é uma credencial de posse, **sem HMAC ou verificação de quem enviou**: quem obtiver a URL pode forjar remetentes e iniciar turnos com os poderes do agente. Troque o segredo se ele vazar.

## Formatos e comportamento

- **PerfectHub:** envelope `event.type=whatsapp.message.received`, `event.version=1.0`, `data.resource` e `whatsapp.original_payload`. Para texto, a projeção `data.resource.attributes` é conferida com a mensagem Meta original. Não exige tenant, WABA, canal ou lista de números predefinidos.
- **WhatsApp Meta (JSON encaminhado):** `object=whatsapp_business_account`, `entry[].changes[]` com `field=messages` e `value.messages[]`. Lê `id`, `from` e `text.body` de itens `type=text`. Não implementa o handshake `GET hub.challenge` de cadastro direto na Meta nem valida assinatura Meta.
- Aceita mensagens de qualquer número com formato internacional aceito pelo parser e **classifica cada uma pelo tipo** (`type` da mensagem Meta original):

  | Tipo | O que chega ao agente |
  |---|---|
  | `text` | o texto |
  | `audio` (inclui notas de voz) | `[Áudio recebido] <texto transcrito>`; se a transcrição falhar, `[Áudio recebido] (não foi possível transcrever)` e o agente pede que a pessoa escreva |
  | `image`, `video`, `document`, `sticker`, `location`, `contacts`, `interactive`, `button`, `order` e tipos desconhecidos | `[Imagem recebida — só aceitamos texto e áudio]` (e equivalentes); a legenda de imagem, vídeo ou documento segue como `Legenda: …` |
  | `reaction`, `system`, `unsupported`, `errors`, `request_welcome`, `ephemeral` | nada: só registrado |

  Os avisos e as transcrições entram no mesmo lote e na ordem de chegada do texto. Só o áudio é baixado; outras mídias nunca. Eventos de status e eco marcado continuam fora. Formatos não reconhecidos recebem `422`; JSON ou mensagens inválidas recebem `400`. Outros encaminhadores podem ser adicionados em `payloads.py` com um reconhecedor explícito e um parser próprio.
- **Transcrição de áudio.** O POST do webhook responde na hora; a transcrição acontece quando o lote sai da fila, depois do tempo de agrupamento:
  1. O plugin procura a mensagem na API PerfectHub (`GET /api/v2/messages?filter[type]=audio`) pelo ID da mensagem do WhatsApp e lê o nome do arquivo em `GET /api/v2/messages/{id}` (campo `url`). Tenta por até ~15 s, caso o PerfectHub ainda não tenha guardado o arquivo.
  2. Baixa `https://app.perfecthub.com.br/storage/whatsapp-attachments/<arquivo>` (até 16 MB) para `<home-do-perfil>/whatsapp_webhook/tmp/`, privado. Se o armazenamento recusar sem chave, tenta uma vez com a chave.
  3. Transcreve com o STT nativo do Hermes, **local primeiro**: tenta o Whisper local já instalado (`transcribe_audio_local_fallback`, que nunca instala nada nem chama a nuvem); se ele não existir ou falhar, usa o provedor da seção `stt` do perfil (`transcribe_audio`, ex. `stt.provider: groq`). O plugin não escolhe provedor nem guarda chave de STT. O log informa só a rota usada (`local` ou `configured`).
  4. Apaga o arquivo, inclusive em erro.

  A chave da API PerfectHub vem do campo **Chave da API PerfectHub (áudios)** (`WHATSAPP_WEBHOOK_PERFECTHUB_API_KEY`) ou, se ele estiver vazio, da chave que o MCP PerfectHub do próprio perfil já usa (`Authorization: Bearer` ou `X-API-Key` em `mcp_servers`, com `${VAR}` lido só do `.env` do perfil). Sem chave ou sem STT, todo áudio chega como não transcrito. O log registra só o motivo da falha (ex. `stt_failed`, `not_found_in_perfecthub`), nunca ID, nome de arquivo ou texto. Defina o idioma do STT do perfil (`hermes -p <perfil> config set stt.language pt`) para áudios em português.

  **OpenRouter como reserva** (endpoint `/api/v1/audio/transcriptions`, compatível com OpenAI): use o provedor `openai` do Hermes apontado para a OpenRouter, com a chave que o perfil já tem:

  ```sh
  hermes -p <perfil> config set stt.provider openai
  hermes -p <perfil> config set stt.openai.base_url https://openrouter.ai/api/v1
  hermes -p <perfil> config set stt.openai.api_key '${OPENROUTER_API_KEY}'
  hermes -p <perfil> config set stt.openai.model openai/whisper-1
  hermes -p <perfil> config set stt.language pt
  ```

  Isso vale para toda transcrição do perfil, não só deste canal.
- **Registro por tipo.** Cada mensagem nova (após deduplicação) soma no contador do seu tipo, visível na aba **WhatsApp Webhook**. O plugin guarda também a estrutura sanitizada do último áudio e do último POST recusado: só caminhos de campos, tipos e tamanhos, mais os valores de chaves de formato (`type`, `mime_type`, `voice`, `duration`…). Números, IDs, links, texto e mídia nunca são gravados. O log do gateway registra o tipo de cada mensagem que não é texto, sem número nem conteúdo.
- `202` indica gravação na fila local, **não** execução do agente nem entrega WhatsApp. Duplicatas e notificações ignoradas recebem `200`; credencial de caminho incorreta recebe `404`; caminho correto sem `POST` recebe `405`. A fila está limitada a 1.000 entradas pendentes por perfil e volta `503` quando não há capacidade. Até 12 mensagens por turno; a janela não fica aberta mais de 60 s.
- A fila SQLite fica em `<home-do-perfil>/whatsapp_webhook/`. As entradas pendentes sobrevivem a reinício, e os IDs processados ficam deduplicados por sete dias. Texto e número são removidos do registro da fila quando ele termina; o histórico permanece no armazenamento Hermes conforme a política do perfil. Há uma conversa nomeada persistente por perfil/número, sem reset por inatividade imposto pelo plugin. Não compartilhe o mesmo diretório de configuração ou a mesma credencial de caminho entre perfis.
- Um lote por número é encaminhado de cada vez. A API recebe `POST /p/<perfil>/v1/runs` com `X-Hermes-Session-Key` estável; o plugin consulta o estado pelo ID do run por até 10 minutos e não solicita, aprova ou envia nada em nome do agente. Após uma tentativa ambígua, timeout depois de conectar, interrupção de um lote em curso ou falha da API, não há replay automático; o run anterior ainda pode estar ativo. O log indica o estado sem registrar o payload. Falhas de conexão antes de transmitir têm tentativas limitadas. Não há reprocessamento administrativo pelo plugin.
- **Título da sessão = número do participante.** Depois do primeiro turno de cada sessão, o plugin dá à sessão do Hermes o título `+<número>` (ex. `+5511999999999`) via `PATCH /p/<perfil>/api/sessions/<id>`, então a conversa aparece com o número na lista de **Sessões**. O título é gravado como de usuário: o gerador automático de títulos não o substitui. Se outra sessão já usa o número (a conversa foi reiniciada), a nova recebe `+<número> · AAAA-MM-DD`. Um título que já contém o número, inclusive um renomeado à mão, é mantido. O número é dado pessoal: quem acessa o dashboard o vê, e o log registra só que a nomeação falhou, sem o número.
- O texto final da API não vira mensagem no WhatsApp. O plugin não chama o handler nativo de mensagens do gateway, então esse fluxo não usa `BasePlatformAdapter.send` para responder. Se outro recurso do Hermes chamar `send` neste canal, o adaptador não faz I/O de saída e retorna `SendResult(success=False, retryable=False)`, sem ID de mensagem. Só a ferramenta MCP chamada pelo agente pode efetuar o envio.

## Licença

Nenhuma licença de distribuição foi definida neste projeto.
