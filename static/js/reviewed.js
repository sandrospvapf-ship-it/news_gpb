import { api } from "./api.js";
import { clear, element, get } from "./ui.js";

const dom = {
  authAction: document.querySelector("#auth-action"),
  subinfo: document.querySelector("#subinfo"),
  list: document.querySelector("#noticias-lista"),
  search: document.querySelector("#reviewed-search"),
  periodButtons: [...document.querySelectorAll("[data-period]")],
  shown: document.querySelector("#metric-shown"),
  recent: document.querySelector("#metric-recent"),
  older: document.querySelector("#metric-older"),
  total: document.querySelector("#metric-total"),
  shareDialog: document.querySelector("#share-dialog"),
  shareTitle: document.querySelector("#share-news-title"),
  shareSummary: document.querySelector("#share-summary"),
  shareLink: document.querySelector("#share-link"),
  shareClose: document.querySelector("#share-close"),
  copyShare: document.querySelector("#copy-share"),
  copyStatus: document.querySelector("#copy-status"),
  toast: document.querySelector("#public-toast"),
};

const params = new URLSearchParams(window.location.search);
const filterLabels = {
  fonte: "Fonte", tipo_fonte: "Tipo de fonte", municipio: "Município",
  tema: "Tema", palavra_chave: "Palavra-chave",
};
const filters = Object.fromEntries(Object.keys(filterLabels)
  .filter((key) => params.get(key)).map((key) => [key, params.get(key)]));

const state = {
  period: ["recentes", "anteriores", "todas"].includes(params.get("periodo"))
    ? params.get("periodo") : Object.keys(filters).length ? "todas" : "recentes",
  filters,
  search: "",
  news: [],
  admin: false,
  direct: directIdentifier(),
  shareContent: "",
};

function directIdentifier() {
  const match = window.location.pathname.match(/^\/noticias-revisadas\/([a-z0-9-]+)\/?$/i);
  return match ? decodeURIComponent(match[1]) : null;
}

