/**
 * Cliente HTTP da interface.
 *
 * Contrato: respostas JSON usam {ok: true, data: ...}; erros usam
 * {ok: false, error: {code, message, details?}}. Downloads retornam blob com
 * Content-Disposition. Todas as chamadas enviam cookies same-origin.
 */

export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_error", details = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function createSignal(externalSignal, timeoutMs = 60000) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort("timeout"), timeoutMs);

  if (externalSignal) {
    if (externalSignal.aborted) controller.abort(externalSignal.reason);
    else externalSignal.addEventListener(
      "abort",
      () => controller.abort(externalSignal.reason),
      { once: true },
    );
  }

  return { signal: controller.signal, clear: () => window.clearTimeout(timeout) };
}

function messageFromPayload(payload, fallback) {
  return payload?.error?.message
    || payload?.message
    || payload?.detail
    || payload?.erro
    || fallback;
}

async function parseJsonSafely(response) {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return { message: text };
  }
}

export function unwrap(payload) {
  if (payload && payload.ok === false) {
    throw new ApiError(messageFromPayload(payload, "A operação não foi concluída."), {
      code: payload.error?.code,
      details: payload.error?.details,
    });
  }
  if (payload && payload.ok === true && Object.hasOwn(payload, "data")) {
    return payload.data;
  }
  return payload;
}

export async function request(path, {
  method = "GET",
  body,
  headers = {},
  signal,
  timeoutMs = 60000,
} = {}) {
  const timed = createSignal(signal, timeoutMs);
  const options = {
    method,
    credentials: "same-origin",
    headers: { Accept: "application/json", ...headers },
    signal: timed.signal,
  };

  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  try {
    const response = await fetch(path, options);
    const payload = await parseJsonSafely(response);
    if (!response.ok || payload?.ok === false) {
      const error = new ApiError(
        messageFromPayload(payload, `Falha HTTP ${response.status}.`),
        {
          status: response.status,
          code: payload?.error?.code || `http_${response.status}`,
          details: payload?.error?.details,
        },
      );
      if (response.status === 401) {
        window.dispatchEvent(new CustomEvent("api:unauthorized"));
      }
      throw error;
    }
    return unwrap(payload);
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (timed.signal.aborted) {
      throw new ApiError("A requisição demorou demais ou foi cancelada.", {
        code: "request_aborted",
      });
    }
    throw new ApiError("Não foi possível comunicar com o servidor.", {
      code: "network_error",
      details: String(error),
    });
  } finally {
    timed.clear();
  }
}

export function queryString(params = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      for (const item of value) query.append(key, String(item));
    } else {
      query.set(key, String(value));
    }
  }
  const serialized = query.toString();
  return serialized ? `?${serialized}` : "";
}

function filenameFromDisposition(value, fallback) {
  if (!value) return fallback;
  const encoded = value.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try { return decodeURIComponent(encoded); } catch { return encoded; }
  }
  return value.match(/filename="?([^";]+)"?/i)?.[1] || fallback;
}

export async function exportBlob({ formato, filtros = {}, salvar = false, signal } = {}) {
  const timed = createSignal(signal, 120000);
  try {
    const response = await fetch("/api/exportacoes", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "text/csv, application/json, text/html, application/octet-stream",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ formato, filtros, salvar }),
      signal: timed.signal,
    });
    if (!response.ok) {
      const payload = await parseJsonSafely(response);
      throw new ApiError(messageFromPayload(payload, `Falha HTTP ${response.status}.`), {
        status: response.status,
        code: payload?.error?.code || `http_${response.status}`,
        details: payload?.error?.details,
      });
    }
    const blob = await response.blob();
    return {
      blob,
      filename: filenameFromDisposition(
        response.headers.get("Content-Disposition"),
        `noticias_${salvar ? "exportadas" : "filtradas"}.${formato}`,
      ),
      savedName: response.headers.get("X-Export-Filename") || "",
    };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      timed.signal.aborted
        ? "A exportação demorou demais ou foi cancelada."
        : "Não foi possível gerar a exportação.",
      { code: timed.signal.aborted ? "request_aborted" : "network_error" },
    );
  } finally {
    timed.clear();
  }
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const get = (path, params, options) => request(`${path}${queryString(params)}`, options);
const post = (path, body, options) => request(path, { ...options, method: "POST", body });
const put = (path, body, options) => request(path, { ...options, method: "PUT", body });
const patch = (path, body, options) => request(path, { ...options, method: "PATCH", body });
const del = (path, options) => request(path, { ...options, method: "DELETE" });

