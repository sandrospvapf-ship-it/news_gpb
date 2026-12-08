const nodeTypes = new Set([Node.ELEMENT_NODE, Node.TEXT_NODE, Node.DOCUMENT_FRAGMENT_NODE]);

let nextId = 0;

// Identificadores locais da interface tamb?m funcionam em HTTP na rede local.
export function uniqueId() {
  nextId += 1;
  return `monitor-${nextId}`;
}

export function element(tag, attributes = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "className") node.className = String(value);
    else if (key === "text") node.textContent = String(value);
    else if (key === "dataset") {
      for (const [dataKey, dataValue] of Object.entries(value)) {
        node.dataset[dataKey] = String(dataValue);
      }
    } else if (key === "style") {
      for (const [styleKey, styleValue] of Object.entries(value)) {
        node.style[styleKey] = styleValue;
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (key in node && !key.startsWith("aria-")) {
      try { node[key] = value; } catch { node.setAttribute(key, String(value)); }
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  append(node, children);
  return node;
}

export function append(parent, children) {
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child === undefined || child === null || child === false) continue;
    if (child instanceof Node && nodeTypes.has(child.nodeType)) parent.append(child);
    else parent.append(document.createTextNode(String(child)));
  }
  return parent;
}

export function clear(node) {
  node.replaceChildren();
  return node;
}

export function pageHeader(title, description = "", actions = []) {
  const heading = element("div", {}, [
    element("p", { className: "eyebrow", text: "Monitor Notícias" }),
    element("h1", { text: title, tabindex: "-1" }),
  ]);
  if (description) heading.append(element("p", { text: description }));
  return element("header", { className: "page-header" }, [
    heading,
    actions.length ? element("div", { className: "page-actions" }, actions) : null,
  ]);
}

export function panel(title, description = "", content = [], actions = []) {
  const header = element("div", { className: "panel-header" }, [
    element("div", {}, [
      element("h2", { text: title }),
      description ? element("p", { text: description }) : null,
    ]),
    actions.length ? element("div", { className: "button-row" }, actions) : null,
  ]);
  return element("section", { className: "panel" }, [header, ...content]);
}

export function button(label, {
  variant = "secondary",
  type = "button",
  className = "",
  ...attributes
} = {}) {
  return element("button", {
    type,
    className: `button ${variant} ${className}`.trim(),
    text: label,
    ...attributes,
  });
}

export function iconButton(label, symbol, attributes = {}) {
  return element("button", {
    type: "button",
    className: "icon-button",
    "aria-label": label,
    text: symbol,
    ...attributes,
  });
}

export function field(labelText, control, {
  className = "",
  help = "",
} = {}) {
  if (!control.id) control.id = `field-${uniqueId()}`;
  const wrapper = element("div", { className: `field ${className}`.trim() }, [
    element("label", { htmlFor: control.id, text: labelText }),
    control,
  ]);
  if (help) wrapper.append(element("p", { className: "help-text", text: help }));
  return wrapper;
}

export function input(name, {
  type = "text",
  value = "",
  id = "",
  ...attributes
} = {}) {
  return element("input", { name, type, value: value ?? "", id, ...attributes });
}

export function textarea(name, { value = "", id = "", ...attributes } = {}) {
  const control = element("textarea", { name, id, ...attributes });
  control.value = value ?? "";
  return control;
}

export function select(name, options, {
  value = "",
  id = "",
  placeholder = "",
  ...attributes
} = {}) {
  const control = element("select", { name, id, ...attributes });
  if (placeholder) {
    control.append(element("option", { value: "", text: placeholder }));
  }
  for (const option of options || []) {
    const normalized = typeof option === "object"
      ? option
      : { value: option, label: option };
    control.append(element("option", {
      value: normalized.value ?? normalized.id ?? "",
      text: normalized.label ?? normalized.nome ?? normalized.termo ?? "",
      disabled: Boolean(normalized.disabled),
    }));
  }
  control.value = value === null || value === undefined ? "" : String(value);
  return control;
}

export function checkbox(name, labelText, {
  checked = false,
  disabled = false,
  value = "true",
  id = "",
  className = "check-field",
} = {}) {
  const control = element("input", {
    id: id || `check-${uniqueId()}`,
    name,
    type: "checkbox",
    value,
    checked,
    disabled,
  });
  return element("label", { className }, [control, element("span", { text: labelText })]);
}

export function formDataObject(form) {
  const data = {};
  for (const control of form.elements) {
    if (!control.name || control.disabled) continue;
    if (control.type === "checkbox") data[control.name] = control.checked;
    else if (control.type === "number") {
      data[control.name] = control.value === "" ? null : Number(control.value);
    } else data[control.name] = control.value;
  }
  return data;
}