function normalized(value) {
  return String(value || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("pt-BR");
}

function searchableText(news) {
  return normalized([
    news.data,
    news.titulo,
    news.subtitulo,
    news.resumo,
    news.texto,
    news.texto_completo,
    news.cidade,
    news.fonte,
    news.palavras_chave,
  ].join(" "));
}

function filteredNews() {
  if (state.direct !== null) {
    return state.news.filter((news) => String(news.slug || news.id) === state.direct
      || String(news.id) === state.direct);
  }
  const term = normalized(state.search.trim());
  return state.news.filter((news) => {
    const periodMatches = state.period === "todas"
      || (state.period === "recentes" && news.ultimos_30_dias)
      || (state.period === "anteriores" && !news.ultimos_30_dias);
    const filtersMatch = Object.entries(state.filters).every(([key, value]) => {
      const values = key === "fonte" ? [news.fonte || "nao_informado"]
        : key === "tipo_fonte" ? [news.tipo_fonte || "nao_informado"]
          : news.filtros?.[key] || [];
      return values.some((item) => normalized(item) === normalized(value));
    });
    return periodMatches && filtersMatch && (!term || searchableText(news).includes(term));
  });
}

function setMetrics(shown) {
  const recent = state.news.filter((news) => Boolean(news.ultimos_30_dias)).length;
  dom.shown.textContent = String(shown.length);
  dom.recent.textContent = String(recent);
  dom.older.textContent = String(state.news.length - recent);
  dom.total.textContent = String(state.news.length);
}

function safeExternalUrl(value) {
  const candidate = String(value || "").trim();
  return /^https?:\/\/[^\s]+$/i.test(candidate) ? candidate : "";
}

function notify(message) {
  dom.toast.textContent = message;
  dom.toast.hidden = false;
  window.clearTimeout(notify.timer);
  notify.timer = window.setTimeout(() => { dom.toast.hidden = true; }, 4000);
}

function showShare(news) {
  const slug = news.slug || String(news.id);
  const link = new URL(`/noticias-revisadas/${encodeURIComponent(slug)}`, window.location.origin).href;
  const title = news.titulo || news.subtitulo || "Notícia revisada";
  const summary = news.resumo || news.texto || "";
  dom.shareTitle.textContent = title;
  dom.shareSummary.textContent = summary;
  dom.shareLink.textContent = link;
  dom.shareLink.href = link;
  dom.copyStatus.textContent = "";
  state.shareContent = `${title}\n\n${summary}\n\n${link}`;
  if (typeof dom.shareDialog.showModal === "function") dom.shareDialog.showModal();
  else dom.shareDialog.setAttribute("open", "");
}

function closeShare() {
  if (typeof dom.shareDialog.close === "function") dom.shareDialog.close();
  else dom.shareDialog.removeAttribute("open");
}

function copyFallback(text) {
  const area = element("textarea", { value: text, readOnly: true });
  area.style.position = "fixed";
  area.style.left = "-10000px";
  document.body.append(area);
  area.focus();
  area.select();
  let copied = false;
  try { copied = document.execCommand("copy"); } finally { area.remove(); }
  return copied;
}

async function copyShareContent() {
  const original = dom.copyShare.textContent;
  dom.copyShare.disabled = true;
  dom.copyShare.textContent = "Copiando...";
  try {
    if (navigator.clipboard?.writeText && window.isSecureContext) {
      await navigator.clipboard.writeText(state.shareContent);
    } else if (!copyFallback(state.shareContent)) {
      throw new Error("A cópia automática não está disponível neste navegador.");
    }
    dom.copyStatus.textContent = "Conteúdo copiado.";
    notify("Conteúdo da notícia copiado.");
  } catch (error) {
    dom.copyStatus.textContent = error.message;
  } finally {
    dom.copyShare.disabled = false;
    dom.copyShare.textContent = original;
  }
}

async function markIrrelevant(news, control) {
  if (!window.confirm("Marcar esta notícia como irrelevante?")) return;
  const original = control.textContent;
  control.disabled = true;
  control.textContent = "Salvando...";
  try {
    await api.reviewed.irrelevant(news.id);
    state.news = state.news.filter((item) => item.id !== news.id);
    render();
    notify("Notícia marcada como irrelevante.");
  } catch (error) {
    control.disabled = false;
    control.textContent = original;
    notify(`Não foi possível marcar como irrelevante: ${error.message}`);
  }
}

function actionButton(label, className = "") {
  return element("button", {
    type: "button",
    className: `news-action ${className}`.trim(),
    text: label,
  });
}

function newsCard(news) {
  const direct = state.direct !== null
    && (String(news.slug || news.id) === state.direct || String(news.id) === state.direct);
  const fullText = element("div", {
    className: "full-text",
    id: `texto-completo-${news.id}`,
    text: news.texto_completo || "Texto completo não disponível.",
    hidden: !direct,
  });
  const toggle = actionButton(direct ? "Ocultar texto completo" : "Texto completo", "primary");
  toggle.setAttribute("aria-expanded", String(direct));
  toggle.setAttribute("aria-controls", fullText.id);
  toggle.addEventListener("click", () => {
    const opening = fullText.hidden;
    fullText.hidden = !opening;
    toggle.setAttribute("aria-expanded", String(opening));
    toggle.textContent = opening ? "Ocultar texto completo" : "Texto completo";
  });

  const actions = element("div", { className: "news-actions" }, [toggle]);
  const sourceUrl = safeExternalUrl(news.url);
  if (sourceUrl) {
    actions.append(element("a", {
      className: "news-action",
      href: sourceUrl,
      target: "_blank",
      rel: "noopener",
      text: `Ver em ${news.fonte || "fonte"}`,
    }));
  }
  const share = actionButton("Compartilhar");
  share.addEventListener("click", () => showShare(news));
  actions.append(share);
  if (state.admin) {
    const irrelevant = actionButton("Irrelevante", "danger");
    irrelevant.addEventListener("click", () => markIrrelevant(news, irrelevant));
    actions.append(irrelevant);
  }

  const otherSources = element("div", { className: "news-actions news-other-sources", "aria-label": "Outras fontes do mesmo fato" });
  const seenUrls = new Set([sourceUrl]);
  for (const source of news.outras_fontes || []) {
    const url = safeExternalUrl(source.url);
    if (!url || seenUrls.has(url) || source.fonte === news.fonte) continue;
    seenUrls.add(url);
    otherSources.append(element("a", {
      className: "news-action", href: url, target: "_blank", rel: "noopener",
      text: `Ver em ${source.fonte || "outra fonte"}`, title: source.titulo || "Outra cobertura do mesmo fato",
    }));
  }
  if (otherSources.childElementCount) {
    otherSources.prepend(element("span", { className: "other-sources-label", text: "Mesmo fato em outras fontes:" }));
  }

  return element("article", {
    className: `reviewed-card${direct ? " direct" : ""}`,
    id: `noticia-${news.id}`,
  }, [
    element("div", { className: "news-meta" }, [
      element("span", { className: "news-date", text: news.data || "Sem data" }),
      element("span", { text: news.cidade || "Cidade não informada" }),
      element("span", { text: news.fonte || "Fonte não informada" }),
    ]),
    element("h2", { text: news.titulo || news.subtitulo || "Sem título" }),
    element("p", { className: "reviewed-summary" }, [
      element("strong", { text: "Resumo: " }),
      news.resumo || news.texto || "Resumo não disponível.",
    ]),
    actions,
    otherSources.childElementCount ? otherSources : null,
    fullText,
    element("div", { className: "keywords" }, [
      element("strong", { text: "Palavras-chave: " }),
      news.palavras_chave || "Não informadas",
    ]),
  ]);
}

function render() {
  const news = filteredNews();
  setMetrics(news);
  dom.list.setAttribute("aria-busy", "false");
  clear(dom.list);
  if (!news.length) {
    const message = state.direct
      ? "Esta notícia não está mais disponível entre as notícias revisadas."
      : "Nenhuma notícia revisada encontrada para este filtro.";
    dom.list.append(element("div", { className: "public-empty", text: message }));
    return;
  }
  news.forEach((item) => dom.list.append(newsCard(item)));
  if (state.direct) {
    requestAnimationFrame(() => dom.list.querySelector(".direct")?.scrollIntoView({ block: "start" }));
  }
}

function bindEvents() {
  const filterHost = document.querySelector("#active-filters");
  if (Object.keys(state.filters).length) {
    filterHost.hidden = false;
    filterHost.append(element("span", {
      text: Object.entries(state.filters).map(([key, value]) => `${filterLabels[key]}: ${value}`).join(" · "),
    }), element("a", { href: "/noticias-revisadas?periodo=todas", text: "Remover filtros" }));
  }
  dom.periodButtons.forEach((control) => {
    const active = control.dataset.period === state.period;
    control.classList.toggle("active", active);
    control.setAttribute("aria-pressed", String(active));
    control.addEventListener("click", () => {
      if (state.direct !== null) {
        state.direct = null;
        history.replaceState({}, "", "/noticias-revisadas");
      }
      state.period = control.dataset.period;
      dom.periodButtons.forEach((button) => {
        const active = button === control;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", String(active));
      });
      render();
    });
  });
  dom.search.addEventListener("input", () => {
    state.search = dom.search.value;
    render();
  });
  dom.shareClose.addEventListener("click", closeShare);
  dom.copyShare.addEventListener("click", copyShareContent);
  dom.shareDialog.addEventListener("click", (event) => {
    if (event.target === dom.shareDialog) closeShare();
  });
}

async function loadNews() {
  dom.list.setAttribute("aria-busy", "true");
  try {
    const payload = await api.reviewed.list();
    state.news = Array.isArray(payload) ? payload : get(payload, "noticias", "items") || [];
    state.admin = Boolean(payload?.admin);
    dom.authAction.href = state.admin ? "/logout" : "/login";
    dom.authAction.textContent = state.admin ? "Sair" : "Entrar";
    const updatedAt = get(payload, "ultima_validacao_em", "atualizado_em") || "data não informada";
    dom.subinfo.textContent = state.direct === null
      ? `Dados atualizados em ${updatedAt}. Selecione o período para consultar as notícias revisadas.`
      : `Notícia compartilhada. Dados atualizados em ${updatedAt}.`;
    render();
  } catch (error) {
    dom.list.setAttribute("aria-busy", "false");
    dom.subinfo.textContent = "Não foi possível carregar as notícias.";
    clear(dom.list).append(element("div", {
      className: "public-error",
      text: `Erro ao carregar notícias revisadas: ${error.message}`,
    }));
  }
}

bindEvents();
loadNews();
