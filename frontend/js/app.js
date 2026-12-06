(() => {
  "use strict";

  const state = {
    sessionId: null,
    inspection: null,
    mapping: {},
    rules: {
      processing_date: new Date().toISOString().slice(0, 10),
      overdue: { enabled: true, pending_statuses: ["Pending", "Open", "In Progress", "Overdue", "On Hold"] },
      due_shortly: { enabled: true, window_days: 7, pending_statuses: ["Pending", "Open", "In Progress", "On Hold"] },
      incomplete: { enabled: true, mandatory_fields: ["reference_id", "description", "due_date", "status"] },
      duplicate: { enabled: true, key_fields: ["reference_id"] },
      high_value: { enabled: true, threshold: 10000 },
      invalid_status: { enabled: true, accepted_statuses: ["Pending", "Open", "In Progress", "Completed", "Closed", "Cancelled", "On Hold"] },
    },
    processed: null,
    groqConfigured: false,
    groqModel: "",
  };

  const BUSINESS_FIELD_LABELS = {
    reference_id: "Reference / Account ID",
    description: "Description / Item",
    due_date: "Due Date",
    completion_date: "Completion Date",
    status: "Status",
    amount: "Amount / Value",
    owner: "Owner / Responsible",
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);

  function showAlert(msg, type = "error") {
    const el = $("globalAlert");
    el.textContent = msg;
    el.className = `alert alert-${type}`;
    el.classList.remove("hidden");
  }

  function clearAlert() {
    $("globalAlert").classList.add("hidden");
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function severityClass(sev) {
    if (sev === "Critical") return "pill-crit";
    if (sev === "High") return "pill-high";
    if (sev === "Medium") return "pill-warn";
    return "pill-muted";
  }

  function setStagesFromInspection(inspection) {
    resetStages();
    markStage("uploaded", true, null);
    markStage("inspected", true, `${inspection.file_reading_ms} ms`);
  }

  function setStagesFromProcessed(stages, timings) {
    stages.forEach((st) => {
      markStage(st.stage, st.completed, st.duration_ms != null ? `${st.duration_ms} ms` : "");
    });
    if (timings) {
      const badge = $("totalTimingBadge");
      badge.textContent = `Total processing time: ${timings.total_processing_ms} ms`;
      badge.classList.remove("hidden");
    }
  }

  function resetStages() {
    document.querySelectorAll("#stageList .stage-item").forEach((li) => {
      li.classList.remove("completed");
      li.querySelector(".stage-time").textContent = "";
    });
    $("totalTimingBadge").classList.add("hidden");
  }

  function markStage(stageKey, completed, timeText) {
    const el = document.querySelector(`#stageList .stage-item[data-stage="${stageKey}"]`);
    if (!el) return;
    el.classList.toggle("completed", Boolean(completed));
    if (timeText) el.querySelector(".stage-time").textContent = timeText;
  }

  async function initHealth() {
    try {
      const res = await fetch("/api/health");
      const data = await res.json();
      state.groqConfigured = Boolean(data.groq_configured);
      state.groqModel = data.groq_model || "";
      $("healthBadge").textContent = "Backend Ready";
      $("healthBadge").className = "pill pill-ok";

      const groqBadge = $("groqBadge");
      if (state.groqConfigured) {
        groqBadge.textContent = `Groq Optional: Ready (${state.groqModel})`;
        groqBadge.className = "pill pill-navy";
      } else {
        groqBadge.textContent = "Groq Optional: Not Configured (Deterministic Mode)";
        groqBadge.className = "pill pill-muted";
      }
    } catch {
      $("healthBadge").textContent = "Backend Unreachable";
      $("healthBadge").className = "pill pill-crit";
    }
  }

  // Upload handling
  function initUploadEvents() {
    const dropZone = $("dropZone");
    const fileInput = $("fileInput");
    const browseBtn = $("browseBtn");

    browseBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      fileInput.click();
    });
    dropZone.addEventListener("click", () => fileInput.click());
    dropZone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });

    dropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropZone.classList.add("drag-over");
    });
    dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
    dropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropZone.classList.remove("drag-over");
      if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        uploadFile(e.dataTransfer.files[0]);
      }
    });

    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files.length > 0) {
        uploadFile(fileInput.files[0]);
      }
    });

    $("sheetSelect").addEventListener("change", async (e) => {
      if (!state.sessionId) return;
      clearAlert();
      try {
        const res = await fetch(
          `/api/sessions/${state.sessionId}/sheet?sheet_name=${encodeURIComponent(e.target.value)}`,
          { method: "POST" }
        );
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to switch worksheet.");
        onInspectionReceived(data);
      } catch (err) {
        showAlert(err.message);
      }
    });
  }

  async function uploadFile(file) {
    clearAlert();
    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch("/api/upload", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "File upload failed.");
      onInspectionReceived(data);
    } catch (err) {
      showAlert(err.message);
    }
  }

  function onInspectionReceived(inspection) {
    state.sessionId = inspection.session_id;
    state.inspection = inspection;
    state.processed = null;
    $("resultsWorkspace").classList.add("hidden");

    setStagesFromInspection(inspection);

    // File summary bar
    $("fileSummaryBar").classList.remove("hidden");
    $("metaFilename").textContent = inspection.filename;
    $("metaFormat").textContent = inspection.file_format;
    $("metaRows").textContent = inspection.row_count.toLocaleString();
    $("metaCols").textContent = inspection.column_count;
    $("metaExactDups").textContent = inspection.exact_duplicate_row_count;
    $("metaReadMs").textContent = `${inspection.file_reading_ms} ms`;

    // Multi-sheet selector
    const sheetWrap = $("sheetSelectorWrap");
    const sheetSel = $("sheetSelect");
    if (inspection.sheet_names && inspection.sheet_names.length > 1) {
      sheetSel.innerHTML = inspection.sheet_names
        .map((s) => `<option value="${escapeHtml(s)}" ${s === inspection.selected_sheet ? "selected" : ""}>${escapeHtml(s)}</option>`)
        .join("");
      sheetWrap.classList.remove("hidden");
    } else {
      sheetWrap.classList.add("hidden");
    }

    renderPreview(inspection);
    initMappingAndRules(inspection);

    $("previewSection").classList.remove("hidden");
    $("configSection").classList.remove("hidden");
  }

  function renderPreview(inspection) {
    // Column profiles
    const profBody = document.querySelector("#columnProfileTable tbody");
    profBody.innerHTML = inspection.column_profiles
      .map(
        (cp) => `
      <tr>
        <td><strong>${escapeHtml(cp.name)}</strong></td>
        <td><span class="pill pill-navy">${escapeHtml(cp.dtype)}</span></td>
        <td>${cp.non_null_count}</td>
        <td>${cp.missing_count} (${cp.missing_pct}%)</td>
        <td>${cp.unique_count}</td>
        <td>${cp.sample_values.map((v) => `<code>${escapeHtml(v)}</code>`).join(", ") || "<em>empty</em>"}</td>
      </tr>`
      )
      .join("");

    // Sample records
    const headEl = document.querySelector("#sampleRecordsTable thead");
    const bodyEl = document.querySelector("#sampleRecordsTable tbody");
    headEl.innerHTML =
      "<tr><th>Row</th>" +
      inspection.columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("") +
      "</tr>";
    bodyEl.innerHTML = inspection.sample_records
      .map(
        (rec) =>
          `<tr><td>${rec._row}</td>` +
          inspection.columns.map((c) => `<td>${escapeHtml(rec[c] || "")}</td>`).join("") +
          "</tr>"
      )
      .join("");
  }

  function initMappingAndRules(inspection) {
    state.mapping = {};
    inspection.mapping_suggestions.forEach((s) => {
      state.mapping[s.business_field] = s.suggested_column || null;
    });

    // Adjust default mandatory fields to only mapped fields initially
    const mappedDefaults = ["reference_id", "description", "due_date", "status"].filter(
      (f) => Boolean(state.mapping[f])
    );
    state.rules.incomplete.mandatory_fields = mappedDefaults.length
      ? mappedDefaults
      : ["reference_id"];
    if (!state.mapping.reference_id) {
      const firstMapped = Object.keys(state.mapping).find((k) => state.mapping[k]);
      state.rules.duplicate.key_fields = firstMapped ? [firstMapped] : ["reference_id"];
    } else {
      state.rules.duplicate.key_fields = ["reference_id"];
    }

    $("processingDateInput").value = state.rules.processing_date;
    renderMappingControls(inspection);
    renderRuleControls();
  }

  function renderMappingControls(inspection) {
    const container = $("mappingList");
    const cols = inspection.columns;

    container.innerHTML = inspection.mapping_suggestions
      .map((s) => {
        const currentVal = state.mapping[s.business_field] || "";
        const confBadge =
          s.confidence === "high"
            ? '<span class="pill pill-ok">Auto: High</span>'
            : s.confidence === "medium"
            ? '<span class="pill pill-warn">Auto: Medium</span>'
            : '<span class="pill pill-muted">Unmapped</span>';
        const options =
          `<option value="">-- Not Mapped --</option>` +
          cols
            .map(
              (c) =>
                `<option value="${escapeHtml(c)}" ${c === currentVal ? "selected" : ""}>${escapeHtml(c)}</option>`
            )
            .join("");

        return `
        <div class="mapping-row">
          <div>
            <div class="mapping-field-title">${escapeHtml(s.label)} ${confBadge}</div>
            <div class="mapping-field-desc">${escapeHtml(s.description)}</div>
          </div>
          <select data-map-field="${escapeHtml(s.business_field)}">${options}</select>
        </div>`;
      })
      .join("");

    container.querySelectorAll("select[data-map-field]").forEach((sel) => {
      sel.addEventListener("change", (e) => {
        const field = e.target.getAttribute("data-map-field");
        state.mapping[field] = e.target.value || null;
        validateMappingConflicts();
        renderRuleControls();
        markStage("mapped", true, null);
      });
    });

    validateMappingConflicts();
  }

  function validateMappingConflicts() {
    const used = {};
    const conflicts = [];
    for (const [field, col] of Object.entries(state.mapping)) {
      if (!col) continue;
      if (used[col]) {
        conflicts.push(`"${col}" is mapped to both ${BUSINESS_FIELD_LABELS[used[col]]} and ${BUSINESS_FIELD_LABELS[field]}.`);
      } else {
        used[col] = field;
      }
    }
    const warn = $("mappingWarning");
    if (conflicts.length > 0) {
      warn.textContent = conflicts.join(" ");
      warn.classList.remove("hidden");
      $("runProcessingBtn").disabled = true;
    } else {
      warn.classList.add("hidden");
      $("runProcessingBtn").disabled = false;
    }
  }

  function renderRuleControls() {
    const m = state.mapping;
    const mappedFields = Object.keys(m).filter((k) => Boolean(m[k]));
    const activeContainer = $("activeRulesList");
    const unavailableBox = $("unavailableRulesBox");
    const unavailableList = $("unavailableRulesList");

    const rulesMeta = [
      {
        key: "overdue",
        title: "Rule 1 — Overdue Records",
        applicable: Boolean(m.due_date && m.status),
        missingReason: "Requires both Due Date and Status columns to be mapped.",
        controlsHtml: () =>
          `<label>Pending statuses (comma-separated): <input type="text" id="overduePendingInput" value="${escapeHtml(state.rules.overdue.pending_statuses.join(", "))}" style="min-width:260px"/></label>`,
      },
      {
        key: "due_shortly",
        title: "Rule 2 — Records Due Shortly",
        applicable: Boolean(m.due_date && m.status),
        missingReason: "Requires both Due Date and Status columns to be mapped.",
        controlsHtml: () =>
          `<label>Alert window (days): <input type="number" id="dueSoonDaysInput" min="0" max="365" value="${state.rules.due_shortly.window_days}" style="width:80px"/></label>`,
      },
      {
        key: "incomplete",
        title: "Rule 3 — Incomplete Records",
        applicable: mappedFields.length > 0,
        missingReason: "Requires at least one mapped business field.",
        controlsHtml: () =>
          `<span>Mandatory fields:</span><div class="checkbox-pills">` +
          mappedFields
            .map(
              (f) =>
                `<label><input type="checkbox" class="mandatory-chk" value="${f}" ${state.rules.incomplete.mandatory_fields.includes(f) ? "checked" : ""}/> ${escapeHtml(BUSINESS_FIELD_LABELS[f])}</label>`
            )
            .join("") +
          `</div>`,
      },
      {
        key: "duplicate",
        title: "Rule 4 — Duplicate Records",
        applicable: mappedFields.length > 0,
        missingReason: "Requires at least one mapped field to check duplicates.",
        controlsHtml: () =>
          `<span>Duplicate key fields:</span><div class="checkbox-pills">` +
          mappedFields
            .map(
              (f) =>
                `<label><input type="checkbox" class="dupkey-chk" value="${f}" ${state.rules.duplicate.key_fields.includes(f) ? "checked" : ""}/> ${escapeHtml(BUSINESS_FIELD_LABELS[f])}</label>`
            )
            .join("") +
          `</div>`,
      },
      {
        key: "high_value",
        title: "Rule 5 — High-Value Records",
        applicable: Boolean(m.amount),
        missingReason: "Requires the Amount / Value column to be mapped.",
        controlsHtml: () =>
          `<label>Threshold amount (&gt;): <input type="number" id="highValThresholdInput" min="0" step="0.01" value="${state.rules.high_value.threshold}" style="width:130px"/></label>`,
      },
      {
        key: "invalid_status",
        title: "Rule 6 — Invalid Status",
        applicable: Boolean(m.status),
        missingReason: "Requires the Status column to be mapped.",
        controlsHtml: () =>
          `<label>Accepted statuses: <input type="text" id="acceptedStatusesInput" value="${escapeHtml(state.rules.invalid_status.accepted_statuses.join(", "))}" style="min-width:300px"/></label>`,
      },
    ];

    const activeHtml = [];
    const unavailableHtml = [];

    rulesMeta.forEach((r) => {
      if (!r.applicable) {
        unavailableHtml.push(`<li><strong>${escapeHtml(r.title)}:</strong> ${escapeHtml(r.missingReason)}</li>`);
        return;
      }
      const enabled = state.rules[r.key].enabled;
      activeHtml.push(`
        <div class="rule-card">
          <div class="rule-card-head">
            <label class="rule-toggle">
              <input type="checkbox" class="rule-enable-chk" data-rule="${r.key}" ${enabled ? "checked" : ""}/>
              <span>${escapeHtml(r.title)}</span>
            </label>
            <span class="pill ${enabled ? "pill-navy" : "pill-muted"}">${enabled ? "Enabled" : "Disabled"}</span>
          </div>
          <div class="rule-controls ${enabled ? "" : "hidden"}">${r.controlsHtml()}</div>
        </div>
      `);
    });

    activeContainer.innerHTML = activeHtml.join("");
    if (unavailableHtml.length > 0) {
      unavailableList.innerHTML = unavailableHtml.join("");
      unavailableBox.classList.remove("hidden");
    } else {
      unavailableBox.classList.add("hidden");
    }

    // Bind rule control events
    activeContainer.querySelectorAll(".rule-enable-chk").forEach((chk) => {
      chk.addEventListener("change", (e) => {
        const key = e.target.getAttribute("data-rule");
        state.rules[key].enabled = e.target.checked;
        renderRuleControls();
      });
    });

    const bindInput = (id, fn) => {
      const el = $(id);
      if (el) el.addEventListener("change", fn);
    };
    bindInput("overduePendingInput", (e) => {
      state.rules.overdue.pending_statuses = splitCsvList(e.target.value);
    });
    bindInput("dueSoonDaysInput", (e) => {
      state.rules.due_shortly.window_days = Math.max(0, parseInt(e.target.value || "7", 10));
    });
    bindInput("highValThresholdInput", (e) => {
      state.rules.high_value.threshold = Math.max(0, parseFloat(e.target.value || "0"));
    });
    bindInput("acceptedStatusesInput", (e) => {
      state.rules.invalid_status.accepted_statuses = splitCsvList(e.target.value);
    });

    activeContainer.querySelectorAll(".mandatory-chk").forEach((chk) => {
      chk.addEventListener("change", () => {
        state.rules.incomplete.mandatory_fields = Array.from(
          activeContainer.querySelectorAll(".mandatory-chk:checked")
        ).map((c) => c.value);
      });
    });
    activeContainer.querySelectorAll(".dupkey-chk").forEach((chk) => {
      chk.addEventListener("change", () => {
        state.rules.duplicate.key_fields = Array.from(
          activeContainer.querySelectorAll(".dupkey-chk:checked")
        ).map((c) => c.value);
      });
    });
  }

  function splitCsvList(text) {
    return text
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  // Run pipeline
  async function runProcessing() {
    if (!state.sessionId) return;
    clearAlert();
    state.rules.processing_date = $("processingDateInput").value || new Date().toISOString().slice(0, 10);

    $("runProcessingBtn").disabled = true;
    $("processingSpinner").classList.remove("hidden");

    try {
      const res = await fetch(`/api/sessions/${state.sessionId}/process`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mapping: state.mapping,
          rules: state.rules,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Processing failed.");
      state.processed = data;
      renderProcessedResults(data);
    } catch (err) {
      showAlert(err.message);
    } finally {
      $("runProcessingBtn").disabled = false;
      $("processingSpinner").classList.add("hidden");
    }
  }

  function renderProcessedResults(data) {
    setStagesFromProcessed(data.stages, data.timings);
    $("resultsWorkspace").classList.remove("hidden");

    const s = data.summary;
    const dq = data.data_quality;

    // Dashboard KPIs
    $("kpiTotalRecords").textContent = s.total_records.toLocaleString();
    $("kpiAffectedRecords").textContent = s.records_with_exceptions.toLocaleString();
    $("kpiAffectedRate").textContent = `${s.affected_record_rate_pct}% of records`;
    $("kpiCleanRecords").textContent = s.records_without_exceptions.toLocaleString();
    $("kpiTotalInstances").textContent = s.total_exception_instances.toLocaleString();
    $("kpiMultiException").textContent = `${s.multi_exception_records_count} multi-exception record(s)`;

    const statusBadge = $("overallStatusBadge");
    statusBadge.textContent = s.overall_status;
    statusBadge.className =
      "status-badge " +
      (s.overall_status === "Clear"
        ? "pill-ok"
        : s.overall_status === "Immediate Attention Required"
        ? "pill-crit"
        : "pill-warn");

    // Category bar chart + table
    const chartEl = $("categoryChart");
    const catBody = document.querySelector("#categoryBreakdownTable tbody");
    if (s.category_breakdown.length === 0) {
      chartEl.innerHTML = '<p class="muted-small">No business exceptions detected across active rules.</p>';
      catBody.innerHTML = '<tr><td colspan="4">No exceptions detected.</td></tr>';
    } else {
      const maxCnt = Math.max(...s.category_breakdown.map((c) => c.affected_record_count), 1);
      chartEl.innerHTML = s.category_breakdown
        .map((c) => {
          const widthPct = Math.round((c.affected_record_count / maxCnt) * 100);
          return `
          <div class="bar-row">
            <strong>${escapeHtml(c.category)}</strong>
            <div class="bar-track"><div class="bar-fill" style="width:${widthPct}%"></div></div>
            <span>${c.affected_record_count} (${c.pct_of_total_records}%)</span>
          </div>`;
        })
        .join("");

      catBody.innerHTML = s.category_breakdown
        .map(
          (c) => `
        <tr>
          <td><strong>${escapeHtml(c.category)}</strong></td>
          <td>${c.affected_record_count}</td>
          <td>${c.instance_count}</td>
          <td>${c.pct_of_total_records}%</td>
        </tr>`
        )
        .join("");
    }

    // Severity & Data quality
    $("severityStrip").innerHTML = Object.entries(s.severity_record_breakdown)
      .map(
        ([sev, cnt]) =>
          `<span class="pill ${severityClass(sev)}">${sev}: ${cnt} record(s)</span>`
      )
      .join("");

    $("dqSummaryBox").innerHTML = `
      <strong>Data-Quality Issues:</strong> ${dq.total_issues} &nbsp;|&nbsp;
      <strong>Missing Mandatory:</strong> ${dq.missing_mandatory_count} &nbsp;|&nbsp;
      <strong>Invalid Dates:</strong> ${dq.invalid_date_count} &nbsp;|&nbsp;
      <strong>Invalid Numbers:</strong> ${dq.invalid_numeric_count} &nbsp;|&nbsp;
      <strong>Duplicate Refs:</strong> ${dq.duplicate_reference_count} &nbsp;|&nbsp;
      <strong>Normalisations Applied:</strong> ${dq.normalisation_count}
    `;

    const dqBody = document.querySelector("#dqIssuesTable tbody");
    dqBody.innerHTML = dq.issues.length
      ? dq.issues
          .slice(0, 100)
          .map(
            (i) =>
              `<tr><td>${i.row_number}</td><td>${escapeHtml(i.reference_id)}</td><td>${escapeHtml(i.issue_type)}</td><td>${escapeHtml(i.detail)}</td></tr>`
          )
          .join("")
      : '<tr><td colspan="4">No data-quality issues found.</td></tr>';

    const normBody = document.querySelector("#normalisationTable tbody");
    normBody.innerHTML = dq.normalisation_sample.length
      ? dq.normalisation_sample
          .map(
            (n) =>
              `<tr><td>${n.row_number}</td><td>${escapeHtml(n.field)}</td><td><code>${escapeHtml(n.original_value)}</code></td><td><code>${escapeHtml(n.normalised_value)}</code></td><td>${escapeHtml(n.action)}</td></tr>`
          )
          .join("")
      : '<tr><td colspan="5">No normalisations required.</td></tr>';

    populateExplorerFilters(data.flagged_records);
    renderExceptionExplorer();
    renderStatusNote(data.status_note);
    $("resultsWorkspace").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function populateExplorerFilters(flagged) {
    const cats = new Set();
    const statuses = new Set();
    flagged.forEach((r) => {
      r.categories.forEach((c) => cats.add(c));
      if (r.status) statuses.add(r.status);
    });

    $("filterCategory").innerHTML =
      '<option value="">All Categories</option>' +
      Array.from(cats)
        .sort()
        .map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`)
        .join("");

    $("filterStatus").innerHTML =
      '<option value="">All Record Statuses</option>' +
      Array.from(statuses)
        .sort()
        .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
        .join("");
  }

  function renderExceptionExplorer() {
    if (!state.processed) return;
    const search = $("filterSearch").value.trim().toLowerCase();
    const cat = $("filterCategory").value;
    const sev = $("filterSeverity").value;
    const st = $("filterStatus").value;
    const revSt = $("filterReviewStatus").value;

    const filtered = state.processed.flagged_records.filter((r) => {
      if (cat && !r.categories.includes(cat)) return false;
      if (sev && r.max_severity !== sev) return false;
      if (st && r.status !== st) return false;
      if (revSt && r.review_status !== revSt) return false;
      if (search) {
        const hay = `${r.reference_id} ${r.reasons.join(" ")} ${r.owner || ""}`.toLowerCase();
        if (!hay.includes(search)) return false;
      }
      return true;
    });

    $("explorerCountBadge").textContent = `${filtered.length} of ${state.processed.flagged_records.length} flagged record(s)`;

    const tbody = document.querySelector("#exceptionTable tbody");
    if (filtered.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8">No flagged records match the selected filters.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered
      .map((r) => {
        const catPills = r.categories
          .map((c) => `<span class="pill pill-navy">${escapeHtml(c)}</span>`)
          .join(" ");
        const revSelect = `
          <select class="inline-review-select" data-row="${r.row_number}">
            ${["Pending Review", "Approved", "Resolved", "Escalated", "Dismissed"]
              .map((opt) => `<option value="${opt}" ${opt === r.review_status ? "selected" : ""}>${opt}</option>`)
              .join("")}
          </select>`;

        return `
        <tr>
          <td>${r.row_number}</td>
          <td><strong>${escapeHtml(r.reference_id)}</strong></td>
          <td>${escapeHtml(r.status || "-")}</td>
          <td><span class="pill ${severityClass(r.max_severity)}">${escapeHtml(r.max_severity)}</span></td>
          <td>${catPills}</td>
          <td>${r.reasons.map((rs) => `<div>&bull; ${escapeHtml(rs)}</div>`).join("")}</td>
          <td>${revSelect}</td>
          <td><button type="button" class="btn btn-outline btn-sm inspect-row-btn" data-row="${r.row_number}">Details (${r.exception_count})</button></td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll(".inline-review-select").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const rowNum = parseInt(e.target.getAttribute("data-row"), 10);
        await saveRecordReview(rowNum, e.target.value, undefined);
      });
    });

    tbody.querySelectorAll(".inspect-row-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const rowNum = parseInt(e.target.getAttribute("data-row"), 10);
        openRecordModal(rowNum);
      });
    });
  }

  async function saveRecordReview(rowNumber, reviewStatus, comment) {
    const rec = state.processed.flagged_records.find((r) => r.row_number === rowNumber);
    if (!rec) return;
    const payload = {
      review_status: reviewStatus,
      reviewer_comment: comment !== undefined ? comment : rec.reviewer_comment || "",
    };
    try {
      const res = await fetch(`/api/sessions/${state.sessionId}/exceptions/${rowNumber}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to update review status.");
      rec.review_status = data.review_status;
      rec.reviewer_comment = data.reviewer_comment;
    } catch (err) {
      showAlert(err.message);
    }
  }

  function openRecordModal(rowNumber) {
    const rec = state.processed.flagged_records.find((r) => r.row_number === rowNumber);
    if (!rec) return;

    $("modalTitle").textContent = `Row ${rec.row_number} — ${rec.reference_id} (${rec.exception_count} exception(s))`;
    const excRows = rec.exceptions
      .map(
        (e) => `
      <tr>
        <td><strong>${escapeHtml(e.category)}</strong></td>
        <td><span class="pill ${severityClass(e.severity)}">${escapeHtml(e.severity)}</span></td>
        <td><code>${escapeHtml(e.rule_id)}</code></td>
        <td>${escapeHtml(e.reason)}</td>
      </tr>`
      )
      .join("");

    const rawEntries = Object.entries(rec.raw_record)
      .map(([k, v]) => `<div><strong>${escapeHtml(k)}:</strong> ${escapeHtml(v || "(blank)")}</div>`)
      .join("");

    const dqHtml = rec.data_quality_issues.length
      ? `<ul>${rec.data_quality_issues.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul>`
      : "<p class='muted-small'>None</p>";

    $("modalBody").innerHTML = `
      <h4>All Detected Exceptions</h4>
      <div class="table-wrap" style="margin-bottom:14px;">
        <table class="data-table compact">
          <thead><tr><th>Category</th><th>Severity</th><th>Rule ID</th><th>Reason</th></tr></thead>
          <tbody>${excRows}</tbody>
        </table>
      </div>
      <h4>Data-Quality Observations</h4>
      ${dqHtml}
      <h4>Original Source Record Values</h4>
      <div class="dq-summary-box" style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">${rawEntries}</div>
      <h4>Human Review</h4>
      <div style="display:flex;flex-direction:column;gap:8px;">
        <select id="modalReviewSelect">
          ${["Pending Review", "Approved", "Resolved", "Escalated", "Dismissed"]
            .map((opt) => `<option value="${opt}" ${opt === rec.review_status ? "selected" : ""}>${opt}</option>`)
            .join("")}
        </select>
        <textarea id="modalReviewComment" rows="3" placeholder="Optional reviewer note...">${escapeHtml(rec.reviewer_comment || "")}</textarea>
        <div>
          <button type="button" id="modalSaveReviewBtn" class="btn btn-primary">Save Review Decision</button>
        </div>
      </div>
    `;

    $("modalSaveReviewBtn").addEventListener("click", async () => {
      await saveRecordReview(
        rec.row_number,
        $("modalReviewSelect").value,
        $("modalReviewComment").value
      );
      closeModal();
      renderExceptionExplorer();
    });

    $("recordModal").classList.remove("hidden");
  }

  function closeModal() {
    $("recordModal").classList.add("hidden");
  }

  // Status Note Workspace
  function renderStatusNote(note) {
    $("originalDraftView").value = note.original_draft;
    $("editableNoteInput").value = note.current_text;

    const sourceLabel =
      note.active_draft_source === "groq"
        ? `Groq-Refined (${note.groq_model_used || state.groqModel})`
        : note.active_draft_source === "manual"
        ? "Human-Edited"
        : "Deterministic Python";
    $("noteSourceBadge").textContent = `Source: ${sourceLabel}`;

    const appBadge = $("noteApprovalBadge");
    appBadge.textContent = `Status: ${note.approval_status}`;
    appBadge.className =
      "pill " + (note.approval_status === "Approved" ? "pill-ok" : "pill-muted");

    $("approvedTimestamp").textContent = note.approved_at
      ? `Approved at ${new Date(note.approved_at).toLocaleString()}`
      : "";

    const hasGroq = Boolean(note.groq_refined_draft);
    $("acceptGroqBtn").classList.toggle("hidden", !hasGroq);
    $("rejectGroqBtn").classList.toggle("hidden", !hasGroq);

    const refineBtn = $("refineGroqBtn");
    if (!state.groqConfigured) {
      refineBtn.disabled = true;
      refineBtn.title = "GROQ_API_KEY is not configured in .env; deterministic draft is ready.";
    } else {
      refineBtn.disabled = false;
      refineBtn.title = "";
    }
  }

  async function postNoteAction(action, content = null) {
    try {
      const res = await fetch(`/api/sessions/${state.sessionId}/note`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, content }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to update status note.");
      state.processed.status_note = data;
      renderStatusNote(data);
    } catch (err) {
      showAlert(err.message);
    }
  }

  async function refineWithGroq() {
    const btn = $("refineGroqBtn");
    const msgEl = $("groqStatusMsg");
    btn.disabled = true;
    msgEl.textContent = "Requesting optional language refinement from Groq...";
    msgEl.classList.remove("hidden");

    try {
      const res = await fetch(`/api/sessions/${state.sessionId}/refine-note`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Groq refinement request failed.");
      state.processed.status_note = data.status_note;
      renderStatusNote(data.status_note);
      msgEl.textContent = data.message;
    } catch (err) {
      msgEl.textContent = err.message;
    } finally {
      btn.disabled = !state.groqConfigured;
    }
  }

  function initTabsAndControls() {
    document.querySelectorAll(".tab-btn[data-preview-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn[data-preview-tab]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const target = btn.getAttribute("data-preview-tab");
        $("profilesTab").classList.toggle("hidden", target !== "profiles");
        $("samplesTab").classList.toggle("hidden", target !== "samples");
      });
    });

    $("runProcessingBtn").addEventListener("click", runProcessing);

    ["filterSearch", "filterCategory", "filterSeverity", "filterStatus", "filterReviewStatus"].forEach((id) => {
      $(id).addEventListener("input", renderExceptionExplorer);
      $(id).addEventListener("change", renderExceptionExplorer);
    });

    $("closeModalBtn").addEventListener("click", closeModal);
    $("modalBackdrop").addEventListener("click", closeModal);

    $("refineGroqBtn").addEventListener("click", refineWithGroq);
    $("acceptGroqBtn").addEventListener("click", () => postNoteAction("accept_groq"));
    $("rejectGroqBtn").addEventListener("click", () => postNoteAction("reject_groq"));
    $("resetOriginalBtn").addEventListener("click", () => postNoteAction("reset_to_original"));
    $("saveNoteBtn").addEventListener("click", () =>
      postNoteAction("save_edit", $("editableNoteInput").value)
    );
    $("approveNoteBtn").addEventListener("click", () =>
      postNoteAction("approve", $("editableNoteInput").value)
    );

    document.querySelectorAll(".export-card[data-export]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.sessionId) return;
        const kind = btn.getAttribute("data-export");
        window.location.href = `/api/sessions/${state.sessionId}/export/${kind}`;
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initHealth();
    initUploadEvents();
    initTabsAndControls();
  });
})();
