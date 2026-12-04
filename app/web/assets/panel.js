
"use strict";

const byId = (id) => document.getElementById(id);
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const statuses = { AGENDADO: "Agendado", CONCLUIDO: "Concluído", CANCELADO: "Cancelado", FALTOU: "Faltou" };
const weekdays = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];
const titles = { dashboard: "Visão geral", agenda: "Agenda", barbers: "Barbeiros", services: "Serviços", hours: "Expediente", contact: "Contato", reports: "Relatórios" };
const state = { csrf: "", admin: false, view: "dashboard", revision: 0 };

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, action, primary = false) {
  const node = element("button", label, primary ? "primary" : "");
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function message(node, text = "") {
  node.textContent = text;
  node.hidden = !text;
}

async function api(path, method = "GET", payload) {
  const headers = {};
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  if (state.csrf) headers["X-CSRF-Token"] = state.csrf;
  const response = await fetch("/api/panel" + path, {
    method, headers, body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  if (response.status === 204) return;
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 401 && !byId("login-form")) location.replace("/login");
    const detail = data.detail;
    const error = new Error(typeof detail === "string" ? detail : detail?.message || "Confira os campos informados.");
    error.alternatives = detail?.alternatives || [];
    throw error;
  }
  return data;
}

function dateValue(value) {
  return new Date(value + "T12:00:00Z");
}

function iso(value) {
  return value.toISOString().slice(0, 10);
}

function formatDate(value, options) {
  return new Intl.DateTimeFormat("pt-BR", { ...options, timeZone: "UTC" }).format(dateValue(value));
}

function monthOf(day, shift = 0) {
  const value = dateValue(day);
  value.setUTCDate(1);
  value.setUTCMonth(value.getUTCMonth() + shift);
  return iso(value);
}

function monthEnd(month) {
  const value = dateValue(monthOf(month, 1));
  value.setUTCDate(0);
  return iso(value);
}

function query(start, end) {
  return "?" + new URLSearchParams({ start, end });
}

function section(title) {
  const node = element("section", undefined, "section");
  if (title) node.append(element("h2", title));
  return node;
}

function entries(container, rows, render, empty) {
  const list = element("div", undefined, "entries");
  for (const row of rows) list.append(render(row));
  if (!rows.length) list.append(element("p", empty, "empty"));
  container.append(list);
}

function entry(title, lines, controls) {
  const wrapper = element("article", undefined, "entry");
  const text = element("div");
  text.append(element("strong", title));
  for (const line of lines) text.append(element("p", line));
  wrapper.append(text);
  if (controls) wrapper.append(controls);
  return wrapper;
}

function field(container, label, name, options = {}) {
  const wrapper = element("label", undefined, options.type === "checkbox" ? "check" : "");
  const input = element(options.choices ? "select" : "input");
  input.name = name;
  if (options.choices) {
    for (const [value, text] of options.choices) {
      const choice = element("option", text);
      choice.value = value;
      input.append(choice);
    }
  } else {
    input.type = options.type || "text";
    for (const key of ["min", "max", "step", "minLength", "maxLength", "autocomplete"]) {
      if (options[key] !== undefined) input[key] = options[key];
    }
  }
  if (options.type !== "checkbox") input.value = options.value ?? "";
  if (options.choices && options.value === undefined) input.selectedIndex = 0;
  input.required = options.required ?? true;
  input.checked = Boolean(options.checked);
  wrapper.append(label, input);
  container.append(wrapper);
  return input;
}

function editor(title, build, submit, onError) {
  const dialog = byId("editor");
  const form = byId("editor-form");
  const area = byId("fields");
  const error = byId("editor-error");
  const save = form.querySelector("[type=submit]");
  byId("editor-title").textContent = title;
  area.replaceChildren();
  message(error);
  build(area);
  form.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    message(error);
    try {
      await submit(Object.fromEntries(new FormData(form)));
      dialog.close();
      await render(state.view);
    } catch (failure) {
      message(error, failure.message);
      onError?.(failure);
    } finally {
      save.disabled = false;
    }
  };
  dialog.showModal();
}

function showMetrics(target, totals) {
  const labels = {
    total: "Agendamentos", scheduled: "Agendados", completed: "Concluídos",
    cancelled: "Cancelados", absent: "Faltas", revenue_cents: "Receita dos concluídos",
  };
  const grid = element("div", undefined, "metrics");
  for (const [key, value] of Object.entries(totals)) {
    const card = element("div", undefined, "metric");
    card.append(element("span", labels[key]), element("strong", key === "revenue_cents" ? money.format(value / 100) : value));
    grid.append(card);
  }
  target.append(grid);
}

