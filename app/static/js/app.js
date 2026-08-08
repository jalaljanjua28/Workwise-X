"use strict";

const state = {
  csrfToken: "",
  user: null,
  config: null,
  catalog: { tracks: [], categories: [], tools: [], resources: [] },
  currentStep: 1,
  currentAssessmentId: null,
  currentReport: null,
  currentProfile: null,
  currentSaved: false,
  peerConnection: null,
  localMedia: null,
  dataChannel: null,
  voiceTranscript: "",
  loadingTimer: null,
  reportLoading: false,
  progress: {
    completed_action_ids: [],
    evidence_notes: "",
    weekly_hours_logged: 0,
    current_focus: "",
  },
  progressActionIds: [],
};

const SCORE_META = {
  overall_readiness: {
    label: "Overall readiness",
    description: "Current ability to adopt AI through a supervised professional workflow.",
  },
  automation_exposure: {
    label: "Automation exposure",
    description: "How much routine work may be drafted or standardized—not probability of job loss.",
  },
  augmentation_opportunity: {
    label: "Augmentation opportunity",
    description: "Potential to improve speed or breadth while retaining human review.",
  },
  human_advantage: {
    label: "Human advantage",
    description: "Context, judgment, communication and accountability already present in your role.",
  },
  learning_momentum: {
    label: "Learning momentum",
    description: "Capacity to build capability with your current time and starting confidence.",
  },
  verification_judgment: {
    label: "Verification judgment",
    description: "Readiness to test, challenge and safely approve generated work.",
  },
};

const CATEGORY_LABELS = {
  automate: "Automate",
  accelerate: "Accelerate",
  human_led: "Human-led",
  develop: "Develop",
};

const TRACK_SYMBOLS = {
  "software-developer": "</>",
  "administrative-professional": "DOC",
  "accountant-bookkeeper": "123",
  "teacher-educator": "EDU",
  "marketing-content": "MKT",
  "legal-paralegal": "LAW",
  "healthcare-administration": "HLT",
  "small-business-owner": "BIZ",
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function clearNode(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function createElement(tag, options = {}) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text !== undefined) node.textContent = String(options.text);
  if (options.attrs) {
    Object.entries(options.attrs).forEach(([key, value]) => {
      if (value !== null && value !== undefined) node.setAttribute(key, String(value));
    });
  }
  return node;
}

function appendTextList(container, items, ordered = false) {
  clearNode(container);
  items.forEach((item) => {
    const li = createElement("li", { text: item });
    container.appendChild(li);
  });
  if (ordered) container.setAttribute("role", "list");
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(date);
}

function firstName(name) {
  return (name || "Account").trim().split(/\s+/)[0] || "Account";
}

function initials(name) {
  return (name || "AI")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join("") || "AI";
}

function errorMessage(error) {
  if (!error) return "Something went wrong. Please try again.";
  if (typeof error === "string") return error;
  if (error.payload?.errors?.length) {
    return error.payload.errors
      .slice(0, 4)
      .map((item) => `${item.field ? `${item.field}: ` : ""}${item.message}`)
      .join(" ");
  }
  return error.payload?.detail || error.message || "Something went wrong. Please try again.";
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  let body = options.body;

  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.json);
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && state.csrfToken) {
    headers.set("X-CSRF-Token", state.csrfToken);
  }

  const response = await fetch(path, {
    method,
    headers,
    body,
    credentials: "same-origin",
    signal: options.signal,
  });
  const contentType = response.headers.get("content-type") || "";
  let payload = null;
  if (contentType.includes("application/json")) {
    payload = await response.json().catch(() => null);
  } else {
    payload = await response.text().catch(() => "");
  }
  if (!response.ok) {
    const error = new Error(
      typeof payload === "object" && payload?.detail
        ? payload.detail
        : `Request failed with status ${response.status}.`,
    );
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

function toast(title, message, type = "success", duration = 5500) {
  const region = $("#toast-region");
  const item = createElement("div", { className: `toast ${type === "error" ? "error" : ""}` });
  const icon = createElement("span", { text: type === "error" ? "!" : "✓" });
  const copy = createElement("div");
  copy.append(createElement("strong", { text: title }), createElement("p", { text: message }));
  const close = createElement("button", { text: "×", attrs: { type: "button", "aria-label": "Dismiss" } });
  close.addEventListener("click", () => item.remove());
  item.append(icon, copy, close);
  region.appendChild(item);
  window.setTimeout(() => item.remove(), duration);
}

function setBusy(button, busy, label = "Working…") {
  if (!button) return;
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.textContent = label;
    button.disabled = true;
  } else {
    button.textContent = button.dataset.originalText || button.textContent;
    button.disabled = false;
  }
}

async function loadSession() {
  const session = await api("/api/session");
  state.csrfToken = session.csrf_token;
  state.user = session.user;
  state.config = session.config;
  updateSessionUI();
}

async function loadCatalog() {
  state.catalog = await api("/api/catalog");
  populateTrackControls();
  populateResourceFilters();
  renderHomeTracks();
  renderResourceLibrary();
  window.PlatformV3?.onCatalog?.(state.catalog);
}

function updateSessionUI() {
  const signedIn = Boolean(state.user);
  $("#auth-open-button").classList.toggle("hidden", signedIn);
  $("#user-menu").classList.toggle("hidden", !signedIn);
  $("#history-nav").classList.toggle("hidden", !signedIn);
  $("#guest-save-reminder").classList.toggle("hidden", signedIn);

  if (signedIn) {
    $("#user-first-name").textContent = firstName(state.user.name);
    $("#user-avatar").textContent = initials(state.user.name);
    $("#user-email").textContent = state.user.email;
  }
  if (state.config) {
    const pill = $("#ai-mode-pill");
    pill.textContent = state.config.ai_mode === "openai" ? "Live AI analysis" : "Built-in planning mode";
    pill.title = state.config.ai_mode === "openai"
      ? "OpenAI structured analysis is configured."
      : "No OpenAI key is configured; deterministic reports remain available.";
    $("#chat-mode-label").textContent = state.config.ai_mode === "openai" ? "Live AI follow-up" : "Built-in guidance";
  }
  window.PlatformV3?.onSession?.(state.user, state.config);
}

