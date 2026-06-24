/**
 * PulseTrack — Employee Dashboard
 * Handles API calls, dashboard card updates, department filter,
 * and renders a real Gantt chart from task data.
 */

"use strict";

// ── Config ───────────────────────────────────────────────────────────────────
const API_BASE = "http://localhost:5000";

// ── DOM refs ─────────────────────────────────────────────────────────────────
const fileInput       = document.getElementById("fileInput");
const fileNameEl      = document.getElementById("fileName");
const uploadBtn       = document.getElementById("uploadBtn");
const clearBtn        = document.getElementById("clearBtn");
const deptFilter      = document.getElementById("deptFilter");
const ganttChart      = document.getElementById("ganttChart");
const ganttEmpty      = document.getElementById("ganttEmpty");
const toastEl         = document.getElementById("toast");

// Stat cards
const elEmployees = document.getElementById("totalEmployees");
const elTasks     = document.getElementById("totalTasks");
const elDepts     = document.getElementById("totalDepts");
const elDelayed   = document.getElementById("delayedTasks");

// ── State ────────────────────────────────────────────────────────────────────
let allRecords = [];      // full dataset from backend
let toastTimer = null;    // debounce toast hide

// ── Utility: format a YYYY-MM-DD string into "DD MMM YYYY" ──────────────────
function fmtDate(str) {
  if (!str) return "—";
  const d = new Date(str + "T00:00:00");
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

// ── Utility: short date for axis ticks "DD MMM" ─────────────────────────────
function shortDate(str) {
  if (!str) return "";
  const d = new Date(str + "T00:00:00");
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
}

// ── Toast notification ───────────────────────────────────────────────────────
function showToast(msg, type = "info", duration = 3500) {
  toastEl.textContent  = msg;
  toastEl.className    = `toast ${type} show`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.classList.remove("show");
  }, duration);
}

// ── Animated counter ─────────────────────────────────────────────────────────
function animateCount(el, target, duration = 600) {
  const start = parseInt(el.textContent) || 0;
  const diff  = target - start;
  if (diff === 0) return;

  el.classList.add("counting");
  const startTime = performance.now();

  function step(now) {
    const elapsed  = now - startTime;
    const progress = Math.min(elapsed / duration, 1);
    const eased    = 1 - Math.pow(1 - progress, 3);  // ease-out cubic
    el.textContent = Math.round(start + diff * eased);
    if (progress < 1) requestAnimationFrame(step);
    else {
      el.textContent = target;
      el.classList.remove("counting");
    }
  }
  requestAnimationFrame(step);
}

// ── Update summary cards ─────────────────────────────────────────────────────
function updateCards(records) {
  const uniqueEmployees  = new Set(records.map(r => r.employee)).size;
  const uniqueDepts      = new Set(records.map(r => r.department)).size;
  const delayedCount     = records.filter(r => r.delay_days && r.delay_days > 0).length;

  animateCount(elEmployees, uniqueEmployees);
  animateCount(elTasks,     records.length);
  animateCount(elDepts,     uniqueDepts);
  animateCount(elDelayed,   delayedCount);
}

// ── Populate department filter ────────────────────────────────────────────────
function populateDeptFilter(records) {
  const depts  = [...new Set(records.map(r => r.department))].sort();
  const current = deptFilter.value;

  // Remove old options except "All"
  while (deptFilter.options.length > 1) deptFilter.remove(1);

  depts.forEach(d => {
    const opt = document.createElement("option");
    opt.value = opt.textContent = d;
    deptFilter.appendChild(opt);
  });

  // Restore selection if still valid
  if (depts.includes(current)) deptFilter.value = current;
}