async function dashboard(target) {
  const month = monthOf(state.today);
  const data = await api("/dashboard" + query(month, monthEnd(month)));
  target.append(element("p", formatDate(month, { month: "long", year: "numeric" })));
  showMetrics(target, data.totals);
  target.append(button("Abrir agenda", () => render("agenda"), true));
}

async function reports(target) {
  const box = section("Período");
  const form = element("form", undefined, "toolbar");
  field(form, "De", "start", { type: "date", value: state.reportStart || monthOf(state.today) });
  field(form, "Até", "end", { type: "date", value: state.reportEnd || state.today });
  form.append(element("button", "Consultar", "primary"));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    state.reportStart = form.elements.start.value;
    state.reportEnd = form.elements.end.value;
    render("reports");
  });
  box.append(form);
  target.append(box);
  try {
    const result = await api("/dashboard" + query(form.elements.start.value, form.elements.end.value));
    showMetrics(target, result.totals);
    const summary = section("Por barbeiro");
    entries(summary, result.barbers, (row) => entry(row.name, [
      row.total + " agendamentos · " + row.completed + " concluídos",
      money.format(row.revenue_cents / 100),
    ]), "Sem atendimentos no período.");
    target.append(summary);
  } catch (error) {
    box.append(element("p", error.message, "empty"));
  }
}

function appointmentCard(row) {
  const lines = [
    row.starts.slice(11, 16) + "–" + row.ends.slice(11, 16) + " · " + row.service_name,
    row.barber_name + " · " + statuses[row.status],
    row.customer_phone,
  ];
  const edit = row.status === "AGENDADO" ? button("Atualizar status", () => {
    editor("Atualizar status", (area) => field(area, "Status", "status", {
      choices: [["", "Selecione"], ...Object.entries(statuses).filter(([key]) => key !== "AGENDADO")],
    }), (data) => api("/appointments/" + encodeURIComponent(row.id) + "/status", "PATCH", data));
  }) : null;
  return entry(row.customer_name, lines, edit);
}

function appointmentEditor(barbers, services) {
  const suggestions = element("div");
  suggestions.setAttribute("aria-live", "polite");
  let startsAt;
  editor("Novo agendamento", (area) => {
    field(area, "Nome do cliente", "customer_name", { maxLength: 120 });
    field(area, "Telefone", "customer_phone", { type: "tel", maxLength: 30 });
    field(area, "Barbeiro", "barber_id", { choices: barbers.map((item) => [item.id, item.name]) });
    field(area, "Serviço", "service_id", { choices: services.map((item) => [item.id, item.name]) });
    startsAt = field(area, "Data e hora (São Paulo)", "starts_at", {
      type: "datetime-local", value: state.day + "T09:00",
    });
    for (const control of area.querySelectorAll("input, select")) {
      control.addEventListener("change", () => suggestions.replaceChildren());
    }
    area.append(suggestions);
  }, (data) => {
    suggestions.replaceChildren();
    return api("/appointments", "POST", data);
  }, (error) => {
    if (!error.alternatives.length) return;
    const choices = element("div", undefined, "toolbar");
    for (const alternative of error.alternatives) {
      const date = formatDate(alternative.slice(0, 10), { dateStyle: "short" });
      choices.append(button(date + " às " + alternative.slice(11, 16), () => {
        startsAt.value = alternative.slice(0, 16);
        startsAt.focus();
        suggestions.replaceChildren();
        message(byId("editor-error"));
      }));
    }
    suggestions.append(element("p", "Horários alternativos"), choices);
  });
}