function showView(name, updateHash = true) {
  const allowed = new Set([
    "home", "platform", "assessment", "results", "resources", "history",
    "passport", "labs", "consultants", "organizations", "intelligence",
    "account", "admin", "public-passport", "privacy", "terms",
  ]);
  if (!allowed.has(name)) name = "home";
  if (name === "results" && !state.currentReport && !state.reportLoading) name = "assessment";

  $$(".app-view").forEach((view) => view.classList.toggle("active", view.dataset.view === name));
  $$(".primary-nav [data-view-target]").forEach((button) => {
    button.classList.toggle("active", button.dataset.viewTarget === name);
  });
  $("#primary-nav").classList.remove("open");
  $("#mobile-nav-toggle").setAttribute("aria-expanded", "false");
  $("#user-menu-popover").classList.add("hidden");
  window.scrollTo({ top: 0, behavior: "auto" });
  if (updateHash) history.replaceState(null, "", `#${name}`);
  if (name === "history") loadHistory();
  if (name === "resources") renderResourceLibrary();
  window.PlatformV3?.onView?.(name);
}

function bindNavigation() {
  $$('[data-view-target]').forEach((button) => {
    button.addEventListener("click", () => showView(button.dataset.viewTarget));
  });
  $("#mobile-nav-toggle").addEventListener("click", () => {
    const nav = $("#primary-nav");
    const open = !nav.classList.contains("open");
    nav.classList.toggle("open", open);
    $("#mobile-nav-toggle").setAttribute("aria-expanded", String(open));
  });
  $("#user-menu-button").addEventListener("click", () => {
    const popover = $("#user-menu-popover");
    const hidden = popover.classList.toggle("hidden");
    $("#user-menu-button").setAttribute("aria-expanded", String(!hidden));
  });
  document.addEventListener("click", (event) => {
    const menu = $("#user-menu");
    if (menu && !menu.contains(event.target)) {
      $("#user-menu-popover").classList.add("hidden");
      $("#user-menu-button").setAttribute("aria-expanded", "false");
    }
  });
  $("#voice-hero-button").addEventListener("click", () => {
    showView("assessment");
    toast(
      "Build context first",
      "Complete the short assessment, then the voice consultant can discuss your professional plan.",
    );
  });
}

function populateTrackControls() {
  const assessmentSelect = $("#assessment-track");
  const filterSelect = $("#resource-track-filter");
  const categorySelect = $("#track-category-filter");
  const existingAssessment = assessmentSelect.value;
  const existingFilter = filterSelect.value;
  const existingCategory = categorySelect.value;

  [...assessmentSelect.querySelectorAll("option:not(:first-child), optgroup")].forEach((option) => option.remove());
  [...filterSelect.querySelectorAll("option:not(:first-child), optgroup")].forEach((option) => option.remove());
  [...categorySelect.querySelectorAll("option:not(:first-child)")].forEach((option) => option.remove());

  const categories = state.catalog.categories?.length
    ? state.catalog.categories
    : [...new Map(state.catalog.tracks.map((track) => [
        track.category,
        { id: track.category, label: track.category_label || track.category },
      ])).values()];

  categories.forEach((category) => {
    categorySelect.appendChild(createElement("option", {
      text: category.label,
      attrs: { value: category.id },
    }));
    const assessmentGroup = createElement("optgroup", { attrs: { label: category.label } });
    const filterGroup = createElement("optgroup", { attrs: { label: category.label } });
    state.catalog.tracks
      .filter((track) => track.category === category.id)
      .forEach((track) => {
        assessmentGroup.appendChild(createElement("option", {
          text: track.name,
          attrs: { value: track.id },
        }));
        filterGroup.appendChild(createElement("option", {
          text: track.name,
          attrs: { value: track.id },
        }));
      });
    assessmentSelect.appendChild(assessmentGroup);
    filterSelect.appendChild(filterGroup);
  });

  assessmentSelect.value = existingAssessment;
  filterSelect.value = existingFilter || "all";
  categorySelect.value = existingCategory || "all";
}

function renderHomeTracks() {
  const grid = $("#home-track-grid");
  if (!grid) return;
  const term = ($("#track-search")?.value || "").trim().toLowerCase();
  const category = $("#track-category-filter")?.value || "all";
  const matches = state.catalog.tracks.filter((track) => {
    const categoryMatch = category === "all" || track.category === category;
    const haystack = `${track.name} ${track.audience || ""} ${track.category_label || ""} ${track.advantage_shift || ""}`.toLowerCase();
    return categoryMatch && (!term || haystack.includes(term));
  });

  clearNode(grid);
  matches.forEach((track) => {
    const card = createElement("article", { className: "track-card" });
    const top = createElement("div", { className: "track-card-top" });
    const symbol = createElement("div", {
      className: "track-symbol",
      text: track.icon || TRACK_SYMBOLS[track.id] || "AI+",
    });
    const sector = createElement("span", {
      className: "track-sector",
      text: track.category_label || "Career pathway",
    });
    top.append(symbol, sector);
    const heading = createElement("h3", { text: track.name });
    const audience = createElement("p", {
      className: "track-audience",
      text: track.audience || "Profession-specific task and skills pathway.",
    });
    const shift = createElement("p", {
      className: "track-shift",
      text: track.advantage_shift || "Build a task-specific AI adoption plan.",
    });
    const button = createElement("button", { text: "Choose this pathway →", attrs: { type: "button" } });
    button.addEventListener("click", () => {
      $("#assessment-track").value = track.id;
      showView("assessment");
      $("#assessment-track").focus();
    });
    card.append(top, heading, audience, shift, button);
    grid.appendChild(card);
  });

  $("#track-count").textContent = `${matches.length} of ${state.catalog.tracks.length} pathways`;
  $("#track-empty").classList.toggle("hidden", matches.length > 0);
}

function bindTrackFilters() {
  $("#track-search").addEventListener("input", renderHomeTracks);
  $("#track-category-filter").addEventListener("change", renderHomeTracks);
}

function bindAssessmentForm() {
  $("#assessment-prev").addEventListener("click", () => setAssessmentStep(state.currentStep - 1));
  $("#assessment-next").addEventListener("click", () => {
    if (validateAssessmentStep(state.currentStep)) setAssessmentStep(state.currentStep + 1);
  });
  $("#assessment-form").addEventListener("submit", submitAssessment);
  $("#sign-in-from-form").addEventListener("click", () => openAuthModal("login"));

  const comfortLabels = ["", "New to this", "Cautious", "Developing", "Comfortable", "Very confident"];
  const concernLabels = ["", "Low", "Some concern", "Concerned", "High concern", "Very high concern"];
  const comfort = $("#ai-comfort");
  const concern = $("#concern-level");
  const updateRanges = () => {
    $("#ai-comfort-output").textContent = `${comfort.value} — ${comfortLabels[Number(comfort.value)]}`;
    $("#concern-output").textContent = `${concern.value} — ${concernLabels[Number(concern.value)]}`;
  };
  comfort.addEventListener("input", updateRanges);
  concern.addEventListener("input", updateRanges);
  updateRanges();
  setAssessmentStep(1);
}

