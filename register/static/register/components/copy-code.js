for (const container of document.querySelectorAll("[data-copy-code]")) {
  const code = container.querySelector("code");
  const button = container.querySelector("button");
  const feedback = container.querySelector(".copy-code-feedback");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      feedback.textContent = button.dataset.copySuccess;
    } catch {
      const selection = window.getSelection();
      if (selection) {
        code.focus();
        const range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
      }
      feedback.textContent = button.dataset.copyFallback;
    }
  });
}
