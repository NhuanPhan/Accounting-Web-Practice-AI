import { enhanceWorkbookPickers } from "../components/workbook-picker.js";

const workbookFlow = document.querySelector("[data-workbook-flow]");

if (workbookFlow) {
  let workbook;
  let pending = false;
  const errorLabel = workbookFlow.querySelector("[data-workbook-error]");

  workbookFlow.addEventListener("change", (event) => {
    const column = event.target;
    if (!column.matches("[data-workbook-column]")) return;
    const example = column.selectedOptions[0]?.dataset.workbookExample;
    const sample = column.parentElement.querySelector("[data-workbook-sample]");
    sample.querySelector("span").textContent = example || "";
    sample.hidden = !example;
    column.form.querySelector("[data-workbook-required]").hidden =
      !column.form.querySelector("[data-workbook-column]:required:invalid");
  });

  workbookFlow.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches("[data-workbook-form]")) return;
    event.preventDefault();
    if (pending) return;
    const selectedWorkbook = form.elements.workbook.files[0];
    if (selectedWorkbook) workbook = selectedWorkbook;
    if (!workbook) return;

    const button = event.submitter || form.querySelector("button[type=submit]");
    const data = new FormData(form, button);
    data.set("workbook", workbook);
    errorLabel.hidden = true;
    pending = button.disabled = true;
    form.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(form.getAttribute("action") || window.location.href, { method: "POST", body: data });
      if (!response.ok) throw new Error("Workbook request failed");
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      const content = html.querySelector("[data-workbook-content]");
      if (!content) throw new Error("Workbook response did not contain a form");
      for (const field of content.querySelectorAll("[data-workbook-reselect]")) {
        field.hidden = true;
        field.querySelector("input").required = false;
      }
      workbookFlow.querySelector("[data-workbook-content]").replaceWith(content);
      enhanceWorkbookPickers(content);
      const checkpoint = content.querySelector("#workbook-preview") || content.querySelector("[data-workbook-focus]");
      checkpoint?.focus();
    } catch {
      errorLabel.textContent = workbookFlow.dataset.uploadError;
      errorLabel.hidden = false;
    } finally {
      form.removeAttribute("aria-busy");
      pending = button.disabled = false;
    }
  });
}