function setAssessmentStep(step) {
  state.currentStep = Math.max(1, Math.min(4, step));
  $$(".form-step").forEach((fieldSet) => {
    fieldSet.classList.toggle("active", Number(fieldSet.dataset.step) === state.currentStep);
  });
  $$('[data-step-indicator]').forEach((item) => {
    const itemStep = Number(item.dataset.stepIndicator);
    item.classList.toggle("active", itemStep === state.currentStep);
    item.classList.toggle("complete", itemStep < state.currentStep);
  });
  $("#form-progress-label").textContent = `Step ${state.currentStep} of 4`;
  $("#form-progress-bar").style.width = `${state.currentStep * 25}%`;
  $("#assessment-prev").classList.toggle("hidden", state.currentStep === 1);
  $("#assessment-next").classList.toggle("hidden", state.currentStep === 4);
  $("#assessment-submit").classList.toggle("hidden", state.currentStep !== 4);
  $("#assessment-error").classList.add("hidden");
  const legend = $(`.form-step[data-step="${state.currentStep}"] legend`);
  if (legend && document.activeElement?.closest(".assessment-form")) legend.focus?.();
}

function validateAssessmentStep(step) {
  const fieldset = $(`.form-step[data-step="${step}"]`);
  if (!fieldset) return true;
  $$(".field.invalid", fieldset).forEach((field) => field.classList.remove("invalid"));
  const required = $$('[required]', fieldset);
  for (const input of required) {
    if (!input.checkValidity()) {
      input.closest(".field")?.classList.add("invalid");
      input.reportValidity();
      return false;
    }
  }
  if (step === 2) {
    const taskInput = $('[name="daily_tasks"]', fieldset);
    const tasks = parseLines(taskInput.value);
    if (tasks.length < 3) {
      taskInput.closest(".field")?.classList.add("invalid");
      taskInput.focus();
      showAssessmentError("Enter at least three distinct daily or weekly tasks, one per line.");
      return false;
    }
  }
  return true;
}

function showAssessmentError(message) {
  const box = $("#assessment-error");
  box.textContent = message;
  box.classList.remove("hidden");
}

function parseLines(value) {
  return [...new Set(
    String(value || "")
      .split(/\r?\n/)
      .map((item) => item.trim().replace(/\s+/g, " "))
      .filter(Boolean),
  )];
}

function parseCommaList(value) {
  return [...new Set(
    String(value || "")
      .split(",")
      .map((item) => item.trim().replace(/\s+/g, " "))
      .filter(Boolean),
  )];
}

function assessmentPayload() {
  const form = $("#assessment-form");
  const data = new FormData(form);
  return {
    track_id: data.get("track_id"),
    role_title: data.get("role_title"),
    industry: data.get("industry"),
    work_setting: data.get("work_setting"),
    seniority: data.get("seniority"),
    years_experience: Number(data.get("years_experience")),
    education: data.get("education"),
    languages_frameworks: parseCommaList(data.get("languages_frameworks")),
    daily_tasks: parseLines(data.get("daily_tasks")),
    tools_currently_used: parseCommaList(data.get("tools_currently_used")),
    responsibilities: data.getAll("responsibilities"),
    ai_usage: data.get("ai_usage"),
    ai_comfort: Number(data.get("ai_comfort")),
    concern_level: Number(data.get("concern_level")),
    learning_hours_per_week: Number(data.get("learning_hours_per_week")),
    repetitive_hours_per_week: Number(data.get("repetitive_hours_per_week") || 0),
    ai_policy_status: data.get("ai_policy_status") || "not_sure",
    career_goal: data.get("career_goal"),
    biggest_concern: data.get("biggest_concern"),
    consent_professional_data: data.get("consent_professional_data") === "on",
  };
}

async function submitAssessment(event) {
  event.preventDefault();
  if (!validateAssessmentStep(4)) return;
  const payload = assessmentPayload();
  state.currentProfile = payload;
  const submitButton = $("#assessment-submit");
  setBusy(submitButton, true, "Building plan…");
  startReportLoading();
  showView("results");

  try {
    const result = await api("/api/assessments", { method: "POST", json: payload });
    state.currentAssessmentId = result.assessment_id;
    state.currentReport = result.report;
    state.currentSaved = result.saved;
    renderReport(result);
    stopReportLoading();
  } catch (error) {
    stopReportLoading();
    showView("assessment");
    showAssessmentError(errorMessage(error));
    toast("Assessment could not be completed", errorMessage(error), "error");
  } finally {
    setBusy(submitButton, false);
  }
}

function startReportLoading() {
  state.reportLoading = true;
  $("#report-loading").classList.remove("hidden");
  $("#report-content").classList.add("hidden");
  const steps = $$(".loading-steps span");
  let index = 0;
  steps.forEach((step, i) => step.classList.toggle("active", i === 0));
  clearInterval(state.loadingTimer);
  state.loadingTimer = window.setInterval(() => {
    index = (index + 1) % steps.length;
    steps.forEach((step, i) => step.classList.toggle("active", i === index));
  }, 1600);
}

function stopReportLoading() {
  state.reportLoading = false;
  clearInterval(state.loadingTimer);
  state.loadingTimer = null;
  $("#report-loading").classList.add("hidden");
  if (state.currentReport) $("#report-content").classList.remove("hidden");
}

