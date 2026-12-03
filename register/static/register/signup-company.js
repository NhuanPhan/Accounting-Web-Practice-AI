const signup = document.querySelector("[data-company-check]");
const username = signup.elements.namedItem("username");
const companyName = signup.querySelector("#id_workspace");
const invite = signup.querySelector("#id_invite");
const confirmedCompany = signup.querySelector("#id_confirm_company");
const confirmJoin = signup.querySelector("#id_confirm_join");
const confirmation = signup.querySelector("[data-join-confirmation]");
const message = signup.querySelector("[data-company-message]");
const createLabel = signup.querySelector("[data-create-label]");
const requestLabel = signup.querySelector("[data-request-label]");
const activationCode = signup.querySelector("[data-activation-code]");
const requestMode = document.querySelector("#request-company-code");
const requestForm = document.querySelector("#company-code-request-form");
const requestName = requestForm.elements.namedItem("request-workspace");
const requestFeedback = requestForm.querySelector("#request-company-feedback");
const requestButton = requestForm.querySelector("button[type=submit]");

function showCompany({ company, message: warning = "" } = {}) {
  confirmedCompany.value = company ?? "";
  confirmation.hidden = !company;
  confirmJoin.required = Boolean(company);
  confirmJoin.checked = false;
  message.textContent = warning;
  message.hidden = !warning;
  createLabel.hidden = Boolean(company);
  requestLabel.hidden = !company;
  activationCode.hidden = Boolean(company || invite.value.trim());
}

function availabilityChecker(input, endpoint, showResult, { purpose, skip } = {}) {
  let check;
  let timer;
  return () => {
    clearTimeout(timer);
    check?.abort();
    showResult();
    const name = input.value.trim();
    if (!name || !input.validity.valid || skip?.()) return;

    timer = setTimeout(async () => {
      const controller = new AbortController();
      check = controller;
      const url = new URL(endpoint, location.origin);
      url.searchParams.set("name", name);
      if (purpose) url.searchParams.set("purpose", purpose);
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) return;
        const result = await response.json();
        if (!controller.signal.aborted) showResult(result);
      } catch {
        // Submission always checks the company again on the server.
      }
    }, 220);
  };
}

function fieldFeedback(input, feedback, button) {
  const show = ({ message: warning = "" } = {}) => {
    feedback.textContent = warning;
    input.setCustomValidity(warning);
    input.setAttribute("aria-invalid", String(Boolean(warning)));
    button.disabled = Boolean(warning);
  };
  show({ message: feedback.textContent });
  return show;
}

const scheduleCompanyCheck = availabilityChecker(companyName, signup.dataset.companyCheck, showCompany, {
  skip: () => invite.value.trim(),
});
const scheduleCodeRequestCheck = availabilityChecker(requestName, signup.dataset.companyCheck,
  fieldFeedback(requestName, requestFeedback, requestButton), { purpose: "creation-code" });
const scheduleUsernameCheck = availabilityChecker(username, signup.dataset.usernameCheck,
  fieldFeedback(username, signup.querySelector("#signup-username-feedback"), signup.querySelector("button[type=submit]")));

confirmJoin.required = Boolean(confirmedCompany.value);
companyName.addEventListener("input", scheduleCompanyCheck);
invite.addEventListener("input", scheduleCompanyCheck);

username.addEventListener("input", scheduleUsernameCheck);
requestName.addEventListener("input", scheduleCodeRequestCheck);

requestMode.closest("label").hidden = false;
requestMode.addEventListener("change", () => {
  const requesting = requestMode.checked;
  if (requesting) {
    const requestUser = requestForm.elements.namedItem("request-username");
    if (!requestName.value) requestName.value = companyName.value;
    if (!requestUser.value) requestUser.value = username.value;
    scheduleCodeRequestCheck();
  }
  requestForm.hidden = !requesting;
  signup.hidden = requesting;
});
