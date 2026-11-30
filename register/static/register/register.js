const fileInput = document.querySelector("#files");

if (fileInput) {
  const dropzone = fileInput.closest(".dropzone");
  const selection = dropzone.querySelector(".selection");
  const form = fileInput.form;
  const copy = form.dataset;

  fileInput.addEventListener("change", () => {
    const count = fileInput.files.length;
    selection.textContent = count ? count + " " + (count === 1 ? copy.fileSelected : copy.filesSelected) : "";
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

  const indicator = form.parentElement.querySelector(".upload-progress");
  const meter = indicator.querySelector("progress");
  const label = indicator.querySelector("p");
  const button = form.querySelector("button[type=submit]");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (button.disabled) return;
    const upload = new XMLHttpRequest();
    upload.open("POST", form.action);
    indicator.hidden = false;
    meter.removeAttribute("value");
    label.textContent = copy.uploading;
    button.disabled = true;
    upload.upload.addEventListener("progress", (progress) => {
      if (!progress.lengthComputable) return;
      const percent = Math.round(progress.loaded * 100 / progress.total);
      meter.value = percent;
      label.textContent = copy.uploadPrefix + " " + percent + "%";
    });
    upload.upload.addEventListener("load", () => {
      meter.removeAttribute("value");
      label.textContent = copy.processing;
    });
    const failed = () => {
      meter.hidden = true;
      label.textContent = copy.uploadError;
      button.disabled = false;
    };
    upload.addEventListener("load", () => {
      if (upload.status >= 200 && upload.status < 300 && upload.responseURL) {
        window.location.assign(upload.responseURL);
      } else {
        failed();
      }
    });
    upload.addEventListener("error", failed);
    meter.hidden = false;
    upload.send(new FormData(form));
  });
}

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
