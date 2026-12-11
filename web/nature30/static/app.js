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

    // Graphiques de l'écart : barres mensuelles (échelle propre) puis cumul (aire + ligne), même axe temporel.
    if (cumul) {
      const xOf = function (i) { return (i - from) * 100 / count; };
      const svgEl = function (tag) { return document.createElementNS("http://www.w3.org/2000/svg", tag); };
      // Échelle « ronde » incluant zéro ; renvoie les fonctions de projection et la position du zéro.
      const scale = function (values) {
        const extent = values.concat([0]);
        let top = Math.max.apply(null, extent), bottom = Math.min.apply(null, extent);
        const step = Math.pow(10, Math.floor(Math.log10(Math.max(top - bottom, 1)))) / 2;
        top = top > 0 ? Math.ceil(top * 1.1 / step) * step : 0;
        bottom = bottom < 0 ? Math.floor(bottom * 1.1 / step) * step : 0;
        if (top === bottom) { top = step; bottom = -step; }
        const yOf = function (v) { return 90 - (v - bottom) / (top - bottom) * 80; };
        return { top: top, bottom: bottom, yOf: yOf, zeroY: yOf(0) };
      };
      const applyAxis = function (prefix, sc) {
        const axisMax = cumul.querySelector('[data-' + prefix + '-axis="max"]'), axisMin = cumul.querySelector('[data-' + prefix + '-axis="min"]'), axisZero = cumul.querySelector('[data-' + prefix + '-axis="zero"]');
        axisMax.textContent = formatFrancs(sc.top); axisMin.textContent = formatFrancs(sc.bottom);
        axisMax.style.top = "10%"; axisMin.style.top = "90%"; axisZero.style.top = sc.zeroY.toFixed(2) + "%";
        axisZero.hidden = sc.zeroY < 17 || sc.zeroY > 83;
        const zero = cumul.querySelector("[data-" + prefix + "-zero]");
        zero.setAttribute("y1", sc.zeroY.toFixed(2)); zero.setAttribute("y2", sc.zeroY.toFixed(2));
        const tickBox = cumul.querySelector("[data-" + prefix + "-ticks]");
        tickBox.innerHTML = "";
        ticks.forEach(function (t) {
          const line = svgEl("line");
          line.setAttribute("x1", t.x); line.setAttribute("x2", t.x); line.setAttribute("y1", "10"); line.setAttribute("y2", "90"); line.setAttribute("class", "chart-tick");
          tickBox.appendChild(line);
        });
      };
      const slot = 100 / Math.max(monthsCount, 1);
      const hoverZones = function (prefix) {
        const hover = cumul.querySelector("[data-" + prefix + "-hover]");
        hover.innerHTML = "";
        for (let i = from; i <= to; i++) {
          const zone = svgEl("rect");
          zone.setAttribute("x", Math.max(0, xOf(i) - slot / 2).toFixed(2)); zone.setAttribute("width", slot.toFixed(2)); zone.setAttribute("y", "0"); zone.setAttribute("height", "100");
          zone.setAttribute("class", "chart-hover");
          const title = svgEl("title");
          title.textContent = months[i].label + " · écart du mois " + formatChf(deltas[i]) + " · cumul " + formatChf(cumulative[i - from]) + " · simulation " + formatChf(simulation[i]) + " (référence " + formatChf(baseline[i]) + ")";
          zone.appendChild(title); hover.appendChild(zone);
        }
      };

      // 1. Écart du mois.
      const monthly = scale(deltas.slice(from, to + 1));
      applyAxis("monthly", monthly);
      const barWidth = Math.min(slot * 0.6, 3.5);
      const bars = cumul.querySelector("[data-monthly-bars]");
      bars.innerHTML = "";
      for (let i = from; i <= to; i++) {
        const d = deltas[i];
        if (Math.round(d) === 0) continue;
        const bar = svgEl("rect");
        bar.setAttribute("x", Math.min(100 - barWidth, Math.max(0, xOf(i) - barWidth / 2)).toFixed(2)); bar.setAttribute("width", barWidth.toFixed(2));
        bar.setAttribute("y", Math.min(monthly.zeroY, monthly.yOf(d)).toFixed(2)); bar.setAttribute("height", Math.abs(monthly.zeroY - monthly.yOf(d)).toFixed(2));
        bar.setAttribute("class", d > 0 ? "chart-bar chart-bar-cost" : "chart-bar chart-bar-saving");
        bars.appendChild(bar);
      }
      hoverZones("monthly");

      // 2. Écart cumulé : aires au-dessus (surcoût) et en dessous (économie) de zéro, avec les passages par zéro.
      const sc = scale(cumulative);
      applyAxis("cumul", sc);
      const yOf = sc.yOf, zeroY = sc.zeroY;
      const area = function (sign) {
        const pts = [[0, zeroY]];
        cumulative.forEach(function (v, i) {
          if (i > 0) {
            const prev = cumulative[i - 1];
            if ((prev > 0 && v < 0) || (prev < 0 && v > 0)) pts.push([xOf(from + i - 1) + prev / (prev - v) * (xOf(from + i) - xOf(from + i - 1)), zeroY]);
          }
          pts.push([xOf(from + i), yOf(sign > 0 ? Math.max(v, 0) : Math.min(v, 0))]);
        });
        pts.push([xOf(to), zeroY]);
        return pts.map(function (p) { return p[0].toFixed(2) + "," + p[1].toFixed(2); }).join(" ");
      };
      cumul.querySelector('[data-cumul-area="cost"]').setAttribute("points", area(1));
      cumul.querySelector('[data-cumul-area="saving"]').setAttribute("points", area(-1));
      cumul.querySelector("[data-cumul-line]").setAttribute("points", cumulative.map(function (v, i) { return xOf(from + i).toFixed(2) + "," + yOf(v).toFixed(2); }).join(" "));
      hoverZones("cumul");
      const yearBox = cumul.querySelector("[data-cumul-years]");
      yearBox.innerHTML = "";
      ticks.forEach(function (t) { const span = document.createElement("span"); span.textContent = t.year; span.style.left = t.x + "%"; yearBox.appendChild(span); });
      // Annotations : fin de période, point d'équilibre.
      const endLabel = cumul.querySelector("[data-cumul-end]");
      endLabel.textContent = "Fin " + months[to].label + " : " + formatChf(totalDelta);
      endLabel.style.top = yOf(totalDelta).toFixed(2) + "%"; endLabel.hidden = false;
      const marker = cumul.querySelector("[data-cumul-breakeven]"), markerLabel = cumul.querySelector("[data-cumul-breakeven-label]");
      if (breakevenIndex >= 0) {
        const x = xOf(breakevenIndex).toFixed(2);
        marker.setAttribute("cx", x); marker.setAttribute("cy", zeroY.toFixed(2)); marker.hidden = false;
        markerLabel.textContent = "Équilibre · " + months[breakevenIndex].label;
        markerLabel.style.left = x + "%"; markerLabel.style.top = zeroY.toFixed(2) + "%"; markerLabel.hidden = false;
      } else { marker.hidden = true; markerLabel.hidden = true; }
      // Contexte en clair.
      const names = selected.map(function (s) { return s.name + " (n° " + s.id + ")"; });
      cumul.querySelector("[data-cumul-caption]").textContent = months[from].label + " – " + months[to].label + " · " + monthsCount + " mois · " + (selected.length ? (selected.length + " scénario" + (selected.length > 1 ? "s" : "") + " : " + names.join(" ; ")) : "aucun scénario coché");
      const steadyAbs = formatChf(Math.abs(deltas[to]));
      let summary;
      if (!selected.length) summary = "Aucun scénario coché : la simulation est égale à la référence, l'écart est nul.";
      else if (Math.round(totalDelta) === 0) summary = "Sur " + monthsCount + " mois, les scénarios cochés laissent les charges inchangées par rapport à la référence.";
      else {
        const pct = Math.abs(totalDelta / sumBaseline * 100).toFixed(2).replace(".", ",");
        const verb = selected.length > 1 ? (totalDelta < 0 ? "réduisent" : "augmentent") : (totalDelta < 0 ? "réduit" : "augmente");
        summary = "Sur " + monthsCount + " mois, " + (selected.length > 1 ? "les " + selected.length + " scénarios cochés " : "le scénario coché ") + verb + " les charges de " + formatChf(Math.abs(totalDelta)) + " par rapport à la référence (" + (totalDelta < 0 ? "−" : "+") + pct + "\u00a0%). "
          + (Math.round(deltas[to]) === 0 ? "Au dernier mois, l'écart mensuel est nul." : "En régime (dernier mois), " + (deltas[to] < 0 ? "l'économie" : "le surcoût") + " est de " + steadyAbs + " par mois.")
          + (breakevenIndex >= 0 ? " Le cumul change de signe en " + months[breakevenIndex].label + " (point d'équilibre)." : projectedBreakeven());
      }
      cumul.querySelector("[data-cumul-summary]").textContent = summary;
      function projectedBreakeven() {
        const steady = deltas[to];
        if (Math.round(steady) === 0 || (steady > 0) === (totalDelta > 0)) return " Le cumul ne change pas de signe sur la période.";
        const needed = Math.ceil(Math.abs(totalDelta) / Math.abs(steady));
        const monthIndex = Number(months[to].month.slice(5, 7)) - 1 + needed;
        const year = Number(months[to].month.slice(0, 4)) + Math.floor(monthIndex / 12);
        const label = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."][monthIndex % 12] + " " + year;
        return " Le cumul ne change pas de signe sur la période ; au rythme du dernier mois (" + formatChf(steady) + "), l'équilibre serait atteint vers " + label + ", hors période analysée.";
      }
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