// ── Gantt chart renderer ─────────────────────────────────────────────────────
function renderGantt(records) {
  ganttChart.innerHTML = "";

  if (!records || records.length === 0) {
    ganttChart.classList.remove("visible");
    ganttEmpty.style.display = "flex";
    return;
  }

  ganttEmpty.style.display = "none";
  ganttChart.classList.add("visible");

  // ── 1. Compute global date range ─────────────────────────────────────────
  const dates = records.flatMap(r =>
    [r.start_date, r.end_date, r.deadline].filter(Boolean)
  ).map(s => new Date(s + "T00:00:00"));

  const minDate = new Date(Math.min(...dates));
  const maxDate = new Date(Math.max(...dates));

  // Pad by a few days on each side so bars don't hug the edges
  minDate.setDate(minDate.getDate() - 2);
  maxDate.setDate(maxDate.getDate() + 3);

  const totalMs   = maxDate - minDate;
  const totalDays = totalMs / 86400000;

  // Helper: convert a date string → % from left
  function toPercent(str) {
    if (!str) return null;
    const d = new Date(str + "T00:00:00");
    return ((d - minDate) / totalMs) * 100;
  }

  // ── 2. Build tick marks (roughly every 7 days or adjusted) ───────────────
  const tickInterval = totalDays <= 30  ? 3  :
                       totalDays <= 90  ? 7  :
                       totalDays <= 180 ? 14 : 30;

  const ticks = [];
  const cur = new Date(minDate);
  while (cur <= maxDate) {
    ticks.push(new Date(cur));
    cur.setDate(cur.getDate() + tickInterval);
  }

  // ── 3. Header ─────────────────────────────────────────────────────────────
  const header = document.createElement("div");
  header.className = "gantt-header";

  const headerLabels = document.createElement("div");
  headerLabels.className = "gantt-header-labels";
  headerLabels.textContent = "Employee / Task";

  const headerDates = document.createElement("div");
  headerDates.className = "gantt-header-dates";

  ticks.forEach(tick => {
    const pct   = ((tick - minDate) / totalMs) * 100;
    const wrap  = document.createElement("div");
    wrap.className = "gantt-tick";
    wrap.style.left = `${pct}%`;

    const line  = document.createElement("div");
    line.className = "gantt-tick-line";

    const label = document.createElement("div");
    label.className  = "gantt-tick-label";
    label.textContent = shortDate(tick.toISOString().slice(0, 10));

    wrap.append(line, label);
    headerDates.appendChild(wrap);
  });

  header.append(headerLabels, headerDates);
  ganttChart.appendChild(header);

  // ── 4. Rows ────────────────────────────────────────────────────────────────
  records.forEach((rec, idx) => {
    const row = document.createElement("div");
    row.className  = "gantt-row";
    row.style.animationDelay = `${idx * 30}ms`;

    // Label column
    const labelCol = document.createElement("div");
    labelCol.className = "gantt-row-label";

    const empName  = document.createElement("div");
    empName.className   = "gantt-employee-name";
    empName.textContent = rec.employee;
    empName.title       = rec.employee;

    const taskName = document.createElement("div");
    taskName.className   = "gantt-task-name";
    taskName.textContent = rec.task;
    taskName.title       = rec.task;

    labelCol.append(empName, taskName);

    // Timeline column
    const timeline = document.createElement("div");
    timeline.className = "gantt-row-timeline";

    // Draw vertical grid lines for each tick
    ticks.forEach(tick => {
      const isToday = tick.toDateString() === new Date().toDateString();
      const gl = document.createElement("div");
      gl.className = isToday ? "gantt-gridline today" : "gantt-gridline";
      gl.style.left = `${((tick - minDate) / totalMs) * 100}%`;
      timeline.appendChild(gl);
    });

    // Draw the bar
    const startPct = toPercent(rec.start_date);
    const endPct   = toPercent(rec.end_date);

    if (startPct !== null && endPct !== null) {
      const widthPct  = Math.max(endPct - startPct, 0.5);
      const progress  = Math.min(Math.max(parseFloat(rec.progress) || 0, 0), 100);
      const completed = (progress / 100) * widthPct;
      const remaining = widthPct - completed;

      const track = document.createElement("div");
      track.className = "gantt-bar-track";
      if (progress < 100) track.classList.add("in-progress");
      track.style.left  = `${startPct}%`;
      track.style.width = `${widthPct}%`;

      // Tooltip
      track.title = [
        `${rec.employee} — ${rec.task}`,
        `Start: ${fmtDate(rec.start_date)}`,
        `End:   ${fmtDate(rec.end_date)}`,
        `Deadline: ${fmtDate(rec.deadline)}`,
        `Progress: ${progress}%`,
        `Status: ${rec.delay_label}`
      ].join("\n");

      // Green (completed) fill
      const fill = document.createElement("div");
      fill.className = "gantt-bar-fill";
      fill.style.width = `${(completed / widthPct) * 100}%`;

      // Violet (remaining) fill – sits beside the green
      const rem = document.createElement("div");
      rem.className  = "gantt-bar-remaining";
      rem.style.width = `${(remaining / widthPct) * 100}%`;

      // Progress percentage label
      const pctLabel = document.createElement("div");
      pctLabel.className   = "gantt-bar-pct";
      pctLabel.textContent = `${Math.round(progress)}%`;

      track.append(fill, rem, pctLabel);
      timeline.appendChild(track);

      // Delay badge – placed to the right of the bar
      const badge = document.createElement("div");
      badge.className = "delay-badge " + (rec.delay_days && rec.delay_days > 0 ? "late" : "on-time");
      badge.style.position = "absolute";
      badge.style.top       = "50%";
      badge.style.transform = "translateY(-50%)";
      badge.style.left      = `${Math.min(endPct + 0.5, 97)}%`;
      badge.textContent     = rec.delay_label;
      timeline.appendChild(badge);
    }

    row.append(labelCol, timeline);
    ganttChart.appendChild(row);
  });
}

