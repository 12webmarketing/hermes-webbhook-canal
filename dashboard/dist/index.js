/**
 * WhatsApp Webhook — aba do dashboard Hermes.
 *
 * IIFE sem etapa de build: usa React e componentes de window.__HERMES_PLUGIN_SDK__.
 * Mostra a URL do webhook com o segredo mascarado e copia a URL completa sem exibi-la.
 */
(function () {
  "use strict";

  const SDK = window.__HERMES_PLUGIN_SDK__;
  if (!SDK) return;

  const { React } = SDK;
  const h = React.createElement;
  const { Card, CardHeader, CardTitle, CardContent, Badge, Button } = SDK.components;
  const { useState, useEffect, useCallback } = SDK.hooks;
  const API = "/api/plugins/hermes-webbhook-canal";

  const STATES = {
    connected: ["Conectado", "success"],
    retrying: ["Reconectando", "warning"],
    fatal: ["Erro", "destructive"],
    startup_failed: ["Erro", "destructive"],
    disconnected: ["Desconectado", "outline"],
  };

  function errorText(err) {
    const raw = String((err && err.message) || err || "");
    const match = raw.match(/"detail"\s*:\s*"([^"]+)"/);
    return match ? match[1] : raw.replace(/^\d+:\s*/, "") || "Falha inesperada.";
  }

  async function writeClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    area.value = "";
    if (!ok) throw new Error("O navegador bloqueou a cópia.");
  }

  function Row(props) {
    return h("div", { style: { display: "flex", flexDirection: "column", gap: "0.35rem" } },
      h("span", { className: "text-xs uppercase tracking-wide text-muted-foreground" }, props.label),
      props.children);
  }

  function Note(props) {
    return h("p", {
      className: props.tone === "error" ? "text-xs text-destructive" : "text-xs text-muted-foreground",
    }, props.children);
  }

  function when(epochSeconds) {
    if (!epochSeconds) return "";
    return SDK.utils.timeAgo ? SDK.utils.timeAgo(epochSeconds * 1000) : new Date(epochSeconds * 1000).toLocaleString();
  }

  const CELL = { padding: "0.35rem 0.75rem 0.35rem 0", textAlign: "left", verticalAlign: "top" };

  function TypesTable(props) {
    const types = props.types;
    if (!types.length) {
      return h(Note, null, "Nenhuma mensagem registrada ainda nesta versão do plugin.");
    }
    return h("table", { className: "text-sm", style: { borderCollapse: "collapse", width: "100%" } },
      h("thead", null, h("tr", { className: "text-xs text-muted-foreground" },
        h("th", { style: CELL }, "Tipo"), h("th", { style: CELL }, "Recebidas"),
        h("th", { style: CELL }, "Última"), h("th", { style: CELL }, "O que o canal faz"))),
      h("tbody", null, types.map(function (row) {
        return h("tr", { key: row.kind, style: { borderTop: "1px solid var(--border, #333)" } },
          h("td", { style: CELL }, row.label),
          h("td", { style: CELL }, String(row.total)),
          h("td", { style: CELL }, when(row.last_at)),
          h("td", { style: CELL, className: "text-muted-foreground" }, row.handling));
      })));
  }

  function ShapeBox(props) {
    const fields = props.shape.fields || {};
    return h("details", null,
      h("summary", { className: "text-sm", style: { cursor: "pointer" } },
        props.title + " — " + when(props.shape.at) + " (" + Object.keys(fields).length + " campos)"),
      h("pre", {
        className: "font-mono text-xs",
        style: { whiteSpace: "pre-wrap", wordBreak: "break-all", marginTop: "0.5rem", padding: "0.5rem 0.75rem",
                 border: "1px solid var(--border, #333)", borderRadius: "0.375rem", maxHeight: "24rem", overflow: "auto" },
      }, Object.keys(fields).map(function (path) {
        const value = fields[path];
        return path + " = " + (typeof value === "string" ? value : JSON.stringify(value));
      }).join("\n")));
  }

  function WebhookPage() {
    const [data, setData] = useState(null);
    const [loadError, setLoadError] = useState("");
    const [copy, setCopy] = useState({ state: "idle", text: "" });

    const load = useCallback(function () {
      setLoadError("");
      return SDK.fetchJSON(API + "/status")
        .then(setData)
        .catch(function (err) { setLoadError(errorText(err)); });
    }, []);

    useEffect(function () {
      load();
      const timer = setInterval(load, 15000);
      return function () { clearInterval(timer); };
    }, [load]);

    async function copyUrl() {
      setCopy({ state: "busy", text: "" });
      try {
        const answer = await SDK.fetchJSON(API + "/webhook-url", { method: "POST" });
        await writeClipboard(answer.url);
        setCopy({
          state: "ok",
          text: answer.complete
            ? "URL completa copiada, com o segredo. Cole direto no PerfectHub."
            : "Caminho copiado, com o segredo. Preencha o domínio público para copiar a URL completa.",
        });
      } catch (err) {
        setCopy({ state: "error", text: errorText(err) });
      }
      setTimeout(function () { setCopy({ state: "idle", text: "" }); }, 6000);
    }

    if (loadError && !data) {
      return h(Card, null, h(CardContent, { className: "p-4" },
        h(Note, { tone: "error" }, "Não foi possível ler o canal: " + loadError)));
    }
    if (!data) {
      return h("p", { className: "text-sm text-muted-foreground p-4" }, "Carregando…");
    }

    const state = STATES[data.state] || ["Sem status", "outline"];
    const debounce = data.debounce || {};
    const debounceText = debounce.valid
      ? (debounce.seconds === 0
        ? "0 s: cada mensagem é enviada sozinha"
        : debounce.seconds + " s de espera para agrupar mensagens do mesmo número")
      : "Valor inválido. Use de 0 a " + data.max_debounce + " s.";
    const sourceText = { card: "definido no card do canal", "config.yaml": "definido no config.yaml", "padrão": "valor padrão" }[debounce.source] || "";

    return h("div", { style: { display: "flex", flexDirection: "column", gap: "1rem", maxWidth: "56rem" } },
      h(Card, null,
        h(CardHeader, null,
          h("div", { style: { display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" } },
            h(CardTitle, null, "WhatsApp Webhook"),
            h(Badge, { tone: state[1] }, state[0]),
            h("span", { className: "text-xs text-muted-foreground" }, "perfil " + data.profile))),
        h(CardContent, { style: { display: "flex", flexDirection: "column", gap: "1.25rem" } },
          data.error_message ? h(Note, { tone: "error" }, data.error_message) : null,

          h(Row, { label: "URL do webhook" },
            h("code", {
              className: "font-mono text-sm break-all",
              style: { padding: "0.5rem 0.75rem", border: "1px solid var(--border, #333)", borderRadius: "0.375rem" },
            }, data.masked_url),
            h("div", { style: { display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap", marginTop: "0.5rem" } },
              h(Button, { onClick: copyUrl, disabled: !data.secret_set || copy.state === "busy" },
                copy.state === "busy" ? "Copiando…" : copy.state === "ok" ? "Copiado ✓" : "Copiar URL do webhook"),
              copy.text ? h(Note, { tone: copy.state === "error" ? "error" : "info" }, copy.text) : null),
            !data.secret_set ? h(Note, { tone: "error" }, "Defina o segredo do webhook em Canais → WhatsApp Webhook.") : null,
            data.public_url_invalid ? h(Note, { tone: "error" }, "O domínio público salvo é inválido; use só a origem HTTPS.") : null,
            !data.public_url && !data.public_url_invalid
              ? h(Note, null, "Sem domínio público: aparece só o caminho. Preencha \"Domínio público do webhook\" em Canais.")
              : null,
            h(Note, null, "O segredo nunca aparece na tela. A cópia leva a URL real; não a envie por chat.")),

          h(Row, { label: "Tempo de agrupamento" },
            h("span", { className: "text-sm" }, debounceText),
            sourceText ? h(Note, null, sourceText + ". Para mudar, edite \"Tempo de agrupamento\" em Canais → WhatsApp Webhook.") : null),

          h(Row, { label: "Mensagens recebidas por tipo" },
            h(Note, null, "O canal aceita texto e áudio. O áudio é transcrito e chega como \"[Áudio recebido] <texto>\"; se falhar, o agente pede que a pessoa escreva. Outros tipos são registrados e o agente avisa que só aceitamos texto e áudio."),
            h(TypesTable, { types: (data.received && data.received.types) || [] }),
            data.received && data.received.shapes && data.received.shapes.audio
              ? h(ShapeBox, { title: "Estrutura do último áudio", shape: data.received.shapes.audio }) : null,
            data.received && data.received.shapes && data.received.shapes.rejeitado
              ? h(ShapeBox, { title: "Estrutura do último POST recusado", shape: data.received.shapes.rejeitado }) : null,
            h(Note, null, "A estrutura mostra só caminhos de campos, tipos e tamanhos: nunca números, IDs, links ou conteúdo.")),

          h(Row, { label: "Transcrição de áudio" },
            (function () {
              const tr = data.transcription || {};
              const key = { card: "chave PerfectHub do card do canal", mcp: "chave PerfectHub do MCP do perfil" }[tr.key_source];
              return h("div", { style: { display: "flex", flexDirection: "column", gap: "0.25rem" } },
                h("span", { className: "text-sm" }, key && tr.stt_enabled
                  ? "Ativa: " + key + "; provedor " + tr.stt_provider + "; idioma " + tr.stt_language + "."
                  : "Inativa: os áudios chegam como \"(não foi possível transcrever)\"."),
                !key ? h(Note, { tone: "error" }, "Sem chave PerfectHub: preencha \"Chave da API PerfectHub (áudios)\" em Canais → WhatsApp Webhook ou configure o MCP PerfectHub no perfil.") : null,
                !tr.stt_enabled ? h(Note, { tone: "error" }, "A transcrição (stt) está desligada na configuração do perfil.") : null,
                h(Note, null, "Provedor e idioma vêm da configuração de fala (stt) do perfil. Reinicie o gateway após mudar a chave."));
            })()),

          h(Row, { label: "Modo" },
            h("span", { className: "text-sm" }, data.multiplex
              ? "Multiplex: o webhook usa a porta da API do perfil default (8642)."
              : "Gateway próprio: o webhook usa a porta do plugin (8690).")),

          h("div", { style: { display: "flex", gap: "0.75rem", flexWrap: "wrap" } },
            h(Button, { variant: "outline", onClick: load }, "Atualizar"),
            h("a", {
              className: "text-sm underline text-muted-foreground",
              href: "https://github.com/12webmarketing/hermes-webbhook-canal/blob/main/docs/dominio-webhook.md",
              target: "_blank", rel: "noreferrer",
            }, "Como publicar o domínio do webhook")),
          loadError ? h(Note, { tone: "error" }, "Última atualização falhou: " + loadError) : null)));
  }

  if (window.__HERMES_PLUGINS__ && typeof window.__HERMES_PLUGINS__.register === "function") {
    window.__HERMES_PLUGINS__.register("hermes-webbhook-canal", WebhookPage);
  }
})();