export function formatDate(value, { dateOnly = false } = {}) {
  if (!value) return "";
  if (typeof value === "string" && /^\d{2}\/\d{2}\/\d{4}/.test(value)) return value;
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return String(value);
  return new Intl.DateTimeFormat("pt-BR", dateOnly
    ? { dateStyle: "short" }
    : { dateStyle: "short", timeStyle: "short" }).format(date);
}

export function formatNumber(value) {
  const number = Number(value ?? 0);
  return Number.isFinite(number) ? new Intl.NumberFormat("pt-BR").format(number) : String(value ?? "");
}

export function boolText(value) {
  return value ? "Sim" : "Não";
}

export function toText(value) {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) {
    return value.map((item) => typeof item === "object"
      ? item.nome || item.termo || item.termo_encontrado || ""
      : String(item)).filter(Boolean).join(", ");
  }
  if (typeof value === "object") {
    return Object.entries(value)
      .filter(([, content]) => Array.isArray(content) ? content.length : Boolean(content))
      .map(([key]) => key)
      .join(", ");
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    if ((trimmed.startsWith("[") || trimmed.startsWith("{"))) {
      try { return toText(JSON.parse(trimmed)); } catch { return value; }
    }
  }
  return String(value);
}

export function get(object, ...keys) {
  for (const key of keys) {
    if (object && object[key] !== undefined && object[key] !== null) return object[key];
  }
  return undefined;
}

export function asItems(payload, ...keys) {
  if (Array.isArray(payload)) return payload;
  for (const key of keys) {
    if (Array.isArray(payload?.[key])) return payload[key];
  }
  if (Array.isArray(payload?.items)) return payload.items;
  if (Array.isArray(payload?.resultados)) return payload.resultados;
  return [];
}

export function alertBox(message, type = "info") {
  return element("div", { className: `alert ${type}`, role: type === "error" ? "alert" : "status", text: message });
}

export function emptyState(message, action = null) {
  return element("div", { className: "empty-state" }, [
    element("p", { text: message }),
    action,
  ]);
}

export function errorState(error, retry = null) {
  return element("div", { className: "error-state", role: "alert" }, [
    element("div", {}, [
      element("strong", { text: "Não foi possível carregar esta área." }),
      element("p", { text: error?.message || String(error) }),
    ]),
    retry,
  ]);
}

export function metricCard(label, value) {
  return element("article", { className: "metric-card" }, [
    element("span", { text: label }),
    element("strong", { text: formatNumber(value) }),
  ]);
}

export function badge(text, type = "") {
  return element("span", { className: `badge ${type}`.trim(), text });
}

