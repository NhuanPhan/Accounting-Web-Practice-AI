for (const form of document.querySelectorAll("form[data-live-filter]")) {
  let timer;
  let request;
  const regions = () => document.querySelectorAll("[data-filter-region]");

  async function applySearch() {
    if (!form.checkValidity()) return;
    const url = new URL(form.action);
    url.search = new URLSearchParams([...new FormData(form)].filter(([, value]) => value)).toString();
    if (url.href === location.href) return;
    request?.abort();
    const controller = new AbortController();
    request = controller;
    try {
      const response = await fetch(url, { signal: controller.signal });
      if (!response.ok) throw new Error("Filter request failed");
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (controller.signal.aborted) return;
      const replacements = [...regions()].map(current => [current, page.getElementById(current.id)]);
      if (replacements.some(([, next]) => !next)) {
        location.assign(response.url);
        return;
      }
      for (const [current, next] of replacements) current.replaceWith(next);
      history.replaceState(null, "", response.url);
    } catch (error) {
      if (error.name !== "AbortError") location.assign(url);
    }
  }

  form.addEventListener("submit", () => {
    clearTimeout(timer);
    request?.abort();
  });
  for (const input of form.querySelectorAll('input[type="search"]')) {
    const wrapper = document.createElement("span");
    wrapper.className = "filter-search-control";
    input.before(wrapper);
    wrapper.append(input);
    const clear = document.createElement("button");
    clear.type = "button";
    clear.className = "filter-search-clear";
    clear.setAttribute("aria-label", form.dataset.clearSearch);
    clear.textContent = "×";
    wrapper.append(clear);

    function sync() {
      clear.hidden = !input.value;
    }
    sync();
    input.addEventListener("input", () => {
      sync();
      clearTimeout(timer);
      request?.abort();
      timer = setTimeout(applySearch, 280);
    });
    clear.addEventListener("click", () => {
      input.value = "";
      sync();
      input.focus();
      clearTimeout(timer);
      request?.abort();
      applySearch();
    });
  }
}
