const fileInput = document.querySelector("#files");

if (fileInput) {
  const dropzone = fileInput.closest(".dropzone");
  const selection = dropzone.querySelector(".selection");

  fileInput.addEventListener("change", () => {
    const count = fileInput.files.length;
    selection.textContent = count ? count + (count === 1 ? " file selected" : " files selected") : "";
  });
  dropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropzone.classList.add("dragging");
  });
  dropzone.addEventListener("dragleave", (event) => {
    if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove("dragging");
  });
  dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("dragging");
    fileInput.files = event.dataTransfer.files;
    fileInput.dispatchEvent(new Event("change"));
  });
}