export function createTable({ columns, rows, rowClass, caption = "", sortState = {}, pagination = null }) {
  const table = element("table", { className: "data-table" });
  const headRow = element("tr");
  const headers = [];
  const bulkCheckboxes = [];
  let selectingAll = false;
  const collator = new Intl.Collator("pt-BR", { numeric: true, sensitivity: "base" });
  let entries = [];
  let visibleEntries = [];
  const pageState = pagination;
  if (pageState) {
    pageState.pageSize ||= 50;
    pageState.page ||= 1;
  }
  const paginationHost = element("nav", { className: "table-pagination", "aria-label": "Paginação de notícias" });
  const renderPage = () => {
    const pageCount = pageState ? Math.max(1, Math.ceil(entries.length / pageState.pageSize)) : 1;
    if (pageState) pageState.page = Math.max(1, Math.min(pageState.page, pageCount));
    const start = pageState ? (pageState.page - 1) * pageState.pageSize : 0;
    visibleEntries = pageState ? entries.slice(start, start + pageState.pageSize) : entries;
    body.replaceChildren(...visibleEntries.map((entry) => entry.tr));
    bulkCheckboxes.forEach((sync) => sync());
    if (!pageState) return;
    const size = select("noticias_por_pagina", [10, 25, 50, 100, 200].map((value) => ({ value, label: String(value) })), { value: String(pageState.pageSize) });
    size.addEventListener("change", () => {
      pageState.pageSize = Number(size.value);
      pageState.page = 1;
      renderPage();
    });
    paginationHost.replaceChildren(
      field("Notícias por página", size),
      element("span", { role: "status", text: `${entries.length ? start + 1 : 0}–${start + visibleEntries.length} de ${entries.length} notícias · Página ${pageState.page} de ${pageCount}` }),
      button("Anterior", { disabled: pageState.page === 1, onclick: () => { pageState.page -= 1; renderPage(); } }),
      button("Próxima", { disabled: pageState.page === pageCount, onclick: () => { pageState.page += 1; renderPage(); } }),
    );
  };
  const sortBy = (column, toggle = true) => {
    sortState.direction = toggle && sortState.key === column.key && sortState.direction === "ascending"
      ? "descending" : toggle ? "ascending" : sortState.direction;
    sortState.key = column.key;
    const value = (entry) => column.sortValue ? column.sortValue(entry.row) : entry.row[column.key];
    entries.sort((a, b) => {
      const left = value(a);
      const right = value(b);
      const missing = (item) => item === null || item === undefined || item === "" || (typeof item === "number" && Number.isNaN(item));
      if (missing(left) || missing(right)) return Number(missing(left)) - Number(missing(right)) || a.index - b.index;
      const compared = typeof left === "number" && typeof right === "number"
        ? left - right : typeof left === "boolean" && typeof right === "boolean"
          ? Number(left) - Number(right) : collator.compare(toText(left), toText(right));
      return (sortState.direction === "descending" ? -compared : compared) || a.index - b.index;
    });
    if (pageState && toggle) pageState.page = 1;
    renderPage();
    headers.forEach(({ column: item, th, indicator, control }) => {
      const active = item.key === sortState.key;
      th.setAttribute("aria-sort", active ? sortState.direction : "none");
      indicator.textContent = active ? (sortState.direction === "ascending" ? "▲" : "▼") : "↕";
      control.setAttribute("aria-label", `Ordenar por ${item.label} em ordem ${active && sortState.direction === "ascending" ? "decrescente" : "crescente"}`);
    });
  };
  for (const [columnIndex, column] of columns.entries()) {
    const th = element("th", {
      scope: "col",
      className: column.className || "",
    });
    if (column.key) {
      const indicator = element("span", { "aria-hidden": "true", text: "↕" });
      const control = element("button", {
        type: "button", className: "table-sort-button",
        "aria-label": `Ordenar por ${column.label} em ordem crescente`,
        onclick: () => sortBy(column),
      }, [column.label, indicator]);
      th.setAttribute("aria-sort", "none");
      th.append(control);
      headers.push({ column, th, indicator, control });
    } else th.textContent = column.label;
    if (column.selectAll) {
      const control = element("input", {
        type: "checkbox", className: "table-check",
        "aria-label": `Selecionar todas: ${column.label}`,
      });
      const cells = () => visibleEntries.map(({ tr }) => tr.children[columnIndex]
        .querySelector('input[type="checkbox"]')).filter((input) => input && !input.disabled);
      const sync = () => {
        const inputs = cells();
        const checked = inputs.filter((input) => input.checked).length;
        control.disabled = !inputs.length;
        control.checked = inputs.length > 0 && checked === inputs.length;
        control.indeterminate = checked > 0 && checked < inputs.length;
      };
      control.addEventListener("change", () => {
        const checked = control.checked;
        selectingAll = true;
        try {
          for (const input of cells()) {
            input.checked = checked;
            input.dispatchEvent(new Event("change", { bubbles: true }));
          }
        } finally {
          selectingAll = false;
          bulkCheckboxes.forEach((sync) => sync());
        }
      });
      bulkCheckboxes.push(sync);
      th.append(element("label", { className: "table-select-all" }, [control, "Selecionar todas"]));
    }
    headRow.append(th);
  }
  table.append(element("thead", {}, [headRow]));
  const body = element("tbody");
  rows.forEach((row, index) => {
    const tr = element("tr", {
      className: typeof rowClass === "function" ? rowClass(row, index) : "",
      dataset: row?.id !== undefined ? { id: row.id } : {},
    });
    columns.forEach((column) => {
      const value = typeof column.render === "function"
        ? column.render(row, index, tr)
        : row[column.key];
      tr.append(element("td", { className: column.cellClassName || "" }, [
        value instanceof Node ? value : document.createTextNode(toText(value)),
      ]));
    });
    body.append(tr);
    entries.push({ row, index, tr });
  });
  table.append(body);
  body.addEventListener("change", () => {
    if (!selectingAll) bulkCheckboxes.forEach((sync) => sync());
  });
  const initialSort = columns.find((column) => column.key && column.key === sortState.key);
  if (initialSort) sortBy(initialSort, false);
  else renderPage();
  return element("div", {}, [
    caption ? element("p", { className: "table-caption", text: caption }) : null,
    pageState ? paginationHost : null,
    element("div", { className: "table-wrap" }, [table]),
  ]);
}

