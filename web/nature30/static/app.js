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
document.body.addEventListener("htmx:afterSwap", function (event) { placeYearTicks(event.detail.target); initSimulation(event.detail.target); });

// ---------------------------------------------------------------------------------------------
// Simulation locale : composition de scénarios, période glissante, indicateurs et point d'équilibre.
// Les montants sont indicatifs (flottants arrondis au franc) ; la publication reste la référence.
// ---------------------------------------------------------------------------------------------
function formatFrancs(value) {
  const rounded = Math.round(value);
  const digits = Math.abs(rounded).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "\u2019");
  return (rounded < 0 ? "-" : "") + digits;
}
function formatChf(value) { return "CHF\u00a0" + formatFrancs(value); }

function initSimulation(root) {
  const scope = root || document;
  const dataNode = scope.querySelector("#simulation-data");
  const panel = scope.querySelector("[data-simulation]");
  const svg = scope.querySelector(".chart-card svg.chart");
  if (!dataNode || !panel || !svg) return;
  let data;
  try { data = JSON.parse(dataNode.textContent); } catch (error) { return; }
  const months = data.months;
  const n = months.length;
  if (!n) return;
  panel.hidden = false;
  const cumul = scope.querySelector("[data-cumul]");
  if (cumul) cumul.hidden = false;
  for (const cell of scope.querySelectorAll(".sim-col")) cell.hidden = false;

  const startSelect = panel.querySelector("[data-sim-start]");
  const endSelect = panel.querySelector("[data-sim-end]");
  const scenarioBoxes = Array.from(panel.querySelectorAll("[data-sim-scenario]"));
  const seriesBoxes = Array.from(panel.querySelectorAll("[data-sim-series]"));
  const conflictsNode = panel.querySelector("[data-sim-conflicts]");
  const axis = scope.querySelector(".chart-card .chart-axis");
  const axisSpans = axis ? axis.querySelectorAll("span") : [];
  const chartWrap = svg.parentElement;
  let simulationLine = svg.querySelector('[data-series="simulation"]');
  if (!simulationLine) {
    simulationLine = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
    simulationLine.setAttribute("class", "chart-line chart-simulation");
    simulationLine.setAttribute("data-series", "simulation");
    svg.appendChild(simulationLine);
  }
  const baselineLine = svg.querySelector('[data-series="baseline"]');
  const publishedLine = svg.querySelector('[data-series="published"]');
  const tickGroup = svg.querySelector("[data-year-ticks]");
  const yearsBox = chartWrap.querySelector(".chart-years");
  const rows = Array.from(scope.querySelectorAll("table[data-ventilation] tbody tr[data-month]"));
  const indicator = function (key) { return panel.querySelector('[data-ind="' + key + '"]'); };

  function selectedScenarios() {
    const ids = scenarioBoxes.filter(function (b) { return b.checked; }).map(function (b) { return Number(b.dataset.simScenario); });
    return data.scenarios.filter(function (s) { return ids.includes(s.id); });
  }
  function overlaps(a, b) { return a.start <= b.end && b.start <= a.end; }
  function conflicts(selected) {
    const found = [];
    for (let i = 0; i < selected.length; i++) for (let j = i + 1; j < selected.length; j++) {
      const a = selected[i], b = selected[j];
      if (a.target_type === "employee" && b.target_type === "employee" && a.target_id === b.target_id && overlaps(a, b)) {
        found.push("n° " + a.id + " et n° " + b.id + " (" + a.target_label + ")");
      }
    }
    return found;
  }
  function pointsFor(values, lo, hi, from, to) {
    const span = hi - lo || 1;
    const count = Math.max(to - from, 1);
    return values.slice(from, to + 1).map(function (v, i) {
      const x = (i * 100 / count).toFixed(2);
      const y = (90 - (v - lo) / span * 80).toFixed(2);
      return x + "," + y;
    }).join(" ");
  }

  function render() {
    let from = Number(startSelect.value), to = Number(endSelect.value);
    if (from > to) { const swap = from; from = to; to = swap; startSelect.value = from; endSelect.value = to; }
    const selected = selectedScenarios();
    const baseline = months.map(function (m) { return m.baseline; });
    const published = months.map(function (m) { return m.baseline + m.published; });
    const simulation = months.map(function (m, i) {
      return m.baseline + selected.reduce(function (sum, s) { return sum + (s.impact[i] || 0); }, 0);
    });
    const show = {};
    seriesBoxes.forEach(function (b) { show[b.dataset.simSeries] = b.checked; });
    const visible = [];
    if (show.baseline !== false) visible.push(baseline);
    if (show.published) visible.push(published);
    if (show.simulation !== false) visible.push(simulation);
    const window = visible.flatMap(function (serie) { return serie.slice(from, to + 1); });
    const highest = window.length ? Math.max.apply(null, window) : 0;
    const lowest = window.length ? Math.min.apply(null, window) : 0;
    const margin = highest !== lowest ? (highest - lowest) * 0.08 : Math.max(Math.abs(highest) * 0.01, 1);
    const lo = Math.floor(lowest - margin), hi = Math.ceil(highest + margin);
    if (baselineLine) { baselineLine.setAttribute("points", pointsFor(baseline, lo, hi, from, to)); baselineLine.style.display = show.baseline === false ? "none" : ""; }
    if (publishedLine) { publishedLine.setAttribute("points", pointsFor(published, lo, hi, from, to)); publishedLine.style.display = show.published ? "" : "none"; }
    simulationLine.setAttribute("points", pointsFor(simulation, lo, hi, from, to));
    simulationLine.style.display = show.simulation === false ? "none" : "";
    if (axisSpans.length === 3) { axisSpans[0].textContent = formatFrancs(hi); axisSpans[1].textContent = formatFrancs((hi + lo) / 2); axisSpans[2].textContent = formatFrancs(lo); }
    // Repères d'année dans la fenêtre.
    const count = Math.max(to - from, 1);
    const ticks = [];
    for (let i = from; i <= to; i++) if (months[i].month.endsWith("-01")) ticks.push({ x: ((i - from) * 100 / count).toFixed(2), year: months[i].month.slice(0, 4) });
    if (tickGroup) { tickGroup.innerHTML = ""; ticks.forEach(function (t) { const line = document.createElementNS("http://www.w3.org/2000/svg", "line"); line.setAttribute("x1", t.x); line.setAttribute("x2", t.x); line.setAttribute("y1", "10"); line.setAttribute("y2", "90"); line.setAttribute("class", "chart-tick"); tickGroup.appendChild(line); }); }
    if (yearsBox) { yearsBox.innerHTML = ""; ticks.forEach(function (t) { const span = document.createElement("span"); span.textContent = t.year; span.style.left = t.x + "%"; yearsBox.appendChild(span); }); }

    // Indicateurs sur la fenêtre.
    const deltas = simulation.map(function (v, i) { return v - baseline[i]; });
    let sumBaseline = 0, sumSimulation = 0, running = 0, breakevenIndex = -1, firstSign = 0;
    const cumulative = [];
    let extremeIndex = from;
    for (let i = from; i <= to; i++) {
      sumBaseline += baseline[i]; sumSimulation += simulation[i];
      running += deltas[i];
      cumulative.push(running);
      if (Math.abs(deltas[i]) > Math.abs(deltas[extremeIndex])) extremeIndex = i;
      const sign = Math.round(running) === 0 ? 0 : (running > 0 ? 1 : -1);
      if (firstSign === 0 && sign !== 0) firstSign = sign;
      else if (firstSign !== 0 && breakevenIndex < 0 && sign !== 0 && sign !== firstSign) breakevenIndex = i;
      else if (firstSign !== 0 && breakevenIndex < 0 && sign === 0 && i > from) breakevenIndex = i;
    }
    const totalDelta = sumSimulation - sumBaseline;
    const monthsCount = to - from + 1;
    indicator("baseline").textContent = formatChf(sumBaseline);
    indicator("months").textContent = monthsCount + " mois · " + months[from].label + " – " + months[to].label;
    indicator("simulation").textContent = formatChf(sumSimulation);
    indicator("average").textContent = formatChf(sumSimulation / monthsCount) + " par mois en moyenne";
    indicator("delta").textContent = formatChf(totalDelta);
    indicator("percent").textContent = sumBaseline ? ((totalDelta > 0 ? "+" : "") + (totalDelta / sumBaseline * 100).toFixed(2).replace(".", ",") + "\u00a0% de la référence") : "—";
    if (breakevenIndex >= 0) {
      indicator("breakeven").textContent = months[breakevenIndex].label;
      indicator("breakeven-note").textContent = firstSign > 0 ? "les économies cumulées compensent les charges engagées depuis le début de la période" : "les charges cumulées absorbent les économies réalisées depuis le début de la période";
    } else {
      indicator("breakeven").textContent = "—";
      indicator("breakeven-note").textContent = firstSign === 0 ? "aucun écart sur la période" : (firstSign > 0 ? "les charges cumulées restent supérieures aux économies sur toute la période" : "les économies cumulées restent supérieures aux charges sur toute la période");
    }
    indicator("steady").textContent = formatChf(deltas[to]);
    indicator("steady-year").textContent = "soit " + formatChf(deltas[to] * 12) + " par an en régime";
    indicator("extreme").textContent = formatChf(deltas[extremeIndex]);
    indicator("extreme-month").textContent = "en " + months[extremeIndex].label;

    // Conflits visibles côté client (même personne, périodes qui se chevauchent).
    if (conflictsNode) {
      const found = conflicts(selected);
      conflictsNode.hidden = found.length === 0;
      conflictsNode.textContent = found.length ? "Chevauchement sur une même personne : " + found.join(" ; ") + ". La publication refuserait cette combinaison." : "";
    }

    // Tableau : lignes de la fenêtre, colonnes de simulation, totaux.
    let cumulRow = 0;
    rows.forEach(function (row, i) {
      const inside = i >= from && i <= to;
      row.hidden = !inside;
      if (!inside) return;
      cumulRow += deltas[i];
      const cells = row.querySelectorAll("[data-sim-cell]");
      if (cells.length === 3) { cells[0].textContent = formatFrancs(simulation[i]); cells[1].textContent = formatFrancs(deltas[i]); cells[2].textContent = formatFrancs(cumulRow); }
    });
    const totalLabel = scope.querySelector("[data-total-label]");
    if (totalLabel) totalLabel.textContent = "Total " + monthsCount + " mois";
    const totals = { value: sumSimulation, delta: totalDelta, cumul: totalDelta };
    for (const cell of scope.querySelectorAll("[data-sim-total]")) cell.textContent = formatFrancs(totals[cell.dataset.simTotal]);

    // Graphique du cumul.
    if (cumul) {
      const maxAbs = Math.max.apply(null, cumulative.map(Math.abs).concat([1]));
      const top = maxAbs * 1.1, bottom = -maxAbs * 1.1;
      cumul.querySelector('[data-cumul-axis="max"]').textContent = formatFrancs(top);
      cumul.querySelector('[data-cumul-axis="min"]').textContent = formatFrancs(bottom);
      const line = cumul.querySelector("[data-cumul-line]");
      line.setAttribute("points", pointsFor(cumulative, bottom, top, 0, cumulative.length - 1));
      const marker = cumul.querySelector("[data-cumul-breakeven]");
      if (breakevenIndex >= 0) {
        const x = ((breakevenIndex - from) * 100 / count).toFixed(2);
        marker.setAttribute("cx", x); marker.setAttribute("cy", "50"); marker.hidden = false;
      } else { marker.hidden = true; }
    }
  }

  [startSelect, endSelect].concat(scenarioBoxes, seriesBoxes).forEach(function (control) { control.addEventListener("change", render); });
  render();
}
initSimulation(document);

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
