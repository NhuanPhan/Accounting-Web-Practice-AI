export function enhanceWorkbookPickers(scope) {
  for (const picker of scope.querySelectorAll("[data-workbook-picker]:not(.is-enhanced)")) {
    const input = picker.querySelector('input[type="file"]');
    const name = picker.querySelector("[data-workbook-name]");
    const emptyName = name.textContent;
    const showFilename = () => {
      name.textContent = input.files[0]?.name || emptyName;
    };
    input.addEventListener("change", showFilename);
    showFilename();
    picker.classList.add("is-enhanced");
    picker.querySelector(".workbook-picker-content").hidden = false;
  }
}

enhanceWorkbookPickers(document);
