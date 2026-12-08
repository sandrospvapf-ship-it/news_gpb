import { api, ApiError, downloadBlob, exportBlob } from "./api.js";
import {
  alertBox,
  asItems,
  badge,
  boolText,
  button,
  checkbox,
  clear,
  closeDialog,
  confirmAction,
  createTable,
  debounce,
  element,
  emptyState,
  errorState,
  field,
  formDataObject,
  formatDate,
  formatNumber,
  get,
  highlightedText,
  input,
  jsonBlock,
  metricCard,
  notify,
  pageHeader,
  panel,
  select,
  setBusy,
  showDialog,
  sleep,
  tabs,
  textarea,
  toText,
  uniqueId,
  withBusy,
} from "./ui.js";

const VIEWS = new Set([
  "dashboard",
  "agendamento",
  "validacao",
  "fontes",
  "temas",
  "municipios",
  "consulta",
  "exportacoes",
  "ajuda",
  "detalhe",
]);

const VIEW_TITLES = {
  dashboard: "Dashboard",
  agendamento: "Agendamento e logs",
  validacao: "Validar notícias",
  fontes: "Fontes das notícias",
  temas: "Temas e palavras-chave",
  municipios: "Municípios",
  consulta: "Painel de consulta",
  exportacoes: "Exportações",
  ajuda: "Ajuda",
  detalhe: "Detalhar notícia",
};

const dom = {
  loginScreen: document.querySelector("#login-screen"),
  loginForm: document.querySelector("#login-form"),
  loginError: document.querySelector("#login-error"),
  appShell: document.querySelector("#app-shell"),
  appView: document.querySelector("#app-view"),
  viewLoading: document.querySelector("#view-loading"),
  logout: document.querySelector("#logout-button"),
  currentUser: document.querySelector("#current-user"),
  topbarTitle: document.querySelector("#topbar-title"),
  connection: document.querySelector("#connection-state"),
  sidebar: document.querySelector("#sidebar"),
  backdrop: document.querySelector("#sidebar-backdrop"),
  menuButton: document.querySelector("#menu-button"),
  cadastrosToggle: document.querySelector("#cadastros-toggle"),
  cadastrosMenu: document.querySelector("#cadastros-menu"),
  detailDialog: document.querySelector("#detail-dialog"),
  detailBody: document.querySelector("#detail-dialog-body"),
  detailTitle: document.querySelector("#detail-dialog-title"),
};

const state = {
  authenticated: false,
  user: "",
  view: "dashboard",
  viewController: null,
  options: null,
  currentJobId: sessionStorage.getItem("monitor_job_id") || "",
};

function setConnected(connected) {
  dom.connection.classList.toggle("offline", !connected);
  dom.connection.querySelector("span:last-child").textContent = connected ? "Conectado" : "Sem conexão";
}

function setViewLoading(loading) {
  dom.viewLoading.hidden = !loading;
  dom.appView.setAttribute("aria-busy", String(loading));
}

function showLogin(message = "") {
  state.authenticated = false;
  state.viewController?.abort();
  dom.appShell.hidden = true;
  dom.loginScreen.hidden = false;
  dom.loginError.hidden = !message;
  dom.loginError.textContent = message;
  requestAnimationFrame(() => dom.loginForm.elements.usuario?.focus());
}

function showApp(user = "") {
  state.authenticated = true;
  state.user = user || state.user;
  dom.loginScreen.hidden = true;
  dom.appShell.hidden = false;
  dom.currentUser.hidden = !state.user;
  dom.currentUser.textContent = state.user;
}

function closeMobileMenu() {
  dom.sidebar.classList.remove("open");
  dom.backdrop.hidden = true;
  dom.menuButton.setAttribute("aria-expanded", "false");
}

function openMobileMenu() {
  dom.sidebar.classList.add("open");
  dom.backdrop.hidden = false;
  dom.menuButton.setAttribute("aria-expanded", "true");
}

function updateNavigation(view) {
  for (const control of document.querySelectorAll("[data-view]")) {
    control.classList.toggle("active", control.dataset.view === view);
    if (control.dataset.view === view) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
  }
  if (["fontes", "temas", "municipios"].includes(view)) {
    dom.cadastrosToggle.setAttribute("aria-expanded", "true");
    dom.cadastrosMenu.hidden = false;
  }
  dom.topbarTitle.textContent = VIEW_TITLES[view] || "Monitor Notícias";
}

function currentUrlView() {
  const value = new URL(window.location.href).searchParams.get("view") || "dashboard";
  return VIEWS.has(value) ? value : "dashboard";
}

function navigate(view, params = {}, { replace = false, preserve = false } = {}) {
  const url = new URL(window.location.href);
  if (!preserve) url.search = "";
  url.searchParams.set("view", VIEWS.has(view) ? view : "dashboard");
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") url.searchParams.delete(key);
    else url.searchParams.set(key, String(value));
  });
  history[replace ? "replaceState" : "pushState"]({}, "", url);
  renderCurrentView();
}

async function getOptions({ refresh = false } = {}) {
  if (!state.options || refresh) state.options = await api.options();
  return state.options || {};
}

function optionItems(options, ...keys) {
  for (const key of keys) {
    if (Array.isArray(options?.[key])) return options[key];
  }
  return [];
}

function optionsForSelect(items, labelKey = "nome") {
  return (items || []).map((item) => typeof item === "object"
    ? { value: item.id ?? item.valor ?? item.nome, label: item[labelKey] ?? item.nome ?? item.termo }
    : { value: item, label: item });
}

function normalizeNewsResponse(payload) {
  return {
    items: asItems(payload, "noticias", "dados"),
    statistics: payload?.estatisticas || payload?.statistics || {},
  };
}

function mount(...nodes) {
  clear(dom.appView);
  dom.appView.append(...nodes.filter(Boolean));
  requestAnimationFrame(() => dom.appView.querySelector("h1")?.focus());
}

function handleViewError(error, retry) {
  setConnected(error?.code !== "network_error");
  mount(errorState(error, button("Tentar novamente", { onclick: retry })));
}

async function renderCurrentView() {
  if (!state.authenticated) return;
  const view = currentUrlView();
  state.view = view;
  state.viewController?.abort();
  const controller = new AbortController();
  state.viewController = controller;
  updateNavigation(view);
  closeMobileMenu();
  setViewLoading(true);
  setConnected(true);
  try {
    const renderers = {
      dashboard: renderDashboard,
      agendamento: renderScheduler,
      validacao: renderValidation,
      fontes: renderSources,
      temas: renderThemesAndKeywords,
      municipios: renderMunicipalities,
      consulta: renderAdvancedSearch,
      exportacoes: renderExports,
      ajuda: renderHelp,
      detalhe: renderDirectDetail,
    };
    await renderers[view](controller.signal);
  } catch (error) {
    if (controller.signal.aborted || state.viewController !== controller) return;
    if (error?.status === 401) return showLogin("Sua sessão expirou. Entre novamente.");
    handleViewError(error, renderCurrentView);
  } finally {
    if (state.viewController === controller) setViewLoading(false);
  }
}

function rankingCard(title, values, filterKey) {
  const entries = Array.isArray(values)
    ? values.map((item) => [item.termo ?? item.nome ?? item.label, item.total ?? item.valor ?? item.count])
    : Object.entries(values || {});
  return element("article", { className: "ranking-card" }, [
    element("h3", { text: title }),
    entries.length
      ? element("ol", { className: "ranking-list" }, entries.slice(0, 10).map(([label, total]) =>
        element("li", {}, [filterKey ? element("a", {
          text: label,
          href: `/noticias-revisadas?${new URLSearchParams({ periodo: "todas", [filterKey]: label })}`,
        }) : element("span", { text: label }), element("strong", { text: formatNumber(total) })])))
      : element("p", { className: "muted", text: "Nenhum registro." }),
  ]);
}

async function renderDashboard(signal) {
  const summary = await api.dashboard({ signal });
  const metrics = [
    ["Fontes", "total_fontes"],
    ["Fontes ativas", "fontes_ativas"],
    ["Municípios", "total_municipios"],
    ["Municípios ativos", "municipios_ativos"],
    ["Temas", "total_temas"],
    ["Temas ativos", "temas_ativos"],
    ["Palavras-chave", "total_palavras_chave"],
    ["Palavras ativas", "palavras_chave_ativas"],
    ["URLs pendentes", "urls_pendentes"],
    ["URLs com texto", "urls_texto_extraido"],
    ["URLs relevantes", "urls_processada_relevante"],
    ["URLs irrelevantes", "urls_processada_irrelevante"],
    ["URLs com erro", "urls_erro"],
    ["Textos extraídos", "total_textos_extraidos"],
    ["Notícias", "total_noticias"],
    ["Revisadas", "noticias_revisadas"],
    ["Não revisadas", "noticias_nao_revisadas"],
    ["Score médio", "media_score_relevancia"],
    ["Execuções", "total_execucoes_monitoramento"],
    ["Execuções OK", "execucoes_concluidas"],
    ["Execuções com erro", "execucoes_com_erro"],
  ];
  mount(
    pageHeader("Dashboard", "Visão consolidada do banco e das execuções de monitoramento."),
    element("section", { className: "metrics-grid", "aria-label": "Indicadores" },
      metrics.map(([label, key]) => metricCard(label, summary?.[key] ?? 0))),
    element("section", { className: "rankings-grid", "aria-label": "Distribuições e rankings" }, [
      rankingCard("Notícias por fonte", summary?.noticias_por_fonte, "fonte"),
      rankingCard("Notícias por tipo de fonte", summary?.noticias_por_tipo_fonte, "tipo_fonte"),
      rankingCard("Top municípios", summary?.top_municipios_encontrados, "municipio"),
      rankingCard("Top temas", summary?.top_temas_encontrados, "tema"),
      rankingCard("Top palavras-chave", summary?.top_palavras_chave_encontradas, "palavra_chave"),
    ]),
  );
}

function schedulerStatusNode(status, config) {
  const enabled = Boolean(get(config, "scheduler_enabled", "habilitado", "enabled"));
  const service = status?.servico_agendador || status || {};
  const active = Boolean(get(service, "ativo", "agendador_ativo", "scheduler_active"));
  if (!enabled) return alertBox("Scheduler desabilitado na configuração.", "info");
  if (active) {
    const pid = get(service, "pid", "agendador_pid", "scheduler_pid");
    return alertBox(`Agendador independente ativo${pid ? ` (PID ${pid})` : ""}.`, "success");
  }
  return alertBox("Scheduler habilitado, mas o serviço do agendador não está ativo.", "warning");
}

function configValue(config, ...keys) {
  return get(config, ...keys);
}

