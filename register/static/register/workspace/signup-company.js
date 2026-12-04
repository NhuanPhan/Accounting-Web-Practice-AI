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

function initRegistration(form) {
  const username = form.elements.namedItem("username");
  const companyName = form.elements.namedItem("workspace");
  const invite = form.elements.namedItem("invite");
  const confirmedCompany = form.elements.namedItem("confirm_company");
  const confirmJoin = form.elements.namedItem("confirm_join");
  const confirmation = form.querySelector("[data-join-confirmation]");
  const message = form.querySelector("[data-company-message]");
  const createLabel = form.querySelector("[data-create-label]");
  const requestLabel = form.querySelector("[data-request-label]");
  const activationCode = form.querySelector("[data-activation-code]");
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

  const scheduleCompanyCheck = deferredLookup(() => {
    const code = invite.value.trim();
    if (!code) return nameLookup(companyName, form.dataset.companyCheck);
    if (!invite.validity.valid) return null;
    return {
      url: form.dataset.invitationCheck,
      options: {
        method: "POST",
        body: new URLSearchParams({ code, csrfmiddlewaretoken: form.elements.namedItem("csrfmiddlewaretoken").value }),
      },
    };
  }, showCompany);
  const scheduleUsernameCheck = deferredLookup(() => nameLookup(username, form.dataset.usernameCheck),
    fieldFeedback(username, form.querySelector("#signup-username-feedback"), form.querySelector("button[type=submit]")));

  confirmJoin.required = Boolean(confirmedCompany.value);
  companyName.addEventListener("input", scheduleCompanyCheck);
  invite.addEventListener("input", scheduleCompanyCheck);
  username.addEventListener("input", scheduleUsernameCheck);
  if (invite.value || (companyName.value && !confirmedCompany.value)) scheduleCompanyCheck();
}

function initCodeRequest(form) {
  const companyName = form.elements.namedItem("request-workspace");
  const scheduleCompanyCheck = deferredLookup(
    () => nameLookup(companyName, form.dataset.codeRequestCheck, "creation-code"),
    fieldFeedback(companyName, form.querySelector("#request-company-feedback"), form.querySelector("button[type=submit]")),
  );
  companyName.addEventListener("input", scheduleCompanyCheck);
}

const registrationForm = document.querySelector("[data-company-check]");
const codeRequestForm = document.querySelector("[data-code-request-check]");
if (registrationForm) initRegistration(registrationForm);
if (codeRequestForm) initCodeRequest(codeRequestForm);
