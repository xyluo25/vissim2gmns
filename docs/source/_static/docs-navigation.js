const docsMenuToggle = document.querySelector(".docs-menu-toggle");
const docsSidebar = document.querySelector(".wy-nav-side");

if (docsMenuToggle && docsSidebar) {
  const mobileLayout = window.matchMedia("(max-width: 768px)");
  docsSidebar.id = "docs-sidebar";

  function syncMenuState() {
    const expanded = mobileLayout.matches && docsSidebar.classList.contains("shift");
    docsMenuToggle.setAttribute("aria-expanded", String(expanded));
    if (expanded) {
      docsSidebar.querySelector(".wy-menu a")?.focus({ preventScroll: true });
    } else if (mobileLayout.matches && docsSidebar.contains(document.activeElement)) {
      docsMenuToggle.focus({ preventScroll: true });
    }
  }

  new MutationObserver(syncMenuState).observe(docsSidebar, {
    attributes: true,
    attributeFilter: ["class"],
  });
  mobileLayout.addEventListener("change", () => {
    if (!mobileLayout.matches && docsSidebar.classList.contains("shift")) {
      docsMenuToggle.click();
    }
    syncMenuState();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && docsMenuToggle.getAttribute("aria-expanded") === "true") {
      docsMenuToggle.click();
      docsMenuToggle.focus({ preventScroll: true });
    }
  });
}
