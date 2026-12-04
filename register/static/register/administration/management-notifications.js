const bell = document.querySelector("[data-notifications-url]");
const summary = bell.querySelector("summary");
const description = bell.querySelector("#notification-summary");
const content = bell.querySelector("[data-notification-content]");
const error = bell.querySelector("[data-notification-error]");
const pendingRequestBadges = document.querySelectorAll("[data-pending-request-count]");
let refreshRequest;
let marking = false;

function applySnapshot(snapshot, { force = false } = {}) {
  for (const badge of document.querySelectorAll("[data-notification-count]")) {
    const counts = badge.dataset.notificationScope === bell.dataset.notificationScope ? snapshot.counts : snapshot.system_counts;
    if (!counts) continue;
    const count = counts[badge.dataset.notificationCount];
    badge.textContent = count ? (badge.dataset.countPrefix || "") + count : "";
    badge.hidden = !count;
  }
  const count = snapshot.counts.total;
  for (const badge of pendingRequestBadges) {
    const pending = snapshot[badge.dataset.pendingRequestCount];
    if (!Number.isInteger(pending)) continue;
    badge.textContent = pending ? ` · ${pending}` : "";
    badge.hidden = pending === 0;
  }
  description.textContent = count ? `${description.dataset.unreadLabel} · ${count}` : "";
  if (typeof snapshot.panel === "string" && (force || !content.contains(document.activeElement))) {
    content.innerHTML = snapshot.panel;
  }
}

async function refresh() {
  if (document.hidden || refreshRequest || marking) return;
  const controller = new AbortController();
  refreshRequest = controller;
  try {
    const url = new URL(bell.dataset.notificationsUrl, location.origin);
    if (bell.open) url.searchParams.set("panel", "1");
    const response = await fetch(url, { cache: "no-store", signal: controller.signal });
    if (!response.ok || response.redirected) return;
    const snapshot = await response.json();
    if (!controller.signal.aborted) applySnapshot(snapshot);
  } catch {
    // Keep the last snapshot until the next refresh.
  } finally {
    refreshRequest = null;
  }
}

bell.addEventListener("toggle", () => { if (bell.open) refresh(); });
window.addEventListener("focus", refresh);
window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
document.addEventListener("visibilitychange", refresh);
window.setInterval(refresh, 30_000);

document.addEventListener("click", event => {
  if (bell.open && !bell.contains(event.target)) bell.open = false;
});
bell.addEventListener("keydown", event => {
  if (event.key === "Escape" && bell.open) {
    bell.open = false;
    summary.focus();
  }
});

bell.addEventListener("submit", async event => {
  const form = event.target;
  if (!form.matches("[data-read-all-notifications]")) return;
  event.preventDefault();
  if (marking) return;
  marking = true;
  refreshRequest?.abort();
  error.hidden = true;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: "POST", body: new FormData(form), headers: { Accept: "application/json" },
    });
    if (!response.ok || response.redirected) throw new Error();
    const snapshot = await response.json();
    if (content.contains(document.activeElement)) summary.focus();
    applySnapshot(snapshot, { force: true });
  } catch {
    error.hidden = false;
  } finally {
    button.disabled = false;
    marking = false;
  }
});