// ── Fetch data from backend and refresh UI ─────────────────────────────────
async function fetchAndRender(dept = "") {
  try {
    const url = dept
      ? `${API_BASE}/data?department=${encodeURIComponent(dept)}`
      : `${API_BASE}/data`;

    const res = await fetch(url);
    if (!res.ok) throw new Error(`Server error ${res.status}`);

    const records = await res.json();
    allRecords = records;

    updateCards(records);
    populateDeptFilter(records);
    renderGantt(records);
  } catch (err) {
    showToast("Could not load data from server. Is the backend running?", "error");
    console.error(err);
  }
}

// ── File input: show chosen file name ────────────────────────────────────────
fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  fileNameEl.textContent = file ? file.name : "No file chosen";
});

// ── Upload button ─────────────────────────────────────────────────────────────
uploadBtn.addEventListener("click", async () => {
  const file = fileInput.files[0];
  if (!file) {
    showToast("Please choose an Excel file first.", "error");
    return;
  }

  uploadBtn.disabled    = true;
  uploadBtn.textContent = "Uploading…";

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res  = await fetch(`${API_BASE}/upload`, { method: "POST", body: formData });
    const data = await res.json();

    if (!res.ok) {
      showToast(data.error || "Upload failed.", "error");
      return;
    }

    showToast(
      `✓ Upload successful — ${data.inserted} added, ${data.updated} updated.`,
      "success"
    );

    // Reset file input
    fileInput.value    = "";
    fileNameEl.textContent = "No file chosen";

    // Refresh dashboard
    await fetchAndRender(deptFilter.value);
  } catch (err) {
    showToast("Network error. Please check the backend server.", "error");
    console.error(err);
  } finally {
    uploadBtn.disabled    = false;
    uploadBtn.textContent = "Upload Excel";
  }
});

// ── Clear button ──────────────────────────────────────────────────────────────
clearBtn.addEventListener("click", async () => {
  if (!confirm("Clear all data? This cannot be undone.")) return;

  try {
    const res = await fetch(`${API_BASE}/clear`, { method: "DELETE" });
    if (!res.ok) throw new Error("Clear failed");

    showToast("All data cleared.", "info");

    // Reset UI
    allRecords = [];
    [elEmployees, elTasks, elDepts, elDelayed].forEach(el => (el.textContent = "0"));

    // Remove dept options except "All"
    while (deptFilter.options.length > 1) deptFilter.remove(1);
    deptFilter.value = "";

    renderGantt([]);
  } catch (err) {
    showToast("Could not clear data.", "error");
    console.error(err);
  }
});

// ── Department filter change ──────────────────────────────────────────────────
deptFilter.addEventListener("change", () => {
  const dept = deptFilter.value;
  // Filter locally for speed
  const filtered = dept
    ? allRecords.filter(r => r.department === dept)
    : allRecords;

  // Update cards with full dataset for counts, gantt with filtered view
  updateCards(allRecords);
  renderGantt(filtered);
});

// ── Initial load ──────────────────────────────────────────────────────────────
fetchAndRender();