async function renderScheduler(signal) {
  const [config, status, runsPayload, logsPayload] = await Promise.all([
    api.scheduler.config({ signal }),
    api.scheduler.status({ signal }),
    api.scheduler.runs({ limite: 50 }, { signal }),
    api.scheduler.logs({ limite: 100 }, { signal }),
  ]);
  const runs = asItems(runsPayload, "execucoes", "historico");
  const currentTimes = configValue(config, "scheduler_horarios", "horarios", "times") || [];
  const availableTimes = configValue(config, "horarios_disponiveis", "available_times")
    || ["01:00", "07:00", "08:00", "09:30", "11:00", "13:00", "15:00", "18:30", "22:00"];

  const configForm = element("form", { className: "form-grid", id: "scheduler-config-form" });
  configForm.append(
    element("div", { className: "field span-3" }, [checkbox("scheduler_enabled", "Scheduler habilitado", {
      checked: Boolean(configValue(config, "scheduler_enabled", "habilitado", "enabled")),
    })]),
    element("div", { className: "field span-3" }, [checkbox("scheduler_run_on_start", "Executar ao iniciar", {
      checked: Boolean(configValue(config, "scheduler_run_on_start", "executar_ao_iniciar", "run_on_start")),
    })]),
    field("Limite de extração", input("scheduler_max_extractions_per_run", {
      type: "number", min: 1, max: 1000, step: 10,
      value: configValue(config, "scheduler_max_extractions_per_run", "limite_extracao") || 100,
    }), { className: "span-3" }),
    field("Limite de validação", input("scheduler_max_validations_per_run", {
      type: "number", min: 1, max: 1000, step: 10,
      value: configValue(config, "scheduler_max_validations_per_run", "limite_validacao") || 100,
    }), { className: "span-3" }),
  );
  const times = element("fieldset", { className: "field span-12" }, [
    element("legend", { className: "field-label", text: "Horários das execuções completas (America/Sao_Paulo)" }),
    element("div", { className: "schedule-times" }, availableTimes.map((time) => checkbox(
      "scheduler_horarios",
      time,
      { checked: currentTimes.includes(time), value: time },
    ))),
  ]);
  configForm.append(times);
  configForm.append(
    element("div", { className: "field span-6" }, [checkbox("reinicio_servicos_habilitado", "Reiniciar serviços diariamente", {
      checked: Boolean(configValue(config, "reinicio_servicos_habilitado", "services_restart_enabled", "restart_enabled")),
    })]),
    field("Horário do reinício", input("restart_time", {
      value: configValue(config, "services_restart_time", "reinicio_servicos_horario", "restart_time") || "04:00",
      disabled: true,
    }), { className: "span-6", help: "Horário administrado pelo supervisor do projeto." }),
  );
  const saveConfig = button("Salvar configuração", { variant: "primary", type: "submit" });
  configForm.append(element("div", { className: "field span-12 button-row end" }, [saveConfig]));
  configForm.addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(saveConfig, async () => {
      const data = formDataObject(configForm);
      data.scheduler_horarios = [...configForm.querySelectorAll('[name="scheduler_horarios"]:checked')]
        .map((control) => control.value);
      if (!data.scheduler_horarios.length) throw new ApiError("Selecione pelo menos um horário.");
      await api.scheduler.updateConfig(data);
      notify("Configuração salva e aplicada ao agendador.", "success");
      await renderCurrentView();
    }, "Salvando...").catch((error) => notify(error.message, "error"));
  });

  const manualForm = element("form", { className: "form-grid", id: "manual-run-form" }, [
    field("Limite de extração", input("limite_extracao", {
      type: "number", min: 1, max: 1000,
      value: configValue(config, "scheduler_max_extractions_per_run", "limite_extracao") || 100,
    }), { className: "span-6" }),
    field("Limite de validação", input("limite_validacao", {
      type: "number", min: 1, max: 1000,
      value: configValue(config, "scheduler_max_validations_per_run", "limite_validacao") || 100,
    }), { className: "span-6" }),
  ]);
  const runButton = button("Executar fluxo agora", { variant: "primary", type: "submit" });
  const progress = element("div", { hidden: true }, [
    element("div", { className: "status-line mt-2" }, [
      element("span", { className: "spinner", "aria-hidden": "true" }),
      element("strong", { id: "manual-job-status", text: "Preparando execução..." }),
    ]),
    element("div", { className: "progress-track mt-1" }, [element("div", { className: "progress-bar", id: "manual-progress" })]),
    element("pre", { className: "log-viewer mt-2", id: "manual-log", text: "Aguardando primeiras linhas de log..." }),
    element("div", { id: "manual-summary", className: "mt-2" }),
  ]);
  manualForm.append(element("div", { className: "field span-12" }, [runButton, progress]));
  manualForm.addEventListener("submit", (event) => {
    event.preventDefault();
    startManualJob(formDataObject(manualForm), { runButton, progress, signal }).catch((error) => {
      notify(error.message, "error");
      setBusy(runButton, false);
    });
  });

  const historyLimit = input("limite", { type: "number", min: 1, max: 500, value: 50, className: "table-input number" });
  const historyContainer = element("div");
  renderRunsTable(historyContainer, runs);
  const refreshHistory = button("Atualizar histórico", {
    className: "small",
    onclick: (event) => withBusy(event.currentTarget, async () => {
      const payload = await api.scheduler.runs({ limite: Number(historyLimit.value) || 50 });
      renderRunsTable(historyContainer, asItems(payload, "execucoes", "historico"));
    }, "Atualizando...").catch((error) => notify(error.message, "error")),
  });
  const historyControls = element("div", { className: "button-row" }, [
    element("label", { className: "field-label", htmlFor: historyLimit.id, text: "Limite" }),
    historyLimit,
    refreshHistory,
  ]);

  const recentLogValue = Array.isArray(logsPayload)
    ? logsPayload
    : get(logsPayload, "linhas", "texto", "logs", "conteudo");
  const recentLogs = Array.isArray(recentLogValue)
    ? recentLogValue.join("\n")
    : recentLogValue || "Arquivo de log ainda não possui linhas.";

  mount(
    pageHeader("Agendamento e logs", "Configure as rodadas, execute o fluxo completo e acompanhe o histórico."),
    schedulerStatusNode(status, config),
    panel("Configuração do agendador", "As alterações são aplicadas pelo supervisor sem expor o arquivo de configuração.", [
      supervisorStatus(status),
      configForm,
    ]),
    panel("Execução manual", "Executa, em sequência, coleta, extração e validação usando somente cadastros ativos.", [manualForm]),
    panel("Histórico de execuções", "Abra uma execução para consultar erros e o resumo completo.", [historyControls, historyContainer]),
    panel("Logs recentes", "Últimas 100 linhas, com as mais recentes primeiro.", [
      element("pre", { className: "log-viewer", text: recentLogs }),
    ]),
  );

  if (state.currentJobId) {
    progress.hidden = false;
    setBusy(runButton, true, "Execução em andamento...");
    pollManualJob(state.currentJobId, { runButton, progress, signal }).catch((error) => {
      if (!signal.aborted) notify(error.message, "error");
    });
  }
}

function supervisorStatus(status) {
  const supervisor = status?.supervisor || status || {};
  const supervisorActive = Boolean(get(supervisor, "ativo", "supervisor_ativo", "supervisor_active"));
  if (!supervisorActive) {
    return alertBox("Supervisor sem sinal recente. A recuperação automática pode estar indisponível.", "warning");
  }
  const services = get(supervisor, "servicos", "services") || {};
  const serviceItems = Array.isArray(services) ? services : Object.values(services);
  const total = Number(get(supervisor, "servicos_total", "total_servicos") || serviceItems.length);
  const active = Number(get(supervisor, "servicos_ativos", "active_services")
    ?? serviceItems.filter((service) => service?.ativo).length);
  const message = `Supervisor ativo. Serviços monitorados: ${active}/${total || active}.`;
  const wrapper = element("div", {}, [alertBox(message, "success")]);
  const last = get(supervisor, "ultimo_reinicio", "last_restart");
  if (last) wrapper.append(element("p", {
    className: "help-text",
    text: `Último reinício: ${formatDate(last)} — ${get(supervisor, "motivo_ultimo_reinicio", "last_restart_reason") || ""}`,
  }));
  return wrapper;
}

async function startManualJob(data, context) {
  setBusy(context.runButton, true, "Iniciando...");
  context.progress.hidden = false;
  const created = await api.scheduler.startManual({
    limite_extracao: Number(data.limite_extracao),
    limite_validacao: Number(data.limite_validacao),
  });
  const jobId = get(created, "job_id", "id");
  if (!jobId) throw new ApiError("O servidor não retornou o identificador da execução.");
  state.currentJobId = String(jobId);
  sessionStorage.setItem("monitor_job_id", state.currentJobId);
  await pollManualJob(state.currentJobId, context);
}

async function pollManualJob(jobId, { runButton, progress, signal }) {
  let cursor = 0;
  const logNode = progress.querySelector("#manual-log");
  const statusNode = progress.querySelector("#manual-job-status");
  const progressBar = progress.querySelector("#manual-progress");
  const summaryNode = progress.querySelector("#manual-summary");
  setBusy(runButton, true, "Execução em andamento...");
  while (!signal.aborted) {
    const [job, logs] = await Promise.all([
      api.scheduler.job(jobId, { signal }),
      api.scheduler.jobLogs(jobId, { desde: cursor }, { signal }),
    ]);
    const lines = Array.isArray(logs) ? logs : asItems(logs, "linhas", "logs");
    if (lines.length) {
      const existing = logNode.textContent.startsWith("Aguardando") ? "" : `${logNode.textContent}\n`;
      logNode.textContent = `${existing}${lines.join("\n")}`.trim();
      logNode.scrollTop = logNode.scrollHeight;
      cursor = Number(get(logs, "proximo", "proximo_indice", "next", "cursor") || cursor + lines.length);
    }
    const status = String(get(job, "status", "estado") || "em_andamento");
    statusNode.textContent = get(job, "mensagem", "message") || `Status: ${status}`;
    const runningStatuses = ["na_fila", "executando", "pendente", "iniciada", "em_andamento", "running", "queued"];
    const percent = Number(get(job, "progresso", "progress") || (runningStatuses.includes(status) ? 45 : 100));
    progressBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    if (!runningStatuses.includes(status)) {
      clear(summaryNode).append(
        alertBox(
          status === "concluida"
            ? "Fluxo concluído."
            : status === "concluida_com_erros"
              ? "Fluxo concluído com erros."
              : "Fluxo finalizado com erro.",
          status === "concluida" ? "success" : status === "concluida_com_erros" ? "warning" : "error",
        ),
        jsonBlock(get(job, "resumo", "resultado", "summary") || job),
      );
      state.currentJobId = "";
      sessionStorage.removeItem("monitor_job_id");
      setBusy(runButton, false);
      notify("Execução manual finalizada.", status === "concluida" ? "success" : "warning");
      return;
    }
    await sleep(1000);
  }
}

function renderRunsTable(container, runs) {
  clear(container);
  if (!runs.length) {
    container.append(emptyState("Nenhuma execução registrada."));
    return;
  }
  container.append(createTable({
    rows: runs,
    columns: [
      { label: "ID", render: (row) => row.id },
      { label: "Tipo", render: (row) => get(row, "tipo_execucao", "tipo") || "" },
      { label: "Status", render: (row) => badge(row.status || "", row.status === "concluida" ? "success" : row.status?.includes("erro") ? "danger" : "warning") },
      { label: "Início", render: (row) => formatDate(get(row, "data_inicio_local", "data_inicio", "inicio")) },
      { label: "Fim", render: (row) => formatDate(get(row, "data_fim_local", "data_fim", "fim")) },
      { label: "Duração", render: (row) => `${get(row, "duracao_segundos", "duracao") || 0}s` },
      { label: "Links", render: (row) => get(row, "links_novos", "links") || 0 },
      { label: "Textos", render: (row) => get(row, "textos_extraidos", "textos") || 0 },
      { label: "Relevantes", render: (row) => get(row, "noticias_relevantes", "relevantes") || 0 },
      { label: "Irrelevantes", render: (row) => get(row, "noticias_irrelevantes", "irrelevantes") || 0 },
      { label: "Ações", render: (row) => button("Detalhar", {
        className: "small",
        onclick: (event) => withBusy(event.currentTarget, () => showRunDetail(row.id), "Carregando...")
          .catch((error) => notify(error.message, "error")),
      }) },
    ],
  }));
}

async function showRunDetail(id) {
  const run = await api.scheduler.run(id);
  dom.detailTitle.textContent = `Execução #${id}`;
  clear(dom.detailBody).append(
    element("div", { className: "detail-grid" }, [
      detailItem("Tipo", get(run, "tipo_execucao", "tipo")),
      detailItem("Status", run.status),
      detailItem("Início", formatDate(get(run, "data_inicio_local", "data_inicio", "inicio"))),
      detailItem("Fim", formatDate(get(run, "data_fim_local", "data_fim", "fim"))),
      detailItem("Duração", `${get(run, "duracao_segundos", "duracao") || 0}s`),
      detailItem("Links novos", get(run, "links_novos", "links") || 0),
      detailItem("Textos extraídos", get(run, "textos_extraidos", "textos") || 0),
      detailItem("Notícias relevantes", get(run, "noticias_relevantes", "relevantes") || 0),
      detailItem("Notícias irrelevantes", get(run, "noticias_irrelevantes", "irrelevantes") || 0),
    ]),
    element("h3", { text: "Erros" }),
    jsonBlock(get(run, "erros", "errors") || []),
    element("h3", { text: "Resumo completo" }),
    jsonBlock(get(run, "resumo", "resumo_json", "summary") || {}),
  );
  showDialog(dom.detailDialog);
}

function detailItem(label, value) {
  return element("dl", { className: "detail-item" }, [
    element("dt", { text: label }),
    element("dd", { text: value ?? "" }),
  ]);
}

function sourceData(source) {
  return {
    id: source.id ?? null,
    nome: source.nome || "",
    tipo_fonte: get(source, "tipo_fonte", "tipo") || "",
    orgao: source.orgao || "",
    dominio: source.dominio || "",
    base_url: get(source, "base_url", "url_base") || "",
    prioridade: source.prioridade || "normal",
    confiabilidade_fonte: get(source, "confiabilidade_fonte", "confiabilidade") || "",
    ativo: source.ativo !== false,
  };
}