export function tabs(items, initial, onChange) {
  const tabList = element("div", { className: "tabs", role: "tablist" });
  const buttons = new Map();
  let active = initial || items[0]?.id;

  const activate = (id, invoke = true) => {
    active = id;
    for (const [itemId, control] of buttons) {
      control.setAttribute("aria-selected", String(itemId === id));
      control.tabIndex = itemId === id ? 0 : -1;
    }
    if (invoke) onChange?.(id);
  };

  items.forEach((item, index) => {
    const control = element("button", {
      type: "button",
      role: "tab",
      className: "tab-button",
      text: item.label,
      "aria-selected": String(item.id === active),
      tabindex: item.id === active ? 0 : -1,
      onclick: () => activate(item.id),
      onkeydown: (event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const current = items.findIndex((entry) => entry.id === active);
        const next = event.key === "Home" ? 0
          : event.key === "End" ? items.length - 1
            : (current + (event.key === "ArrowRight" ? 1 : -1) + items.length) % items.length;
        activate(items[next].id);
        buttons.get(items[next].id)?.focus();
      },
    });
    buttons.set(item.id, control);
    tabList.append(control);
  });
  return { node: tabList, activate, get active() { return active; } };
}

export function setBusy(control, busy, label = "Processando...") {
  if (!control) return;
  if (busy) {
    if (!control.dataset.originalLabel) control.dataset.originalLabel = control.textContent;
    control.disabled = true;
    control.setAttribute("aria-busy", "true");
    control.textContent = label;
  } else {
    control.disabled = false;
    control.removeAttribute("aria-busy");
    if (control.dataset.originalLabel) {
      control.textContent = control.dataset.originalLabel;
      delete control.dataset.originalLabel;
    }
  }
}

export async function withBusy(control, task, label) {
  if (control?.disabled) return undefined;
  setBusy(control, true, label);
  try { return await task(); }
  finally { setBusy(control, false); }
}

export function notify(message, type = "info", timeout = 5000) {
  const region = document.querySelector("#toast-region");
  if (!region) return;
  const toast = element("div", {
    className: `toast ${type}`,
    role: type === "error" ? "alert" : "status",
    text: message,
  });
  region.append(toast);
  window.setTimeout(() => toast.remove(), timeout);
}

export function confirmAction(message, { title = "Confirmar ação", confirmLabel = "Confirmar" } = {}) {
  const dialog = document.querySelector("#confirm-dialog");
  const titleNode = dialog.querySelector("#confirm-dialog-title");
  const messageNode = dialog.querySelector("#confirm-dialog-message");
  const action = dialog.querySelector("#confirm-dialog-action");
  titleNode.textContent = title;
  messageNode.textContent = message;
  action.textContent = confirmLabel;
  dialog.showModal();
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      action.removeEventListener("click", accept);
      dialog.removeEventListener("close", cancel);
      if (dialog.open) dialog.close();
      resolve(value);
    };
    const accept = () => finish(true);
    const cancel = () => finish(false);
    action.addEventListener("click", accept, { once: true });
    dialog.addEventListener("close", cancel, { once: true });
  });
}

export function showDialog(dialog) {
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
}

export function closeDialog(dialog) {
  if (dialog?.open && typeof dialog.close === "function") dialog.close();
  else dialog?.removeAttribute("open");
}

function normalizedTerms(terms) {
  return [...new Set((terms || [])
    .flatMap((value) => toText(value).split(","))
    .map((value) => value.trim())
    .filter((value) => value.length >= 2))]
    .sort((a, b) => b.length - a.length);
}

export function highlightedText(text, terms = []) {
  const fragment = document.createDocumentFragment();
  const source = String(text || "");
  const candidates = normalizedTerms(terms);
  if (!source || !candidates.length) {
    fragment.append(document.createTextNode(source));
    return fragment;
  }
  const escaped = candidates.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  let regex;
  try { regex = new RegExp(`(${escaped.join("|")})`, "giu"); }
  catch {
    fragment.append(document.createTextNode(source));
    return fragment;
  }
  let cursor = 0;
  for (const match of source.matchAll(regex)) {
    fragment.append(document.createTextNode(source.slice(cursor, match.index)));
    fragment.append(element("mark", { text: match[0] }));
    cursor = match.index + match[0].length;
  }
  fragment.append(document.createTextNode(source.slice(cursor)));
  return fragment;
}

export function debounce(callback, delay = 250) {
  let timer = 0;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => callback(...args), delay);
  };
}

export function jsonBlock(value) {
  return element("pre", {
    className: "json-view",
    text: JSON.stringify(value ?? {}, null, 2),
  });
}

export function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}
