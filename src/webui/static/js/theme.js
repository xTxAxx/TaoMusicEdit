"use strict";

(() => {
  const storageKey = "tao.ui.theme";
  const systemScheme = window.matchMedia("(prefers-color-scheme: dark)");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;
  let preference = null;

  try {
    const saved = localStorage.getItem(storageKey);
    if (saved === "light" || saved === "dark") preference = saved;
  } catch {}

  const activeTheme = () => preference || (systemScheme.matches ? "dark" : "light");
  root.dataset.theme = activeTheme();

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("themeToggle");
    const symbol = document.getElementById("themeSymbol");
    const label = document.getElementById("themeLabel");
    if (!document.startViewTransition) root.classList.add("theme-fade");

    function applyTheme() {
      const theme = activeTheme();
      const dark = theme === "dark";
      if (root.dataset.theme !== theme) root.dataset.theme = theme;
      toggle.setAttribute("aria-pressed", String(dark));
      toggle.title = dark ? "切换到日间模式" : "切换到夜间模式";
      symbol.textContent = dark ? "☾" : "☀";
      label.textContent = dark ? "夜间" : "日间";
    }

    function changeTheme() {
      if (root.dataset.theme === activeTheme()) return;
      if (document.startViewTransition && !reducedMotion.matches) {
        document.startViewTransition(applyTheme);
      } else {
        applyTheme();
      }
    }

    toggle.addEventListener("click", () => {
      preference = activeTheme() === "dark" ? "light" : "dark";
      try { localStorage.setItem(storageKey, preference); } catch {}
      changeTheme();
    });
    systemScheme.addEventListener("change", changeTheme);
    applyTheme();
  });
})();