function sourceTypeData(type) {
  return {
    id: type.id ?? null,
    nome: type.nome || String(type || ""),
    ativo: type.ativo !== false,
    fontes: get(type, "fontes", "total_fontes", "quantidade_fontes") || 0,
    noticias: get(type, "noticias", "total_noticias", "quantidade_noticias") || 0,
  };
}

async function renderSources(signal) {
  const [sourcesPayload, typesPayload] = await Promise.all([
    api.sources.list({ signal }),
    api.sourceTypes.list({ signal }),
  ]);
  const sources = asItems(sourcesPayload, "fontes").map(sourceData);
  const sourceTypes = asItems(typesPayload, "tipos", "tipos_fonte").map(sourceTypeData);
  const tabHost = element("div");
  const tabControl = tabs([
    { id: "lista", label: "Lista" },
    { id: "editar", label: "Editar fonte" },
    { id: "tipos", label: "Editar tipo de fonte" },
  ], "lista", (tab) => drawSourceTab(tabHost, tab, sources, sourceTypes));
  mount(
    pageHeader("Fontes das notícias", "Cadastre e mantenha as origens usadas na coleta."),
    tabControl.node,
    tabHost,
  );
  drawSourceTab(tabHost, "lista", sources, sourceTypes);
}

function drawSourceTab(host, tab, sources, types) {
  clear(host);
  if (tab === "lista") renderSourceGrid(host, sources, types);
  else if (tab === "editar") renderSourceEditor(host, sources, types);
  else renderSourceTypes(host, types);
}

function renderSourceGrid(host, initialSources, types) {
  const rows = initialSources.map((source) => ({ ...source }));
  const originals = new Map(initialSources.map((source) => [source.id, { ...source }]));
  const content = element("div");
  const save = button("Salvar fontes da tabela", { variant: "primary" });
  const add = button("Adicionar fonte", {
    onclick: () => {
      rows.push({
        id: null, nome: "", tipo_fonte: types[0]?.nome || "", orgao: "",
        dominio: "", base_url: "", prioridade: "normal", confiabilidade_fonte: "", ativo: true,
        _newKey: uniqueId(),
      });
      draw();
    },
  });

  const draw = () => {
    clear(content);
    if (!rows.length) content.append(emptyState("Nenhuma fonte cadastrada. Use Adicionar fonte para criar a primeira."));
    else content.append(createTable({
      caption: "O domínio é recalculado pelo servidor a partir da base URL. Fontes existentes não são excluídas ao remover uma linha.",
      rows,
      columns: [
        { label: "ID", render: (row) => row.id || "Nova" },
        { label: "Nome", render: (row) => tableText(row, "nome", { required: true, wide: true }) },
        { label: "Tipo", render: (row) => tableSelect(row, "tipo_fonte", types.map((item) => item.nome)) },
        { label: "Órgão", render: (row) => tableText(row, "orgao") },
        { label: "Domínio", render: (row) => row.dominio || "Calculado ao salvar" },
        { label: "Base URL", render: (row) => tableText(row, "base_url", { required: true, wide: true, type: "url" }) },
        { label: "Prioridade", render: (row) => tableSelect(row, "prioridade", ["normal", "alta", "baixa"]) },
        { label: "Confiabilidade", render: (row) => tableSelect(row, "confiabilidade_fonte", ["", "media", "alta", "baixa"], { blank: "Não informar" }) },
        { label: "Ativa", render: (row) => tableCheckbox(row, "ativo") },
        { label: "Ações", render: (row) => row.id ? element("span", { className: "muted", text: "Mantida" }) : button("Descartar", {
          variant: "ghost", className: "small",
          onclick: () => { rows.splice(rows.indexOf(row), 1); draw(); },
        }) },
      ],
    }));
  };

  save.addEventListener("click", () => withBusy(save, async () => {
    let changes = 0;
    for (const row of rows) {
      const data = {
        nome: row.nome.trim(),
        tipo_fonte: row.tipo_fonte,
        orgao: row.orgao.trim() || null,
        base_url: row.base_url.trim(),
        prioridade: row.prioridade,
        confiabilidade_fonte: row.confiabilidade_fonte || null,
        ativo: Boolean(row.ativo),
      };
      if (!row.id) {
        if (!data.nome && !data.base_url && !data.orgao) continue;
        if (!data.nome || !data.base_url) throw new ApiError("Toda nova fonte precisa de nome e base URL.");
        await api.sources.create(data);
        changes += 1;
        continue;
      }
      const original = originals.get(row.id);
      const comparable = { ...data, orgao: data.orgao || "", confiabilidade_fonte: data.confiabilidade_fonte || "" };
      const changedFields = ["nome", "tipo_fonte", "orgao", "base_url", "prioridade", "confiabilidade_fonte"]
        .some((key) => comparable[key] !== (original[key] ?? ""));
      if (changedFields) {
        const { ativo: _ativo, ...updateData } = data;
        await api.sources.update(row.id, updateData);
        changes += 1;
      }
      if (data.ativo !== original.ativo) {
        await api.sources.setStatus(row.id, data.ativo);
        changes += 1;
      }
    }
    notify(changes ? `Fontes salvas: ${changes} alteração(ões).` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) {
      state.options = null;
      await renderCurrentView();
    }
  }, "Salvando...").catch((error) => notify(error.message, "error")));

  host.append(panel(
    "Lista de fontes",
    "Edite fontes existentes ou adicione novas linhas diretamente na tabela.",
    [content],
    [add, save],
  ));
  draw();
}

function tableText(row, key, { required = false, wide = false, type = "text" } = {}) {
  const control = element("input", {
    type,
    value: row[key] ?? "",
    required,
    className: `table-input ${wide ? "wide" : ""}`.trim(),
    "aria-label": key.replaceAll("_", " "),
  });
  control.addEventListener("input", () => { row[key] = control.value; });
  return control;
}

function tableNumber(row, key, { min = 0, max, step = 1 } = {}) {
  const control = element("input", {
    type: "number", value: row[key] ?? 0, min, max, step,
    className: "table-input number", "aria-label": key.replaceAll("_", " "),
  });
  control.addEventListener("input", () => { row[key] = Number(control.value); });
  return control;
}

function tableSelect(row, key, values, { blank = "" } = {}) {
  const control = element("select", {
    className: "table-select", "aria-label": key.replaceAll("_", " "),
  });
  values.forEach((value) => control.append(element("option", {
    value, text: value === "" ? blank : value,
  })));
  control.value = row[key] ?? "";
  control.addEventListener("change", () => { row[key] = control.value; });
  return control;
}

function tableCheckbox(row, key, { label = "" } = {}) {
  const control = element("input", {
    type: "checkbox", checked: Boolean(row[key]), className: "table-check",
    dataset: { field: key },
    "aria-label": label || key.replaceAll("_", " "),
  });
  control.addEventListener("change", () => {
    row[key] = control.checked;
    const opposite = key === "revisada" ? "irrelevante" : key === "irrelevante" ? "revisada" : null;
    if (control.checked && opposite) {
      row[opposite] = false;
      const other = control.closest("tr")?.querySelector(`input[data-field="${opposite}"]`);
      if (other) other.checked = false;
    }
  });
  return control;
}

function renderSourceEditor(host, sources, types) {
  if (!sources.length) {
    host.append(emptyState("Nenhuma fonte cadastrada."));
    return;
  }
  const selector = select("source_id", sources.map((source) => ({ value: source.id, label: `${source.id} - ${source.nome}` })));
  const formHost = element("div");
  const draw = () => {
    const source = sources.find((item) => String(item.id) === selector.value) || sources[0];
    selector.value = source.id;
    const form = element("form", { className: "form-grid" });
    form.append(
      field("Nome da fonte", input("nome", { value: source.nome, required: true }), { className: "span-6" }),
      field("Tipo da fonte", select("tipo_fonte", types.map((type) => type.nome), { value: source.tipo_fonte }), { className: "span-6" }),
      field("Base URL / link inicial da coleta", input("base_url", { type: "url", value: source.base_url, required: true }), {
        className: "span-8", help: "O domínio será recalculado e este link será a primeira página da coleta.",
      }),
      field("Órgão", input("orgao", { value: source.orgao }), { className: "span-4" }),
      field("Prioridade", select("prioridade", ["normal", "alta", "baixa"], { value: source.prioridade }), { className: "span-6" }),
      field("Confiabilidade", select("confiabilidade_fonte", [
        { value: "", label: "Não informar" }, { value: "media", label: "média" },
        { value: "alta", label: "alta" }, { value: "baixa", label: "baixa" },
      ], { value: source.confiabilidade_fonte }), { className: "span-6" }),
    );
    const save = button("Salvar alterações", { variant: "primary", type: "submit" });
    const activate = button("Ativar fonte", {
      onclick: (event) => withBusy(event.currentTarget, async () => {
        await api.sources.setStatus(source.id, true);
        notify("Fonte ativada.", "success");
        await renderCurrentView();
      }, "Ativando...").catch((error) => notify(error.message, "error")),
    });
    const deactivate = button("Desativar fonte", {
      variant: "warning",
      onclick: (event) => withBusy(event.currentTarget, async () => {
        await api.sources.setStatus(source.id, false);
        notify("Fonte desativada.", "success");
        await renderCurrentView();
      }, "Desativando...").catch((error) => notify(error.message, "error")),
    });
    form.append(element("div", { className: "field span-12 button-row end" }, [activate, deactivate, save]));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      withBusy(save, async () => {
        await api.sources.update(source.id, formDataObject(form));
        notify("Fonte atualizada.", "success");
        state.options = null;
        await renderCurrentView();
      }, "Salvando...").catch((error) => notify(error.message, "error"));
    });
    clear(formHost).append(form);
  };
  selector.addEventListener("change", draw);
  host.append(panel("Editar fonte", "Selecione uma fonte para alterar todos os dados administrativos.", [
    field("Fonte para editar", selector, { className: "span-12" }),
    formHost,
  ]));
  draw();
}

