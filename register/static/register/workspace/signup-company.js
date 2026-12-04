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

let typedCompanyName = companyName.value;

function showCompany({ company, invited_company: invitedCompany, message: warning = "" } = {}) {
  if (invitedCompany) {
    typedCompanyName = companyName.value;
    companyName.value = invitedCompany;
    companyName.readOnly = true;
  } else if (companyName.readOnly) {
    companyName.value = typedCompanyName;
    companyName.readOnly = false;
  }
  confirmedCompany.value = company ?? "";
  confirmation.hidden = !company;
  confirmJoin.required = Boolean(company);
  confirmJoin.checked = false;
  message.textContent = warning;
  message.hidden = !warning;
  createLabel.hidden = Boolean(company || invitedCompany);
  requestLabel.hidden = !company && !invitedCompany;
  activationCode.hidden = Boolean(company || invite.value.trim());
}

function deferredLookup(prepareRequest, showResult) {
  let check;
  let timer;
  return () => {
    clearTimeout(timer);
    check?.abort();
    showResult();
    const lookup = prepareRequest();
    if (!lookup) return;

    timer = setTimeout(async () => {
      const controller = new AbortController();
      check = controller;
      try {
        const response = await fetch(lookup.url, { ...lookup.options, signal: controller.signal });
        if (!response.ok) return;
        const result = await response.json();
        if (!controller.signal.aborted) showResult(result);
      } catch {
        // Submission always checks the company again on the server.
      }
    }, 220);
  };
}

function nameLookup(input, endpoint, purpose) {
  const name = input.value.trim();
  if (!name || !input.validity.valid) return null;
  const url = new URL(endpoint, location.origin);
  url.searchParams.set("name", name);
  if (purpose) url.searchParams.set("purpose", purpose);
  return { url };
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

const scheduleCompanyCheck = deferredLookup(() => {
  const code = invite.value.trim();
  if (!code) return nameLookup(companyName, signup.dataset.companyCheck);
  if (!invite.validity.valid) return null;
  return {
    url: signup.dataset.invitationCheck,
    options: {
      method: "POST",
      body: new URLSearchParams({ code, csrfmiddlewaretoken: signup.elements.namedItem("csrfmiddlewaretoken").value }),
    },
  };
}, showCompany);
const scheduleCodeRequestCheck = deferredLookup(() => nameLookup(requestName, signup.dataset.companyCheck, "creation-code"),
  fieldFeedback(requestName, requestFeedback, requestButton));
const scheduleUsernameCheck = deferredLookup(() => nameLookup(username, signup.dataset.usernameCheck),
  fieldFeedback(username, signup.querySelector("#signup-username-feedback"), signup.querySelector("button[type=submit]")));

confirmJoin.required = Boolean(confirmedCompany.value);
companyName.addEventListener("input", scheduleCompanyCheck);
invite.addEventListener("input", scheduleCompanyCheck);
if (!signup.hidden && (invite.value || (companyName.value && !confirmedCompany.value))) scheduleCompanyCheck();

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