async function agenda(target, actions) {
  const month = monthOf(state.day);
  const rows = await api("/appointments" + query(month, monthEnd(month)));
  const grouped = new Map();
  for (const row of rows) {
    const day = row.starts.slice(0, 10);
    if (!grouped.has(day)) grouped.set(day, []);
    grouped.get(day).push(row);
  }
  const box = section();
  const toolbar = element("div", undefined, "toolbar");
  const title = element("strong", formatDate(month, { month: "long", year: "numeric" }));
  const go = (day) => { state.day = day; render("agenda"); };
  toolbar.append(button("Anterior", () => go(monthOf(month, -1))), title,
    button("Próximo", () => go(monthOf(month, 1))));
  const grid = element("div", undefined, "calendar");
  for (const day of weekdays) grid.append(element("strong", day.slice(0, 3)));
  const blank = (dateValue(month).getUTCDay() + 6) % 7;
  for (let index = 0; index < blank; index += 1) grid.append(element("span"));
  const details = section();
  function select(date) {
    state.day = date;
    for (const control of grid.querySelectorAll("button")) {
      control.setAttribute("aria-pressed", String(control.dataset.date === date));
    }
    details.replaceChildren(element("h2", formatDate(date, { dateStyle: "long" })));
    entries(details, grouped.get(date) || [], appointmentCard, "Sem agendamentos neste dia.");
  }
  const last = dateValue(monthEnd(month)).getUTCDate();
  for (let number = 1; number <= last; number += 1) {
    const date = month.slice(0, 8) + String(number).padStart(2, "0");
    const count = grouped.get(date)?.length || 0;
    const control = button(number, () => select(date));
    control.dataset.date = date;
    control.setAttribute("aria-label", formatDate(date, { dateStyle: "long" }) + ", " + count + " agendamentos");
    if (date === state.today) control.setAttribute("aria-current", "date");
    if (count) control.append(element("small", count));
    grid.append(control);
  }
  box.append(toolbar, grid);
  target.append(box, details);
  select(state.day);
  if (state.admin) {
    const [barberList, serviceList] = await Promise.all([api("/barbers"), api("/services")]);
    const barbers = barberList.filter((item) => item.active);
    const services = serviceList.filter((item) => item.active && item.duration_minutes);
    if (barbers.length && services.length) {
      actions.append(button("Novo agendamento", () => appointmentEditor(barbers, services), true));
    } else {
      target.prepend(element("p", "Para agendar, é preciso ter um barbeiro ativo e um serviço ativo com duração definida.", "empty"));
    }
  }
}

async function catalog(target, actions, kind) {
  const isBarber = kind === "barbers";
  const label = isBarber ? "barbeiro" : "serviço";
  const path = "/" + kind;
  const rows = await api(path);
  function edit(item) {
    const current = item || {};
    editor((item ? "Editar " : "Cadastrar ") + label, (area) => {
      field(area, "Nome", "name", { value: current.name, maxLength: 120 });
      if (isBarber) {
        field(area, "Login", "login", { value: current.login, maxLength: 120, autocomplete: "off" });
        const passwordLabel = item?.has_password ? "Nova senha (opcional)" : "Senha inicial";
        field(area, passwordLabel, "password", {
          type: "password", minLength: 6, maxLength: 128, autocomplete: "new-password", required: !item,
        });
      } else {
        field(area, "Duração em minutos (opcional no catálogo)", "duration_minutes", {
          type: "number", min: 5, max: 720, value: current.duration_minutes, required: false,
        });
        field(area, "Preço em reais", "price", {
          type: "number", min: 0, max: 1000000, step: "0.01",
          value: item ? (current.price_cents / 100).toFixed(2) : "",
        });
      }
      field(area, "Ativo", "active", { type: "checkbox", checked: item ? current.active : true, required: false });
    }, (values) => {
      const data = { name: values.name, active: values.active === "on" };
      if (isBarber) {
        data.login = values.login;
        data.password = values.password || null;
      } else {
        data.duration_minutes = values.duration_minutes ? Number(values.duration_minutes) : null;
        data.price_cents = Math.round(Number(values.price) * 100);
      }
      return api(item ? path + "/" + encodeURIComponent(item.id) : path, item ? "PUT" : "POST", data);
    });
  }
  actions.append(button("Cadastrar " + label, () => edit(), true));
  entries(target, rows, (row) => {
    const lines = [
      isBarber ? row.login : money.format(row.price_cents / 100),
      row.active ? "Ativo" : "Inativo",
    ];
    if (isBarber && !row.has_password) lines.push("Acesso pendente de senha");
    if (!isBarber) lines.push(row.duration_minutes ? row.duration_minutes + " min" : "Duração não definida");
    return entry(row.name, lines, button("Editar", () => edit(row)));
  }, "Nenhum " + label + " cadastrado.");
}

async function contact(target, actions) {
  const { phone } = await api("/business-contact");
  const box = section("Telefone da barbearia");
  if (phone) {
    const link = element("a", phone);
    link.href = "tel:" + phone;
    box.append(link);
  } else {
    box.append(element("p", "Telefone ainda não configurado.", "empty"));
  }
  actions.append(button("Editar telefone", () => {
    editor("Telefone da barbearia", (area) => {
      field(area, "Telefone com código do país", "phone", { type: "tel", value: phone, maxLength: 16 });
    }, (data) => api("/business-contact", "PUT", data));
  }, true));
  target.append(box);
}

