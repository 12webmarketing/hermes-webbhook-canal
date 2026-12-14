# Domínio público do webhook

O Hermes não fica exposto na internet. O caminho do webhook chega até ele por um proxy HTTPS: Traefik do Easypanel, Nginx, Caddy ou Cloudflare Tunnel. Este guia mostra como publicar **só o caminho do webhook**, sem expor a API do Hermes.

## 1. Descubra o endereço interno

| Situação do perfil | Porta interna | Caminho |
|---|---|---|
| Perfil secundário com multiplex (`gateway.multiplex_profiles: true`) | porta da API do perfil `default` (padrão `8642`) | `/p/<perfil>/whatsapp-webhook/<segredo>` |
| Perfil principal ou gateway próprio | porta do plugin (padrão `8690`) | `/whatsapp-webhook/<segredo>` |

Para conferir se o multiplex está ligado:

```sh
hermes config get gateway.multiplex_profiles
```

Com o canal conectado, o card **Canais → WhatsApp Webhook** mostra o caminho com o segredo mascarado.

## 2. Deixe a porta alcançável pelo proxy

O proxy roda em outro container ou processo. Por isso a porta interna precisa aceitar conexões vindas da rede interna, e não só do `127.0.0.1`.

- **Multiplex (porta 8642):** defina `API_SERVER_HOST=0.0.0.0` nas variáveis de ambiente do container do Hermes e recrie o container.
- **Gateway próprio (porta 8690):** defina `hermes config set platforms.whatsapp_webhook.extra.host 0.0.0.0`.

**Nunca publique essas portas no host.** Não use `ports:` no Docker nem regra de firewall abrindo 8642/8690. Só o proxy deve alcançá-las.

Teste de dentro do container. O resultado deve ser `200`:

```sh
curl -s -o /dev/null -w "%{http_code}\n" http://$(hostname -i | awk '{print $1}'):8642/health
```

## 3. Crie o domínio no proxy

### Easypanel (Traefik)

No serviço do Hermes, abra **Domínios → Adicionar domínio** e preencha:

| Campo | Valor |
|---|---|
| Host | um domínio exclusivo para o webhook, ex. `webhook-cliente.seudominio.com` |
| HTTPS | ligado |
| **Path** | `/p/<perfil>/whatsapp-webhook` (multiplex) ou `/whatsapp-webhook` (gateway próprio) |
| Porta | `8642` (multiplex) ou `8690` (gateway próprio) |

Preencha o **Path** antes de mudar o `API_SERVER_HOST`. Sem ele, o domínio expõe a API inteira do Hermes (`/v1/...`).

O domínio do dashboard (porta `9119`) não muda. Endereços como `https://host:8642` não funcionam: o Easypanel só publica as portas 80 e 443, e é o domínio que escolhe a porta interna.

### Nginx

```nginx
location /p/<perfil>/whatsapp-webhook/ {
    proxy_pass http://127.0.0.1:8642;
    access_log off;            # a URL contém o segredo
    client_max_body_size 256k;
}
```

### Cloudflare Tunnel

```yaml
ingress:
  - hostname: webhook-cliente.seudominio.com
    path: ^/p/<perfil>/whatsapp-webhook/
    service: http://localhost:8642
  - service: http_status:404
```

## 4. Mostre a URL pública no card

No card **Canais → WhatsApp Webhook**, preencha **Domínio público do webhook** só com a origem, por exemplo `https://webhook-cliente.seudominio.com`. Não inclua o caminho nem o segredo. Salve. Com o canal conectado, o card passa a mostrar:

```
https://webhook-cliente.seudominio.com/p/<perfil>/whatsapp-webhook/••••••••
```

Para cadastrar no encaminhador (PerfectHub), troque `••••••••` pelo segredo do perfil. Nunca envie o segredo por chat nem o salve em arquivos versionados.

## 5. Valide

Rode os testes com `curl`. Leia o segredo em uma variável e não o imprima:

```sh
U=https://webhook-cliente.seudominio.com/p/<perfil>/whatsapp-webhook
curl -s -o /dev/null -w "%{http_code}\n" "$U/xxxxxxxx"                     # 404, corpo vazio
curl -s -o /dev/null -w "%{http_code}\n" "$U/$SEGREDO"                     # 405
curl -s -o /dev/null -w "%{http_code}\n" -X POST -H 'Content-Type: application/json' -d '{}' "$U/$SEGREDO"   # 422
```

| Resposta | Significado |
|---|---|
| `Service is not reachable` (Easypanel) | a porta interna só escuta em `127.0.0.1`; revise o passo 2 |
| `404 page not found` | resposta do proxy: o Path ou o host estão errados |
| `Unknown or unconfigured profile` | o canal não está conectado nesse perfil |
| `404` com corpo vazio | resposta do plugin para segredo errado, está correto |
| `405` / `422` | resposta do plugin: a rota funciona de ponta a ponta |
