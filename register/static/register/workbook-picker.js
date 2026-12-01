const workbookPicker = document.querySelector("[data-workbook-picker]");

if (workbookPicker) {
  const input = workbookPicker.querySelector('input[type="file"]');
  const name = workbookPicker.querySelector("[data-workbook-name]");
  const emptyName = name.textContent;
  const showFilename = () => {
    name.textContent = input.files[0]?.name || emptyName;
  };
  input.addEventListener("change", showFilename);
  showFilename();
  workbookPicker.classList.add("is-enhanced");
  workbookPicker.querySelector(".workbook-picker-content").hidden = false;
}