function renderReport(result) {
  const report = result.report;
  state.currentReport = report;
  $("#report-headline").textContent = report.headline;
  $("#report-transition").textContent = report.role_transition;
  $("#report-next-step").textContent = report.next_step;
  $("#report-reassurance").textContent = report.reassurance;
  $("#report-reality").textContent = report.reality_check;
  $("#report-disclaimer").textContent = report.disclaimer;
  $("#report-date").textContent = formatDate(result.created_at || new Date());
  $("#report-mode-badge").textContent = result.generated_by === "openai" ? "Live structured AI analysis" : "Built-in V3 planning engine";
  $("#report-save-state").textContent = result.saved ? "Saved to your account" : "Guest report—not stored";

  const warning = $("#report-warning");
  if (result.generation_warning) {
    warning.textContent = result.generation_warning;
    warning.classList.remove("hidden");
  } else {
    warning.classList.add("hidden");
  }

  renderScores(report.scores);
  renderProductivity(report.productivity_estimate || {});
  renderExperiments(report.productivity_experiments || []);
  renderTaskMap(report.task_map || []);
  appendTextList($("#strength-list"), report.existing_strengths || []);
  appendTextList($("#gap-list"), report.priority_skill_gaps || []);
  renderCareerPathways(report.career_pathways || []);
  renderWorkplacePlan(report.workplace_conversation || {});
  renderRoadmap(report.roadmap || []);
  renderTools(report.tool_recommendations || []);
  renderResources(report.resource_recommendations || []);
  renderPortfolio(report.portfolio_project);
  renderProgressMetrics(report.progress_metrics || []);
  renderRoutine(report.weekly_routine || []);
  appendTextList($("#privacy-list"), report.privacy_rules || []);
  void loadProgressWorkspace(report, Boolean(result.saved));

  $("#start-voice-button").disabled = !state.config?.realtime_enabled;
  $("#start-voice-button").title = state.config?.realtime_enabled
    ? "Start an optional WebRTC voice consultation"
    : "Voice requires an OpenAI key and REALTIME_ENABLED=true on the server.";
  resetChat();
}

function formatHours(value) {
  const number = Number(value || 0);
  return Number.isInteger(number) ? String(number) : number.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
}

function renderProductivity(estimate) {
  $("#productivity-baseline").textContent = `${formatHours(estimate.baseline_repetitive_hours_per_week)} h/week`;
  $("#productivity-rate").textContent = `${Number(estimate.conservative_savings_rate_percent || 0)}%`;
  $("#productivity-weekly").textContent = `${formatHours(estimate.estimated_hours_reclaimed_per_week)} h/week`;
  $("#productivity-annual").textContent = `${formatHours(estimate.estimated_hours_reclaimed_per_year)} hours`;
  $("#productivity-assumptions").textContent = estimate.assumptions || "Re-run the V3 assessment to calculate a productivity planning estimate.";
  $("#productivity-warning").textContent = estimate.warning || "Measure a real task before claiming a productivity gain.";
}

function renderExperiments(items) {
  const grid = $("#experiment-grid");
  clearNode(grid);
  items.forEach((item, index) => {
    const card = createElement("article", { className: "experiment-card" });
    const header = createElement("header");
    header.append(
      createElement("span", { text: String(index + 1).padStart(2, "0") }),
      createElement("h3", { text: item.task }),
    );
    const workflow = createElement("p", { className: "experiment-workflow", text: item.workflow });
    const details = createElement("dl");
    [
      ["Baseline", item.baseline_measure],
      ["Guardrail", item.guardrail],
      ["Success", item.success_metric],
    ].forEach(([label, value]) => {
      details.append(createElement("dt", { text: label }), createElement("dd", { text: value }));
    });
    const estimate = createElement("div", {
      className: "experiment-estimate",
      text: `Planning contribution: ${formatHours(item.estimated_weekly_hours_reclaimed)} h/week`,
    });
    card.append(header, workflow, details, estimate);
    grid.appendChild(card);
  });
}

function renderCareerPathways(items) {
  const list = $("#career-pathway-list");
  clearNode(list);
  items.forEach((item) => {
    const card = createElement("article", { className: "pathway-card" });
    const track = state.catalog.tracks.find((candidate) => candidate.id === item.track_id);
    const top = createElement("div", { className: "pathway-card-top" });
    top.append(
      createElement("span", { className: "pathway-icon", text: track?.icon || "↗" }),
      createElement("h3", { text: item.title }),
    );
    card.append(top, createElement("p", { text: item.why_it_fits }));
    const skills = createElement("div", { className: "pathway-skills" });
    (item.skills_to_add || []).forEach((skill) => skills.appendChild(createElement("span", { text: skill })));
    const evidence = createElement("div", { className: "pathway-evidence" });
    evidence.append(createElement("strong", { text: "First evidence" }), createElement("p", { text: item.first_evidence }));
    card.append(skills, evidence);
    list.appendChild(card);
  });
}

function renderWorkplacePlan(plan) {
  $("#workplace-opening").textContent = plan.opening_message || "Propose a small, low-risk pilot with a measurable baseline and human review.";
  appendTextList($("#workplace-questions"), plan.approval_questions || []);
  appendTextList($("#workplace-boundaries"), plan.boundaries || []);
  $("#workplace-pilot").textContent = plan.pilot_request || "Request a time-limited pilot using approved, non-sensitive data.";
}

function renderScores(scores) {
  const grid = $("#score-grid");
  clearNode(grid);
  Object.entries(SCORE_META).forEach(([key, meta]) => {
    const value = Number(scores[key] ?? 0);
    const card = createElement("article", { className: "score-card" });
    const ring = createElement("div", { className: "score-ring" });
    ring.style.setProperty("--value", String(value));
    ring.appendChild(createElement("strong", { text: value }));
    const copy = createElement("div");
    copy.append(createElement("h3", { text: meta.label }), createElement("p", { text: meta.description }));
    card.append(ring, copy);
    grid.appendChild(card);
  });
}

function renderTaskMap(items) {
  const grid = $("#task-map-grid");
  clearNode(grid);
  items.forEach((item) => {
    const card = createElement("article", { className: `task-card ${item.category}` });
    const header = createElement("header");
    header.append(
      createElement("h3", { text: item.task }),
      createElement("span", { text: CATEGORY_LABELS[item.category] || item.category }),
    );
    const why = createElement("p", { text: item.why });
    const footer = createElement("footer");
    footer.append(createElement("strong", { text: "First action: " }), document.createTextNode(item.first_action));
    card.append(header, why, footer);
    grid.appendChild(card);
  });
}

function renderRoadmap(phases) {
  const grid = $("#roadmap-grid");
  clearNode(grid);
  phases.forEach((phase) => {
    const card = createElement("article", { className: "roadmap-card" });
    card.append(
      createElement("span", { className: "period", text: phase.period }),
      createElement("h3", { text: phase.title }),
      createElement("p", { text: phase.objective }),
    );
    const list = createElement("ol");
    phase.actions.forEach((action) => list.appendChild(createElement("li", { text: action })));
    const proof = createElement("div", { className: "roadmap-proof" });
    proof.append(createElement("strong", { text: "Proof of progress" }), createElement("p", { text: phase.proof_of_progress }));
    card.append(list, proof, createElement("span", { className: "roadmap-hours", text: `Estimated effort: ${phase.estimated_hours} hours` }));
    grid.appendChild(card);
  });
}

