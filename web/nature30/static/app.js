document.body.addEventListener("htmx:beforeSwap", function (event) {
  if ([400, 401, 403, 502, 503].includes(event.detail.xhr.status)) {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
  }
});
document.body.addEventListener("htmx:sendError", function () {
  const target = document.getElementById("projection");
  if (target) {
    target.textContent = "La connexion au service a échoué. Réessayez.";
    target.setAttribute("role", "alert");
  }
});

// Repères d'année sous le graphique : positionnés via le CSSOM (la CSP interdit les styles en ligne).
function placeYearTicks(root) {
  for (const tick of (root || document).querySelectorAll(".chart-years span[data-x]")) {
    tick.style.left = tick.dataset.x + "%";
  }
}
placeYearTicks(document);
document.body.addEventListener("htmx:afterSwap", function (event) { placeYearTicks(event.detail.target); });

const scenarioForm = document.querySelector("[data-scenario-form]");
if (scenarioForm) {
  const kind = scenarioForm.querySelector("#kind");
  const target = scenarioForm.querySelector("#target");
  const endDate = scenarioForm.querySelector("#end_date");
  let previousEndDate = "";
  const targetTypes = {
    recruitment: "team",
    retirement: "employee",
    activity_change: "employee",
    salary_adjustment: null,
    temporary_staff: "team",
    external_service: "team",
  };
  function updateScenarioForm() {
    if (kind.value === "retirement") {
      if (!endDate.readOnly) previousEndDate = endDate.value;
      endDate.value = scenarioForm.dataset.retirementEnd;
      endDate.readOnly = true;
      scenarioForm.querySelector("[data-end-field]").hidden = true;
    } else if (endDate.readOnly) {
      endDate.readOnly = false;
      endDate.value = previousEndDate;
      scenarioForm.querySelector("[data-end-field]").hidden = false;
    }
    const type = targetTypes[kind.value];
    scenarioForm.querySelector("[data-target-label]").textContent =
      type === "employee" ? "Personne concernée" : type === "team" ? "Équipe concernée" : "Personne ou équipe concernée";
    scenarioForm.querySelector("[data-start-label]").textContent =
      kind.value === "retirement" ? "Date de départ à la retraite" : "Début de l'effet";
    for (const option of target.options) {
      if (!option.value) continue;
      const allowed = !type || option.value.startsWith(type + ":");
      option.hidden = !allowed;
      option.disabled = !allowed;
      if (!allowed && option.selected) target.value = "";
    }
    for (const hint of scenarioForm.querySelectorAll("[data-hint-kinds]")) {
      hint.hidden = !hint.dataset.hintKinds.split(" ").includes(kind.value);
    }
    let visible = 0;
    for (const field of scenarioForm.querySelectorAll("[data-kinds]")) {
      const shown = field.dataset.kinds.split(" ").includes(kind.value);
      field.hidden = !shown;
      const input = field.querySelector("input");
      input.disabled = !shown;
      input.required = shown;
      if (shown) visible++;
    }
    scenarioForm.querySelector("[data-parameters]").hidden = visible === 0;
    scenarioForm.querySelector("[data-no-parameters]").hidden = visible !== 0;
    scenarioForm.querySelector("[data-retirement-hint]").hidden = kind.value !== "retirement";
  }
  kind.addEventListener("change", updateScenarioForm);
  updateScenarioForm();
}

// Tri côté client des tableaux d'effectifs (page affichée uniquement) ; aria-sort reflète l'état.
for (const table of document.querySelectorAll("table[data-sortable]")) {
  const headers = Array.from(table.querySelectorAll("thead th[data-sort]"));
  headers.forEach(function (header, index) {
    header.setAttribute("tabindex", "0");
    header.setAttribute("role", "button");
    const sort = function () {
      const direction = header.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
      headers.forEach(function (h) { h.removeAttribute("aria-sort"); });
      header.setAttribute("aria-sort", direction);
      const numeric = header.dataset.sort === "number";
      const body = table.tBodies[0];
      const rows = Array.from(body.rows);
      const key = function (row) {
        const cell = row.cells[index];
        const raw = cell.dataset.value !== undefined ? cell.dataset.value : cell.textContent.trim();
        return numeric ? parseFloat(raw.replace(/'/g, "")) || 0 : raw.toLocaleLowerCase("fr");
      };
      rows.sort(function (a, b) {
        const x = key(a), y = key(b);
        const result = numeric ? x - y : x.localeCompare(y, "fr");
        return direction === "ascending" ? result : -result;
      });
      rows.forEach(function (row) { body.appendChild(row); });
    };
    header.addEventListener("click", sort);
    header.addEventListener("keydown", function (event) { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); sort(); } });
  });
}
