for (const toggle of document.querySelectorAll("[data-reconcile-expand]")) {
  const panel = document.getElementById(toggle.getAttribute("aria-controls"));
  toggle.addEventListener("click", () => {
    const expanded = panel.hidden;
    panel.hidden = !expanded;
    toggle.setAttribute("aria-expanded", String(expanded));
  });
}