function progressStorageKey() {
  return `ai-advantage-v2-progress:${state.currentAssessmentId || "current"}`;
}

function defaultProgress() {
  return {
    completed_action_ids: [],
    evidence_notes: "",
    weekly_hours_logged: 0,
    current_focus: "",
  };
}

function roadmapActionIds(report) {
  const ids = [];
  (report.roadmap || []).forEach((phase, phaseIndex) => {
    (phase.actions || []).forEach((_, actionIndex) => ids.push(`phase-${phaseIndex}-action-${actionIndex}`));
  });
  return ids;
}

function renderProgressActions(report) {
  const list = $("#progress-action-list");
  clearNode(list);
  const completed = new Set(state.progress.completed_action_ids || []);
  (report.roadmap || []).forEach((phase, phaseIndex) => {
    const group = createElement("section", { className: "progress-phase" });
    group.appendChild(createElement("h3", { text: `${phase.period} · ${phase.title}` }));
    (phase.actions || []).forEach((action, actionIndex) => {
      const id = `phase-${phaseIndex}-action-${actionIndex}`;
      const label = createElement("label", { className: "progress-action" });
      const input = createElement("input", { attrs: { type: "checkbox", value: id } });
      input.checked = completed.has(id);
      input.addEventListener("change", updateProgressSummary);
      label.append(input, createElement("span", { text: action }));
      group.appendChild(label);
    });
    list.appendChild(group);
  });
}

function updateProgressSummary() {
  const checked = $$("#progress-action-list input:checked").length;
  const total = state.progressActionIds.length;
  const percent = total ? Math.round((checked / total) * 100) : 0;
  $("#progress-count").textContent = `${checked} of ${total} actions complete`;
  $("#progress-percent").textContent = `${percent}%`;
  $("#progress-bar").style.width = `${percent}%`;
}

function populateProgressFields() {
  $("#progress-current-focus").value = state.progress.current_focus || "";
  $("#progress-hours").value = Number(state.progress.weekly_hours_logged || 0);
  $("#progress-notes").value = state.progress.evidence_notes || "";
}

async function loadProgressWorkspace(report, saved) {
  state.progress = defaultProgress();
  state.progressActionIds = roadmapActionIds(report);
  $("#progress-status").textContent = "Loading progress…";
  $("#progress-save-note").textContent = saved && state.user
    ? "Progress is stored with this private report. Never enter confidential information in evidence notes."
    : "Guest progress is kept only for this browser session. Sign in before a new assessment to store the report and progress.";

  try {
    if (saved && state.user && state.currentAssessmentId) {
      const result = await api(`/api/assessments/${encodeURIComponent(state.currentAssessmentId)}/progress`);
      if (result.progress) state.progress = { ...defaultProgress(), ...result.progress };
      state.progressActionIds = result.available_action_ids || state.progressActionIds;
      $("#progress-status").textContent = result.progress
        ? `Last saved ${formatDate(result.progress.updated_at)}`
        : "No progress saved yet.";
    } else {
      const raw = sessionStorage.getItem(progressStorageKey());
      if (raw) state.progress = { ...defaultProgress(), ...JSON.parse(raw) };
      $("#progress-status").textContent = raw ? "Guest progress restored for this session." : "Not saved yet.";
    }
  } catch (error) {
    $("#progress-status").textContent = "Progress could not be loaded.";
    toast("Progress could not be loaded", errorMessage(error), "error");
  }

  state.progress.completed_action_ids = (state.progress.completed_action_ids || [])
    .filter((id) => state.progressActionIds.includes(id));
  renderProgressActions(report);
  populateProgressFields();
  updateProgressSummary();
}

function collectProgress() {
  return {
    completed_action_ids: $$("#progress-action-list input:checked").map((input) => input.value),
    evidence_notes: $("#progress-notes").value.trim(),
    weekly_hours_logged: Number($("#progress-hours").value || 0),
    current_focus: $("#progress-current-focus").value.trim(),
  };
}

async function saveProgress() {
  if (!state.currentReport) return;
  const button = $("#save-progress-button");
  const progress = collectProgress();
  setBusy(button, true, "Saving…");
  try {
    if (state.currentSaved && state.user && state.currentAssessmentId) {
      const result = await api(`/api/assessments/${encodeURIComponent(state.currentAssessmentId)}/progress`, {
        method: "PUT",
        json: progress,
      });
      state.progress = { ...defaultProgress(), ...result.progress };
      $("#progress-status").textContent = `Saved ${formatDate(result.progress.updated_at)}`;
      toast("Progress saved", "Your roadmap actions and evidence notes are linked to this report.");
    } else {
      state.progress = progress;
      sessionStorage.setItem(progressStorageKey(), JSON.stringify(progress));
      $("#progress-status").textContent = "Saved for this browser session.";
      toast("Guest progress saved", "This progress is temporary because the report is not stored in an account.");
    }
    updateProgressSummary();
  } catch (error) {
    $("#progress-status").textContent = "Progress was not saved.";
    toast("Progress was not saved", errorMessage(error), "error");
  } finally {
    setBusy(button, false);
  }
}

function bindProgress() {
  $("#save-progress-button").addEventListener("click", saveProgress);
}

function catalogTool(id) {
  return state.catalog.tools.find((item) => item.id === id) || null;
}

function catalogResource(id) {
  return state.catalog.resources.find((item) => item.id === id) || null;
}

function recommendationCard({ name, provider, icon, useCase, experiment, caution, url, linkLabel }) {
  const card = createElement("article", { className: "recommendation-card" });
  const header = createElement("header");
  const symbol = createElement("div", { className: "recommendation-icon", text: icon });
  const titleCopy = createElement("div");
  titleCopy.append(createElement("h3", { text: name }), createElement("span", { className: "provider", text: provider }));
  header.append(symbol, titleCopy);
  card.append(header, createElement("p", { text: useCase }));
  if (experiment) card.appendChild(createElement("div", { className: "experiment", text: experiment }));
  if (caution) card.appendChild(createElement("span", { className: "caution", text: `Guardrail: ${caution}` }));
  if (url) {
    const link = createElement("a", {
      text: `${linkLabel || "Open official resource"} →`,
      attrs: { href: url, target: "_blank", rel: "noopener noreferrer" },
    });
    card.appendChild(link);
  }
  return card;
}

