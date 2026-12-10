(() => {
  "use strict";
  const sidebar = document.getElementById("sidebar");
  const menu = document.querySelector(".menu-button");
  const scrim = document.querySelector(".scrim");
  function toggleMenu(open) {
    sidebar.classList.toggle("open", open);
    menu.setAttribute("aria-expanded", String(open));
    menu.setAttribute("aria-label", open ? "关闭导航" : "打开导航");
    scrim.hidden = !open;
    if (open) sidebar.querySelector("a").focus();
  }
  menu.addEventListener("click", () => toggleMenu(menu.getAttribute("aria-expanded") !== "true"));
  scrim.addEventListener("click", () => { toggleMenu(false); menu.focus(); });
  sidebar.addEventListener("click", event => {
    if (event.target.closest("a") && !scrim.hidden) toggleMenu(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !scrim.hidden) { toggleMenu(false); menu.focus(); }
  });
  matchMedia("(min-width:901px)").addEventListener("change", event => {
    if (event.matches) toggleMenu(false);
  });
  document.getElementById("snapshot-select")?.addEventListener("change", event => {
    window.location.assign(event.target.value + window.location.hash);
  });
  document.getElementById("catalog-filter")?.addEventListener("input", event => {
    const query = event.target.value.trim().toLowerCase();
    const rows = Array.from(document.querySelectorAll(".catalog-row"));
    rows.forEach(row => {
      row.hidden = !(row.textContent + row.dataset.commit).toLowerCase().includes(query);
    });
    document.getElementById("catalog-empty").hidden = rows.some(row => !row.hidden);
  });
  document.querySelectorAll("[data-expand]").forEach(button => {
    button.addEventListener("click", () => {
      const panel = document.getElementById(button.dataset.expand);
      const existing = panel.closest("dialog");
      if (existing) { existing.close(); return; }
      const dialog = document.createElement("dialog");
      dialog.className = "chart-dialog";
      dialog.setAttribute("aria-label", panel.querySelector("h2").textContent);
      const anchor = document.createComment("chart position");
      panel.before(anchor);
      document.body.append(dialog);
      dialog.append(panel);
      button.setAttribute("aria-label", "收起视图");
      button.title = "收起视图";
      dialog.addEventListener("close", () => {
        anchor.replaceWith(panel);
        dialog.remove();
        button.setAttribute("aria-label", "展开视图");
        button.title = "展开视图";
        button.focus({preventScroll: true});
      }, {once: true});
      dialog.showModal();
      button.focus();
    });
  });
})();