async function hours(target) {
  const rows = await api("/hours");
  const box = section("Horário de funcionamento");
  const form = element("form");
  const times = weekdays.slice(0, 6).map((name, weekday) => {
    const row = element("div", undefined, "hours-row");
    const current = rows.find((item) => item.weekday === weekday);
    const active = field(row, name, "active-" + weekday, { type: "checkbox", checked: current, required: false });
    const opens = field(row, "Abre", "opens-" + weekday, { type: "time", min: "09:00", max: "19:00", value: current?.opens || "09:00" });
    const closes = field(row, "Fecha", "closes-" + weekday, { type: "time", min: "09:00", max: "19:00", value: current?.closes || "19:00" });
    const toggle = () => { opens.disabled = closes.disabled = !active.checked; };
    active.addEventListener("change", toggle);
    toggle();
    form.append(row);
    return { active, opens, closes, weekday };
  });
  form.append(element("p", "Domingo fechado."));
  const controls = element("div", undefined, "buttons");
  const save = element("button", "Salvar expediente", "primary");
  const feedback = element("p");
  feedback.setAttribute("role", "status");
  controls.append(feedback, save);
  form.append(controls);
  box.append(form);
  target.append(box);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await api("/hours", "PUT", times.filter(({ active }) => active.checked).map(({ weekday, opens, closes }) => ({
        weekday, opens: opens.value, closes: closes.value,
      })));
      message(feedback, "Expediente salvo.");
    } catch (error) {
      message(feedback, error.message);
    } finally {
      save.disabled = false;
    }
  });
}

async function serviceCatalog(target, actions) {
  await catalog(target, actions, "services");
  const plans = await api("/subscription-plans");
  const box = section("Assinaturas");
  entries(box, plans, (plan) => entry(plan.name, [
    money.format(plan.monthly_price_cents / 100) + " por mês",
  ]), "Nenhuma assinatura cadastrada.");
  target.append(box);
}

const views = {
  dashboard, agenda, reports, hours, contact,
  barbers: (target, actions) => catalog(target, actions, "barbers"),
  services: serviceCatalog,
};

async function render(view) {
  state.view = view;
  const revision = ++state.revision;
  byId("title").textContent = titles[view];
  const content = byId("content");
  const actions = byId("actions");
  const pending = document.createDocumentFragment();
  const pendingActions = document.createDocumentFragment();
  actions.replaceChildren();
  content.replaceChildren(element("p", "Carregando…", "empty"));
  message(byId("notice"));
  for (const item of byId("menu").querySelectorAll("button")) {
    if (item.dataset.view === view) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  try {
    await views[view](pending, pendingActions);
    if (revision !== state.revision) return;
    content.replaceChildren(pending);
    actions.replaceChildren(pendingActions);
  } catch (error) {
    if (revision !== state.revision) return;
    content.replaceChildren();
    message(byId("notice"), error.message);
  }
}

function bindLogin(form) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector("[type=submit]");
    submit.disabled = true;
    try {
      await api("/login", "POST", Object.fromEntries(new FormData(form)));
      location.replace("/painel");
    } catch (error) {
      message(byId("login-error"), error.message);
      submit.disabled = false;
    }
  });
}

async function startPanel() {
  try {
    const user = await api("/me");
    state.csrf = user.csrf;
    state.admin = user.role === "ADMINISTRADOR";
    const settings = await api("/settings");
    state.today = state.day = settings.today;
    byId("person").textContent = user.name;
    byId("role").textContent = state.admin ? "Administrador" : "Barbeiro";
    for (const item of byId("menu").querySelectorAll("button")) {
      if (item.hasAttribute("data-admin")) item.hidden = !state.admin;
      item.addEventListener("click", () => render(item.dataset.view));
    }
    byId("menu").hidden = byId("account").hidden = false;
    byId("close-editor").addEventListener("click", () => byId("editor").close());
    byId("logout").addEventListener("click", async () => {
      try {
        await api("/logout", "POST");
        location.replace("/login");
      } catch (error) {
        message(byId("notice"), error.message);
      }
    });
    await render("dashboard");
  } catch (error) {
    message(byId("notice"), error.message);
  }
}

for (const logo of document.querySelectorAll(".brand-logo")) {
  const showLogo = () => { logo.hidden = !logo.naturalWidth; };
  if (logo.complete) showLogo();
  else logo.addEventListener("load", showLogo, { once: true });
}

const loginForm = byId("login-form");
if (loginForm) bindLogin(loginForm);
else startPanel();