function renderTools(items) {
  const list = $("#tool-list");
  clearNode(list);
  items.forEach((item) => {
    const meta = catalogTool(item.tool_id);
    if (!meta) return;
    list.appendChild(recommendationCard({
      name: meta.name,
      provider: `${meta.vendor} · ${meta.kind}`,
      icon: initials(meta.name),
      useCase: item.use_case,
      experiment: item.first_experiment,
      caution: item.caution || meta.privacy_note,
      url: meta.url,
      linkLabel: "View tool documentation",
    }));
  });
}

function renderResources(items) {
  const list = $("#resource-list");
  clearNode(list);
  items.forEach((item) => {
    const meta = catalogResource(item.resource_id);
    if (!meta) return;
    list.appendChild(recommendationCard({
      name: meta.title,
      provider: `${meta.provider} · ${meta.type}`,
      icon: initials(meta.provider),
      useCase: item.reason,
      experiment: item.completion_target,
      caution: `Catalog review: ${meta.last_reviewed}. Confirm availability and terms before relying on it.`,
      url: meta.url,
      linkLabel: "Open learning resource",
    }));
  });
}

function renderPortfolio(project) {
  $("#portfolio-title").textContent = project.title;
  $("#portfolio-problem").textContent = project.problem;
  appendTextList($("#portfolio-deliverables"), project.deliverables, true);
  appendTextList($("#portfolio-review"), project.human_review_checklist);
  $("#portfolio-evidence").textContent = project.evidence_of_value;
}

function renderProgressMetrics(items) {
  const list = $("#progress-metric-list");
  clearNode(list);
  items.forEach((item) => list.appendChild(createElement("span", { text: item })));
}

function renderRoutine(items) {
  const list = $("#weekly-routine");
  clearNode(list);
  items.forEach((item) => {
    const row = createElement("article", { className: "routine-item" });
    row.append(
      createElement("strong", { text: item.day_or_block }),
      createElement("p", { text: item.activity }),
      createElement("span", { text: `${item.minutes} min` }),
      createElement("small", { text: `Outcome: ${item.outcome}` }),
    );
    list.appendChild(row);
  });
}

function bindAuth() {
  $("#auth-open-button").addEventListener("click", () => openAuthModal("login"));
  $("#auth-close-button").addEventListener("click", closeAuthModal);
  $("#history-sign-in").addEventListener("click", () => openAuthModal("login"));
  $("#auth-modal").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeAuthModal();
  });
  $$('[data-auth-tab]').forEach((tab) => {
    tab.addEventListener("click", () => setAuthTab(tab.dataset.authTab));
  });
  $("#login-form").addEventListener("submit", submitLogin);
  $("#register-form").addEventListener("submit", submitRegistration);
  $("#logout-button").addEventListener("click", logout);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeAuthModal();
      closeFeedbackModal();
    }
  });
}

function openAuthModal(tab = "login") {
  setAuthTab(tab);
  $("#auth-modal").classList.remove("hidden");
  document.body.classList.add("modal-open");
  window.setTimeout(() => $(`[data-auth-panel="${tab}"] input`)?.focus(), 40);
}

function closeAuthModal() {
  $("#auth-modal").classList.add("hidden");
  if ($("#feedback-modal").classList.contains("hidden")) document.body.classList.remove("modal-open");
  $$('[data-auth-error]').forEach((box) => box.classList.add("hidden"));
}

function setAuthTab(name) {
  $$('[data-auth-tab]').forEach((tab) => tab.classList.toggle("active", tab.dataset.authTab === name));
  $$('[data-auth-panel]').forEach((panel) => panel.classList.toggle("active", panel.dataset.authPanel === name));
}

function showAuthError(form, message) {
  const box = $('[data-auth-error]', form);
  box.textContent = message;
  box.classList.remove("hidden");
}

async function submitLogin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = $('button[type="submit"]', form);
  const data = new FormData(form);
  setBusy(button, true, "Signing in…");
  try {
    await api("/api/auth/login", {
      method: "POST",
      json: { email: data.get("email"), password: data.get("password") },
    });
    await loadSession();
    closeAuthModal();
    form.reset();
    toast("Signed in", "New assessments will be saved to your private report workspace.");
    if (location.hash === "#history") loadHistory();
  } catch (error) {
    showAuthError(form, errorMessage(error));
  } finally {
    setBusy(button, false);
  }
}

async function submitRegistration(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = $('button[type="submit"]', form);
  const data = new FormData(form);
  setBusy(button, true, "Creating account…");
  try {
    await api("/api/auth/register", {
      method: "POST",
      json: {
        name: data.get("name"),
        email: data.get("email"),
        password: data.get("password"),
        accept_terms: data.get("accept_terms") === "on",
        consent_professional_data: data.get("consent_professional_data") === "on",
      },
    });
    await loadSession();
    closeAuthModal();
    form.reset();
    toast("Account created", "You are signed in. Complete an assessment to save your first report.");
  } catch (error) {
    showAuthError(form, errorMessage(error));
  } finally {
    setBusy(button, false);
  }
}

async function logout() {
  try {
    await api("/api/auth/logout", { method: "POST", json: {} });
    await stopVoice(false);
    await loadSession();
    state.currentSaved = false;
    toast("Signed out", "Your saved reports remain in your account.");
    showView("home");
  } catch (error) {
    toast("Could not sign out", errorMessage(error), "error");
  }
}

function populateResourceFilters() {
  const types = [...new Set(state.catalog.resources.map((item) => item.type))].sort();
  const select = $("#resource-type-filter");
  [...select.querySelectorAll("option:not(:first-child)")].forEach((option) => option.remove());
  types.forEach((type) => select.appendChild(createElement("option", { text: type, attrs: { value: type } })));
  $("#resource-count").textContent = String(state.catalog.resources.length);
}

function bindResourceFilters() {
  [$("#resource-track-filter"), $("#resource-type-filter")].forEach((control) => {
    control.addEventListener("change", renderResourceLibrary);
  });
  $("#resource-search").addEventListener("input", renderResourceLibrary);
}

function catalogItemMatchesTrack(item, trackId) {
  if (trackId === "all") return true;
  const trackIds = item.track_ids || [];
  if (trackIds.includes("*") || trackIds.includes(trackId)) return true;
  const track = state.catalog.tracks.find((candidate) => candidate.id === trackId);
  return Boolean(track && (item.category_ids || []).includes(track.category));
}