function renderSourceTypes(host, initialTypes) {
  const rows = initialTypes.map((type) => ({ ...type }));
  const originals = new Map(initialTypes.map((type) => [type.id, { ...type }]));
  const content = element("div");
  const draw = () => {
    clear(content).append(createTable({
      caption: "Ao renomear um tipo, fontes e notícias associadas também são atualizadas. Remover uma linha existente não exclui o tipo.",
      rows,
      columns: [
        { label: "ID", render: (row) => row.id || "Novo" },
        { label: "Tipo de fonte", render: (row) => tableText(row, "nome", { required: true }) },
        { label: "Ativo para coleta", render: (row) => tableCheckbox(row, "ativo") },
        { label: "Fontes", render: (row) => row.fontes || 0 },
        { label: "Notícias", render: (row) => row.noticias || 0 },
        { label: "Ações", render: (row) => row.id ? "Mantido" : button("Descartar", {
          className: "small", variant: "ghost", onclick: () => { rows.splice(rows.indexOf(row), 1); draw(); },
        }) },
      ],
    }));
  };
  const add = button("Adicionar tipo", {
    onclick: () => { rows.push({ id: null, nome: "", ativo: true, fontes: 0, noticias: 0 }); draw(); },
  });
  const save = button("Salvar tipos de fonte", { variant: "primary" });
  save.addEventListener("click", () => withBusy(save, async () => {
    let changes = 0;
    for (const row of rows) {
      const data = { nome: row.nome.trim(), ativo: Boolean(row.ativo) };
      if (!row.id) {
        if (!data.nome) continue;
        await api.sourceTypes.create(data);
        changes += 1;
      } else {
        const original = originals.get(row.id);
        if (data.nome !== original.nome || data.ativo !== original.ativo) {
          await api.sourceTypes.update(row.id, data);
          changes += 1;
        }
      }
    }
    notify(changes ? `Tipos salvos: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) { state.options = null; await renderCurrentView(); }
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(panel("Tipos de fonte", "Crie, renomeie ou ative tipos usados para organizar e selecionar fontes de coleta.", [content], [add, save]));
  draw();
}

function municipalityData(item) {
  return {
    id: item.id ?? null,
    nome: item.nome || "",
    estado: item.estado || "PR",
    ativo: item.ativo !== false,
    observacao: item.observacao || "",
  };
}

async function renderMunicipalities(signal) {
  const payload = await api.municipalities.list({}, { signal });
  const municipalities = asItems(payload, "municipios").map(municipalityData);
  const createForm = element("form", { className: "form-grid" }, [
    field("Nome do município", input("nome", { required: true }), { className: "span-5" }),
    field("Estado", input("estado", { value: "PR", maxlength: 2, required: true }), { className: "span-2" }),
    field("Observação", input("observacao"), { className: "span-5" }),
  ]);
  const createButton = button("Adicionar município", { variant: "primary", type: "submit" });
  createForm.append(element("div", { className: "field span-12 button-row end" }, [createButton]));
  createForm.addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(createButton, async () => {
      const data = formDataObject(createForm);
      data.estado = String(data.estado || "PR").toUpperCase();
      await api.municipalities.create(data);
      notify("Município cadastrado.", "success");
      state.options = null;
      await renderCurrentView();
    }, "Adicionando...").catch((error) => notify(error.message, "error"));
  });

  const selected = select("municipio_acao", municipalities.map((item) => ({ value: item.id, label: `${item.id} - ${item.nome}` })), {
    placeholder: municipalities.length ? "Selecione" : "Nenhum município",
    disabled: !municipalities.length,
  });
  const setMunicipalityStatus = (ativo, control) => withBusy(control, async () => {
    if (!selected.value) throw new ApiError("Selecione um município.");
    await api.municipalities.setStatus(selected.value, ativo);
    notify(`Município ${ativo ? "ativado" : "desativado"}.`, "success");
    state.options = null;
    await renderCurrentView();
  }, ativo ? "Ativando..." : "Desativando...").catch((error) => notify(error.message, "error"));
  const activate = button("Ativar", { onclick: (event) => setMunicipalityStatus(true, event.currentTarget) });
  const deactivate = button("Desativar", { variant: "warning", onclick: (event) => setMunicipalityStatus(false, event.currentTarget) });

  const filter = select("filtro", [
    { value: "todos", label: "Todos" },
    { value: "ativos", label: "Ativos" },
    { value: "inativos", label: "Inativos" },
  ], { value: "todos" });
  const gridHost = element("div");
  const draw = () => {
    const visible = municipalities.filter((item) => filter.value === "todos"
      || (filter.value === "ativos" && item.ativo)
      || (filter.value === "inativos" && !item.ativo));
    renderMunicipalityGrid(gridHost, visible);
  };
  filter.addEventListener("change", draw);

  mount(
    pageHeader("Municípios", "Mantenha a lista territorial usada na validação de relevância."),
    panel("Adicionar município", "Novos registros são criados ativos.", [createForm]),
    panel("Ativar ou desativar", "O histórico é preservado quando um município é desativado.", [
      element("div", { className: "form-grid" }, [
        field("Município", selected, { className: "span-8" }),
        element("div", { className: "field span-4 button-row" }, [activate, deactivate]),
      ]),
    ]),
    panel("Lista de municípios", "Edite os registros diretamente e salve as alterações.", [
      field("Filtro", filter, { className: "span-3" }),
      gridHost,
    ]),
  );
  draw();
}

function renderMunicipalityGrid(host, visible) {
  clear(host);
  if (!visible.length) {
    host.append(emptyState("Nenhum município para este filtro."));
    return;
  }
  const rows = visible.map((item) => ({ ...item }));
  const originals = new Map(visible.map((item) => [item.id, { ...item }]));
  const save = button("Salvar alterações de municípios", { variant: "primary" });
  host.append(createTable({
    rows,
    columns: [
      { label: "ID", render: (row) => row.id },
      { label: "Nome", render: (row) => tableText(row, "nome", { required: true }) },
      { label: "Estado", render: (row) => {
        const control = tableText(row, "estado", { required: true });
        control.maxLength = 2;
        control.addEventListener("input", () => { row.estado = control.value.toUpperCase(); control.value = row.estado; });
        return control;
      } },
      { label: "Ativo", render: (row) => tableCheckbox(row, "ativo") },
      { label: "Observação", render: (row) => tableText(row, "observacao", { wide: true }) },
    ],
  }), element("div", { className: "button-row end mt-2" }, [save]));
  save.addEventListener("click", () => withBusy(save, async () => {
    let changes = 0;
    for (const row of rows) {
      const original = originals.get(row.id);
      const data = {
        nome: row.nome.trim(), estado: (row.estado || "PR").trim().toUpperCase(),
        observacao: row.observacao.trim() || null, ativo: Boolean(row.ativo),
      };
      if (data.nome !== original.nome || data.estado !== original.estado || (data.observacao || "") !== original.observacao) {
        await api.municipalities.update(row.id, data);
        changes += 1;
      }
      if (row.ativo !== original.ativo) {
        await api.municipalities.setStatus(row.id, row.ativo);
        changes += 1;
      }
    }
    notify(changes ? `Municípios atualizados: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) { state.options = null; await renderCurrentView(); }
  }, "Salvando...").catch((error) => notify(error.message, "error")));
}

function themeData(theme) {
  return {
    id: theme.id ?? null,
    nome: theme.nome || "",
    nome_normalizado: theme.nome_normalizado || "",
    ativo: theme.ativo !== false,
    descricao: theme.descricao || "",
    excluir: false,
  };
}

function keywordData(keyword) {
  return {
    id: keyword.id ?? null,
    tema_id: get(keyword, "tema_id") || keyword.tema?.id || null,
    tema: typeof keyword.tema === "object" ? keyword.tema.nome : keyword.tema || "",
    termo: keyword.termo || "",
    termo_normalizado: keyword.termo_normalizado || "",
    peso: Number(keyword.peso || 1),
    ativo: keyword.ativo !== false,
    observacao: keyword.observacao || "",
    excluir: false,
  };
}

async function renderThemesAndKeywords(signal) {
  const [themesPayload, keywordsPayload] = await Promise.all([
    api.themes.list({ signal }),
    api.keywords.list({}, { signal }),
  ]);
  const themes = asItems(themesPayload, "temas").map(themeData);
  const keywords = asItems(keywordsPayload, "palavras_chave", "palavras").map(keywordData);
  const host = element("div");
  const tabControl = tabs([
    { id: "temas", label: "Temas" },
    { id: "palavras", label: "Palavras-chave" },
  ], "temas", (tab) => {
    clear(host);
    if (tab === "temas") renderThemesGrid(host, themes);
    else renderKeywordsGrid(host, keywords, themes);
  });
  mount(
    pageHeader("Temas e palavras-chave", "Mantenha os termos que alimentam a validação de relevância."),
    tabControl.node,
    host,
  );
  renderThemesGrid(host, themes);
}

