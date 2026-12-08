import { api } from "./api.js";

const form = document.querySelector("#public-login-form");
const errorNode = document.querySelector("#public-login-error");
const submit = document.querySelector("#public-login-submit");

function destination() {
  const requested = new URL(window.location.href).searchParams.get("next") || "";
  return /^\/noticias-revisadas(?:\/[a-z0-9-]+)?\/?$/i.test(requested)
    ? requested
    : "/noticias-revisadas";
}

function showError(message) {
  errorNode.textContent = message;
  errorNode.hidden = false;
}

const legacyError = new URL(window.location.href).searchParams.get("erro");
if (legacyError === "credenciais_invalidas") {
  showError("Usuário ou senha inválidos.");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorNode.hidden = true;
  if (!form.reportValidity()) return;
  const original = submit.textContent;
  submit.disabled = true;
  submit.textContent = "Entrando...";
  try {
    const data = new FormData(form);
    await api.auth.login(data.get("usuario"), data.get("senha"), { ambiente: "dynamic" });
    window.location.replace(destination());
  } catch (error) {
    showError(error.message || "Não foi possível entrar.");
    submit.disabled = false;
    submit.textContent = original;
    form.elements.senha.focus();
  }
});