export const api = {
  auth: {
    status: (options) => get("/api/auth/status", undefined, options),
    me: (options) => get("/api/auth/me", undefined, options),
    login: (usuario, senha, { ambiente = "streamlit", ...options } = {}) =>
      post("/api/auth/login", { usuario, senha, ambiente }, options),
    logout: (options) => post("/api/auth/logout", {}, options),
  },
  dashboard: (options) => get("/api/dashboard", undefined, options),
  options: (options) => get("/api/opcoes", undefined, options),

  sources: {
    list: (options) => get("/api/fontes", undefined, options),
    create: (data, options) => post("/api/fontes", data, options),
    update: (id, data, options) => put(`/api/fontes/${encodeURIComponent(id)}`, data, options),
    setStatus: (id, ativo, options) => patch(`/api/fontes/${encodeURIComponent(id)}/status`, { ativo }, options),
  },
  sourceTypes: {
    list: (options) => get("/api/tipos-fonte", undefined, options),
    create: (data, options) => post("/api/tipos-fonte", data, options),
    update: (id, data, options) => put(`/api/tipos-fonte/${encodeURIComponent(id)}`, data, options),
  },
  municipalities: {
    list: (params, options) => get("/api/municipios", params, options),
    create: (data, options) => post("/api/municipios", data, options),
    update: (id, data, options) => put(`/api/municipios/${encodeURIComponent(id)}`, data, options),
    setStatus: (id, ativo, options) => patch(`/api/municipios/${encodeURIComponent(id)}/status`, { ativo }, options),
  },
  themes: {
    list: (options) => get("/api/temas", undefined, options),
    create: (data, options) => post("/api/temas", data, options),
    update: (id, data, options) => put(`/api/temas/${encodeURIComponent(id)}`, data, options),
    remove: (id, options) => del(`/api/temas/${encodeURIComponent(id)}`, options),
  },
  keywords: {
    list: (params, options) => get("/api/palavras-chave", params, options),
    create: (data, options) => post("/api/palavras-chave", data, options),
    update: (id, data, options) => put(`/api/palavras-chave/${encodeURIComponent(id)}`, data, options),
    remove: (id, options) => del(`/api/palavras-chave/${encodeURIComponent(id)}`, options),
  },

  news: {
    search: (params, options) => get("/api/noticias", params, options),
    detail: (id, options) => get(`/api/noticias/${encodeURIComponent(id)}`, undefined, options),
    update: (id, data, options) => patch(`/api/noticias/${encodeURIComponent(id)}`, data, options),
    review: (id, data, options) => patch(`/api/noticias/${encodeURIComponent(id)}/revisao`, data, options),
    irrelevant: (id, options) => post(`/api/noticias/${encodeURIComponent(id)}/irrelevante`, {}, options),
  },
  validation: {
    decideEvent: (id, data, options) => post(`/api/textos/${encodeURIComponent(id)}/acontecimento/decisao`, data, options),
    event: (id, options) => get(`/api/textos/${encodeURIComponent(id)}/acontecimento`, undefined, options),
    separate: (id, options) => post(`/api/textos/${encodeURIComponent(id)}/acontecimento/separar`, {}, options),
    confirmEvent: (id, options) => post(`/api/textos/${encodeURIComponent(id)}/acontecimento/confirmar`, {}, options),
    pending: (params, options) => get("/api/validacao/pendentes", params, options),
    relevant: (params, options) => get("/api/validacao/relevantes", params, options),
    irrelevant: (params, options) => get("/api/validacao/irrelevantes", params, options),
    reclassify: (id, options) => post(`/api/textos/${encodeURIComponent(id)}/reclassificar`, {}, options),
  },

  scheduler: {
    config: (options) => get("/api/agendador/configuracao", undefined, options),
    updateConfig: (data, options) => put("/api/agendador/configuracao", data, options),
    status: (options) => get("/api/agendador/status", undefined, options),
    runs: (params, options) => get("/api/execucoes", params, options),
    run: (id, options) => get(`/api/execucoes/${encodeURIComponent(id)}`, undefined, options),
    logs: (params, options) => get("/api/logs", params, options),
    startManual: (data, options) => post("/api/monitoramento/jobs", data, options),
    job: (id, options) => get(`/api/monitoramento/jobs/${encodeURIComponent(id)}`, undefined, options),
    jobLogs: (id, params, options) => get(`/api/monitoramento/jobs/${encodeURIComponent(id)}/logs`, params, options),
  },

  reviewed: {
    list: (params, options) => get("/api/noticias-revisadas", params, options),
    detail: (slugOrId, options) => get(`/api/noticias-revisadas/${encodeURIComponent(slugOrId)}`, undefined, options),
    irrelevant: (id, options) => post(`/api/noticias-revisadas/${encodeURIComponent(id)}/irrelevante`, {}, options),
  },
};