function renderThemesGrid(host, initialThemes) {
  const rows = initialThemes.map((item) => ({ ...item }));
  const originals = new Map(initialThemes.map((item) => [item.id, { ...item }]));
  const content = element("div");
  const draw = () => {
    clear(content);
    if (!rows.length) content.append(emptyState("Nenhum tema cadastrado."));
    else content.append(createTable({
      caption: "Marcar Excluir ou remover uma linha exclui o tema e suas palavras-chave vinculadas ao salvar.",
      rows,
      rowClass: (row) => row.excluir ? "selected" : "",
      columns: [
        { label: "ID", render: (row) => row.id || "Novo" },
        { label: "Excluir", render: (row) => tableCheckbox(row, "excluir", { label: `Excluir tema ${row.nome}` }) },
        { label: "Nome", render: (row) => tableText(row, "nome", { required: true }) },
        { label: "Nome normalizado", render: (row) => row.nome_normalizado || "Gerado ao salvar" },
        { label: "Ativo", render: (row) => tableCheckbox(row, "ativo") },
        { label: "Descrição", render: (row) => tableText(row, "descricao", { wide: true }) },
        { label: "Ações", render: (row) => button(row.id ? "Marcar exclusão" : "Descartar", {
          variant: row.id ? "warning" : "ghost", className: "small",
          onclick: () => {
            if (row.id) row.excluir = !row.excluir;
            else rows.splice(rows.indexOf(row), 1);
            draw();
          },
        }) },
      ],
    }));
  };
  const add = button("Adicionar tema", {
    onclick: () => { rows.push({ id: null, nome: "", nome_normalizado: "", ativo: true, descricao: "", excluir: false }); draw(); },
  });
  const save = button("Salvar tabela de temas", { variant: "primary" });
  save.addEventListener("click", () => withBusy(save, async () => {
    const deletions = rows.filter((row) => row.id && row.excluir);
    if (deletions.length && !await confirmAction(
      `Excluir ${deletions.length} tema(s)? As palavras-chave vinculadas também serão removidas.`,
      { title: "Excluir temas", confirmLabel: "Excluir" },
    )) return;
    let created = 0; let updated = 0; let removed = 0;
    for (const row of deletions) { await api.themes.remove(row.id); removed += 1; }
    for (const row of rows.filter((item) => !item.excluir)) {
      const data = { nome: row.nome.trim(), descricao: row.descricao.trim() || null, ativo: Boolean(row.ativo) };
      if (!row.id) {
        if (!data.nome && !data.descricao) continue;
        if (!data.nome) throw new ApiError("Tema sem nome na tabela.");
        await api.themes.create(data); created += 1;
      } else {
        const original = originals.get(row.id);
        if (data.nome !== original.nome || (data.descricao || "") !== original.descricao || data.ativo !== original.ativo) {
          await api.themes.update(row.id, data); updated += 1;
        }
      }
    }
    const total = created + updated + removed;
    notify(total ? `Temas salvos. Novos: ${created}; atualizados: ${updated}; excluídos: ${removed}.` : "Nenhuma alteração para salvar.", total ? "success" : "info");
    if (total) { state.options = null; await renderCurrentView(); }
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(panel("Temas", "Edite, adicione ou marque temas para exclusão.", [content], [add, save]));
  draw();
}

function renderKeywordsGrid(host, initialKeywords, themes) {
  const filterControl = select("tema_filtro", [
    { value: "", label: "Todos" },
    ...themes.map((theme) => ({ value: theme.nome, label: theme.nome })),
  ]);
  const rows = initialKeywords.map((item) => ({ ...item }));
  const originals = new Map(initialKeywords.map((item) => [item.id, { ...item }]));
  const content = element("div");
  const draw = () => {
    const visible = rows.filter((row) => !filterControl.value || row.tema === filterControl.value);
    clear(content);
    if (!visible.length) content.append(emptyState("Nenhuma palavra-chave para este tema."));
    else content.append(createTable({
      caption: "Digite o nome de um tema novo na coluna Tema para criá-lo automaticamente.",
      rows: visible,
      rowClass: (row) => row.excluir ? "selected" : "",
      columns: [
        { label: "ID", render: (row) => row.id || "Nova" },
        { label: "Excluir", render: (row) => tableCheckbox(row, "excluir", { label: `Excluir palavra ${row.termo}` }) },
        { label: "Tema", render: (row) => tableText(row, "tema", { required: true }) },
        { label: "Termo", render: (row) => tableText(row, "termo", { required: true }) },
        { label: "Termo normalizado", render: (row) => row.termo_normalizado || "Gerado ao salvar" },
        { label: "Peso", render: (row) => tableNumber(row, "peso", { min: 1 }) },
        { label: "Ativa", render: (row) => tableCheckbox(row, "ativo") },
        { label: "Observação", render: (row) => tableText(row, "observacao", { wide: true }) },
        { label: "Ações", render: (row) => button(row.id ? "Marcar exclusão" : "Descartar", {
          variant: row.id ? "warning" : "ghost", className: "small",
          onclick: () => {
            if (row.id) row.excluir = !row.excluir;
            else rows.splice(rows.indexOf(row), 1);
            draw();
          },
        }) },
      ],
    }));
  };
  filterControl.addEventListener("change", draw);
  const add = button("Adicionar palavra-chave", {
    onclick: () => {
      rows.push({
        id: null, tema: filterControl.value || themes[0]?.nome || "", termo: "",
        termo_normalizado: "", peso: 1, ativo: true, observacao: "", excluir: false,
      });
      draw();
    },
  });
  const save = button("Salvar tabela de palavras-chave", { variant: "primary" });
  save.addEventListener("click", () => withBusy(save, async () => {
    const deletions = rows.filter((row) => row.id && row.excluir);
    if (deletions.length && !await confirmAction(
      `Excluir ${deletions.length} palavra(s)-chave?`,
      { title: "Excluir palavras-chave", confirmLabel: "Excluir" },
    )) return;
    let created = 0; let updated = 0; let removed = 0;
    for (const row of deletions) { await api.keywords.remove(row.id); removed += 1; }
    for (const row of rows.filter((item) => !item.excluir)) {
      const data = {
        tema: row.tema.trim(), termo: row.termo.trim(), peso: Math.max(1, Number(row.peso || 1)),
        ativo: Boolean(row.ativo), observacao: row.observacao.trim() || null,
      };
      if (!row.id) {
        if (!data.tema && !data.termo && !data.observacao) continue;
        if (!data.tema) throw new ApiError("Palavra-chave sem tema na tabela.");
        if (!data.termo) throw new ApiError("Palavra-chave sem termo na tabela.");
        await api.keywords.create(data); created += 1;
      } else {
        const original = originals.get(row.id);
        const changed = data.tema !== original.tema || data.termo !== original.termo
          || data.peso !== original.peso || data.ativo !== original.ativo
          || (data.observacao || "") !== original.observacao;
        if (changed) { await api.keywords.update(row.id, data); updated += 1; }
      }
    }
    const total = created + updated + removed;
    notify(total ? `Palavras-chave salvas. Novas: ${created}; atualizadas: ${updated}; excluídas: ${removed}.` : "Nenhuma alteração para salvar.", total ? "success" : "info");
    if (total) { state.options = null; await renderCurrentView(); }
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(panel("Palavras-chave", "Filtre por tema e mantenha os termos, pesos e observações.", [
    field("Filtrar por tema", filterControl, { className: "span-4" }), content,
  ], [add, save]));
  draw();
}

function newsData(item) {
  return {
    ...item,
    id: item.id,
    titulo: item.titulo || "",
    subtitulo: item.subtitulo || "",
    autor: item.autor || "",
    url: item.url || "",
    fonte: typeof item.fonte === "object" ? item.fonte?.nome || "" : item.fonte || item.fonte_nome || "",
    data: get(item, "data", "data_publicacao", "data_coleta", "created_at"),
    resumo: get(item, "resumo", "texto_resumo") || "",
    texto: get(item, "texto", "texto_completo", "texto_limpo") || "",
    score_relevancia: Number(get(item, "score_relevancia", "score") || 0),
    revisada: Boolean(item.revisada),
    irrelevante: Boolean(item.irrelevante || item.status === "processada_irrelevante"),
    municipios: toText(get(item, "municipios", "municipios_encontrados")),
    temas: toText(get(item, "temas", "temas_encontrados")),
    palavras_chave: toText(get(item, "palavras_chave", "palavras_chave_encontradas")),
    observacao: item.observacao || item.motivo || item.motivo_descarte || "",
    somente_leitura: Boolean(item.consulta_somente_leitura || item.somente_leitura || Number(item.id) < 0),
  };
}

async function renderValidation(signal) {
  const options = await getOptions();
  const host = element("div");
  let tabController = null;
  const loadTab = async (tab) => {
    tabController?.abort();
    const controller = new AbortController();
    tabController = controller;
    if (signal.aborted) controller.abort(signal.reason);
    else signal.addEventListener("abort", () => controller.abort(signal.reason), { once: true });
    await loadValidationTab(host, tab, options, controller.signal);
  };
  const control = tabs([
    { id: "pendentes", label: "A validar" },
    { id: "relevantes", label: "Notícias relevantes" },
    { id: "irrelevantes", label: "Notícias irrelevantes" },
    { id: "pesquisa", label: "Pesquisar" },
  ], "pendentes", loadTab);
  mount(
    pageHeader("Validar notícias", "Revise classificações, ajuste resultados e reclassifique textos."),
    control.node,
    host,
  );
  await loadTab("pendentes");
}

async function loadValidationTab(host, tab, options, signal) {
  clear(host).append(element("div", { className: "loading-state" }, [
    element("span", { className: "spinner", "aria-hidden": "true" }),
    element("span", { text: "Carregando resultados..." }),
  ]));
  try {
    if (tab === "pendentes") {
      const payload = await api.validation.pending({ limite: 5000, incluir_coberturas: true }, { signal });
      renderPendingValidation(host, asItems(payload, "noticias", "pendentes").map(newsData), signal);
    } else if (tab === "relevantes") {
      const payload = await api.validation.relevant({ limite: 500 }, { signal });
      renderRelevantValidation(host, asItems(payload, "noticias", "relevantes").map(newsData));
    } else if (tab === "irrelevantes") {
      const payload = await api.validation.irrelevant({}, { signal });
      renderIrrelevantValidation(host, asItems(payload, "textos", "irrelevantes").map(newsData));
    } else {
      renderSimpleValidationSearch(host, options, signal);
    }
  } catch (error) {
    if (signal.aborted) return;
    clear(host).append(errorState(error, button("Tentar novamente", {
      onclick: () => loadValidationTab(host, tab, options, signal),
    })));
  }
}

function renderPendingValidation(host, initialRows, signal) {
  clear(host);
  const rows = initialRows.map((row) => ({ ...row, selecionar: false }));
  const originals = new Map(rows.map((row) => [row.id, { ...row }]));
  const detailHost = element("div");
  let selectedId = null;
  const sortState = {};
  const pagination = {};
  const tableHost = element("div");
  const showCoverages = checkbox("exibir_coberturas", "Exibir coberturas repetidas");
  const groupingSummary = element("p", { role: "status" });
  const groupingPanel = element("div", { className: "button-row" }, [showCoverages, groupingSummary]);
  const draw = () => {
    clear(tableHost);
    const groups = new Set();
    const compact = rows.filter((row) => {
      const event = row.acontecimento || {};
      const root = event.principal_texto_id;
      if (!root) return true;
      const repeated = groups.has(root) || event.tem_revisada;
      groups.add(root);
      return !repeated;
    });
    const visible = showCoverages.querySelector("input").checked ? rows : compact;
    groupingSummary.textContent = `${rows.length} notícia(s); ${rows.length - compact.length} cobertura(s) repetida(s) reunida(s). As marcações são individuais.`;
    if (!visible.length) tableHost.append(emptyState("Nenhuma notícia aguardando validação nesta visualização. Use a opção acima para conferir coberturas repetidas."));
    else tableHost.append(createTable({
      caption: "Selecione uma notícia para carregar o detalhe. Revisada, irrelevante e score podem ser alterados na tabela.",
      rows: visible,
      sortState,
      pagination,
      rowClass: (row) => row.id === selectedId ? "selected" : "",
      columns: [
        { label: "ID", key: "id", render: (row) => `N-${row.id}` },
        { label: "Fato", key: "fato", sortValue: eventLabel, render: renderEventCell },
        { label: "Resumo", key: "resumo", cellClassName: "cell-long", render: (row) => row.resumo },
        { label: "Selecionar", render: (row) => {
          const radio = element("input", {
            type: "radio", name: "pending_selection", checked: row.id === selectedId,
            className: "table-check", "aria-label": `Selecionar notícia ${row.id}`,
          });
          radio.addEventListener("change", async () => {
            selectedId = row.id;
            draw();
            await loadInlineNewsDetail(detailHost, row.id, { allowIrrelevant: true, signal });
          });
          return radio;
        } },
        { label: "URL", key: "url", cellClassName: "cell-url", render: (row) => externalLink(row.url, row.url) },
        { label: "Revisada", key: "revisada", selectAll: true, render: (row) => tableCheckbox(row, "revisada") },
        { label: "Irrelevante", key: "irrelevante", selectAll: true, render: (row) => tableCheckbox(row, "irrelevante") },
        { label: "Score", key: "score_relevancia", render: (row) => row.score_relevancia },
        { label: "Municípios", key: "municipios", render: (row) => row.municipios },
        { label: "Temas", key: "temas", render: (row) => row.temas },
        { label: "Data", key: "data", sortValue: (row) => row.data ? new Date(row.data).getTime() : null, render: (row) => formatDate(row.data) },
        { label: "Fonte", key: "fonte", render: (row) => row.fonte },
      ],
    }));
  };
  showCoverages.addEventListener("change", () => { pagination.page = 1; draw(); });
  const save = button("Salvar alterações da tabela A validar", { variant: "primary" });
  save.addEventListener("click", () => withBusy(save, async () => {
    const toDiscard = rows.filter((row) => row.irrelevante && !originals.get(row.id)?.irrelevante);
    if (toDiscard.length && !await confirmAction(
      `Marcar ${toDiscard.length} notícia(s) como irrelevante(s)? Elas sairão da lista de relevantes, mas o texto será preservado.`,
      { title: "Marcar como irrelevante", confirmLabel: "Marcar" },
    )) return;
    let changes = 0;
    for (const row of rows) {
      const original = originals.get(row.id);
      if (row.irrelevante && !original.irrelevante) {
        await api.news.irrelevant(row.id); changes += 1; continue;
      }
      if (row.revisada !== original.revisada) {
        await api.news.update(row.id, { revisada: row.revisada });
        changes += 1;
      }
    }
    notify(changes ? `Alterações salvas: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) await renderCurrentView();
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  const saveBar = element("div", {
    className: "pending-save-bar", role: "group", "aria-label": "Salvar tabela A validar",
  }, [save]);
  host.append(element("div", { className: "pending-validation" }, [
    panel("A validar", `${rows.length} resultado(s).`, [groupingPanel, tableHost]), detailHost, saveBar,
  ]));
  draw();
  clear(detailHost).append(panel("Detalhar notícia", "Selecione uma linha da tabela acima.", [
    emptyState("Nenhuma notícia selecionada."),
  ]));
}

function renderRelevantValidation(host, initialRows) {
  clear(host);
  const rows = initialRows.map((row) => ({ ...row }));
  const originals = new Map(rows.map((row) => [row.id, { ...row }]));
  const save = button("Salvar alterações da tabela de relevantes", { variant: "primary" });
  const content = rows.length ? createTable({
    caption: "Subtítulo, URL, score, revisão e classificação podem ser alterados.",
    pagination: {},
    rows,
    columns: [
      { label: "ID", key: "id", render: (row) => `N-${row.id}` },
      { label: "Fato", key: "fato", sortValue: eventLabel, render: renderEventCell },
      { label: "Data", key: "data", sortValue: (row) => row.data ? new Date(row.data).getTime() : null, render: (row) => formatDate(row.data) },
      { label: "Fonte", key: "fonte", render: (row) => row.fonte },
      { label: "Subtítulo", key: "subtitulo", render: (row) => tableText(row, "subtitulo", { wide: true }) },
      { label: "Resumo", key: "resumo", cellClassName: "cell-long", render: (row) => row.resumo },
      { label: "URL", key: "url", render: (row) => tableText(row, "url", { wide: true, type: "url" }) },
      { label: "Score", key: "score_relevancia", render: (row) => tableNumber(row, "score_relevancia", { min: 0 }) },
      { label: "Revisada", key: "revisada", selectAll: true, render: (row) => tableCheckbox(row, "revisada") },
      { label: "Irrelevante", key: "irrelevante", selectAll: true, render: (row) => tableCheckbox(row, "irrelevante") },
      { label: "Municípios", key: "municipios", render: (row) => row.municipios },
      { label: "Temas", key: "temas", render: (row) => row.temas },
      { label: "Detalhe", render: (row) => button("Abrir", {
        className: "small", onclick: (event) => withBusy(event.currentTarget, () => showNewsDialog(row.id), "Abrindo...")
          .catch((error) => notify(error.message, "error")),
      }) },
    ],
  }) : emptyState("Nenhuma notícia relevante encontrada.");
  save.addEventListener("click", () => withBusy(save, async () => {
    const toDiscard = rows.filter((row) => row.irrelevante && !originals.get(row.id).irrelevante);
    if (toDiscard.length && !await confirmAction(
      `Marcar ${toDiscard.length} notícia(s) como irrelevante(s)?`,
      { title: "Marcar como irrelevante", confirmLabel: "Marcar" },
    )) return;
    let changes = 0;
    for (const row of rows) {
      const original = originals.get(row.id);
      if (row.irrelevante && !original.irrelevante) {
        await api.news.irrelevant(row.id); changes += 1; continue;
      }
      const data = {
        subtitulo: row.subtitulo.trim(), url: row.url.trim(),
        score_relevancia: row.score_relevancia, revisada: row.revisada,
      };
      if (data.subtitulo !== original.subtitulo || data.url !== original.url
          || data.score_relevancia !== original.score_relevancia || data.revisada !== original.revisada) {
        await api.news.update(row.id, data); changes += 1;
      }
    }
    notify(changes ? `Alterações salvas: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) await renderCurrentView();
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(panel("Notícias relevantes", `${rows.length} resultado(s).`, [content], rows.length ? [save] : []));
}

function renderIrrelevantValidation(host, initialRows) {
  clear(host);
  const rows = initialRows.map((row) => ({ ...row, irrelevante: true }));
  const save = button("Salvar alterações da tabela de irrelevantes", { variant: "primary" });
  const content = rows.length ? createTable({
    caption: "Desmarque Irrelevante para devolver o texto à fila de validação.",
    pagination: {},
    rows,
    columns: [
      { label: "ID", key: "id", render: (row) => row.id },
      { label: "Data", key: "data", sortValue: (row) => row.data ? new Date(row.data).getTime() : null, render: (row) => formatDate(row.data) },
      { label: "Fonte", key: "fonte", render: (row) => row.fonte },
      { label: "Subtítulo", key: "subtitulo", render: (row) => row.subtitulo || row.titulo },
      { label: "Resumo", key: "resumo", cellClassName: "cell-long", render: (row) => row.resumo },
      { label: "URL", key: "url", cellClassName: "cell-url", render: (row) => externalLink(row.url, row.url) },
      { label: "Irrelevante", key: "irrelevante", selectAll: true, render: (row) => tableCheckbox(row, "irrelevante") },
      { label: "Motivo", key: "observacao", render: (row) => row.observacao },
    ],
  }) : emptyState("Nenhum texto classificado como irrelevante.");
  save.addEventListener("click", () => withBusy(save, async () => {
    const restore = rows.filter((row) => !row.irrelevante);
    let changes = 0;
    for (const row of restore) { await api.validation.reclassify(row.id); changes += 1; }
    notify(changes ? `Notícias devolvidas para validação: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) await renderCurrentView();
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(panel("Notícias irrelevantes", `${rows.length} resultado(s).`, [content], rows.length ? [save] : []));
}

function externalLink(url, label = "Abrir") {
  if (!url || !/^https?:\/\//i.test(url)) return element("span", { text: url || "" });
  return element("a", { href: url, target: "_blank", rel: "noopener", text: label || url });
}

function simpleFilterForm(options, { includeFormat = false } = {}) {
  const sources = optionItems(options, "fontes", "sources");
  const municipalities = optionItems(options, "municipios", "municipalities");
  const themes = optionItems(options, "temas", "themes");
  const keywords = optionItems(options, "palavras_chave", "palavras", "keywords");
  const form = element("form", { className: "form-grid" }, [
    field("Fonte", select("fonte_id", optionsForSelect(sources), { placeholder: "Todas" }), { className: "span-3" }),
    field("Município", select("municipio", municipalities.map((item) => ({ value: item.nome, label: item.nome })), { placeholder: "Todos" }), { className: "span-3" }),
    field("Tema", select("tema", themes.map((item) => ({ value: item.nome, label: item.nome })), { placeholder: "Todos" }), { className: "span-3" }),
    field("Palavra-chave", select("palavra_chave", keywords.map((item) => {
      const themeName = typeof item.tema === "string" ? item.tema : item.tema?.nome;
      return { value: item.termo, label: `${item.termo}${themeName ? ` (${themeName})` : ""}` };
    }), { placeholder: "Todas" }), { className: "span-3" }),
    element("div", { className: "field span-3" }, [checkbox("somente_nao_revisadas", "Somente não revisadas")]),
    element("div", { className: "field span-3" }, [checkbox("usar_periodo", "Filtrar por período")]),
    field("Data inicial", input("data_inicio", { type: "date", disabled: true }), { className: "span-2" }),
    field("Data final", input("data_fim", { type: "date", disabled: true }), { className: "span-2" }),
    field("Limite", input("limite", { type: "number", min: 1, max: 5000, value: 100 }), { className: "span-2" }),
  ]);
  if (includeFormat) {
    form.append(field("Formato", select("formato", ["csv", "json", "html"], { value: "csv" }), { className: "span-3" }));
  }
  const period = form.elements.usar_periodo;
  const syncPeriod = () => {
    form.elements.data_inicio.disabled = !period.checked;
    form.elements.data_fim.disabled = !period.checked;
    if (!period.checked) { form.elements.data_inicio.value = ""; form.elements.data_fim.value = ""; }
  };
  period.addEventListener("change", syncPeriod);
  syncPeriod();
  return form;
}

function normalizeSimpleFilters(data) {
  const filters = { ...data };
  delete filters.usar_periodo;
  delete filters.somente_nao_revisadas;
  if (data.somente_nao_revisadas) filters.revisada = false;
  if (!data.data_inicio) delete filters.data_inicio;
  if (!data.data_fim) delete filters.data_fim;
  return filters;
}

function renderSimpleValidationSearch(host, options, signal) {
  clear(host);
  const form = simpleFilterForm(options);
  const search = button("Pesquisar", { variant: "primary", type: "submit" });
  const clearButton = button("Limpar filtros", { type: "reset" });
  form.append(element("div", { className: "field span-12 button-row end" }, [clearButton, search]));
  const resultHost = element("div", {}, [alertBox("Informe os filtros e clique em Pesquisar.")]);
  form.addEventListener("reset", () => window.setTimeout(() => {
    form.elements.data_inicio.disabled = true;
    form.elements.data_fim.disabled = true;
    clear(resultHost).append(alertBox("Informe os filtros e clique em Pesquisar."));
  }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    withBusy(search, async () => {
      clear(resultHost).append(element("div", { className: "loading-state" }, [element("span", { className: "spinner" }), "Pesquisando..."]));
      const filters = normalizeSimpleFilters(formDataObject(form));
      const payload = await api.news.search(filters, { signal });
      const rows = normalizeNewsResponse(payload).items.map(newsData);
      clear(resultHost).append(
        element("p", { text: `Total de resultados: ${rows.length}` }),
        renderReadOnlyNewsTable(rows, { pagination: {} }),
      );
    }, "Pesquisando...").catch((error) => clear(resultHost).append(errorState(error)));
  });
  host.append(panel("Pesquisar", "Esta tabela é somente leitura; use as outras abas para alterar classificações.", [form, resultHost]));
}

function renderReadOnlyNewsTable(rows, { pagination = null } = {}) {
  if (!rows.length) return emptyState("Nenhuma notícia encontrada.");
  return createTable({
    rows,
    pagination,
    columns: [
      { label: "ID", key: "id", render: (row) => row.id },
      { label: "Data", key: "data", sortValue: (row) => row.data ? new Date(row.data).getTime() : null, render: (row) => formatDate(row.data) },
      { label: "Fonte", key: "fonte", render: (row) => row.fonte },
      { label: "Subtítulo", key: "subtitulo", render: (row) => row.subtitulo },
      { label: "Resumo", key: "resumo", cellClassName: "cell-long", render: (row) => row.resumo },
      { label: "URL", key: "url", cellClassName: "cell-url", render: (row) => externalLink(row.url, row.url) },
      { label: "Score", key: "score_relevancia", render: (row) => row.score_relevancia },
      { label: "Revisada", key: "revisada", render: (row) => boolText(row.revisada) },
      { label: "Municípios", key: "municipios", render: (row) => row.municipios },
      { label: "Temas", key: "temas", render: (row) => row.temas },
      { label: "Detalhe", render: (row) => row.id > 0 ? button("Abrir", {
        className: "small", onclick: (event) => withBusy(event.currentTarget, () => showNewsDialog(row.id), "Abrindo...")
          .catch((error) => notify(error.message, "error")),
      }) : badge("Somente leitura", "warning") },
    ],
  });
}

async function loadInlineNewsDetail(host, id, { allowIrrelevant = false, signal } = {}) {
  clear(host).append(element("div", { className: "loading-state" }, [element("span", { className: "spinner" }), "Carregando detalhe..."]));
  try {
    const detail = newsData(await api.news.detail(id, { signal }));
    clear(host).append(panel("Detalhar notícia", "Revise o texto e os dados antes de classificar.", [
      renderNewsDetail(detail, { editable: true, allowIrrelevant }),
    ]));
  } catch (error) {
    if (!signal?.aborted) clear(host).append(errorState(error));
  }
}

function eventLabel(row) {
  const event = row.acontecimento;
  if (!event?.texto_id) return "";
  const labels = { sugestao: "Possível mesmo fato", desdobramento: "Possível desdobramento", separada: "Separada manualmente" };
  if (event.coberturas <= 1 && !labels[event.tipo]) return "";
  return labels[event.tipo] || `${event.coberturas} coberturas do mesmo fato`;
}

function renderEventCell(row) {
  const event = row.acontecimento;
  const label = eventLabel(row);
  if (!label) return "—";
  if (event.tipo === "separada") return label;
  return button(label, {
    className: "small", title: event.motivo || "Consultar todas as fontes deste fato",
    onclick: (e) => withBusy(e.currentTarget, () => showEventDialog(event.texto_id), "Abrindo...")
      .catch((error) => notify(error.message, "error")),
  });
}

async function showEventDialog(textId) {
  const payload = await api.validation.event(textId);
  const items = asItems(payload);
  const separated = new Set();
  dom.detailTitle.textContent = "Validar fato";
  const representative = select("representante_acontecimento", items.map((item) => ({
    value: String(item.texto_id), label: `${item.fonte || "Fonte"} — ${item.titulo || `Texto ${item.texto_id}`}`,
  })), { placeholder: "Selecione a notícia que aparecerá nas revisadas", value: payload.representante_texto_id ? String(payload.representante_texto_id) : "" });
  const summary = element("p", { role: "status" });
  const review = button("Marcar como revisada", { variant: "primary" });
  const discard = button("Marcar como irrelevante", { variant: "danger" });
  const cards = element("div");
  clear(dom.detailBody).append(
    panel("Decisão sobre o fato", "Ao salvar, todas as notícias não separadas serão confirmadas como o mesmo fato. Fechar a janela sem salvar não altera nada.", [
      field("Notícia que aparecerá na página de notícias revisadas", representative), summary,
    ], [review, discard]),
    cards,
  );
  const sync = () => {
    for (const option of representative.options) option.disabled = separated.has(Number(option.value));
    if (separated.has(Number(representative.value))) representative.value = "";
    const count = items.length - separated.size;
    summary.textContent = `${count} notícia(s) incluída(s); ${separated.size} separada(s). Revisar marcará todas as incluídas como revisadas e exibirá somente a escolhida. Marcar como irrelevante descartará todas as incluídas.`;
    review.disabled = !count || !representative.value;
    discard.disabled = !count;
  };
  representative.addEventListener("change", sync);
  const save = async (acao, control) => withBusy(control, async () => {
    const count = items.length - separated.size;
    if (!await confirmAction(acao === "irrelevante"
      ? `Marcar as ${count} notícias incluídas como irrelevantes? As separadas não serão descartadas. Salve antes eventuais edições na tabela, pois a página será recarregada.`
      : `Marcar as ${count} notícias incluídas como revisadas e publicar somente a escolhida? Salve antes eventuais edições na tabela, pois a página será recarregada.`,
      { title: acao === "irrelevante" ? "Descartar fato" : "Revisar fato", confirmLabel: "Salvar decisão" })) return;
    review.disabled = true;
    discard.disabled = true;
    try {
      await api.validation.decideEvent(textId, {
        acao, textos_ids: items.map((item) => item.texto_id), separados_ids: [...separated],
        representante_texto_id: acao === "revisada" ? Number(representative.value) : null,
      });
      closeDialog(dom.detailDialog);
      await renderCurrentView();
      notify(acao === "revisada" ? "Fato revisado. Apenas a notícia escolhida aparecerá nas revisadas." : "Todas as notícias incluídas foram marcadas como irrelevantes.", "success");
    } finally { sync(); }
  }).catch((error) => notify(error.message, "error"));
  review.addEventListener("click", () => save("revisada", review));
  discard.addEventListener("click", () => save("irrelevante", discard));
  for (const item of items) {
    const separation = checkbox(`separar_${item.texto_id}`, "Separar deste fato");
    separation.addEventListener("change", () => {
      if (separation.querySelector("input").checked) separated.add(item.texto_id);
      else separated.delete(item.texto_id);
      card.classList.toggle("event-separated", separated.has(item.texto_id));
      sync();
    });
    const card = panel(item.titulo || `Texto ${item.texto_id}`, `${item.fonte || "Fonte"} · ${formatDate(item.data_publicacao)}${item.revisada ? " · Revisada" : ""}`, [
      separation,
      externalLink(item.url, "Abrir publicação original"),
      item.motivo ? element("p", { text: item.motivo }) : null,
      element("details", { className: "inline-details" }, [
        element("summary", { text: "Ler texto preservado" }),
        element("div", { className: "news-full-text", text: item.texto || "Texto indisponível." }),
      ]),
    ].filter(Boolean));
    cards.append(card);
  }
  sync();
  showDialog(dom.detailDialog);
}

async function showNewsDialog(id) {
  const detail = newsData(await api.news.detail(id));
  dom.detailTitle.textContent = detail.titulo || `Notícia #${id}`;
  clear(dom.detailBody).append(renderNewsDetail(detail, { editable: !detail.somente_leitura }));
  showDialog(dom.detailDialog);
}

function renderNewsDetail(detail, {
  editable = false,
  allowIrrelevant = false,
  separateObservation = false,
  terms = [],
} = {}) {
  const wrapper = element("div");
  wrapper.append(
    element("div", { className: "detail-grid" }, [
      detailItem("Fonte", detail.fonte),
      detailItem("Tipo", get(detail, "tipo_fonte", "tipo") || ""),
      detailItem("Órgão oficial", get(detail, "orgao_oficial", "orgao") || ""),
      detailItem("Autor", detail.autor),
      detailItem("Publicação", formatDate(get(detail, "data_publicacao", "data"))),
      detailItem("Coleta", formatDate(detail.data_coleta)),
      detailItem("Score", detail.score_relevancia),
      detailItem("Revisada", boolText(detail.revisada)),
      detailItem("Municípios", detail.municipios),
      detailItem("Temas", detail.temas),
      detailItem("Palavras-chave", detail.palavras_chave),
    ]),
    detail.url ? element("p", {}, [element("strong", { text: "URL: " }), externalLink(detail.url, detail.url)]) : null,
    element("h3", { text: "Resumo" }),
    element("p", { className: "news-summary" }, [highlightedText(detail.resumo, terms)]),
    element("details", { className: "inline-details", open: false }, [
      element("summary", { text: "Texto completo" }),
      element("div", { className: "news-full-text mt-1" }, [highlightedText(detail.texto, terms)]),
    ]),
  );
  const occurrences = asItems(get(detail, "ocorrencias", "occurrences"));
  if (occurrences.length) {
    wrapper.append(element("h3", { text: "Ocorrências" }), createTable({
      rows: occurrences,
      columns: [
        { label: "Tipo", render: (row) => get(row, "tipo_ocorrencia", "tipo") || "" },
        { label: "Termo", render: (row) => row.termo || "" },
        { label: "Normalizado", render: (row) => row.termo_normalizado || "" },
        { label: "Tema", render: (row) => row.tema || "" },
        { label: "Município", render: (row) => row.municipio || "" },
        { label: "Peso", render: (row) => row.peso || 0 },
      ],
    }));
  }
  if (editable && detail.id > 0) {
    const observation = textarea("observacao", { value: detail.observacao, rows: 4 });
    const review = button(
      separateObservation ? "Marcar como revisada" : "Marcar como revisada / atualizar observação",
      { variant: "primary" },
    );
    review.addEventListener("click", () => withBusy(review, async () => {
      await api.news.review(detail.id, { revisada: true, observacao: observation.value || null });
      notify("Notícia atualizada.", "success");
      closeDialog(dom.detailDialog);
      await renderCurrentView();
    }, "Salvando...").catch((error) => notify(error.message, "error")));
    const actions = [review];
    if (separateObservation) {
      const saveObservation = button("Atualizar observação");
      saveObservation.addEventListener("click", () => withBusy(saveObservation, async () => {
        await api.news.review(detail.id, {
          revisada: Boolean(detail.revisada),
          observacao: observation.value || null,
        });
        notify("Observação atualizada.", "success");
        await renderCurrentView();
      }, "Salvando...").catch((error) => notify(error.message, "error")));
      actions.push(saveObservation);
    }
    if (allowIrrelevant) {
      const discard = button("Marcar como irrelevante", { variant: "danger" });
      discard.addEventListener("click", async () => {
        if (!await confirmAction(
          "Marcar esta notícia como irrelevante? O texto será preservado para consulta e reclassificação.",
          { title: "Marcar como irrelevante", confirmLabel: "Marcar" },
        )) return;
        withBusy(discard, async () => {
          await api.news.irrelevant(detail.id);
          notify("Notícia marcada como irrelevante.", "success");
          closeDialog(dom.detailDialog);
          await renderCurrentView();
        }, "Salvando...").catch((error) => notify(error.message, "error"));
      });
      actions.push(discard);
    }
    wrapper.append(field("Observação", observation, { className: "span-12" }), element("div", { className: "button-row end mt-2" }, actions));
  } else if (detail.somente_leitura) {
    wrapper.append(alertBox("Este resultado foi marcado como irrelevante e está disponível apenas para consulta.", "warning"));
  }
  return wrapper;
}

function advancedFilterForm(options, url) {
  const params = url.searchParams;
  const sources = optionItems(options, "fontes_ativas", "active_sources", "fontes", "sources");
  const municipalities = optionItems(options, "municipios_ativos", "active_municipalities", "municipios", "municipalities");
  const themes = optionItems(options, "temas_ativos", "active_themes", "temas", "themes");
  const keywords = optionItems(options, "palavras_chave_ativas", "active_keywords", "palavras_chave", "palavras", "keywords");
  const sourceTypes = optionItems(options, "tipos_fonte", "source_types");
  const agencies = optionItems(options, "orgaos", "orgaos_oficiais", "agencies");
  const form = element("form", { className: "form-grid", id: "advanced-search-form" }, [
    field("Texto livre", input("texto_livre", { value: params.get("texto_livre") || "" }), { className: "span-4" }),
    field("Fonte", select("fonte_id", optionsForSelect(sources), {
      placeholder: "Todas", value: params.get("fonte_id") || "",
    }), { className: "span-4" }),
    field("Município", select("municipio", municipalities.map((item) => ({ value: item.nome, label: item.nome })), {
      placeholder: "Todos", value: params.get("municipio") || "",
    }), { className: "span-4" }),
    field("Tipo de fonte", select("tipo_fonte", optionsForSelect(sourceTypes), {
      placeholder: "Todos", value: params.get("tipo_fonte") || "",
    }), { className: "span-4" }),
    field("Tema", select("tema", themes.map((item) => ({ value: item.nome, label: item.nome })), {
      placeholder: "Todos", value: params.get("tema") || "",
    }), { className: "span-4" }),
    field("Score mínimo", input("score_minimo", {
      type: "number", min: 0, max: 1000, step: 1, value: params.get("score_minimo") || 0,
    }), { className: "span-4" }),
    field("Órgão oficial", select("orgao_oficial", optionsForSelect(agencies), {
      placeholder: "Todos", value: params.get("orgao_oficial") || "",
    }), { className: "span-4" }),
    field("Palavra-chave", select("palavra_chave", keywords.map((item) => {
      const themeName = typeof item.tema === "string" ? item.tema : item.tema?.nome;
      return {
        value: item.termo, label: `${item.termo}${themeName ? ` (${themeName})` : ""}`,
      };
    }), { placeholder: "Todas", value: params.get("palavra_chave") || "" }), { className: "span-4" }),
    field("Revisão", select("revisada", [
      { value: "", label: "Todas" },
      { value: "true", label: "Revisadas" },
      { value: "false", label: "Não revisadas" },
    ], { value: params.get("revisada") || "" }), { className: "span-4" }),
    element("div", { className: "field span-3" }, [checkbox("usar_periodo", "Filtrar por período", {
      checked: Boolean(params.get("data_inicio") || params.get("data_fim")),
    })]),
    field("Data inicial", input("data_inicio", { type: "date", value: params.get("data_inicio") || "" }), { className: "span-3" }),
    field("Data final", input("data_fim", { type: "date", value: params.get("data_fim") || "" }), { className: "span-3" }),
    field("Limite de resultados", input("limite", {
      type: "number", min: 1, max: 5000, step: 10, value: params.get("limite") || 100,
    }), { className: "span-3" }),
  ]);
  const syncPeriod = () => {
    const enabled = form.elements.usar_periodo.checked;
    form.elements.data_inicio.disabled = !enabled;
    form.elements.data_fim.disabled = !enabled;
    if (!enabled) { form.elements.data_inicio.value = ""; form.elements.data_fim.value = ""; }
  };
  form.elements.usar_periodo.addEventListener("change", syncPeriod);
  syncPeriod();
  return form;
}

function advancedFiltersFromForm(form) {
  const data = formDataObject(form);
  delete data.usar_periodo;
  Object.keys(data).forEach((key) => {
    if (data[key] === "" || data[key] === null) delete data[key];
  });
  if (data.revisada === "true") data.revisada = true;
  else if (data.revisada === "false") data.revisada = false;
  data.incluir_irrelevantes = true;
  return data;
}

function writeSearchUrl(filters) {
  const url = new URL(window.location.href);
  url.search = "";
  url.searchParams.set("view", "consulta");
  url.searchParams.set("pesquisar", "1");
  Object.entries(filters).forEach(([key, value]) => {
    if (key !== "incluir_irrelevantes" && value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  });
  history.pushState({}, "", url);
}

async function renderAdvancedSearch(signal) {
  const options = await getOptions();
  const url = new URL(window.location.href);
  const form = advancedFilterForm(options, url);
  const searchButton = button("Pesquisar", { variant: "primary", type: "submit" });
  const resetButton = button("Limpar filtros", { type: "button" });
  form.append(element("div", { className: "field span-12 button-row end" }, [resetButton, searchButton]));
  const resultHost = element("div");
  resetButton.addEventListener("click", () => navigate("consulta", {}, { replace: true }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const filters = advancedFiltersFromForm(form);
    writeSearchUrl(filters);
    executeAdvancedSearch(resultHost, filters, signal, searchButton);
  });
  mount(
    pageHeader("Painel de consulta", "Pesquise notícias relevantes e irrelevantes com filtros compartilháveis pela URL."),
    panel("Filtros", "Os filtros ativos permanecem no endereço da página.", [form]),
    resultHost,
  );
  if (url.searchParams.get("pesquisar") === "1") {
    await executeAdvancedSearch(resultHost, advancedFiltersFromForm(form), signal, searchButton);
  } else {
    resultHost.append(alertBox("Informe os filtros e clique em Pesquisar."));
  }
}

async function executeAdvancedSearch(host, filters, signal, control) {
  clear(host).append(element("div", { className: "loading-state" }, [element("span", { className: "spinner" }), "Consultando notícias..."]));
  setBusy(control, true, "Pesquisando...");
  try {
    const payload = await api.news.search({ ...filters, incluir_texto: true }, { signal });
    const normalized = normalizeNewsResponse(payload);
    const rows = normalized.items.map(newsData);
    renderAdvancedResults(host, rows, normalized.statistics, filters, signal);
  } catch (error) {
    if (!signal.aborted) clear(host).append(errorState(error));
  } finally {
    setBusy(control, false);
  }
}

function renderAdvancedResults(host, rows, statistics, filters, signal) {
  clear(host);
  const metrics = element("section", { className: "metrics-grid", "aria-label": "Resumo dos resultados" }, [
    metricCard("Resultados", get(statistics, "total_resultados", "total") ?? rows.length),
    metricCard("Revisadas", statistics?.revisadas ?? rows.filter((row) => row.revisada).length),
    metricCard("Não revisadas", statistics?.nao_revisadas ?? rows.filter((row) => !row.revisada).length),
    metricCard("Score médio", statistics?.score_medio ?? 0),
  ]);
  const rankings = element("section", { className: "rankings-grid", "aria-label": "Rankings" }, [
    rankingCard("Fontes", statistics?.por_fonte),
    rankingCard("Tipos de fonte", statistics?.por_tipo_fonte),
    rankingCard("Municípios", statistics?.por_municipio),
    rankingCard("Temas", statistics?.por_tema),
    rankingCard("Palavras-chave", statistics?.por_palavra_chave),
    rankingCard("Órgãos oficiais", statistics?.por_orgao_oficial),
  ]);
  const resultContent = element("div");
  const modeTable = button("Tabela", { className: "small" });
  const modeCards = button("Cards", { className: "small" });
  const segmentedControl = element("div", { className: "segmented", role: "group", "aria-label": "Modo de visualização" }, [modeTable, modeCards]);
  const drawTable = () => {
    modeTable.classList.add("active"); modeTable.setAttribute("aria-pressed", "true");
    modeCards.classList.remove("active"); modeCards.setAttribute("aria-pressed", "false");
    renderAdvancedTable(resultContent, rows);
  };
  const drawCards = () => {
    modeCards.classList.add("active"); modeCards.setAttribute("aria-pressed", "true");
    modeTable.classList.remove("active"); modeTable.setAttribute("aria-pressed", "false");
    renderAdvancedCards(resultContent, rows, filters.texto_livre);
  };
  modeTable.addEventListener("click", drawTable);
  modeCards.addEventListener("click", drawCards);

  const detailSection = renderAdvancedDetailSection(rows, filters.texto_livre);
  const exports = renderResultExports(rows, filters);
  host.append(
    metrics,
    rankings,
    panel("Resultados", `${rows.length} notícia(s) encontrada(s).`, [resultContent], [segmentedControl]),
    detailSection,
    exports,
  );
  drawTable();
}

function renderAdvancedTable(host, initialRows) {
  clear(host);
  if (!initialRows.length) {
    host.append(emptyState("Nenhuma notícia encontrada para os filtros informados."));
    return;
  }
  const rows = initialRows.map((row) => ({ ...row }));
  const originals = new Map(rows.map((row) => [row.id, { ...row }]));
  const readOnly = rows.some((row) => row.somente_leitura);
  const columns = [
    { label: "ID", render: (row) => row.id },
    { label: "Fonte", render: (row) => row.fonte },
    { label: "Título", render: (row) => readOnly ? row.titulo : tableText(row, "titulo", { wide: true }) },
    { label: "Subtítulo", render: (row) => readOnly ? row.subtitulo : tableText(row, "subtitulo", { wide: true }) },
    { label: "Autor", render: (row) => readOnly ? row.autor : tableText(row, "autor") },
    { label: "Data", render: (row) => formatDate(row.data) },
    { label: "Municípios", render: (row) => row.municipios },
    { label: "Temas", render: (row) => row.temas },
    { label: "Score", render: (row) => readOnly ? row.score_relevancia : tableNumber(row, "score_relevancia", { min: 0 }) },
    { label: "Revisada", render: (row) => readOnly ? boolText(row.revisada) : tableCheckbox(row, "revisada") },
    { label: "URL", render: (row) => readOnly ? externalLink(row.url, row.url) : tableText(row, "url", { wide: true, type: "url" }) },
    { label: "Resumo", cellClassName: "cell-long", render: (row) => row.resumo },
    { label: "Observação", render: (row) => readOnly ? row.observacao : tableText(row, "observacao", { wide: true }) },
  ];
  host.append(createTable({ rows, columns }));
  if (readOnly) {
    host.prepend(alertBox("Resultados com notícias irrelevantes são exibidos em modo somente leitura.", "warning"));
    return;
  }
  const save = button("Salvar alterações da tabela de resultados", { variant: "primary" });
  save.addEventListener("click", () => withBusy(save, async () => {
    let changes = 0;
    for (const row of rows) {
      const original = originals.get(row.id);
      const data = {
        titulo: row.titulo.trim(), subtitulo: row.subtitulo.trim(), autor: row.autor.trim(),
        url: row.url.trim(), score_relevancia: row.score_relevancia,
        revisada: row.revisada, observacao: row.observacao.trim(),
      };
      const changed = Object.entries(data).some(([key, value]) => value !== (original[key] ?? ""));
      if (changed) { await api.news.update(row.id, data); changes += 1; }
    }
    notify(changes ? `Notícias atualizadas: ${changes}.` : "Nenhuma alteração para salvar.", changes ? "success" : "info");
    if (changes) await renderCurrentView();
  }, "Salvando...").catch((error) => notify(error.message, "error")));
  host.append(element("div", { className: "button-row end mt-2" }, [save]));
}

function renderAdvancedCards(host, rows, freeText = "") {
  clear(host);
  if (!rows.length) return host.append(emptyState("Nenhuma notícia encontrada."));
  const freeTerms = String(freeText || "").split(/\s+/).filter((term) => term.length >= 3);
  rows.forEach((row) => {
    const details = element("details", { className: "news-card" }, [
      element("summary", { text: `${row.id} - ${row.titulo || `Notícia ${row.id}`} [${row.fonte}]` }),
      element("div", { className: "news-card-body" }, [renderNewsDetail(row, {
        editable: false,
        terms: [...freeTerms, row.municipios, row.temas, row.palavras_chave],
      })]),
    ]);
    host.append(details);
  });
}

function renderAdvancedDetailSection(rows, freeText = "") {
  if (!rows.length) return panel("Detalhamento e revisão", "Nenhum resultado disponível.", [emptyState("Faça outra pesquisa para detalhar uma notícia.")]);
  const selector = select("selected_news", rows.map((row) => ({
    value: row.id, label: `${row.id} - ${row.titulo || row.subtitulo || "Sem título"}`,
  })));
  const content = element("div");
  const draw = () => {
    const row = rows.find((item) => String(item.id) === selector.value) || rows[0];
    const terms = [freeText, row.municipios, row.temas, row.palavras_chave];
    clear(content).append(renderNewsDetail(row, {
      editable: !row.somente_leitura,
      separateObservation: true,
      terms,
    }));
  };
  selector.addEventListener("change", draw);
  const section = panel("Detalhamento e revisão", "Selecione uma notícia para ler e revisar.", [
    field("Notícia selecionada", selector, { className: "span-12" }), content,
  ]);
  draw();
  return section;
}

function renderResultExports(rows, filters) {
  if (!rows.length) return panel("Exportação dos resultados", "Não há resultados para exportar.", [emptyState("Altere os filtros e pesquise novamente.")]);
  const actions = element("div", { className: "grid-3" });
  ["csv", "json", "html"].forEach((format) => {
    const save = button(`Exportar ${format.toUpperCase()}`);
    const download = button(`Baixar ${format.toUpperCase()}`, { variant: "primary" });
    save.addEventListener("click", () => performExport(save, format, filters, true, false));
    download.addEventListener("click", () => performExport(download, format, filters, false, true));
    actions.append(element("div", { className: "panel" }, [
      element("h3", { text: format.toUpperCase() }),
      element("div", { className: "button-row mobile-stack" }, [save, download]),
    ]));
  });
  return panel("Exportação dos resultados", "Gere o arquivo no servidor ou baixe exatamente os resultados filtrados.", [actions]);
}

async function performExport(control, format, filters, salvar, download) {
  return withBusy(control, async () => {
    const result = await exportBlob({ formato: format, filtros: filters, salvar });
    if (download) {
      downloadBlob(result.blob, result.filename);
      notify(`Download ${format.toUpperCase()} preparado.`, "success");
    } else {
      notify(result.savedName ? `Arquivo gerado: ${result.savedName}` : `Arquivo ${format.toUpperCase()} gerado no servidor.`, "success");
    }
  }, salvar ? "Gerando..." : "Baixando...").catch((error) => notify(error.message, "error"));
}

async function renderExports(signal) {
  const options = await getOptions();
  const form = simpleFilterForm(options, { includeFormat: true });
  const save = button("Exportar", { variant: "primary", type: "submit" });
  const download = button("Baixar arquivo", { type: "button" });
  const status = element("div");
  form.append(element("div", { className: "field span-12 button-row end" }, [download, save]));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = formDataObject(form);
    const format = data.formato;
    delete data.formato;
    performExport(save, format, normalizeSimpleFilters(data), true, false);
  });
  download.addEventListener("click", () => {
    const data = formDataObject(form);
    const format = data.formato;
    delete data.formato;
    performExport(download, format, normalizeSimpleFilters(data), false, true);
  });
  mount(
    pageHeader("Exportações", "Gere arquivos CSV, JSON ou HTML usando os serviços originais do sistema."),
    panel("Filtros e formato", "O conteúdo e a estrutura dos arquivos são produzidos pelo backend Python.", [form, status]),
  );
}

async function renderDirectDetail(signal) {
  const url = new URL(window.location.href);
  const id = Number(url.searchParams.get("id") || 0);
  const idInput = input("id", { type: "number", min: 1, step: 1, value: id || 1, required: true });
  const form = element("form", { className: "form-grid" }, [
    field("ID da notícia", idInput, { className: "span-4" }),
  ]);
  const load = button("Carregar notícia", { variant: "primary", type: "submit" });
  form.append(element("div", { className: "field span-8 button-row" }, [load]));
  const content = element("div");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    navigate("detalhe", { id: Number(idInput.value) }, { replace: false });
  });
  mount(
    pageHeader("Detalhar notícia", "Acesso direto por ID para consulta, revisão e observação."),
    panel("Localizar notícia", "Informe o identificador numérico.", [form]),
    content,
  );
  if (!id) {
    content.append(alertBox("Informe um ID e clique em Carregar notícia."));
    return;
  }
  try {
    const detail = newsData(await api.news.detail(id, { signal }));
    content.append(panel(detail.titulo || "Notícia sem título", `ID ${id}`, [renderNewsDetail(detail, { editable: true })]));
  } catch (error) {
    content.append(errorState(error));
  }
}

async function renderHelp() {
  const flow = element("ol", {}, [
    element("li", { text: "Coletar links das fontes ativas." }),
    element("li", { text: "Extrair os textos das URLs coletadas." }),
    element("li", { text: "Validar relevância com municípios, temas e palavras-chave ativos." }),
    element("li", { text: "Revisar, consultar ou exportar notícias." }),
  ]);
  const commands = element("pre", { className: "log-viewer", text: [
    "python web_server.py",
    "python -m cli.monitor_cli coletar-links --fonte \"CGN\"",
    "python -m cli.monitor_cli extrair-textos --fonte \"CGN\" --limite 10",
    "python -m cli.monitor_cli validar-relevancia --fonte \"CGN\" --limite 10",
    "python -m cli.monitor_cli listar-noticias --limite 20",
    "python -m cli.monitor_cli exportar-noticias --formato csv",
  ].join("\n") });
  mount(
    pageHeader("Ajuda", "Referência rápida do fluxo operacional."),
    panel("Como o monitor funciona", "O sistema coleta URLs, extrai conteúdo e preserva somente os resultados processados pelas regras Python.", [flow]),
    panel("Comandos CLI", "As operações também permanecem disponíveis no terminal.", [commands]),
    alertBox("Use a coleta com moderação. Falhas TLS/SSL ou de disponibilidade são registradas nos logs e o fluxo continua com as demais fontes.", "warning"),
  );
}

function bindShellEvents() {
  document.querySelector("#main-nav").addEventListener("click", (event) => {
    const control = event.target.closest("[data-view]");
    if (control) navigate(control.dataset.view);
  });
  dom.cadastrosToggle.addEventListener("click", () => {
    const open = dom.cadastrosToggle.getAttribute("aria-expanded") === "true";
    dom.cadastrosToggle.setAttribute("aria-expanded", String(!open));
    dom.cadastrosMenu.hidden = open;
  });
  dom.menuButton.addEventListener("click", () => {
    if (dom.sidebar.classList.contains("open")) closeMobileMenu();
    else openMobileMenu();
  });
  dom.backdrop.addEventListener("click", closeMobileMenu);
  window.addEventListener("popstate", renderCurrentView);
  window.addEventListener("api:unauthorized", () => showLogin("Sua sessão expirou. Entre novamente."));
  window.addEventListener("online", () => setConnected(true));
  window.addEventListener("offline", () => setConnected(false));
  document.addEventListener("click", (event) => {
    const close = event.target.closest("[data-close-dialog]");
    if (close) closeDialog(document.querySelector(`#${CSS.escape(close.dataset.closeDialog)}`));
  });
  for (const dialog of document.querySelectorAll("dialog")) {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeDialog(dialog);
    });
  }
}

function bindAuthEvents() {
  dom.loginForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!dom.loginForm.reportValidity()) return;
    const submit = dom.loginForm.querySelector('[type="submit"]');
    dom.loginError.hidden = true;
    withBusy(submit, async () => {
      const data = formDataObject(dom.loginForm);
      const result = await api.auth.login(data.usuario, data.senha);
      showApp(get(result, "usuario", "username") || data.usuario);
      dom.loginForm.reset();
      await renderCurrentView();
    }, "Entrando...").catch((error) => {
      dom.loginError.textContent = error.message;
      dom.loginError.hidden = false;
    });
  });
  dom.logout.addEventListener("click", () => withBusy(dom.logout, async () => {
    await api.auth.logout();
    state.options = null;
    showLogin();
  }, "Saindo...").catch((error) => notify(error.message, "error")));
}

async function bootstrap() {
  bindShellEvents();
  bindAuthEvents();
  try {
    const status = await api.auth.status();
    const enabled = Boolean(get(status, "enabled", "habilitada", "auth_enabled"));
    const authenticated = Boolean(get(status, "authenticated", "autenticado", "logged_in"));
    dom.logout.hidden = !enabled;
    if (enabled && !authenticated) {
      showLogin();
      return;
    }
    let user = get(status, "usuario", "username", "user") || "";
    if (!user && enabled) {
      try {
        const me = await api.auth.me();
        user = get(me, "usuario", "username", "user") || "";
      } catch { /* status autenticado continua suficiente */ }
    }
    showApp(user);
    const current = currentUrlView();
    if (!new URL(window.location.href).searchParams.has("view")) {
      navigate(current, {}, { replace: true });
    } else await renderCurrentView();
  } catch (error) {
    setConnected(false);
    showLogin(error.message);
  }
}

bootstrap();
