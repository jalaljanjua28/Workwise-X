"use strict";

window.PlatformV3 = (() => {
  let c = null;
  const local = {
    user: null,
    config: null,
    catalog: { tracks: [], tools: [], resources: [] },
    platform: null,
    passport: null,
    labs: [],
    selectedLab: null,
    consultants: [],
    myConsultant: null,
    bookings: [],
    organizations: [],
    selectedOrganization: null,
    intelligence: [],
    initialized: false,
  };

  const viewLoaders = {
    platform: loadPlatformHome,
    passport: loadPassport,
    labs: loadLabs,
    consultants: loadConsultants,
    organizations: loadOrganizations,
    intelligence: loadIntelligence,
    account: loadAccount,
    admin: loadAdmin,
    "public-passport": loadPublicPassport,
  };

  function node(selector) {
    return c?.$(selector) || document.querySelector(selector);
  }

  function nodes(selector, root = document) {
    return c?.$$(selector, root) || [...root.querySelectorAll(selector)];
  }

  function el(tag, options = {}) {
    if (c?.createElement) return c.createElement(tag, options);
    const item = document.createElement(tag);
    if (options.className) item.className = options.className;
    if (options.text !== undefined) item.textContent = String(options.text);
    if (options.attrs) Object.entries(options.attrs).forEach(([key, value]) => item.setAttribute(key, String(value)));
    return item;
  }

  function clear(target) {
    if (!target) return;
    if (c?.clearNode) c.clearNode(target);
    else while (target.firstChild) target.removeChild(target.firstChild);
  }

  function toast(title, message, type = "success", duration) {
    c?.toast?.(title, message, type, duration);
  }

  function errorMessage(error) {
    return c?.errorMessage?.(error) || error?.message || "Something went wrong.";
  }

  function setBusy(button, busy, label) {
    c?.setBusy?.(button, busy, label);
  }

  function api(path, options = {}) {
    return c.api(path, options);
  }

  function splitComma(value) {
    return String(value || "")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function splitLines(value) {
    return String(value || "")
      .split(/\r?\n/)
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function numberOrNull(value) {
    if (value === "" || value === null || value === undefined) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function formatDate(value) {
    return c?.formatDate?.(value) || String(value || "");
  }

  function safeLink(url) {
    try {
      const parsed = new URL(url, window.location.origin);
      return parsed.protocol === "https:" || (parsed.protocol === "http:" && parsed.hostname === "localhost")
        ? parsed.href
        : null;
    } catch (_error) {
      return null;
    }
  }

  function trackName(trackId) {
    return local.catalog.tracks.find((item) => item.id === trackId)?.name || trackId || "Professional track";
  }

  function statusBadge(value) {
    return el("span", { className: `status-badge status-${String(value || "unknown").replace(/[^a-z-]/g, "")}`, text: value || "unknown" });
  }

  function metric(label, value, note = "") {
    const card = el("article", { className: "metric-card" });
    card.append(el("strong", { text: value }), el("span", { text: label }));
    if (note) card.appendChild(el("small", { text: note }));
    return card;
  }

  function setFormError(selector, message = "") {
    const box = node(selector);
    if (!box) return;
    box.textContent = message;
    box.classList.toggle("hidden", !message);
  }

  function requireSignIn() {
    if (local.user) return true;
    c?.openAuthModal?.("login");
    toast("Sign in required", "Create an account or sign in to save platform progress.", "error");
    return false;
  }

  function populateTrackSelect(select, { includeAll = false, preserve = true } = {}) {
    if (!select) return;
    const previous = preserve ? select.value : "";
    clear(select);
    select.appendChild(el("option", { text: includeAll ? "All professions" : "Select a professional track", attrs: { value: "" } }));
    const categories = new Map();
    local.catalog.tracks.forEach((track) => {
      const key = track.category_label || track.category || "Other";
      if (!categories.has(key)) categories.set(key, []);
      categories.get(key).push(track);
    });
    categories.forEach((tracks, label) => {
      const group = el("optgroup", { attrs: { label } });
      tracks.forEach((track) => group.appendChild(el("option", { text: track.name, attrs: { value: track.id } })));
      select.appendChild(group);
    });
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  }

  function populatePlatformTrackControls() {
    [
      "#passport-track",
      "#lab-track-filter",
      "#lab-submit-track",
      "#consultant-track-filter",
      "#intelligence-track-filter",
    ].forEach((selector) => populateTrackSelect(node(selector), { includeAll: selector !== "#passport-track" && selector !== "#lab-submit-track" }));
  }

  async function initialize(context) {
    c = context;
    local.user = context.state.user;
    local.config = context.state.config;
    local.catalog = context.state.catalog;
    bindPlatformNavigation();
    bindAuthLifecycle();
    bindPassport();
    bindLabs();
    bindConsultants();
    bindOrganizations();
    bindIntelligence();
    bindAccount();
    bindAdmin();
    populatePlatformTrackControls();
    updateAuthUI();
    local.initialized = true;
    await handleAccountLinks();
  }

  function onSession(user, config) {
    local.user = user;
    local.config = config;
    if (local.initialized) updateAuthUI();
  }

  function onCatalog(catalog) {
    local.catalog = catalog || local.catalog;
    if (local.initialized) populatePlatformTrackControls();
  }

  function onView(name) {
    if (!local.initialized) return;
    const loader = viewLoaders[name];
    if (loader) loader().catch((error) => toast("Could not load this workspace", errorMessage(error), "error"));
  }

  function bindPlatformNavigation() {
    nodes(".platform-sign-in").forEach((button) => button.addEventListener("click", () => c.openAuthModal("login")));
  }

  function updateAuthUI() {
    const signedIn = Boolean(local.user);
    nodes(".auth-only").forEach((item) => item.classList.toggle("hidden", !signedIn));
    node("#verification-banner")?.classList.toggle("hidden", !signedIn || Boolean(local.user?.email_verified));
    node("#admin-menu-link")?.classList.toggle("hidden", local.user?.role !== "platform_admin");
    node("#forgot-password-button")?.classList.toggle("hidden", local.config?.password_reset_enabled === false);

    const gates = [
      ["#passport-auth-required", "#passport-content"],
      ["#organizations-auth-required", "#organizations-content"],
      ["#account-auth-required", "#account-content"],
    ];
    gates.forEach(([required, content]) => {
      node(required)?.classList.toggle("hidden", signedIn);
      node(content)?.classList.toggle("hidden", !signedIn);
    });
    const isAdmin = local.user?.role === "platform_admin";
    node("#admin-auth-required")?.classList.toggle("hidden", isAdmin);
    node("#admin-content")?.classList.toggle("hidden", !isAdmin);

    if (!signedIn) {
      local.passport = null;
      local.myConsultant = null;
      local.bookings = [];
      local.organizations = [];
      local.selectedOrganization = null;
    }
  }

  function tokenFromAccountUrl(url, name) {
    try {
      const parsed = new URL(url, window.location.origin);
      const fragment = new URLSearchParams(parsed.hash.replace(/^#/, ""));
      return fragment.get(name) || parsed.searchParams.get(name);
    } catch (_error) {
      return null;
    }
  }

  function readAndScrubAccountLinks() {
    const query = new URLSearchParams(window.location.search);
    const rawHash = window.location.hash.replace(/^#/, "");
    const fragment = rawHash.includes("=") ? new URLSearchParams(rawHash) : new URLSearchParams();
    const verificationToken = fragment.get("verify_email") || query.get("verify_email");
    const resetToken = fragment.get("reset_password") || query.get("reset_password");
    if (!verificationToken && !resetToken) return { verificationToken: null, resetToken: null };

    // Remove the secret before any network request so it does not remain in browser
    // history, screenshots, copied URLs or referrer-bearing navigation.
    query.delete("verify_email");
    query.delete("reset_password");
    const cleanQuery = query.toString();
    const cleanView = rawHash && !rawHash.includes("=") ? rawHash : "account";
    history.replaceState(
      null,
      "",
      `${location.pathname}${cleanQuery ? `?${cleanQuery}` : ""}#${cleanView}`,
    );
    return { verificationToken, resetToken };
  }

  async function handleAccountLinks() {
    const { verificationToken, resetToken } = readAndScrubAccountLinks();
    if (verificationToken) {
      try {
        await api("/api/auth/verification/confirm", { method: "POST", json: { token: verificationToken } });
        await c.loadSession();
        toast("Email verified", "Your account recovery and evidence-sharing identity is now verified.");
      } catch (error) {
        toast("Verification failed", errorMessage(error), "error");
      }
    }
    if (resetToken) {
      const form = node("#password-reset-confirm-form");
      if (form) form.elements.token.value = resetToken;
      c.setAuthTab("reset-confirm");
      node("#auth-modal")?.classList.remove("hidden");
      document.body.classList.add("modal-open");
    }
  }

  function bindAuthLifecycle() {
    node("#forgot-password-button")?.addEventListener("click", () => c.setAuthTab("reset-request"));
    nodes("[data-auth-return]").forEach((button) => button.addEventListener("click", () => c.setAuthTab("login")));
    node("#password-reset-request-form")?.addEventListener("submit", submitPasswordResetRequest);
    node("#password-reset-confirm-form")?.addEventListener("submit", submitPasswordResetConfirm);
    node("#verification-banner-button")?.addEventListener("click", sendVerification);
  }

  async function submitPasswordResetRequest(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Sending…");
    try {
      const result = await api("/api/auth/password-reset/request", {
        method: "POST",
        json: { email: data.get("email") },
      });
      toast("Reset link requested", result.message || "Check your email for a one-time link.");
      if (result.delivery?.debug_url) {
        const token = tokenFromAccountUrl(result.delivery.debug_url, "reset_password");
        if (token) node("#password-reset-confirm-form").elements.token.value = token;
        c.setAuthTab("reset-confirm");
      } else {
        c.setAuthTab("login");
      }
    } catch (error) {
      showAuthFormError(form, errorMessage(error));
    } finally {
      setBusy(button, false);
    }
  }

  async function submitPasswordResetConfirm(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Changing…");
    try {
      await api("/api/auth/password-reset/confirm", {
        method: "POST",
        json: { token: data.get("token"), new_password: data.get("new_password") },
      });
      toast("Password changed", "Sign in with your new password.");
      form.reset();
      history.replaceState(null, "", `${location.pathname}#account`);
      c.setAuthTab("login");
    } catch (error) {
      showAuthFormError(form, errorMessage(error));
    } finally {
      setBusy(button, false);
    }
  }

  function showAuthFormError(form, message) {
    const box = form.querySelector("[data-auth-error]");
    if (!box) return;
    box.textContent = message;
    box.classList.remove("hidden");
  }

  async function sendVerification() {
    if (!requireSignIn()) return;
    const buttons = [node("#verification-banner-button"), node("#send-verification-button")].filter(Boolean);
    buttons.forEach((button) => setBusy(button, true, "Sending…"));
    try {
      const result = await api("/api/auth/verification/request", { method: "POST", json: {} });
      if (result.already_verified) {
        toast("Already verified", "This account email is already verified.");
        await c.loadSession();
      } else if (result.delivery?.status === "failed" || result.delivery?.status === "disabled") {
        toast("Verification was not sent", "Email delivery is not available. Please contact the site administrator.", "error");
      } else {
        toast("Verification sent", "Open the one-time link delivered to your account email.");
        if (result.delivery?.debug_url) {
          const link = safeLink(result.delivery.debug_url);
          if (link) {
            const message = el("a", { text: "Open local verification link", attrs: { href: link } });
            const resultBox = node("#passport-share-result");
            if (resultBox) {
              clear(resultBox);
              resultBox.appendChild(message);
              resultBox.classList.remove("hidden");
            }
          }
        }
      }
    } catch (error) {
      toast("Verification was not sent", errorMessage(error), "error");
    } finally {
      buttons.forEach((button) => setBusy(button, false));
    }
  }

  async function loadPlatformHome() {
    const result = await api("/api/platform");
    local.platform = result;
    const grid = node("#platform-stat-grid");
    clear(grid);
    const counts = result.catalog_counts;
    grid.append(
      metric("Career tracks", counts.career_tracks),
      metric("Guided labs", counts.labs),
      metric("Reviewed resources", counts.resources),
      metric("Dated intelligence items", counts.intelligence_items),
    );
    if (result.user_workspace) {
      grid.append(
        metric("My evidence", result.user_workspace.passport_evidence),
        metric("My lab attempts", result.user_workspace.lab_attempts),
        metric("My organizations", result.user_workspace.organizations),
      );
    }
  }

  // ---------------------------------------------------------------------------
  // Passport
  // ---------------------------------------------------------------------------

  function bindPassport() {
    node("#passport-evidence-form")?.addEventListener("submit", createPassportEvidence);
    node("#passport-share-form")?.addEventListener("submit", createPassportShare);
  }

  async function loadPassport() {
    updateAuthUI();
    if (!local.user) return;
    const [passport, shares] = await Promise.all([api("/api/passport"), api("/api/passport/shares")]);
    local.passport = passport;
    renderPassportSummary(passport.summary);
    renderEvidence(passport.evidence, passport.endorsements);
    renderShares(shares.items);
  }

  function renderPassportSummary(summary) {
    const container = node("#passport-summary");
    clear(container);
    container.append(
      metric("Evidence items", summary.total),
      metric("Verified", summary.verified),
      metric("Submitted", summary.submitted),
      metric("Endorsements", summary.endorsements),
      metric("Documented minutes reclaimed", summary.documented_minutes_reclaimed),
    );
    if (summary.verified_skills?.length) container.appendChild(metric("Verified skills", summary.verified_skills.join(", ")));
  }

  function renderEvidence(items, endorsements = []) {
    const container = node("#passport-evidence-list");
    clear(container);
    node("#passport-empty")?.classList.toggle("hidden", items.length > 0);
    const endorsementsByEvidence = new Map();
    endorsements.forEach((item) => {
      if (!endorsementsByEvidence.has(item.evidence_id)) endorsementsByEvidence.set(item.evidence_id, []);
      endorsementsByEvidence.get(item.evidence_id).push(item);
    });
    items.forEach((item) => {
      const card = el("article", { className: "evidence-card" });
      const header = el("div", { className: "evidence-card-header" });
      const title = el("div");
      title.append(el("span", { className: "section-kicker", text: trackName(item.track_id) }), el("h3", { text: item.title }));
      header.append(title, statusBadge(item.status));
      const summary = el("p", { text: item.result });
      const meta = el("div", { className: "evidence-meta" });
      meta.append(
        el("span", { text: `Type: ${String(item.evidence_type).replaceAll("_", " ")}` }),
        el("span", { text: `Corrections: ${item.corrections_count ?? 0}` }),
        el("span", { text: `Updated: ${formatDate(item.updated_at)}` }),
      );
      if (item.baseline_minutes != null && item.final_minutes != null) {
        meta.appendChild(el("span", { text: `Measured saving: ${Math.max(0, item.baseline_minutes - item.final_minutes)} min` }));
      }
      const skills = el("div", { className: "chip-row" });
      (item.skills || []).forEach((skill) => skills.appendChild(el("span", { text: skill })));
      const disclosure = el("details", { className: "evidence-details" });
      const disclosureSummary = el("summary", { text: "Review evidence details" });
      const details = el("dl");
      [
        ["Problem", item.problem],
        ["AI contribution", item.ai_contribution],
        ["Human contribution", item.human_contribution],
        ["Verification", item.verification_performed],
        ["Reviewer note", item.reviewer_note],
      ].forEach(([label, value]) => {
        if (!value) return;
        details.append(el("dt", { text: label }), el("dd", { text: value }));
      });
      disclosure.append(disclosureSummary, details);
      const actions = el("div", { className: "card-actions" });
      const copyId = el("button", { className: "button button-ghost", text: "Copy evidence ID", attrs: { type: "button" } });
      copyId.addEventListener("click", () => copyText(item.id, "Evidence ID copied"));
      actions.appendChild(copyId);
      if (["draft", "rejected"].includes(item.status)) {
        const submit = el("button", { className: "button button-primary", text: "Submit for review", attrs: { type: "button" } });
        submit.addEventListener("click", () => updateEvidenceStatus(item.id, "submitted"));
        actions.appendChild(submit);
      }
      const remove = el("button", { className: "text-button danger-text", text: "Delete", attrs: { type: "button" } });
      remove.addEventListener("click", () => deleteEvidence(item.id));
      actions.appendChild(remove);
      card.append(header, summary, meta, skills, disclosure);
      const itemEndorsements = endorsementsByEvidence.get(item.id) || [];
      itemEndorsements.forEach((endorsement) => {
        card.appendChild(el("blockquote", {
          className: "endorsement",
          text: `“${endorsement.statement}” — ${endorsement.consultant_name}`,
        }));
      });
      card.appendChild(actions);
      container.appendChild(card);
    });
  }

  async function createPassportEvidence(event) {
    event.preventDefault();
    if (!requireSignIn()) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setFormError("#passport-form-error");
    setBusy(button, true, "Saving…");
    try {
      await api("/api/passport/evidence", {
        method: "POST",
        json: {
          title: data.get("title"),
          track_id: data.get("track_id"),
          evidence_type: data.get("evidence_type"),
          problem: data.get("problem"),
          ai_contribution: data.get("ai_contribution"),
          human_contribution: data.get("human_contribution"),
          verification_performed: data.get("verification_performed"),
          result: data.get("result"),
          baseline_minutes: numberOrNull(data.get("baseline_minutes")),
          final_minutes: numberOrNull(data.get("final_minutes")),
          corrections_count: Number(data.get("corrections_count") || 0),
          evidence_url: data.get("evidence_url") || null,
          skills: splitComma(data.get("skills")),
          privacy_confirmed: data.get("privacy_confirmed") === "on",
        },
      });
      form.reset();
      populateTrackSelect(node("#passport-track"), { includeAll: false, preserve: false });
      toast("Evidence saved", "Your draft is private until you submit it or create an inclusive share link.");
      await loadPassport();
    } catch (error) {
      setFormError("#passport-form-error", errorMessage(error));
    } finally {
      setBusy(button, false);
    }
  }

  async function updateEvidenceStatus(id, status) {
    try {
      await api(`/api/passport/evidence/${encodeURIComponent(id)}/status`, { method: "PATCH", json: { status } });
      toast("Evidence submitted", "An approved consultant or administrator can now review it.");
      await loadPassport();
    } catch (error) {
      toast("Could not update evidence", errorMessage(error), "error");
    }
  }

  async function deleteEvidence(id) {
    if (!window.confirm("Delete this evidence and its endorsements? This cannot be undone.")) return;
    try {
      await api(`/api/passport/evidence/${encodeURIComponent(id)}`, { method: "DELETE", json: {} });
      toast("Evidence deleted", "The record was removed from your passport.");
      await loadPassport();
    } catch (error) {
      toast("Could not delete evidence", errorMessage(error), "error");
    }
  }

  async function createPassportShare(event) {
    event.preventDefault();
    if (!requireSignIn()) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Creating…");
    try {
      const result = await api("/api/passport/shares", {
        method: "POST",
        json: {
          label: data.get("label"),
          expires_in_days: Number(data.get("expires_in_days")),
          include_unverified: data.get("include_unverified") === "on",
        },
      });
      const box = node("#passport-share-result");
      clear(box);
      box.classList.remove("hidden");
      box.append(el("strong", { text: "Copy this one-time URL" }));
      const link = el("a", { text: result.share_url, attrs: { href: result.share_url, target: "_blank", rel: "noopener" } });
      const copy = el("button", { className: "text-button", text: "Copy link", attrs: { type: "button" } });
      copy.addEventListener("click", () => copyText(result.share_url, "Passport link copied"));
      box.append(link, copy, el("small", { text: result.notice }));
      toast("Share link created", "The public URL is revocable and expires automatically.");
      await loadPassport();
    } catch (error) {
      toast("Could not create share link", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  function renderShares(items) {
    const list = node("#passport-share-list");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: item.label }), el("small", { text: `${item.token_preview} · expires ${formatDate(item.expires_at)}` }));
      row.appendChild(copy);
      if (item.revoked_at) row.appendChild(statusBadge("revoked"));
      else {
        const revoke = el("button", { className: "text-button danger-text", text: "Revoke", attrs: { type: "button" } });
        revoke.addEventListener("click", () => revokeShare(item.id));
        row.appendChild(revoke);
      }
      list.appendChild(row);
    });
  }

  async function revokeShare(id) {
    try {
      await api(`/api/passport/shares/${encodeURIComponent(id)}`, { method: "DELETE", json: {} });
      toast("Link revoked", "The shared passport URL can no longer be opened.");
      await loadPassport();
    } catch (error) {
      toast("Could not revoke link", errorMessage(error), "error");
    }
  }

  async function copyText(text, successMessage) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied", successMessage);
    } catch (_error) {
      window.prompt("Copy this value:", text);
    }
  }

  // ---------------------------------------------------------------------------
  // Labs
  // ---------------------------------------------------------------------------

  function bindLabs() {
    [node("#lab-track-filter"), node("#lab-level-filter")].forEach((control) => control?.addEventListener("change", loadLabs));
    node("#lab-search")?.addEventListener("input", renderLabs);
    node("#lab-close")?.addEventListener("click", () => node("#lab-workspace")?.classList.add("hidden"));
    node("#lab-submission-form")?.addEventListener("submit", submitLab);
  }

  async function loadLabs() {
    const track = node("#lab-track-filter")?.value || "";
    const path = track ? `/api/labs?track_id=${encodeURIComponent(track)}` : "/api/labs";
    const result = await api(path);
    local.labs = result.items;
    renderLabs();
    if (local.user) await loadLabAttempts();
    node("#lab-attempts-section")?.classList.toggle("hidden", !local.user);
  }

  function renderLabs() {
    const grid = node("#lab-grid");
    clear(grid);
    const level = node("#lab-level-filter")?.value || "all";
    const term = (node("#lab-search")?.value || "").trim().toLowerCase();
    const items = local.labs.filter((lab) => {
      const levelMatch = level === "all" || lab.level === level;
      const haystack = `${lab.title} ${lab.summary} ${(lab.objectives || []).join(" ")}`.toLowerCase();
      return levelMatch && (!term || haystack.includes(term));
    });
    items.forEach((lab) => {
      const card = el("article", { className: "lab-card" });
      const top = el("div", { className: "lab-card-top" });
      top.append(statusBadge(lab.level), el("span", { className: "time-badge", text: `${lab.estimated_minutes} min` }));
      card.append(top, el("h2", { text: lab.title }), el("p", { text: lab.summary }));
      const objective = el("ul");
      (lab.objectives || []).slice(0, 3).forEach((item) => objective.appendChild(el("li", { text: item })));
      const open = el("button", { className: "button button-secondary", text: "Open lab →", attrs: { type: "button" } });
      open.addEventListener("click", () => openLab(lab.id));
      card.append(objective, open);
      grid.appendChild(card);
    });
    node("#lab-empty")?.classList.toggle("hidden", items.length > 0);
  }

  async function openLab(id) {
    const result = await api(`/api/labs/${encodeURIComponent(id)}`);
    const lab = result.lab;
    local.selectedLab = lab;
    node("#lab-detail-level").textContent = lab.level;
    node("#lab-detail-title").textContent = lab.title;
    node("#lab-detail-summary").textContent = lab.summary;
    node("#lab-detail-time").textContent = `${lab.estimated_minutes} minutes`;
    node("#lab-detail-brief").textContent = lab.synthetic_brief;
    node("#lab-detail-privacy").textContent = lab.privacy_rule;
    const deliverables = node("#lab-detail-deliverables");
    const objectives = node("#lab-detail-objectives");
    clear(deliverables);
    clear(objectives);
    (lab.deliverables || []).forEach((item) => deliverables.appendChild(el("li", { text: item })));
    (lab.objectives || []).forEach((item) => objectives.appendChild(el("li", { text: item })));
    const checklist = node("#lab-checklist");
    clear(checklist);
    (lab.checklist || []).forEach((item, index) => {
      const label = el("label", { className: "check-field" });
      label.append(
        el("input", { attrs: { type: "checkbox", name: "completed_checklist", value: item, id: `lab-check-${index}` } }),
        el("span", { text: item }),
      );
      checklist.appendChild(label);
    });
    const form = node("#lab-submission-form");
    form.reset();
    form.elements.lab_id.value = id;
    populateTrackSelect(node("#lab-submit-track"), { includeAll: false, preserve: false });
    const selectedTrack = node("#lab-track-filter")?.value;
    if (selectedTrack) node("#lab-submit-track").value = selectedTrack;
    node("#lab-result")?.classList.add("hidden");
    node("#lab-workspace")?.classList.remove("hidden");
    node("#lab-workspace")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function submitLab(event) {
    event.preventDefault();
    if (!requireSignIn()) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setFormError("#lab-form-error");
    setBusy(button, true, "Scoring…");
    try {
      const result = await api(`/api/labs/${encodeURIComponent(data.get("lab_id"))}/submit?track_id=${encodeURIComponent(data.get("track_id"))}`, {
        method: "POST",
        json: {
          response: data.get("response"),
          completed_checklist: data.getAll("completed_checklist"),
          reflection: data.get("reflection") || "",
          privacy_confirmed: data.get("privacy_confirmed") === "on",
        },
      });
      const box = node("#lab-result");
      clear(box);
      box.classList.remove("hidden");
      box.append(
        el("strong", { text: `${result.attempt.score}/100 — ${result.attempt.passed ? "completion threshold met" : "revision recommended"}` }),
      );
      const list = el("ul");
      result.attempt.feedback.forEach((item) => list.appendChild(el("li", { text: item })));
      box.appendChild(list);
      if (result.passport_evidence_id) {
        const buttonView = el("button", { className: "button button-secondary", text: "Open submitted passport evidence", attrs: { type: "button" } });
        buttonView.addEventListener("click", () => c.showView("passport"));
        box.appendChild(buttonView);
      }
      toast("Lab attempt recorded", result.attempt.passed ? "Submitted passport evidence was created for independent review." : "Use the feedback to revise and resubmit.");
      await loadLabAttempts();
    } catch (error) {
      setFormError("#lab-form-error", errorMessage(error));
    } finally {
      setBusy(button, false);
    }
  }

  async function loadLabAttempts() {
    if (!local.user) return;
    const result = await api("/api/lab-attempts");
    const list = node("#lab-attempt-list");
    clear(list);
    result.items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: local.labs.find((lab) => lab.id === item.lab_id)?.title || item.lab_id }), el("small", { text: `${trackName(item.track_id)} · ${formatDate(item.created_at)}` }));
      row.append(copy, statusBadge(`${item.score}/100`), statusBadge(item.passed ? "passed" : "revise"));
      list.appendChild(row);
    });
    if (!result.items.length) list.appendChild(el("p", { className: "muted", text: "No lab attempts yet." }));
  }

  // ---------------------------------------------------------------------------
  // Consultants
  // ---------------------------------------------------------------------------

  function bindConsultants() {
    node("#consultant-track-filter")?.addEventListener("change", loadConsultants);
    node("#booking-close")?.addEventListener("click", () => node("#booking-panel")?.classList.add("hidden"));
    node("#booking-form")?.addEventListener("submit", submitBooking);
    node("#consultant-application-form")?.addEventListener("submit", submitConsultantApplication);
    node("#endorsement-form")?.addEventListener("submit", submitEndorsement);
  }

  async function loadConsultants() {
    const track = node("#consultant-track-filter")?.value || "";
    const result = await api(track ? `/api/consultants?track_id=${encodeURIComponent(track)}` : "/api/consultants");
    local.consultants = result.items;
    node("#consultant-notice").textContent = result.notice;
    renderConsultants();
    if (local.user) {
      const [profile, bookings] = await Promise.all([api("/api/consultants/me"), api("/api/bookings")]);
      local.myConsultant = profile.profile;
      local.bookings = bookings.items;
      renderConsultantApplicationStatus();
      renderBookings();
      node("#endorsement-card")?.classList.toggle("hidden", local.myConsultant?.status !== "approved");
    }
  }

  function renderConsultants() {
    const grid = node("#consultant-grid");
    clear(grid);
    local.consultants.forEach((item) => {
      const card = el("article", { className: "consultant-card" });
      const avatar = el("div", { className: "consultant-large-avatar", text: String(item.display_name || "C").split(/\s+/).map((part) => part[0]).slice(0, 2).join("") });
      card.append(avatar, el("h2", { text: item.display_name }), el("strong", { text: item.headline }), el("p", { text: item.bio }));
      const qualifications = el("ul");
      (item.qualifications || []).slice(0, 4).forEach((qualification) => qualifications.appendChild(el("li", { text: qualification })));
      const tags = el("div", { className: "chip-row" });
      (item.track_ids || []).slice(0, 4).forEach((track) => tags.appendChild(el("span", { text: trackName(track) })));
      const conflict = el("small", { className: "conflict-note", text: `Conflict disclosure: ${item.conflict_statement}` });
      const button = el("button", {
        className: "button button-primary",
        text: item.accepting_bookings ? "Request consultation" : "Not accepting bookings",
        attrs: { type: "button" },
      });
      button.disabled = !item.accepting_bookings;
      button.addEventListener("click", () => openBooking(item));
      card.append(qualifications, tags, conflict, button);
      grid.appendChild(card);
    });
  }

  function openBooking(consultant) {
    if (!requireSignIn()) return;
    const panel = node("#booking-panel");
    const form = node("#booking-form");
    form.reset();
    form.elements.consultant_id.value = consultant.id;
    node("#booking-consultant-name").textContent = `Request a session with ${consultant.display_name}`;
    panel.classList.remove("hidden");
    panel.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function submitBooking(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Sending…");
    try {
      await api("/api/bookings", {
        method: "POST",
        json: {
          consultant_id: data.get("consultant_id"),
          assessment_id: null,
          topic: data.get("topic"),
          requested_times: splitLines(data.get("requested_times")),
          notes: data.get("notes") || "",
          consent_share_report: data.get("consent_share_report") === "on",
        },
      });
      form.reset();
      node("#booking-panel").classList.add("hidden");
      toast("Consultation requested", "The consultant can accept, decline or propose a scheduled session.");
      await loadConsultants();
    } catch (error) {
      toast("Booking was not created", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function submitConsultantApplication(event) {
    event.preventDefault();
    if (!requireSignIn()) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Submitting…");
    try {
      await api("/api/consultants/apply", {
        method: "POST",
        json: {
          headline: data.get("headline"),
          bio: data.get("bio"),
          qualifications: splitComma(data.get("qualifications")),
          track_ids: splitComma(data.get("track_ids")),
          languages: (() => {
            const values = splitComma(data.get("languages"));
            return values.length ? values : ["English"];
          })(),
          years_experience: Number(data.get("years_experience")),
          meeting_url: data.get("meeting_url") || null,
          conflict_statement: data.get("conflict_statement"),
        },
      });
      toast("Application submitted", "An administrator must verify the listing before bookings are enabled.");
      await loadConsultants();
    } catch (error) {
      toast("Application was not submitted", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  function renderConsultantApplicationStatus() {
    const box = node("#consultant-application-status");
    clear(box);
    if (!local.myConsultant) {
      box.appendChild(el("p", { className: "muted", text: "No application has been submitted from this account." }));
      return;
    }
    box.append(statusBadge(local.myConsultant.status), el("p", { text: local.myConsultant.admin_note || "The application is awaiting administrative review." }));
  }

  function renderBookings() {
    const list = node("#booking-list");
    clear(list);
    local.bookings.forEach((item) => {
      const incoming = item.consultant_user_id === local.user.id;
      const row = el("article", { className: "booking-row" });
      const heading = el("div");
      heading.append(el("strong", { text: incoming ? `Incoming: ${item.topic}` : item.topic }), el("small", { text: `${formatDate(item.created_at)} · ${item.requested_times?.join(", ") || "No time supplied"}` }));
      row.append(heading, statusBadge(item.status));
      if (item.scheduled_time) row.appendChild(el("p", { text: `Scheduled: ${item.scheduled_time}` }));
      if (item.consultant_note) row.appendChild(el("p", { text: item.consultant_note }));
      const actions = el("div", { className: "card-actions" });
      if (incoming && item.status === "requested") {
        ["accepted", "declined"].forEach((next) => {
          const button = el("button", { className: next === "accepted" ? "button button-primary" : "button button-ghost", text: next === "accepted" ? "Accept" : "Decline", attrs: { type: "button" } });
          button.addEventListener("click", () => updateBooking(item.id, next));
          actions.appendChild(button);
        });
      }
      if (incoming && item.status === "accepted") {
        const complete = el("button", { className: "button button-secondary", text: "Mark completed", attrs: { type: "button" } });
        complete.addEventListener("click", () => updateBooking(item.id, "completed"));
        actions.appendChild(complete);
      }
      if (!incoming && ["requested", "accepted"].includes(item.status)) {
        const cancel = el("button", { className: "text-button danger-text", text: "Cancel", attrs: { type: "button" } });
        cancel.addEventListener("click", () => updateBooking(item.id, "cancelled"));
        actions.appendChild(cancel);
      }
      row.appendChild(actions);
      list.appendChild(row);
    });
    if (!local.bookings.length) list.appendChild(el("p", { className: "muted", text: "No consultation requests yet." }));
  }

  async function updateBooking(id, status) {
    try {
      await api(`/api/bookings/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: { status, scheduled_time: null, meeting_url: null, consultant_note: "" },
      });
      toast("Booking updated", `The booking is now ${status}.`);
      await loadConsultants();
    } catch (error) {
      toast("Could not update booking", errorMessage(error), "error");
    }
  }

  async function submitEndorsement(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Endorsing…");
    try {
      await api("/api/consultants/endorsements", {
        method: "POST",
        json: {
          evidence_id: data.get("evidence_id"),
          statement: data.get("statement"),
          skills_confirmed: splitComma(data.get("skills_confirmed")),
        },
      });
      form.reset();
      toast("Evidence verified", "The endorsement is now attached to the owner’s Skill Passport.");
    } catch (error) {
      toast("Could not create endorsement", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  // ---------------------------------------------------------------------------
  // Organizations
  // ---------------------------------------------------------------------------

  function bindOrganizations() {
    node("#organization-create-form")?.addEventListener("submit", createOrganization);
    node("#organization-join-form")?.addEventListener("submit", joinOrganization);
    node("#org-close")?.addEventListener("click", () => node("#organization-detail")?.classList.add("hidden"));
    node("#org-rotate-invite")?.addEventListener("click", rotateOrganizationInvite);
    node("#org-policy-form")?.addEventListener("submit", saveOrganizationPolicy);
    node("#org-assignment-form")?.addEventListener("submit", createOrganizationAssignment);
    nodes("[data-org-tab]").forEach((button) => button.addEventListener("click", () => setOrgTab(button.dataset.orgTab)));
  }

  async function loadOrganizations() {
    updateAuthUI();
    if (!local.user) return;
    const result = await api("/api/organizations");
    local.organizations = result.items;
    renderOrganizationList();
    if (local.selectedOrganization && result.items.some((item) => item.id === local.selectedOrganization.id)) {
      await openOrganization(local.selectedOrganization.id, false);
    }
  }

  function renderOrganizationList() {
    const list = node("#organization-list");
    clear(list);
    local.organizations.forEach((item) => {
      const row = el("article", { className: "compact-row clickable-row", attrs: { tabindex: "0" } });
      const copy = el("div");
      copy.append(el("strong", { text: item.name }), el("small", { text: `${String(item.organization_type).replaceAll("_", " ")} · ${item.membership_role}` }));
      row.append(copy, el("span", { text: "→" }));
      row.addEventListener("click", () => openOrganization(item.id));
      row.addEventListener("keydown", (event) => { if (event.key === "Enter") openOrganization(item.id); });
      list.appendChild(row);
    });
    if (!local.organizations.length) list.appendChild(el("p", { className: "muted", text: "You do not belong to an organization yet." }));
  }

  async function createOrganization(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Creating…");
    try {
      const result = await api("/api/organizations", {
        method: "POST",
        json: { name: data.get("name"), organization_type: data.get("organization_type"), description: data.get("description") || "" },
      });
      form.reset();
      showInviteCode(result.invite_code, result.notice);
      toast("Organization created", "Save the one-time invite code securely.");
      await loadOrganizations();
      await openOrganization(result.organization.id);
    } catch (error) {
      toast("Could not create organization", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  function showInviteCode(code, notice = "") {
    const box = node("#organization-invite-result");
    clear(box);
    box.classList.remove("hidden");
    box.append(el("strong", { text: "One-time invite code" }), el("code", { text: code }));
    const copy = el("button", { className: "text-button", text: "Copy code", attrs: { type: "button" } });
    copy.addEventListener("click", () => copyText(code, "Invite code copied"));
    box.append(copy, el("small", { text: notice }));
  }

  async function joinOrganization(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Joining…");
    try {
      const result = await api("/api/organizations/join", { method: "POST", json: { invite_code: data.get("invite_code") } });
      form.reset();
      toast(result.already_member ? "Already a member" : "Organization joined", "The workspace is now available in your organization list.");
      await loadOrganizations();
      await openOrganization(result.organization_id);
    } catch (error) {
      toast("Could not join organization", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function openOrganization(id, scroll = true) {
    const [detail, dashboard] = await Promise.all([api(`/api/organizations/${encodeURIComponent(id)}`), api(`/api/organizations/${encodeURIComponent(id)}/dashboard`).catch((error) => ({ suppressed: true, message: errorMessage(error) }))]);
    local.selectedOrganization = detail.organization;
    local.selectedOrganization.membership = detail.membership;
    local.selectedOrganization.members = detail.members || [];
    local.selectedOrganization.assignments = detail.assignments || [];
    node("#org-name").textContent = detail.organization.name;
    node("#org-description").textContent = detail.organization.description || "No description supplied.";
    node("#org-role").textContent = `${detail.membership.role} · ${detail.member_count} member${detail.member_count === 1 ? "" : "s"}`;
    const canAdmin = ["owner", "admin"].includes(detail.membership.role) || local.user.role === "platform_admin";
    const canAssign = ["owner", "admin", "reviewer"].includes(detail.membership.role) || local.user.role === "platform_admin";
    node("#org-rotate-invite").classList.toggle("hidden", !canAdmin);
    toggleForm(node("#org-policy-form"), canAdmin);
    toggleForm(node("#org-assignment-form"), canAssign);
    fillOrganizationPolicy(detail.organization.policy || {});
    renderOrganizationAssignments(detail.assignments || []);
    renderOrganizationMembers(detail.members || [], detail.member_count);
    renderOrganizationDashboard(dashboard);
    const panel = node("#organization-detail");
    panel.classList.remove("hidden");
    if (scroll) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function toggleForm(form, enabled) {
    if (!form) return;
    form.classList.toggle("read-only-form", !enabled);
    [...form.elements].forEach((control) => { control.disabled = !enabled; });
  }

  function fillOrganizationPolicy(policy) {
    const form = node("#org-policy-form");
    form.elements.approved_tools.value = (policy.approved_tools || []).join(", ");
    form.elements.prohibited_data.value = (policy.prohibited_data || []).join("\n");
    form.elements.human_review_required.checked = policy.human_review_required !== false;
    form.elements.external_ai_allowed.checked = Boolean(policy.external_ai_allowed);
    form.elements.policy_statement.value = policy.policy_statement || "";
    form.elements.version.value = policy.version || "1.0";
  }

  function renderOrganizationDashboard(dashboard) {
    const container = node("#org-dashboard");
    clear(container);
    container.append(metric("Members", dashboard.member_count ?? 0));
    if (dashboard.suppressed) {
      container.append(metric("Aggregate privacy threshold", dashboard.minimum_aggregate_members || "—", dashboard.message || "Metrics are suppressed."));
      return;
    }
    container.append(
      metric("Members assessed", dashboard.members_with_assessment || 0),
      metric("Lab attempts", dashboard.lab_attempts || 0),
      metric("Labs passed", dashboard.labs_passed || 0),
    );
    if (dashboard.average_scores?.overall_readiness != null) container.append(metric("Average readiness", dashboard.average_scores.overall_readiness));
  }

  function renderOrganizationAssignments(items) {
    const list = node("#org-assignment-list");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: item.title }), el("p", { text: item.description || "" }), el("small", { text: `Labs: ${(item.lab_ids || []).join(", ") || "none"} · Due: ${item.due_date || "not set"}` }));
      row.append(copy, statusBadge(item.status));
      list.appendChild(row);
    });
    if (!items.length) list.appendChild(el("p", { className: "muted", text: "No assignments yet." }));
  }

  function renderOrganizationMembers(items, count) {
    const list = node("#org-member-list");
    clear(list);
    if (!items.length) {
      list.appendChild(el("p", { className: "muted", text: `${count} active member${count === 1 ? "" : "s"}. Names and emails are shown only to organization administrators.` }));
      return;
    }
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: item.display_name }), el("small", { text: item.email }));
      row.append(copy, statusBadge(item.role));
      list.appendChild(row);
    });
  }

  function setOrgTab(name) {
    nodes("[data-org-tab]").forEach((button) => button.classList.toggle("active", button.dataset.orgTab === name));
    nodes("[data-org-panel]").forEach((panel) => panel.classList.toggle("active", panel.dataset.orgPanel === name));
  }

  async function rotateOrganizationInvite() {
    if (!local.selectedOrganization) return;
    try {
      const result = await api(`/api/organizations/${encodeURIComponent(local.selectedOrganization.id)}/invite/rotate`, { method: "POST", json: {} });
      showInviteCode(result.invite_code, "The previous invite code was invalidated.");
      toast("Invite code rotated", "Share the new code through a secure channel.");
    } catch (error) {
      toast("Could not rotate invite", errorMessage(error), "error");
    }
  }

  async function saveOrganizationPolicy(event) {
    event.preventDefault();
    if (!local.selectedOrganization) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Saving…");
    try {
      await api(`/api/organizations/${encodeURIComponent(local.selectedOrganization.id)}/policy`, {
        method: "PUT",
        json: {
          policy: {
            approved_tools: splitComma(data.get("approved_tools")),
            prohibited_data: splitLines(data.get("prohibited_data")),
            human_review_required: data.get("human_review_required") === "on",
            external_ai_allowed: data.get("external_ai_allowed") === "on",
            policy_statement: data.get("policy_statement"),
            version: data.get("version") || "1.0",
          },
        },
      });
      toast("Policy saved", "The organization’s approved tools and data boundaries were updated.");
      await openOrganization(local.selectedOrganization.id, false);
    } catch (error) {
      toast("Policy was not saved", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function createOrganizationAssignment(event) {
    event.preventDefault();
    if (!local.selectedOrganization) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Creating…");
    try {
      await api(`/api/organizations/${encodeURIComponent(local.selectedOrganization.id)}/assignments`, {
        method: "POST",
        json: {
          title: data.get("title"),
          description: data.get("description") || "",
          lab_ids: splitComma(data.get("lab_ids")),
          track_ids: splitComma(data.get("track_ids")),
          due_date: data.get("due_date") || null,
        },
      });
      form.reset();
      toast("Assignment created", "Active members can now see the assigned lab and track scope.");
      await openOrganization(local.selectedOrganization.id, false);
    } catch (error) {
      toast("Assignment was not created", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  // ---------------------------------------------------------------------------
  // Intelligence
  // ---------------------------------------------------------------------------

  function bindIntelligence() {
    node("#intelligence-track-filter")?.addEventListener("change", loadIntelligence);
    node("#intelligence-search")?.addEventListener("input", renderIntelligence);
  }

  async function loadIntelligence() {
    const track = node("#intelligence-track-filter")?.value || "";
    const result = await api(track ? `/api/intelligence?track_id=${encodeURIComponent(track)}` : "/api/intelligence");
    local.intelligence = result.items;
    renderIntelligence();
  }

  function renderIntelligence() {
    const grid = node("#intelligence-grid");
    clear(grid);
    const term = (node("#intelligence-search")?.value || "").trim().toLowerCase();
    const items = local.intelligence.filter((item) => {
      const haystack = `${item.title} ${item.summary} ${(item.tags || []).join(" ")} ${(item.implications || []).join(" ")}`.toLowerCase();
      return !term || haystack.includes(term);
    });
    node("#intelligence-count").textContent = `${items.length} sourced update${items.length === 1 ? "" : "s"}`;
    items.forEach((item) => {
      const card = el("article", { className: "intelligence-card" });
      const top = el("div", { className: "intelligence-meta" });
      top.append(statusBadge(item.confidence), el("span", { text: `Published ${formatDate(item.published_at)}` }), el("span", { text: `Reviewed ${formatDate(item.reviewed_at)}` }));
      card.append(top, el("h2", { text: item.title }), el("p", { text: item.summary }));
      const implications = el("div", { className: "intelligence-columns" });
      const implicationSection = el("div");
      implicationSection.appendChild(el("h3", { text: "Implications" }));
      const implicationList = el("ul");
      (item.implications || []).forEach((entry) => implicationList.appendChild(el("li", { text: entry })));
      implicationSection.appendChild(implicationList);
      const actionSection = el("div");
      actionSection.appendChild(el("h3", { text: "Recommended actions" }));
      const actionList = el("ul");
      (item.recommended_actions || []).forEach((entry) => actionList.appendChild(el("li", { text: entry })));
      actionSection.appendChild(actionList);
      implications.append(implicationSection, actionSection);
      card.appendChild(implications);
      const linkUrl = safeLink(item.source_url);
      if (linkUrl) card.appendChild(el("a", { text: `Open source: ${item.source_name} →`, attrs: { href: linkUrl, target: "_blank", rel: "noopener noreferrer" } }));
      grid.appendChild(card);
    });
    node("#intelligence-empty")?.classList.toggle("hidden", items.length > 0);
  }

  // ---------------------------------------------------------------------------
  // Account
  // ---------------------------------------------------------------------------

  function bindAccount() {
    node("#send-verification-button")?.addEventListener("click", sendVerification);
    node("#account-profile-form")?.addEventListener("submit", saveAccountProfile);
    node("#change-password-form")?.addEventListener("submit", changePassword);
    node("#account-export-button")?.addEventListener("click", exportAccount);
    node("#account-delete-form")?.addEventListener("submit", deleteAccount);
  }

  async function loadAccount() {
    updateAuthUI();
    if (!local.user) return;
    const [profile, sessions, usage] = await Promise.all([
      api("/api/account/profile"),
      api("/api/account/sessions"),
      api("/api/usage"),
    ]);
    const form = node("#account-profile-form");
    form.elements.name.value = profile.user.name;
    form.elements.email.value = profile.user.email;
    form.elements.consent_professional_data.checked = true;
    const status = node("#account-verification-status");
    status.textContent = profile.user.email_verified ? "verified" : "unverified";
    status.className = `status-badge ${profile.user.email_verified ? "status-verified" : "status-unverified"}`;
    node("#send-verification-button").classList.toggle("hidden", profile.user.email_verified);
    renderAccountSessions(sessions.items);
    renderUsage(usage);
  }

  function renderAccountSessions(items) {
    const list = node("#account-session-list");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: item.current ? "Current session" : "Browser session" }), el("small", { text: `${item.user_agent} · last seen ${formatDate(item.last_seen_at)}` }));
      row.append(copy);
      if (item.revoked_at) row.appendChild(statusBadge("revoked"));
      else {
        const revoke = el("button", { className: "text-button danger-text", text: item.current ? "Sign out this device" : "Revoke", attrs: { type: "button" } });
        revoke.addEventListener("click", () => revokeSession(item.id, item.current));
        row.appendChild(revoke);
      }
      list.appendChild(row);
    });
  }

  function renderUsage(usage) {
    const container = node("#account-usage");
    clear(container);
    ["assessment", "consult", "realtime_session"].forEach((key) => {
      container.appendChild(metric(key.replaceAll("_", " "), `${usage[key]}/${usage.limits[key]}`, usage.period));
    });
  }

  async function saveAccountProfile(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Saving…");
    try {
      await api("/api/account/profile", {
        method: "PUT",
        json: { name: data.get("name"), consent_professional_data: data.get("consent_professional_data") === "on" },
      });
      await c.loadSession();
      toast("Profile updated", "Your account name and current consent version were saved.");
    } catch (error) {
      toast("Profile was not saved", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function changePassword(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Changing…");
    try {
      await api("/api/account/change-password", { method: "POST", json: { current_password: data.get("current_password"), new_password: data.get("new_password") } });
      form.reset();
      toast("Password changed", "Other active sessions were revoked.");
      await loadAccount();
    } catch (error) {
      toast("Password was not changed", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function revokeSession(id, current) {
    try {
      await api(`/api/account/sessions/${encodeURIComponent(id)}`, { method: "DELETE", json: {} });
      if (current) {
        await c.loadSession();
        c.showView("home");
      } else {
        await loadAccount();
      }
      toast("Session revoked", current ? "This device was signed out." : "The selected browser session can no longer access the account.");
    } catch (error) {
      toast("Could not revoke session", errorMessage(error), "error");
    }
  }

  async function exportAccount() {
    const button = node("#account-export-button");
    setBusy(button, true, "Preparing…");
    try {
      const payload = await api("/api/account/export");
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = el("a", { attrs: { href: url, download: "ai-advantage-account-export.json" } });
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast("Export created", "Your account data was prepared as a JSON file.");
    } catch (error) {
      toast("Export failed", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function deleteAccount(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    if (data.get("confirmation") !== "DELETE MY ACCOUNT") {
      toast("Confirmation does not match", "Type DELETE MY ACCOUNT exactly.", "error");
      return;
    }
    if (!window.confirm("Permanently delete this account, assessments and owned platform records?")) return;
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Deleting…");
    try {
      await api("/api/account/delete", { method: "POST", json: { password: data.get("password"), confirmation: data.get("confirmation") } });
      await c.loadSession();
      toast("Account deleted", "Your account and owned records were removed.");
      c.showView("home");
    } catch (error) {
      toast("Account was not deleted", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  // ---------------------------------------------------------------------------
  // Admin
  // ---------------------------------------------------------------------------

  function bindAdmin() {
    node("#content-override-form")?.addEventListener("submit", publishContentOverride);
    node("#calibration-note-form")?.addEventListener("submit", createCalibrationNote);
    node("#intelligence-admin-form")?.addEventListener("submit", publishIntelligenceItem);
  }

  async function loadAdmin() {
    updateAuthUI();
    if (local.user?.role !== "platform_admin") return;
    const [overview, consultants, calibration, content, intelligence, users, audit] = await Promise.all([
      api("/api/admin/overview"),
      api("/api/admin/consultants"),
      api("/api/admin/calibration"),
      api("/api/admin/content"),
      api("/api/admin/intelligence"),
      api("/api/admin/users?limit=100"),
      api("/api/admin/audit?limit=100"),
    ]);
    renderAdminOverview(overview);
    renderAdminConsultants(consultants.items);
    renderAdminCalibration(calibration);
    renderAdminOverrides(content.overrides);
    renderAdminIntelligence(intelligence.items);
    renderAdminUsers(users.items);
    renderAdminAudit(audit.items);
  }

  function renderAdminOverview(result) {
    const container = node("#admin-overview");
    clear(container);
    Object.entries(result.counts).forEach(([key, value]) => container.appendChild(metric(key.replaceAll("_", " "), value)));
  }

  function renderAdminConsultants(items) {
    const list = node("#admin-consultants");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "admin-record" });
      row.append(el("strong", { text: item.display_name }), el("p", { text: item.headline }), statusBadge(item.status));
      const actions = el("div", { className: "card-actions" });
      if (item.status !== "approved") {
        const approve = el("button", { className: "button button-primary", text: "Approve", attrs: { type: "button" } });
        approve.addEventListener("click", () => updateConsultantStatus(item.id, "approved", true));
        actions.appendChild(approve);
      }
      if (item.status !== "suspended") {
        const suspend = el("button", { className: "button button-ghost", text: "Suspend", attrs: { type: "button" } });
        suspend.addEventListener("click", () => updateConsultantStatus(item.id, "suspended", false));
        actions.appendChild(suspend);
      }
      row.appendChild(actions);
      list.appendChild(row);
    });
    if (!items.length) list.appendChild(el("p", { className: "muted", text: "No consultant applications." }));
  }

  async function updateConsultantStatus(id, status, accepting) {
    const note = window.prompt("Administrative review note:", status === "approved" ? "Identity, qualifications and conflicts reviewed." : "Listing suspended pending review.");
    if (note === null) return;
    try {
      await api(`/api/admin/consultants/${encodeURIComponent(id)}`, { method: "PATCH", json: { status, accepting_bookings: accepting, admin_note: note } });
      toast("Consultant updated", `The listing is now ${status}.`);
      await loadAdmin();
    } catch (error) {
      toast("Consultant was not updated", errorMessage(error), "error");
    }
  }

  function renderAdminCalibration(result) {
    const container = node("#admin-calibration");
    clear(container);
    container.append(metric("Feedback records", result.feedback_count), metric("Helpful rate", result.helpful_rate == null ? "—" : `${result.helpful_rate}%`));
    Object.entries(result.average_ratings || {}).forEach(([key, value]) => container.appendChild(metric(key, value == null ? "—" : `${value}/5`)));
    container.appendChild(el("p", { className: "muted", text: result.guidance }));
  }

  async function createCalibrationNote(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Recording…");
    try {
      await api("/api/admin/calibration/notes", { method: "POST", json: { title: data.get("title"), finding: data.get("finding"), action: data.get("action"), status: "open" } });
      form.reset();
      toast("Calibration action recorded", "The finding is now part of the audit trail.");
      await loadAdmin();
    } catch (error) {
      toast("Could not record calibration action", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  async function publishContentOverride(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const button = form.querySelector('button[type="submit"]');
    let payload;
    try {
      payload = JSON.parse(String(data.get("payload")));
    } catch (_error) {
      toast("Invalid JSON", "Correct the payload before publishing.", "error");
      return;
    }
    setBusy(button, true, "Publishing…");
    try {
      await api("/api/admin/content", {
        method: "POST",
        json: {
          content_type: data.get("content_type"),
          content_id: data.get("content_id"),
          payload,
          status: "published",
          review_due_at: data.get("review_due_at") || null,
        },
      });
      form.reset();
      toast("Content published", "The override is active across the shared catalog layer.");
      await loadAdmin();
    } catch (error) {
      toast("Content was not published", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  function renderAdminOverrides(items) {
    const list = node("#admin-overrides");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: `${item.content_type}: ${item.content_id}` }), el("small", { text: `Updated ${formatDate(item.updated_at)}${item.review_due_at ? ` · review due ${formatDate(item.review_due_at)}` : ""}` }));
      const remove = el("button", { className: "text-button danger-text", text: "Remove", attrs: { type: "button" } });
      remove.addEventListener("click", () => deleteOverride(item.id));
      row.append(copy, remove);
      list.appendChild(row);
    });
  }

  async function deleteOverride(id) {
    if (!window.confirm("Remove this content override and return to the bundled base item?")) return;
    try {
      await api(`/api/admin/content/${encodeURIComponent(id)}`, { method: "DELETE", json: {} });
      toast("Override removed", "The base catalog is active again for that ID.");
      await loadAdmin();
    } catch (error) {
      toast("Override was not removed", errorMessage(error), "error");
    }
  }

  async function publishIntelligenceItem(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const implications = splitLines(data.get("implications"));
    const recommendedActions = splitLines(data.get("recommended_actions"));
    if (!implications.length || !recommendedActions.length) {
      toast("More detail is required", "Add at least one implication and one recommended action.", "error");
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Publishing…");
    try {
      await api("/api/admin/intelligence", {
        method: "POST",
        json: {
          title: data.get("title"),
          summary: data.get("summary"),
          implications,
          recommended_actions: recommendedActions,
          source_name: data.get("source_name"),
          source_url: data.get("source_url"),
          published_at: data.get("published_at"),
          reviewed_at: data.get("reviewed_at"),
          expires_at: data.get("expires_at") || null,
          track_ids: splitComma(data.get("track_ids")).length ? splitComma(data.get("track_ids")) : ["*"],
          category_ids: splitComma(data.get("category_ids")),
          tags: splitComma(data.get("tags")),
          confidence: data.get("confidence") || "high",
        },
      });
      form.reset();
      form.elements.track_ids.value = "*";
      toast("Intelligence item published", "The sourced update is now available until its review or expiry controls remove it.");
      await loadAdmin();
      if (node("#view-intelligence")?.classList.contains("active")) await loadIntelligence();
    } catch (error) {
      toast("Intelligence item was not published", errorMessage(error), "error");
    } finally {
      setBusy(button, false);
    }
  }

  function renderAdminIntelligence(items) {
    const list = node("#admin-intelligence");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "admin-record intelligence-admin-record" });
      const copy = el("div", { className: "grow" });
      copy.append(
        el("strong", { text: item.title }),
        el("small", { text: `${item.source_name} · published ${formatDate(item.published_at)} · reviewed ${formatDate(item.reviewed_at)}${item.expires_at ? ` · expires ${formatDate(item.expires_at)}` : ""}` }),
      );
      const actions = el("div", { className: "card-actions" });
      actions.appendChild(statusBadge(item.status || (item.expired ? "expired" : "published")));
      [
        ["published", "Publish"],
        ["draft", "Draft"],
        ["expired", "Expire"],
        ["archived", "Archive"],
      ].forEach(([status, label]) => {
        if ((item.status || "published") === status) return;
        const button = el("button", { className: status === "published" ? "text-button" : "text-button danger-text", text: label, attrs: { type: "button" } });
        button.addEventListener("click", () => updateIntelligenceStatus(item.id, status));
        actions.appendChild(button);
      });
      row.append(copy, actions);
      list.appendChild(row);
    });
    if (!items.length) list.appendChild(el("p", { className: "muted", text: "No intelligence items are available." }));
  }

  async function updateIntelligenceStatus(id, status) {
    try {
      await api(`/api/admin/intelligence/${encodeURIComponent(id)}/status`, { method: "PATCH", json: { status } });
      toast("Intelligence status updated", `The item is now ${status}.`);
      await loadAdmin();
      if (node("#view-intelligence")?.classList.contains("active")) await loadIntelligence();
    } catch (error) {
      toast("Intelligence item was not updated", errorMessage(error), "error");
    }
  }

  function renderAdminUsers(items) {
    const list = node("#admin-users");
    clear(list);
    items.forEach((item) => {
      const row = el("article", { className: "compact-row" });
      const copy = el("div");
      copy.append(el("strong", { text: item.name }), el("small", { text: `${item.email} · ${item.email_verified ? "verified" : "unverified"}` }));
      const actions = el("div", { className: "card-actions" });
      actions.appendChild(statusBadge(item.status));
      if (item.email !== local.user.email) {
        const next = item.status === "active" ? "disabled" : "active";
        const toggle = el("button", { className: "text-button", text: next === "disabled" ? "Disable" : "Enable", attrs: { type: "button" } });
        toggle.addEventListener("click", () => updateUserStatus(item.id, next));
        actions.appendChild(toggle);
      }
      row.append(copy, actions);
      list.appendChild(row);
    });
  }

  async function updateUserStatus(id, status) {
    try {
      await api(`/api/admin/users/${encodeURIComponent(id)}/status`, { method: "PATCH", json: { status } });
      toast("Account status updated", `The account is now ${status}.`);
      await loadAdmin();
    } catch (error) {
      toast("Account was not updated", errorMessage(error), "error");
    }
  }

  function renderAdminAudit(items) {
    const container = node("#admin-audit");
    clear(container);
    items.forEach((item) => {
      const row = el("article", { className: "audit-row" });
      row.append(
        el("time", { text: formatDate(item.created_at) }),
        el("strong", { text: item.action }),
        el("span", { text: `${item.object_type}: ${item.object_id}` }),
        el("small", { text: item.actor_email || "system" }),
      );
      container.appendChild(row);
    });
  }

  // ---------------------------------------------------------------------------
  // Public passport
  // ---------------------------------------------------------------------------

  async function loadPublicPassport() {
    const raw = decodeURIComponent(location.pathname.split("/passport/")[1] || "");
    if (!raw) return;
    const notice = node("#public-passport-notice");
    try {
      const result = await api(`/api/public/passport/${encodeURIComponent(raw)}`);
      node("#public-passport-title").textContent = result.label;
      node("#public-passport-owner").textContent = `${result.owner.name} · expires ${formatDate(result.expires_at)}`;
      notice.textContent = `Shared ${formatDate(result.generated_at)}. ${result.evidence.length} evidence item${result.evidence.length === 1 ? "" : "s"}.`;
      const evidence = node("#public-passport-evidence");
      clear(evidence);
      result.evidence.forEach((item) => {
        const card = el("article", { className: "evidence-card" });
        const header = el("div", { className: "evidence-card-header" });
        const title = el("div");
        title.append(el("span", { className: "section-kicker", text: item.track_name || item.track_id }), el("h2", { text: item.title }));
        header.append(title, statusBadge(item.status));
        const details = el("dl");
        [["Problem", item.problem], ["AI contribution", item.ai_contribution], ["Human contribution", item.human_contribution], ["Verification", item.verification_performed], ["Result", item.result]].forEach(([label, value]) => details.append(el("dt", { text: label }), el("dd", { text: value })));
        card.append(header, details);
        evidence.appendChild(card);
      });
      const endorsementList = node("#public-passport-endorsements");
      clear(endorsementList);
      result.endorsements.forEach((item) => endorsementList.appendChild(el("blockquote", { className: "endorsement", text: `“${item.statement}” — ${item.consultant_name}` })));
      node("#public-passport-disclaimer").textContent = result.disclaimer;
    } catch (error) {
      notice.textContent = errorMessage(error);
      notice.classList.add("error-notice");
    }
  }

  return { initialize, onSession, onCatalog, onView };
})();
