function placeRecordMenu(menu) {
  const trigger = document.getElementById(menu.id.replace("actions-", "more-"));
  const anchor = trigger.getBoundingClientRect();
  const { width, height } = menu.getBoundingClientRect();
  const horizontalLimit = document.documentElement.clientWidth;
  const verticalLimit = document.documentElement.clientHeight;
  const gap = 6;
  const inset = 8;
  const below = anchor.bottom + gap;
  const top = below + height + inset <= verticalLimit ? below : anchor.top - height - gap;

  menu.style.top = Math.max(inset, Math.min(top, verticalLimit - height - inset)) + "px";
  menu.style.left = Math.max(inset, Math.min(anchor.right - width, horizontalLimit - width - inset)) + "px";
}

document.addEventListener("toggle", (event) => {
  const menu = event.target;
  if (menu instanceof HTMLElement && menu.matches(".record-menu") && event.newState === "open") {
    placeRecordMenu(menu);
    menu.querySelector("a").focus({ preventScroll: true });
  }
}, true);

function repositionOpenMenu() {
  const menu = document.querySelector(".record-menu:popover-open");
  if (menu) placeRecordMenu(menu);
}

if ("showPopover" in HTMLElement.prototype) {
  window.addEventListener("resize", repositionOpenMenu);
  window.addEventListener("scroll", repositionOpenMenu, true);
}
