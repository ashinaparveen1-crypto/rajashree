(() => {
  "use strict";

  const STORAGE = {
    apiUrl: "pensionwise.apiUrl",
    token: "pensionwise.token",
    fontScale: "pensionwise.fontScale",
    contrast: "pensionwise.highContrast",
    demoState: "pensionwise.demoState",
  };

  const state = {
    apiUrl: getApiUrl(),
    token: localStorage.getItem(STORAGE.token) || "",
    dashboard: null,
    docFilter: "all",
    officeCategory: "All",
    currentView: "overview",
    installPrompt: null,
  };

  function getApiUrl() {
    const saved = localStorage.getItem(STORAGE.apiUrl);
    if (saved) return saved.replace(/\/+$/, "");
    if (location.protocol === "http:" || location.protocol === "https:") {
      return location.origin.replace(/\/+$/, "");
    }
    return "http://127.0.0.1:8000";
  }

  function setApiUrl(url) {
    state.apiUrl = (url || "").trim().replace(/\/+$/, "");
    if (state.apiUrl) localStorage.setItem(STORAGE.apiUrl, state.apiUrl);
    else localStorage.removeItem(STORAGE.apiUrl);
  }

  function isStaticDemoMode() {
    return location.hostname.endsWith(".github.io")
      || location.protocol === "file:";
  }

  function createDemoState() {
    const today = new Date();
    const due = new Date(today);
    due.setDate(due.getDate() + 6);
    const dueDate = due.toLocaleDateString("en-CA");
    const office = {
      id: 1,
      name: "District Pension & Treasury Office",
      category: "Treasury Office",
      address: "Civic Administrative Complex, Block B, Ground Floor, MG Road",
      city: "Central District",
      phone: "+91 1800-11-4001",
      email: "pension.treasury@gov-demo.example",
      hours: "Mon - Fri: 10:00 AM - 5:00 PM",
      services: "Life Certificate, PPO Corrections, Pension Help Desk",
      map_query: "District Pension Treasury Office",
    };
    const documents = [
      ["aadhaar", "Aadhaar Card", "Original Aadhaar card or masked e-Aadhaar copy.", 1],
      ["ppo", "Pension Payment Order (PPO)", "PPO book or PDF showing your pension details.", 1],
      ["passbook", "Bank Passbook (Updated)", "Passbook showing pension account and IFSC.", 1],
      ["pan", "PAN Card", "PAN card for identity or tax verification.", 1],
      ["dlc", "Jeevan Pramaan / Life Certificate", "Digital or signed physical Life Certificate.", 1],
      ["photo", "Passport-Size Photographs", "Two recent photographs.", 1],
      ["mobile", "Registered Mobile Number", "Active mobile linked to Aadhaar and bank.", 1],
      ["witness", "Witness / Officer Signature", "Required only for offline submission.", 0],
    ].map(([doc_key, title, description, required], index) => ({
      id: index + 1,
      doc_key,
      title,
      description,
      required,
      checked: index < 3 ? 1 : 0,
      updated_at: new Date().toISOString(),
    }));
    return {
      user: {
        id: 1,
        entry_name: "senior_demo",
        full_name: "Ramesh Chandra Sharma",
        ppo_number: "PPO-2026-44891",
        pension_type: "Central Civil Pension",
        phone: "+91 98765-43210",
        office_id: 1,
        reminder_lead_days: 7,
        font_scale: "normal",
        high_contrast: 0,
      },
      certificate: {
        id: 1,
        user_id: 1,
        year: today.getFullYear(),
        due_date: dueDate,
        submitted_date: null,
        status: "pending",
        certificate_ref: "",
        notes: "",
        days_remaining: 6,
        in_reminder_window: true,
      },
      certificate_history: [],
      documents,
      notifications: [{
        id: 1,
        user_id: 1,
        title: "Welcome to Pensionwise",
        message: "This public demo is ready. Use the sample account shown on the sign-in screen.",
        level: "info",
        due_date: dueDate,
        days_remaining: 6,
        is_read: 0,
        created_at: new Date().toISOString(),
      }],
      offices: [office],
      preferred_office: office,
    };
  }

  function getDemoState() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE.demoState));
      if (saved && saved.user && saved.certificate) return saved;
    } catch {
      localStorage.removeItem(STORAGE.demoState);
    }
    const seed = createDemoState();
    localStorage.setItem(STORAGE.demoState, JSON.stringify(seed));
    return seed;
  }

  function saveDemoState(demo) {
    localStorage.setItem(STORAGE.demoState, JSON.stringify(demo));
  }

  function demoDashboard(demo) {
    const docs = demo.documents || [];
    const checked = docs.filter((doc) => doc.checked).length;
    const required = docs.filter((doc) => doc.required);
    const requiredChecked = required.filter((doc) => doc.checked).length;
    const notifications = demo.notifications || [];
    const certificate = { ...demo.certificate };
    if (certificate.due_date) {
      const due = new Date(`${certificate.due_date}T12:00:00`);
      certificate.days_remaining = Math.ceil((due - new Date()) / 86400000);
    }
    return {
      ok: true,
      mode: "static-demo",
      user: demo.user,
      certificate,
      certificate_history: demo.certificate_history || [],
      documents: docs,
      document_summary: {
        total: docs.length,
        checked,
        required_total: required.length,
        required_checked: requiredChecked,
        percent: docs.length ? Math.round((checked / docs.length) * 100) : 0,
      },
      notifications,
      unread_notifications: notifications.filter((item) => !item.is_read).length,
      preferred_office: demo.preferred_office,
      offices: demo.offices || [],
      server_time: new Date().toISOString(),
    };
  }

  function demoRequest(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    let body = {};
    if (options.body) {
      try {
        body = JSON.parse(options.body);
      } catch {
        body = {};
      }
    }
    if (path === "/api/health") return { ok: true, service: "Pensionwise Static Demo" };
    if (path === "/api/auth/login") {
      const demo = getDemoState();
      const entryName = String(body.entry_name || "").trim().toLowerCase();
      if (entryName !== "senior_demo" || body.password !== "Pension@2026") {
        const error = new Error("Use Entry Name senior_demo and Password Pension@2026.");
        error.status = 401;
        throw error;
      }
      return { ...demoDashboard(demo), token: "static-demo-token" };
    }
    if (path === "/api/auth/register") {
      const demo = getDemoState();
      demo.user = {
        ...demo.user,
        entry_name: String(body.entry_name || "senior_demo").trim().toLowerCase(),
        full_name: String(body.full_name || "Pensionwise Member").trim(),
        ppo_number: String(body.ppo_number || "").trim(),
        pension_type: String(body.pension_type || "Government Pension").trim(),
        phone: String(body.phone || "").trim(),
      };
      if (body.due_date) demo.certificate.due_date = body.due_date;
      saveDemoState(demo);
      return { ...demoDashboard(demo), token: "static-demo-token" };
    }
    if (path === "/api/auth/logout") return { ok: true };

    const demo = getDemoState();
    if (path === "/api/dashboard") return demoDashboard(demo);
    if (path === "/api/profile" && method === "PUT") {
      demo.user = { ...demo.user, ...body };
      if (body.office_id) {
        demo.preferred_office = demo.offices.find((office) => office.id === Number(body.office_id))
          || demo.preferred_office;
      }
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/certificate" && method === "PUT") {
      demo.certificate = { ...demo.certificate, ...body };
      if (["submitted", "verified"].includes(demo.certificate.status)
        && !demo.certificate.submitted_date) {
        demo.certificate.submitted_date = new Date().toLocaleDateString("en-CA");
      }
      demo.certificate_history = [demo.certificate, ...(demo.certificate_history || [])];
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/documents" && method === "POST") {
      const id = Math.max(0, ...demo.documents.map((doc) => doc.id)) + 1;
      demo.documents.push({
        id,
        doc_key: `custom_${id}`,
        title: body.title,
        description: body.description || "Custom checklist document.",
        required: body.required ? 1 : 0,
        checked: 0,
        updated_at: new Date().toISOString(),
      });
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/documents/reset" && method === "POST") {
      demo.documents.forEach((doc) => { doc.checked = 0; });
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    const docMatch = path.match(/^\/api\/documents\/(\d+)$/);
    if (docMatch) {
      const id = Number(docMatch[1]);
      if (method === "DELETE") {
        demo.documents = demo.documents.filter((doc) => doc.id !== id);
      } else {
        const doc = demo.documents.find((item) => item.id === id);
        if (doc) doc.checked = body.checked ? 1 : 0;
      }
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/notifications/mark-read" && method === "POST") {
      demo.notifications.forEach((item) => {
        if (!body.id || item.id === Number(body.id)) item.is_read = 1;
      });
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/notifications/test-reminder" && method === "POST") {
      demo.notifications.unshift({
        id: Math.max(0, ...demo.notifications.map((item) => item.id)) + 1,
        user_id: 1,
        title: "1-Week Test Reminder",
        message: "Test alert successful. Your Life Certificate reminder is ready.",
        level: "warning",
        due_date: demo.certificate.due_date,
        days_remaining: demo.certificate.days_remaining,
        is_read: 0,
        created_at: new Date().toISOString(),
      });
      saveDemoState(demo);
      return demoDashboard(demo);
    }
    if (path === "/api/auth/change-password" && method === "POST") {
      return demoDashboard(demo);
    }
    if (path === "/api/export") return demoDashboard(demo);
    const error = new Error("This demo action is not available.");
    error.status = 404;
    throw error;
  }

  async function apiRequest(path, options = {}) {
    if (isStaticDemoMode()) return demoRequest(path, options);
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const response = await fetch(`${state.apiUrl}${path}`, {
      ...options,
      headers,
      credentials: "include",
    });
    let data = {};
    try {
      data = await response.json();
    } catch {
      throw new Error("The server returned an unreadable response.");
    }
    if (!response.ok || data.ok === false) {
      const error = new Error(data.error || `Request failed (${response.status}).`);
      error.status = response.status;
      error.retryAfter = data.retry_after;
      throw error;
    }
    return data;
  }

  function saveToken(token) {
    state.token = token || "";
    if (state.token) localStorage.setItem(STORAGE.token, state.token);
    else localStorage.removeItem(STORAGE.token);
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function formatDate(value, options = {}) {
    if (!value) return "--";
    const date = new Date(`${value}T12:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
      ...options,
    });
  }

  function formatDateTime(value) {
    if (!value) return "--";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString();
  }

  function statusLabel(status) {
    return {
      pending: "Pending",
      in_progress: "In Progress",
      submitted: "Submitted",
      verified: "Verified",
      overdue: "Overdue",
    }[status] || status || "Pending";
  }

  function showToast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 4200);
  }

  function showAuthMessage(message, type = "error") {
    const box = document.getElementById("auth-message");
    box.textContent = message;
    box.className = `alert-box ${type}`;
    box.classList.remove("hidden");
  }

  function clearAuthMessage() {
    const box = document.getElementById("auth-message");
    box.className = "alert-box hidden";
    box.textContent = "";
  }

  function setBusy(button, busy, label) {
    if (!button) return;
    if (busy) {
      button.dataset.originalText = button.innerHTML;
      button.disabled = true;
      button.textContent = label || "Please wait…";
    } else {
      button.disabled = false;
      button.innerHTML = button.dataset.originalText || button.innerHTML;
    }
  }

  function updateMode(text, isApi = true) {
    const authText = document.getElementById("auth-mode-text");
    const appText = document.getElementById("app-mode-text");
    if (authText) authText.textContent = text;
    if (appText) appText.textContent = text;
    const authPill = document.getElementById("auth-mode-pill");
    const appPill = document.getElementById("app-mode-pill");
    [authPill, appPill].forEach((pill) => {
      if (pill) pill.classList.toggle("offline", !isApi);
    });
  }

  async function checkHealth() {
    try {
      const health = await apiRequest("/api/health");
      updateMode(isStaticDemoMode() ? "Public Demo Ready" : "Python API Ready", true);
      document.getElementById("api-url-input").value = state.apiUrl;
      return health;
    } catch {
      updateMode("API Offline", false);
      document.getElementById("api-url-input").value = state.apiUrl;
      return null;
    }
  }

  function applyAccessibility(user = {}) {
    const scale = user.font_scale || localStorage.getItem(STORAGE.fontScale) || "normal";
    const contrast = user.high_contrast
      ? true
      : localStorage.getItem(STORAGE.contrast) === "1";
    document.body.classList.toggle("font-large", scale === "large");
    document.body.classList.toggle("font-xlarge", scale === "xlarge");
    document.body.classList.toggle("high-contrast", contrast);
    localStorage.setItem(STORAGE.fontScale, scale);
    localStorage.setItem(STORAGE.contrast, contrast ? "1" : "0");
  }

  function setDashboard(payload) {
    state.dashboard = payload;
    applyAccessibility(payload.user || {});
    renderDashboard();
  }

  function showApp() {
    document.getElementById("auth-screen").classList.add("hidden");
    document.getElementById("app-shell").classList.remove("hidden");
  }

  function showAuth() {
    document.getElementById("app-shell").classList.add("hidden");
    document.getElementById("auth-screen").classList.remove("hidden");
  }

  async function loadDashboard() {
    const payload = await apiRequest("/api/dashboard");
    setDashboard(payload);
    showApp();
    return payload;
  }

  function renderDashboard() {
    const data = state.dashboard;
    if (!data) return;
    const user = data.user || {};
    const cert = data.certificate || {};
    const summary = data.document_summary || {};
    const notifications = data.notifications || [];

    document.getElementById("sidebar-user-name").textContent = user.full_name || "Senior Citizen";
    document.getElementById("sidebar-entry-name").textContent = `Entry: ${user.entry_name || "-"}`;
    document.getElementById("ov-lead-days").textContent = user.reminder_lead_days || 7;
    document.getElementById("rem-lead-select").value = String(user.reminder_lead_days || 7);

    renderCountdown(cert, user);
    renderDocuments(data.documents || [], summary);
    renderNotifications(notifications);
    renderOffices(data.offices || [], data.preferred_office);
    renderStatus(cert, data.certificate_history || []);
    renderProfile(user);
    renderReminderSchedule(cert, user);
    renderBanner(notifications, cert);
    updateUnreadCount(data.unread_notifications || 0);
  }

  function renderCountdown(cert, user) {
    const status = cert.status || "pending";
    const days = Number(cert.days_remaining);
    const due = cert.due_date;
    const pill = document.getElementById("ov-status-pill");
    pill.textContent = statusLabel(status);
    pill.className = `pill pill-${status}`;

    const number = document.getElementById("ov-days-num");
    const caption = document.getElementById("ov-days-cap");
    if (Number.isFinite(days)) {
      number.textContent = days < 0 ? Math.abs(days) : days;
      caption.textContent = days < 0 ? "Days Overdue" : days === 0 ? "Due Today" : "Days Left";
    } else {
      number.textContent = "--";
      caption.textContent = "Days Left";
    }
    document.getElementById("ov-due-date").textContent = formatDate(due);

    let note = "No due date is currently scheduled.";
    if (Number.isFinite(days)) {
      if (days < 0) note = `Overdue by ${Math.abs(days)} day${Math.abs(days) === 1 ? "" : "s"}. Submit immediately.`;
      else if (days === 0) note = "Your certificate is due today.";
      else if (days <= (user.reminder_lead_days || 7)) note = `Action recommended: ${days} day${days === 1 ? "" : "s"} remaining.`;
      else note = "You are within the normal preparation period.";
    }
    document.getElementById("ov-due-note").textContent = note;

    const ring = document.getElementById("countdown-ring");
    ring.classList.remove("warning", "urgent", "success");
    if (["submitted", "verified"].includes(status)) ring.classList.add("success");
    else if (days < 0 || days <= 2) ring.classList.add("urgent");
    else if (days <= (user.reminder_lead_days || 7)) ring.classList.add("warning");
    const progress = Number.isFinite(days)
      ? Math.max(0, Math.min(1, days / 365))
      : 0;
    ring.style.strokeDashoffset = String(377 * (1 - progress));
  }

  function renderDocuments(docs, summary) {
    document.getElementById("ov-doc-percent").textContent = `${summary.percent || 0}%`;
    document.getElementById("ov-doc-bar").style.width = `${summary.percent || 0}%`;
    document.getElementById("ov-doc-summary").textContent =
      `${summary.checked || 0} of ${summary.total || 0} documents ready`;
    document.getElementById("ov-req-ready").textContent =
      `${summary.required_checked || 0}/${summary.required_total || 0}`;
    document.getElementById("doc-page-bar").style.width = `${summary.percent || 0}%`;
    document.getElementById("doc-page-summary").textContent =
      `${summary.checked || 0} of ${summary.total || 0} documents ready (${summary.percent || 0}%)`;

    const filtered = docs.filter((doc) => {
      if (state.docFilter === "checked") return Boolean(doc.checked);
      if (state.docFilter === "pending") return !doc.checked;
      return true;
    });
    const container = document.getElementById("doc-list-container");
    container.innerHTML = filtered.length
      ? filtered.map((doc) => `
        <div class="doc-item ${doc.checked ? "checked" : ""}">
          <input type="checkbox" class="doc-checkbox" ${doc.checked ? "checked" : ""}
            aria-label="Mark ${escapeHtml(doc.title)} ready"
            onchange="toggleDocument(${doc.id}, this.checked)">
          <div class="doc-body">
            <div class="doc-title">
              ${escapeHtml(doc.title)}
              <span class="doc-tag ${doc.required ? "tag-req" : "tag-opt"}">
                ${doc.required ? "Required" : "Optional"}
              </span>
            </div>
            <div class="doc-desc">${escapeHtml(doc.description)}</div>
          </div>
          ${doc.doc_key.startsWith("custom_") ? `<button type="button" class="btn btn-outline btn-sm" onclick="deleteDocument(${doc.id})">Remove</button>` : ""}
        </div>`).join("")
      : `<div class="card-sub">No documents match this filter.</div>`;
  }

  function renderNotifications(notifications) {
    const list = document.getElementById("notif-list-container");
    const recent = document.getElementById("ov-recent-notifs");
    const markup = (items) => items.length
      ? items.map((item) => `
        <div class="notif-item level-${escapeHtml(item.level)} ${item.is_read ? "" : "unread"}"
          onclick="markNotificationRead(${item.id})">
          <div class="notif-title">${escapeHtml(item.title)}</div>
          <div class="notif-msg">${escapeHtml(item.message)}</div>
          <div class="notif-meta">${formatDateTime(item.created_at)} · ${item.is_read ? "Read" : "Unread"}</div>
        </div>`).join("")
      : `<div class="card-sub">No notifications yet.</div>`;
    list.innerHTML = markup(notifications);
    recent.innerHTML = markup(notifications.slice(0, 3));
    document.getElementById("notif-inbox-count").textContent =
      `${notifications.length} notification${notifications.length === 1 ? "" : "s"}`;
  }

  function updateUnreadCount(count) {
    const badge = document.getElementById("sidebar-notif-badge");
    const mobileDot = document.getElementById("mobile-notif-dot");
    document.getElementById("ov-unread-count").textContent = count;
    badge.textContent = count;
    badge.classList.toggle("hidden", count === 0);
    mobileDot.classList.toggle("hidden", count === 0);
  }

  function renderOffices(offices, preferred) {
    const query = document.getElementById("office-search").value.trim().toLowerCase();
    const filtered = offices.filter((office) => {
      const categoryMatches = state.officeCategory === "All"
        || office.category === state.officeCategory;
      const text = [
        office.name, office.category, office.address, office.city, office.services,
      ].join(" ").toLowerCase();
      return categoryMatches && (!query || text.includes(query));
    });
    const grid = document.getElementById("offices-grid");
    grid.innerHTML = filtered.length
      ? filtered.map((office) => `
        <article class="office-card ${preferred && preferred.id === office.id ? "preferred" : ""}">
          <div class="office-title">${escapeHtml(office.name)}</div>
          <div class="card-sub">${escapeHtml(office.category)} · ${escapeHtml(office.city)}</div>
          <div class="office-meta">
            <div><span>📍</span><span>${escapeHtml(office.address)}</span></div>
            <div><span>☎</span><a href="tel:${escapeHtml(office.phone)}">${escapeHtml(office.phone)}</a></div>
            <div><span>✉</span><a href="mailto:${escapeHtml(office.email)}">${escapeHtml(office.email)}</a></div>
            <div><span>🕐</span><span>${escapeHtml(office.hours)}</span></div>
            <div><span>✓</span><span>${escapeHtml(office.services)}</span></div>
          </div>
          <div class="quick-actions">
            <button type="button" class="btn btn-primary btn-sm" onclick="setPreferredOffice(${office.id})">
              ${preferred && preferred.id === office.id ? "Preferred Office" : "Set as Preferred"}
            </button>
            <a class="btn btn-outline btn-sm" target="_blank" rel="noopener"
              href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(office.map_query || office.address)}">
              Directions
            </a>
          </div>
        </article>`).join("")
      : `<div class="card-sub">No pension offices match your search.</div>`;

    const preferredCard = document.getElementById("ov-office-card");
    if (preferred) {
      preferredCard.innerHTML = `
        <strong>${escapeHtml(preferred.name)}</strong>
        <div>${escapeHtml(preferred.address)}</div>
        <div>☎ <a href="tel:${escapeHtml(preferred.phone)}">${escapeHtml(preferred.phone)}</a></div>
        <div>🕐 ${escapeHtml(preferred.hours)}</div>`;
    } else {
      preferredCard.textContent = "No preferred office selected.";
    }
  }

  function renderStatus(cert, history) {
    const status = cert.status || "pending";
    const pill = document.getElementById("st-status-pill");
    pill.textContent = statusLabel(status);
    pill.className = `pill pill-${status}`;
    document.getElementById("st-due-date").value = cert.due_date || "";
    document.getElementById("st-status").value = status;
    document.getElementById("st-submitted-date").value = cert.submitted_date || "";
    document.getElementById("st-ref").value = cert.certificate_ref || "";
    document.getElementById("st-notes").value = cert.notes || "";

    const step = status === "verified" ? 4 : status === "submitted" ? 3
      : status === "in_progress" ? 2 : 1;
    document.querySelectorAll("#status-stepper .step-box").forEach((box) => {
      const value = Number(box.dataset.step);
      box.classList.toggle("done", value < step);
      box.classList.toggle("active", value === step);
    });

    document.getElementById("cert-history-tbody").innerHTML = history.length
      ? history.map((item) => `
        <tr>
          <td>${escapeHtml(item.year)}</td>
          <td>${formatDate(item.due_date)}</td>
          <td><span class="pill pill-${escapeHtml(item.status)}">${escapeHtml(statusLabel(item.status))}</span></td>
          <td>${formatDate(item.submitted_date)}</td>
          <td>${escapeHtml(item.certificate_ref || "-")}</td>
        </tr>`).join("")
      : `<tr><td colspan="5">No certificate history yet.</td></tr>`;
  }

  function renderProfile(user) {
    document.getElementById("prof-entry-name").value = user.entry_name || "";
    document.getElementById("prof-full-name").value = user.full_name || "";
    document.getElementById("prof-ppo").value = user.ppo_number || "";
    document.getElementById("prof-phone").value = user.phone || "";
    document.getElementById("prof-pension-type").value = user.pension_type || "";
  }

  function renderReminderSchedule(cert, user) {
    const due = cert.due_date;
    const lead = Number(user.reminder_lead_days || 7);
    document.getElementById("rem-trigger-sub").textContent =
      `${lead} day${lead === 1 ? "" : "s"} before due date`;
    if (due) {
      const date = new Date(`${due}T12:00:00`);
      date.setDate(date.getDate() - lead);
      document.getElementById("rem-trigger-date").textContent =
        date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
    } else {
      document.getElementById("rem-trigger-date").textContent = "--";
    }
  }

  function renderBanner(notifications, cert) {
    const banner = document.getElementById("global-reminder-banner");
    const newest = notifications.find((item) => item.level === "urgent" || item.level === "warning");
    if (!newest || ["submitted", "verified"].includes(cert.status)) {
      banner.classList.add("hidden");
      return;
    }
    banner.classList.remove("hidden");
    banner.classList.toggle("urgent", newest.level === "urgent");
    document.getElementById("banner-title").textContent = newest.title;
    document.getElementById("banner-message").textContent = newest.message;
  }

  function navigate(view) {
    const valid = ["overview", "documents", "status", "notifications", "offices", "security"];
    if (!valid.includes(view)) return;
    state.currentView = view;
    document.querySelectorAll(".view-section").forEach((section) =>
      section.classList.toggle("hidden", section.id !== `view-${view}`));
    document.querySelectorAll("[data-view]").forEach((item) =>
      item.classList.toggle("active", item.dataset.view === view));
    const titles = {
      overview: ["Overview", "Your annual Life Certificate dashboard"],
      documents: ["Documents", "Prepare your annual submission checklist"],
      status: ["Submission Status", "Track and update your certificate submission"],
      notifications: ["Reminders", "Review and control pension certificate alerts"],
      offices: ["Pension Offices", "Find nearby pension and Jeevan Pramaan support"],
      security: ["Security & Profile", "Manage your account and accessibility"],
    };
    document.getElementById("page-title").textContent = titles[view][0];
    document.getElementById("page-subtitle").textContent = titles[view][1];
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function switchAuthTab(tab) {
    const login = tab === "login";
    document.getElementById("login-form").classList.toggle("hidden", !login);
    document.getElementById("register-form").classList.toggle("hidden", login);
    document.getElementById("tab-login").classList.toggle("active", login);
    document.getElementById("tab-register").classList.toggle("active", !login);
    clearAuthMessage();
  }

  function togglePw(id, button) {
    const input = document.getElementById(id);
    const visible = input.type === "text";
    input.type = visible ? "password" : "text";
    button.textContent = visible ? "Show" : "Hide";
  }

  function fillDemoLogin() {
    document.getElementById("login-entry-name").value = "senior_demo";
    document.getElementById("login-password").value = "Pension@2026";
  }

  function updateStrengthMeter(inputId, fillId, textId) {
    const value = document.getElementById(inputId).value;
    const fill = document.getElementById(fillId);
    const text = document.getElementById(textId);
    const score = Math.min(100, value.length * 12 + (/[A-Z]/.test(value) ? 10 : 0)
      + (/[0-9]/.test(value) ? 10 : 0) + (/[^A-Za-z0-9]/.test(value) ? 10 : 0));
    fill.style.width = `${score}%`;
    fill.style.background = score < 40 ? "#b91c1c" : score < 70 ? "#b45309" : "#047857";
    text.textContent = value.length < 6 ? "Password strength: at least 6 characters required"
      : score < 70 ? "Password strength: good" : "Password strength: strong";
  }

  async function handleLogin(event) {
    event.preventDefault();
    clearAuthMessage();
    const button = document.getElementById("login-btn");
    setBusy(button, true, "Signing in…");
    try {
      const data = await apiRequest("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          entry_name: document.getElementById("login-entry-name").value,
          password: document.getElementById("login-password").value,
        }),
      });
      saveToken(data.token);
      setDashboard(data);
      showApp();
      navigate("overview");
      showToast("Signed in securely.");
    } catch (error) {
      showAuthMessage(error.message);
    } finally {
      setBusy(button, false);
    }
  }

  async function handleRegister(event) {
    event.preventDefault();
    clearAuthMessage();
    const button = document.getElementById("register-btn");
    setBusy(button, true, "Creating account…");
    try {
      const data = await apiRequest("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          entry_name: document.getElementById("reg-entry-name").value,
          full_name: document.getElementById("reg-full-name").value,
          password: document.getElementById("reg-password").value,
          ppo_number: document.getElementById("reg-ppo").value,
          due_date: document.getElementById("reg-due-date").value,
          pension_type: document.getElementById("reg-pension-type").value,
          phone: document.getElementById("reg-phone").value,
        }),
      });
      saveToken(data.token);
      setDashboard(data);
      showApp();
      navigate("overview");
      showToast("Your secure Pensionwise account is ready.");
    } catch (error) {
      showAuthMessage(error.message);
    } finally {
      setBusy(button, false);
    }
  }

  async function logout() {
    try {
      await apiRequest("/api/auth/logout", { method: "POST", body: "{}" });
    } catch {
      // Local session cleanup still occurs when the server is unavailable.
    }
    saveToken("");
    state.dashboard = null;
    showAuth();
    switchAuthTab("login");
  }

  async function toggleDocument(id, checked) {
    try {
      const data = await apiRequest(`/api/documents/${id}`, {
        method: "PUT",
        body: JSON.stringify({ checked }),
      });
      setDashboard(data);
    } catch (error) {
      showToast(error.message, "error");
      renderDashboard();
    }
  }

  async function deleteDocument(id) {
    try {
      const data = await apiRequest(`/api/documents/${id}`, { method: "DELETE" });
      setDashboard(data);
      showToast("Custom document removed.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function resetDocuments() {
    if (!confirm("Reset every document to not ready for a new year?")) return;
    try {
      const data = await apiRequest("/api/documents/reset", {
        method: "POST",
        body: "{}",
      });
      setDashboard(data);
      showToast("Document checklist reset.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function addDocument(event) {
    event.preventDefault();
    const title = document.getElementById("new-doc-title").value.trim();
    const description = document.getElementById("new-doc-desc").value.trim();
    try {
      const data = await apiRequest("/api/documents", {
        method: "POST",
        body: JSON.stringify({ title, description, required: false }),
      });
      setDashboard(data);
      event.target.reset();
      showToast("Custom document added.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  function setDocFilter(filter, button) {
    state.docFilter = filter;
    document.querySelectorAll("[data-doc-filter]").forEach((item) =>
      item.classList.toggle("active", item === button));
    renderDocuments(state.dashboard.documents || [], state.dashboard.document_summary || {});
  }

  async function saveCertificate(event) {
    event.preventDefault();
    try {
      const data = await apiRequest("/api/certificate", {
        method: "PUT",
        body: JSON.stringify({
          due_date: document.getElementById("st-due-date").value,
          status: document.getElementById("st-status").value,
          submitted_date: document.getElementById("st-submitted-date").value || null,
          certificate_ref: document.getElementById("st-ref").value,
          notes: document.getElementById("st-notes").value,
        }),
      });
      setDashboard(data);
      showToast("Certificate status saved.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function quickMarkSubmitted() {
    const cert = state.dashboard.certificate || {};
    try {
      const data = await apiRequest("/api/certificate", {
        method: "PUT",
        body: JSON.stringify({
          due_date: cert.due_date,
          status: "submitted",
          submitted_date: new Date().toLocaleDateString("en-CA"),
          certificate_ref: cert.certificate_ref || "",
          notes: cert.notes || "",
        }),
      });
      setDashboard(data);
      showToast("Certificate marked submitted today.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  function setQuickDueDate(days) {
    const date = new Date();
    date.setDate(date.getDate() + days);
    document.getElementById("st-due-date").value = date.toLocaleDateString("en-CA");
  }

  function setNov30DueDate() {
    const now = new Date();
    let year = now.getFullYear();
    let date = new Date(year, 10, 30);
    if (date < now) date = new Date(++year, 10, 30);
    document.getElementById("st-due-date").value = date.toLocaleDateString("en-CA");
  }

  async function markNotificationRead(id) {
    try {
      const data = await apiRequest("/api/notifications/mark-read", {
        method: "POST",
        body: JSON.stringify(id ? { id } : {}),
      });
      setDashboard(data);
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function markAllNotificationsRead() {
    await markNotificationRead(null);
  }

  async function triggerTestReminder() {
    try {
      const data = await apiRequest("/api/notifications/test-reminder", {
        method: "POST",
        body: "{}",
      });
      setDashboard(data);
      showToast("Test reminder added.");
      navigate("notifications");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function updateLeadDays(value) {
    try {
      const data = await apiRequest("/api/profile", {
        method: "PUT",
        body: JSON.stringify({ reminder_lead_days: Number(value) }),
      });
      setDashboard(data);
      showToast(`Reminder lead time changed to ${value} days.`);
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    try {
      const data = await apiRequest("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          full_name: document.getElementById("prof-full-name").value,
          ppo_number: document.getElementById("prof-ppo").value,
          phone: document.getElementById("prof-phone").value,
          pension_type: document.getElementById("prof-pension-type").value,
        }),
      });
      setDashboard(data);
      showToast("Profile details saved.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function changePassword(event) {
    event.preventDefault();
    const current = document.getElementById("pw-current").value;
    const next = document.getElementById("pw-new").value;
    const confirm = document.getElementById("pw-confirm").value;
    if (next !== confirm) {
      showToast("New passwords do not match.", "error");
      return;
    }
    try {
      const data = await apiRequest("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      setDashboard(data);
      event.target.reset();
      showToast("Security password updated.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function setPreferredOffice(id) {
    try {
      const data = await apiRequest("/api/profile", {
        method: "PUT",
        body: JSON.stringify({ office_id: id }),
      });
      setDashboard(data);
      showToast("Preferred pension office updated.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  function setOfficeCategory(category, button) {
    state.officeCategory = category;
    document.querySelectorAll("#view-offices .chip-btn").forEach((item) =>
      item.classList.toggle("active", item === button));
    renderOffices(state.dashboard.offices || [], state.dashboard.preferred_office);
  }

  function renderOfficesFromInput() {
    renderOffices(state.dashboard.offices || [], state.dashboard.preferred_office);
  }

  async function setFontScale(scale) {
    document.body.classList.toggle("font-large", scale === "large");
    document.body.classList.toggle("font-xlarge", scale === "xlarge");
    localStorage.setItem(STORAGE.fontScale, scale);
    if (state.dashboard) {
      try {
        const data = await apiRequest("/api/profile", {
          method: "PUT",
          body: JSON.stringify({ font_scale: scale }),
        });
        setDashboard(data);
      } catch (error) {
        showToast(error.message, "error");
      }
    }
  }

  async function toggleContrast() {
    const enabled = !document.body.classList.contains("high-contrast");
    document.body.classList.toggle("high-contrast", enabled);
    localStorage.setItem(STORAGE.contrast, enabled ? "1" : "0");
    if (state.dashboard) {
      try {
        const data = await apiRequest("/api/profile", {
          method: "PUT",
          body: JSON.stringify({ high_contrast: enabled }),
        });
        setDashboard(data);
      } catch (error) {
        showToast(error.message, "error");
      }
    }
  }

  async function enableSystemNotifications() {
    if (!("Notification" in window)) {
      showToast("This browser does not support system notifications.", "error");
      return;
    }
    const permission = await Notification.requestPermission();
    document.getElementById("notif-perm-pill").textContent =
      permission === "granted" ? "Enabled" : permission;
    if (permission === "granted") {
      showToast("Device notifications enabled.");
      if ("serviceWorker" in navigator) {
        const registration = await navigator.serviceWorker.ready;
        registration.showNotification("Pensionwise reminders enabled", {
          body: "You will receive annual Life Certificate reminders.",
          icon: "./icon.svg",
        });
      }
    } else {
      showToast("Notification permission was not granted.", "warning");
    }
  }

  function readReminderAloud() {
    if (!("speechSynthesis" in window)) {
      showToast("Voice read-aloud is not available in this browser.", "error");
      return;
    }
    const cert = state.dashboard.certificate || {};
    const text = cert.due_date
      ? `Your Life Certificate is due on ${formatDate(cert.due_date)}. Current status is ${statusLabel(cert.status)}.`
      : "No Life Certificate due date is currently scheduled.";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  }

  async function exportRecords() {
    try {
      const data = await apiRequest("/api/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `pensionwise-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      URL.revokeObjectURL(url);
      showToast("Personal records exported.");
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function saveApiUrl() {
    const input = document.getElementById("api-url-input");
    const url = input.value.trim().replace(/\/+$/, "");
    if (!url) {
      resetApiUrl();
      return;
    }
    setApiUrl(url);
    const health = await checkHealth();
    if (health) showToast("Python API connection successful.");
    else showToast("Could not connect to the Python API.", "error");
  }

  function resetApiUrl() {
    localStorage.removeItem(STORAGE.apiUrl);
    state.apiUrl = location.protocol === "http:" || location.protocol === "https:"
      ? location.origin.replace(/\/+$/, "")
      : "http://127.0.0.1:8000";
    document.getElementById("api-url-input").value = state.apiUrl;
    checkHealth();
  }

  function registerServiceWorker() {
    if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    }

    function isIosDevice() {
      return /iphone|ipad|ipod/i.test(navigator.userAgent)
        && !window.MSStream;
    }

    function updateInstallButtons(visible) {
      ["install-app-btn", "install-app-btn-top"].forEach((id) => {
        const button = document.getElementById(id);
        if (button) button.classList.toggle("hidden", !visible);
      });
    }

    async function installApp() {
      if (state.installPrompt) {
        state.installPrompt.prompt();
        const choice = await state.installPrompt.userChoice;
        state.installPrompt = null;
        if (choice.outcome === "accepted") {
          showToast("Pensionwise app installation started.");
        }
        updateInstallButtons(false);
        return;
      }

      if (isIosDevice()) {
        showToast("On iPhone/iPad: tap Share, then Add to Home Screen.", "warning");
        return;
      }

      showToast("The app is already installed or this browser does not offer installation.", "warning");
    }
  }

  function bindEvents() {
    document.getElementById("login-form").addEventListener("submit", handleLogin);
    document.getElementById("register-form").addEventListener("submit", handleRegister);
    document.getElementById("add-doc-form").addEventListener("submit", addDocument);
    document.getElementById("cert-form").addEventListener("submit", saveCertificate);
    document.getElementById("profile-form").addEventListener("submit", saveProfile);
    document.getElementById("change-pw-form").addEventListener("submit", changePassword);
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      state.installPrompt = event;
      updateInstallButtons(true);
    });
    window.addEventListener("appinstalled", () => {
      state.installPrompt = null;
      updateInstallButtons(false);
      showToast("Pensionwise app installed.");
    });
    if (isIosDevice() && !window.matchMedia("(display-mode: standalone)").matches) {
      updateInstallButtons(true);
    }
  }

  async function init() {
    applyAccessibility();
    bindEvents();
    registerServiceWorker();
    await checkHealth();
    if (state.token) {
      try {
        await loadDashboard();
        navigate("overview");
      } catch (error) {
        saveToken("");
        showAuth();
        showAuthMessage(error.message);
      }
    } else {
      showAuth();
    }
  }

  Object.assign(window, {
    navigate,
    switchAuthTab,
    togglePw,
    fillDemoLogin,
    updateStrengthMeter,
    toggleDocument,
    deleteDocument,
    resetDocuments,
    setDocFilter,
    quickMarkSubmitted,
    setQuickDueDate,
    setNov30DueDate,
    markNotificationRead,
    markAllNotificationsRead,
    triggerTestReminder,
    updateLeadDays,
    setPreferredOffice,
    setOfficeCategory,
    renderOffices: renderOfficesFromInput,
    setFontScale,
    toggleContrast,
    enableSystemNotifications,
    readReminderAloud,
    exportRecords,
    saveApiUrl,
    resetApiUrl,
    logout,
    installApp,
  });

  init();
})();