function renderResourceLibrary() {
  const grid = $("#resource-grid");
  if (!grid || !state.catalog.resources.length) return;
  const track = $("#resource-track-filter").value;
  const type = $("#resource-type-filter").value;
  const term = $("#resource-search").value.trim().toLowerCase();
  const matches = state.catalog.resources.filter((item) => {
    const trackMatch = catalogItemMatchesTrack(item, track);
    const typeMatch = type === "all" || item.type === type;
    const haystack = `${item.title} ${item.provider} ${item.outcome} ${item.type}`.toLowerCase();
    return trackMatch && typeMatch && (!term || haystack.includes(term));
  });
  clearNode(grid);
  matches.forEach((item) => {
    const card = createElement("article", { className: "resource-card" });
    card.append(
      createElement("span", { className: "resource-type", text: item.type }),
      createElement("h2", { text: item.title }),
      createElement("span", { className: "provider", text: item.provider }),
      createElement("p", { text: item.outcome }),
    );
    const details = createElement("dl");
    details.append(
      createElement("dt", { text: "Time" }), createElement("dd", { text: item.duration }),
      createElement("dt", { text: "Reviewed" }), createElement("dd", { text: item.last_reviewed }),
    );
    const link = createElement("a", {
      text: "Open official resource →",
      attrs: { href: item.url, target: "_blank", rel: "noopener noreferrer" },
    });
    card.append(details, link);
    grid.appendChild(card);
  });
  $("#resource-empty").classList.toggle("hidden", matches.length > 0);
}

async function loadHistory() {
  const required = $("#history-auth-required");
  const list = $("#history-list");
  const empty = $("#history-empty");
  clearNode(list);
  if (!state.user) {
    required.classList.remove("hidden");
    empty.classList.add("hidden");
    return;
  }
  required.classList.add("hidden");
  try {
    const result = await api("/api/assessments?limit=30");
    const items = result.items || [];
    empty.classList.toggle("hidden", items.length > 0);
    items.forEach((record) => {
      const card = createElement("article", { className: "history-card" });
      const copy = createElement("div");
      copy.append(
        createElement("h2", { text: record.report.headline }),
        createElement("p", { text: record.report.role_transition }),
      );
      const meta = createElement("div", { className: "history-meta" });
      const track = state.catalog.tracks.find((item) => item.id === record.profile.track_id);
      meta.append(
        createElement("span", { text: track?.name || record.profile.track_id }),
        createElement("span", { text: formatDate(record.created_at) }),
        createElement("span", { text: record.generated_by === "openai" ? "Live AI" : "Built-in plan" }),
      );
      copy.appendChild(meta);
      const open = createElement("button", { className: "button button-secondary", text: "Open report →", attrs: { type: "button" } });
      open.addEventListener("click", () => {
        state.currentAssessmentId = record.id;
        state.currentReport = record.report;
        state.currentProfile = record.profile;
        state.currentSaved = true;
        renderReport({
          assessment_id: record.id,
          report: record.report,
          generated_by: record.generated_by,
          generation_warning: record.generation_warning,
          created_at: record.created_at,
          saved: true,
        });
        showView("results");
      });
      card.append(copy, open);
      list.appendChild(card);
    });
  } catch (error) {
    toast("Could not load reports", errorMessage(error), "error");
  }
}

function bindChat() {
  $("#chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#chat-input");
    const message = input.value.trim();
    if (!message) return;
    addChatMessage(message, "user");
    input.value = "";
    const thinking = addChatMessage("Thinking through your plan…", "assistant thinking");
    const button = $('button[type="submit"]', event.currentTarget);
    button.disabled = true;
    try {
      const payload = { message };
      if (state.currentSaved && state.currentAssessmentId) {
        payload.assessment_id = state.currentAssessmentId;
      } else if (state.currentReport) {
        payload.report_context = state.currentReport;
      }
      const result = await api("/api/consult", { method: "POST", json: payload });
      thinking.remove();
      addChatMessage(result.answer, "assistant");
      $("#chat-mode-label").textContent = result.generated_by === "openai" ? "Live AI response" : "Built-in guidance";
    } catch (error) {
      thinking.remove();
      addChatMessage(`I could not answer that request: ${errorMessage(error)}`, "assistant");
    } finally {
      button.disabled = false;
      input.focus();
    }
  });
}

function resetChat() {
  const messages = $("#chat-messages");
  clearNode(messages);
  addChatMessage(
    "Your report is ready. Ask about a tool, experiment, career pathway, workplace conversation, roadmap action, privacy or portfolio evidence.",
    "assistant",
  );
  $("#chat-mode-label").textContent = state.config?.ai_mode === "openai" ? "Live AI follow-up" : "Built-in guidance";
}

function addChatMessage(text, className) {
  const message = createElement("div", { className: `chat-message ${className}`, text });
  const messages = $("#chat-messages");
  messages.appendChild(message);
  messages.scrollTop = messages.scrollHeight;
  return message;
}

function bindVoice() {
  $("#start-voice-button").addEventListener("click", startVoice);
  $("#stop-voice-button").addEventListener("click", stopVoice);
  window.addEventListener("beforeunload", () => stopVoice());
}

function setVoiceStatus(status, text) {
  const box = $("#voice-status");
  box.classList.toggle("connected", status === "connected");
  box.classList.toggle("error", status === "error");
  $("p", box).textContent = text;
}

async function waitForIceGathering(pc, timeoutMs = 3500) {
  if (pc.iceGatheringState === "complete") return;
  await new Promise((resolve) => {
    const timeout = setTimeout(resolve, timeoutMs);
    const handler = () => {
      if (pc.iceGatheringState === "complete") {
        clearTimeout(timeout);
        pc.removeEventListener("icegatheringstatechange", handler);
        resolve();
      }
    };
    pc.addEventListener("icegatheringstatechange", handler);
  });
}

