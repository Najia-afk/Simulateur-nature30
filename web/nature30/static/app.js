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

const staffTools = document.querySelector("[data-staff-tools]");
if (staffTools) {
  staffTools.hidden = false;
  const search = document.getElementById("staff-search");
  const retiring = document.getElementById("staff-retiring");
  const count = document.getElementById("staff-count");
  const rows = Array.from(document.querySelectorAll("tr[data-person]"));
  function filterStaff() {
    const term = search.value.trim().toLowerCase();
    let shown = 0;
    for (const row of rows) {
      const visible = row.dataset.person.includes(term) && (!retiring.checked || row.dataset.retiring === "1");
      row.hidden = !visible;
      if (visible) shown++;
    }
    for (const team of document.querySelectorAll("[data-team]")) {
      team.hidden = !team.querySelector("tr[data-person]:not([hidden])");
    }
    count.textContent = shown + " personne" + (shown > 1 ? "s" : "") + " affichée" + (shown > 1 ? "s" : "") + " sur " + rows.length;
  }
  search.addEventListener("input", filterStaff);
  retiring.addEventListener("change", filterStaff);
  filterStaff();
}

const publishScenarios = document.querySelectorAll("[data-selects]");
if (publishScenarios.length) {
  const radio = document.querySelector('input[name="mode"][value="scenarios"]');
  const baseOnly = document.querySelector('input[name="mode"][value="base"]');
  for (const box of publishScenarios) {
    box.addEventListener("change", function () {
      if (Array.from(publishScenarios).some(function (b) { return b.checked; })) radio.checked = true;
    });
  }
  baseOnly.addEventListener("change", function () {
    for (const box of publishScenarios) box.checked = false;
  });
}