async function startVoice() {
  if (!state.config?.realtime_enabled) {
    toast("Voice is not configured", "Deploy with an OpenAI API key and REALTIME_ENABLED=true. Text consultation remains available.", "error");
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) {
    toast("Voice is not supported", "Use a modern browser over HTTPS and allow microphone access.", "error");
    return;
  }
  await stopVoice(false);
  const startButton = $("#start-voice-button");
  setBusy(startButton, true, "Connecting…");
  setVoiceStatus("connecting", "Requesting microphone access and opening a secure voice session…");
  state.voiceTranscript = "";
  $("#voice-transcript").classList.add("hidden");
  $("#voice-transcript p").textContent = "";

  try {
    const pc = new RTCPeerConnection();
    state.peerConnection = pc;
    pc.ontrack = (event) => {
      $("#remote-audio").srcObject = event.streams[0];
    };
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "connected") {
        setVoiceStatus("connected", "Connected. Speak naturally; you may interrupt the consultant.");
      } else if (["failed", "disconnected"].includes(pc.connectionState)) {
        setVoiceStatus("error", "Voice connection was interrupted. Stop and reconnect, or continue by text.");
      } else if (pc.connectionState === "closed") {
        setVoiceStatus("idle", "Voice is not connected.");
      }
    };

    state.localMedia = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.localMedia.getTracks().forEach((track) => pc.addTrack(track, state.localMedia));

    const dataChannel = pc.createDataChannel("oai-events");
    state.dataChannel = dataChannel;
    dataChannel.addEventListener("open", () => {
      setVoiceStatus("connected", "Connected. Speak naturally; you may interrupt the consultant.");
      try {
        dataChannel.send(JSON.stringify({
          type: "response.create",
          response: {
            instructions: "Greet the user briefly, explain that you will help turn AI concern into a practical professional plan, and ask which repeated task or professional outcome they most want to improve.",
          },
        }));
      } catch (_) {
        // The user can begin speaking even if the optional greeting event changes in a future API version.
      }
    });
    dataChannel.addEventListener("message", handleRealtimeEvent);
    dataChannel.addEventListener("error", () => setVoiceStatus("error", "The voice event channel reported an error."));

    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await waitForIceGathering(pc);
    const query = state.currentSaved && state.currentAssessmentId
      ? `?assessment_id=${encodeURIComponent(state.currentAssessmentId)}`
      : "";
    const response = await fetch(`/api/realtime/session${query}`, {
      method: "POST",
      body: pc.localDescription.sdp,
      headers: {
        "Content-Type": "application/sdp",
        "X-CSRF-Token": state.csrfToken,
      },
      credentials: "same-origin",
    });
    if (!response.ok) {
      let message = "Voice consultation could not be started.";
      try {
        const payload = await response.json();
        message = payload.detail || message;
      } catch (_) {
        // Keep public fallback message.
      }
      throw new Error(message);
    }
    const answerSdp = await response.text();
    await pc.setRemoteDescription({ type: "answer", sdp: answerSdp });
    $("#start-voice-button").classList.add("hidden");
    $("#stop-voice-button").classList.remove("hidden");
  } catch (error) {
    await stopVoice(false);
    setVoiceStatus("error", errorMessage(error));
    toast("Voice connection failed", errorMessage(error), "error");
  } finally {
    setBusy(startButton, false);
  }
}

function handleRealtimeEvent(event) {
  let payload;
  try {
    payload = JSON.parse(event.data);
  } catch (_) {
    return;
  }
  const deltaTypes = new Set([
    "response.output_audio_transcript.delta",
    "response.audio_transcript.delta",
    "response.output_text.delta",
  ]);
  if (deltaTypes.has(payload.type) && payload.delta) {
    state.voiceTranscript += payload.delta;
    const transcriptBox = $("#voice-transcript");
    transcriptBox.classList.remove("hidden");
    $("p", transcriptBox).textContent = state.voiceTranscript.slice(-3500);
  }
  if (payload.type === "conversation.item.input_audio_transcription.completed" && payload.transcript) {
    state.voiceTranscript += `\nYou: ${payload.transcript}\nConsultant: `;
    $("#voice-transcript").classList.remove("hidden");
    $("#voice-transcript p").textContent = state.voiceTranscript.slice(-3500);
  }
  if (payload.type === "error") {
    setVoiceStatus("error", payload.error?.message || "The voice service reported an error.");
  }
}

async function stopVoice(showToast = true) {
  if (state.dataChannel) {
    try { state.dataChannel.close(); } catch (_) { /* no-op */ }
  }
  if (state.peerConnection) {
    try { state.peerConnection.close(); } catch (_) { /* no-op */ }
  }
  if (state.localMedia) {
    state.localMedia.getTracks().forEach((track) => track.stop());
  }
  state.dataChannel = null;
  state.peerConnection = null;
  state.localMedia = null;
  $("#remote-audio").srcObject = null;
  $("#start-voice-button").classList.remove("hidden");
  $("#stop-voice-button").classList.add("hidden");
  setVoiceStatus("idle", "Voice is not connected.");
  if (showToast) toast("Voice stopped", "You can continue the consultation by text or reconnect later.");
}

function bindFeedback() {
  $("#report-feedback-button").addEventListener("click", () => {
    $("#feedback-modal").classList.remove("hidden");
    document.body.classList.add("modal-open");
  });
  $("#feedback-close").addEventListener("click", closeFeedbackModal);
  $("#feedback-modal").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeFeedbackModal();
  });
  $("#feedback-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = $('button[type="submit"]', form);
    setBusy(button, true, "Sending…");
    try {
      await api("/api/feedback", {
        method: "POST",
        json: {
          assessment_id: state.currentAssessmentId,
          helpful: data.get("helpful") === "true",
          note: data.get("note") || "",
          relevance: data.get("relevance") ? Number(data.get("relevance")) : null,
          accuracy: data.get("accuracy") ? Number(data.get("accuracy")) : null,
          actionability: data.get("actionability") ? Number(data.get("actionability")) : null,
          tone: data.get("tone") ? Number(data.get("tone")) : null,
        },
      });
      closeFeedbackModal();
      form.reset();
      toast("Thank you", "Your feedback was recorded.");
    } catch (error) {
      toast("Feedback was not sent", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  });
}

function closeFeedbackModal() {
  $("#feedback-modal").classList.add("hidden");
  if ($("#auth-modal").classList.contains("hidden")) document.body.classList.remove("modal-open");
}

function bindReportActions() {
  $("#print-report-button").addEventListener("click", () => window.print());
}

async function initialize() {
  $("#footer-year").textContent = String(new Date().getFullYear());
  bindNavigation();
  bindTrackFilters();
  bindAssessmentForm();
  bindAuth();
  bindResourceFilters();
  bindChat();
  bindVoice();
  bindFeedback();
  bindReportActions();
  bindProgress();

  try {
    await Promise.all([loadSession(), loadCatalog()]);
    await window.PlatformV3?.initialize?.({
      state, api, $, $$, clearNode, createElement, toast, errorMessage, setBusy,
      formatDate, showView, openAuthModal, setAuthTab, closeAuthModal, loadSession,
    });
  } catch (error) {
    toast("Application could not initialize", errorMessage(error), "error", 9000);
  }

  const requested = location.pathname.startsWith("/passport/")
    ? "public-passport"
    : location.hash.replace(/^#/, "");
  showView(requested || "home", false);
}

document.addEventListener("DOMContentLoaded", initialize);
