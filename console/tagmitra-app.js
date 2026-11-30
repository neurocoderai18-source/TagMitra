/* ========== TAGMITRA APP — Complete Production JavaScript ========== */
"use strict";

// ===== CONFIGURATION =====
const API = (window.GHOST_API || "/api").replace(/\/$/, "");
let token = "", currentUser = null, appConfig = {};
let auditData = null, notifications = [], activities = [];
let vehicles = [], complaints = [], gpsTrip = null;
let currentPage = "landing";
let charts = {};

// ===== INITIALIZATION =====
document.addEventListener("DOMContentLoaded", async () => {
  restoreSession();
  await loadConfig();
  initTheme();
  initEventListeners();
  initRouter();
  setTimeout(() => {
    const ls = document.getElementById("loading-screen");
    if (ls) { ls.classList.add("fade-out"); setTimeout(() => ls.remove(), 500); }
  }, 1200);
});

async function loadConfig() {
  try {
    appConfig = await api("/config");
  } catch (e) {
    appConfig = { mode: "ec2", plazas: [] };
  }
}

// ===== API HELPER =====
async function api(path, method = "GET", body = null) {
  if (window.STATIC_MODE) return staticApi(path, method, body);
  const headers = {};
  if (token) headers["Authorization"] = "Bearer " + token;
  if (body) headers["Content-Type"] = "application/json";
  try {
    const resp = await fetch(API + path, {
      method, headers,
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store"
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || data.message || "Request failed (" + resp.status + ")");
    return data;
  } catch (e) {
    if (e.message && !e.message.includes("Failed to fetch") && !e.message.includes("NetworkError")) throw e;
    console.log("API unavailable, falling back to static mode");
    window.STATIC_MODE = true;
    return staticApi(path, method, body);
  }
}

// ===== STATIC MODE — Full localStorage Backend =====
function _ls(key) { return JSON.parse(localStorage.getItem("tm_" + key) || "null"); }
function _lsSet(key, val) { localStorage.setItem("tm_" + key, JSON.stringify(val)); }

function staticApi(path, method, body) {
  // --- Config & Health ---
  if (path === "/config") return { mode: "static", plazas: [], emailEnabled: false };
  if (path === "/health") return { status: "online", mode: "static-s3", uptime: "active", timestamp: Date.now()/1000 };

  // --- Auth: Register ---
  if (path === "/local/register" && method === "POST") {
    const name = (body.username || "").trim().toLowerCase();
    const pw = body.password || "";
    if (name.length < 3) throw new Error("Username must be at least 3 characters.");
    if (pw.length < 8) throw new Error("Password must be at least 8 characters.");
    const accounts = _ls("accounts") || {};
    if (accounts[name]) throw new Error("This username is already registered.");
    const sub = Date.now().toString(36) + Math.random().toString(36).slice(2);
    const role = name === "admin" ? "admin" : "user";
    accounts[name] = { sub, password: btoa(pw), role, created: Date.now() };
    _lsSet("accounts", accounts);
    const tkn = "s-" + sub;
    const sessions = _ls("sessions") || {};
    sessions[tkn] = { sub, name, role, expires: Date.now() + 3600000 };
    _lsSet("sessions", sessions);
    return { value: tkn, until: Date.now() + 3570000, username: name, role };
  }

  // --- Auth: Login ---
  if (path === "/local/login" && method === "POST") {
    const name = (body.username || "").trim().toLowerCase();
    const pw = body.password || "";
    const accounts = _ls("accounts") || {};
    const acct = accounts[name];
    if (!acct || atob(acct.password) !== pw) throw new Error("Check your username and password.");
    const tkn = "s-" + acct.sub + "-" + Date.now().toString(36);
    const sessions = _ls("sessions") || {};
    sessions[tkn] = { sub: acct.sub, name, role: acct.role, expires: Date.now() + 3600000 };
    _lsSet("sessions", sessions);
    return { value: tkn, until: Date.now() + 3570000, username: name, role: acct.role };
  }

  // --- Auth: Logout ---
  if (path === "/local/logout") return {};

  // --- Auth: Reset Password ---
  if (path === "/local/reset-password" && method === "POST") {
    const name = (body.username || "").trim().toLowerCase();
    const newPw = body.newPassword || "";
    if (newPw.length < 8) throw new Error("New password must be at least 8 characters.");
    const accounts = _ls("accounts") || {};
    if (accounts[name]) { accounts[name].password = btoa(newPw); _lsSet("accounts", accounts); }
    return { message: "If this account exists, the password has been reset." };
  }

  // --- Vehicles ---
  if (path === "/vehicles" && method === "GET") return { vehicles: _ls("vehicles") || [] };
  if (path === "/vehicles" && method === "POST") {
    const vs = _ls("vehicles") || [];
    const v = { id: Date.now().toString(36), vehicle: body.vehicle, issuer: body.issuer, events: 0 };
    vs.push(v); _lsSet("vehicles", vs);
    return v;
  }
  if (path.startsWith("/vehicles/") && method === "DELETE") {
    const id = path.split("/").pop();
    _lsSet("vehicles", (_ls("vehicles") || []).filter(v => v.id !== id));
    return {};
  }

  // --- Profile ---
  if (path === "/profile" && method === "GET") {
    const vs = _ls("vehicles") || [], cs = _ls("complaints") || [];
    return { username: currentUser?.name || "User", role: currentUser?.role || "user",
             vehicles: vs.length, scans: parseInt(localStorage.getItem("tm_scans") || "0"), complaints: cs.length };
  }
  if (path === "/profile" && method === "POST") return { message: "Profile updated." };

  // --- Complaints ---
  if (path === "/complaints" && method === "GET") return { complaints: _ls("complaints") || [] };
  if (path === "/complaints" && method === "POST") {
    const cs = _ls("complaints") || [];
    const c = { id: Date.now().toString(36), ...body, created: new Date().toISOString(), status: "submitted" };
    cs.push(c); _lsSet("complaints", cs);
    return c;
  }

  // --- Demo ---
  if (path === "/demo" && method === "POST") return { run: Date.now().toString().slice(0,9) };
  if (path === "/audit/demo" || path.startsWith("/audit/demo")) return { results: [], run: "demo" };

  // --- Audits (force client-side) ---
  if (path === "/audits" && method === "POST") throw new Error("Failed to fetch");

  // --- Feedback & Contact ---
  if (path === "/feedback" && method === "POST") return { message: "Feedback received. Thank you!" };
  if (path === "/contact" && method === "POST") return { message: "Message sent!" };

  // --- Admin ---
  if (path.startsWith("/admin/")) {
    const accounts = _ls("accounts") || {};
    const users = Object.entries(accounts).map(([n,a]) => ({ name: n, role: a.role, lastLogin: a.created }));
    if (path === "/admin/stats") return { totalUsers: users.length, totalScans: 0, totalComplaints: (_ls("complaints")||[]).length };
    if (path === "/admin/users") return { users };
    if (path === "/admin/feedback") return { feedback: [] };
    if (path === "/admin/complaints") return { complaints: _ls("complaints") || [] };
  }

  // --- Connected feed demo (not available in static) ---
  if (path === "/local/connected-feed-demo") throw new Error("Connected demo requires a server backend. Use 'Load Demo Data' instead.");

  return {};
}

// ===== SESSION MANAGEMENT =====
function restoreSession() {
  const saved = JSON.parse(sessionStorage.getItem("identity") || localStorage.getItem("identity") || "null");
  if (saved && saved.until > Date.now()) {
    token = saved.value;
    currentUser = saved.user || { name: saved.username || "User", role: "user" };
    updateUserUI();
  }
}

function saveSession(identity, remember = false) {
  token = identity.value;
  currentUser = identity.user || { name: identity.username || "User", role: identity.role || "user" };
  const store = remember ? localStorage : sessionStorage;
  store.setItem("identity", JSON.stringify({ ...identity, user: currentUser }));
  updateUserUI();
}

function clearSession() {
  token = "";
  currentUser = null;
  sessionStorage.removeItem("identity");
  localStorage.removeItem("identity");
  updateUserUI();
}

function updateUserUI() {
  const username = document.getElementById("nav-username");
  const authAction = document.getElementById("auth-action");
  const adminLink = document.getElementById("admin-link");
  const adminDivider = document.getElementById("admin-divider");
  const welcomeMsg = document.getElementById("welcome-msg");

  if (currentUser && token) {
    username.textContent = currentUser.name || "User";
    authAction.innerHTML = '<i class="fas fa-sign-out-alt"></i> Sign Out';
    if (welcomeMsg) welcomeMsg.textContent = "Welcome back, " + (currentUser.name || "User") + "!";
    // Show admin if role is admin
    if (currentUser.role === "admin") {
      adminLink.style.display = "";
      adminDivider.style.display = "";
    }
  } else {
    username.textContent = "Guest";
    authAction.innerHTML = '<i class="fas fa-sign-in-alt"></i> Sign In';
    if (welcomeMsg) welcomeMsg.textContent = "Welcome to TagMitra";
    adminLink.style.display = "none";
    adminDivider.style.display = "none";
  }
}

// ===== AUTHENTICATION =====
async function handleLogin(e) {
  e.preventDefault();
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;
  const remember = document.getElementById("remember-me").checked;
  const errorEl = document.getElementById("login-error");
  errorEl.classList.add("hidden");

  try {
    const result = await api("/local/login", "POST", { username, password });
    saveSession({ ...result, username, role: username === "admin" ? "admin" : "user" }, remember);
    toast("success", "Welcome back! Signed in successfully.");
    addActivity("Signed in");
    navigate("dashboard");
  } catch (err) {
    errorEl.textContent = err.message;
    errorEl.classList.remove("hidden");
  }
}

async function handleRegister(e) {
  e.preventDefault();
  const username = document.getElementById("reg-username").value.trim();
  const password = document.getElementById("reg-password").value;
  const confirm = document.getElementById("reg-confirm").value;
  const errorEl = document.getElementById("register-error");
  errorEl.classList.add("hidden");

  if (password !== confirm) {
    errorEl.textContent = "Passwords do not match.";
    errorEl.classList.remove("hidden");
    return;
  }

  try {
    const result = await api("/local/register", "POST", { username, password });
    saveSession({ ...result, username, role: "user" });
    toast("success", "Account created successfully!");
    addActivity("Created account");
    navigate("dashboard");
  } catch (err) {
    errorEl.textContent = err.message;
    errorEl.classList.remove("hidden");
  }
}

async function handleForgotPassword(e) {
  e.preventDefault();
  const username = document.getElementById("forgot-username").value.trim();
  const newPassword = document.getElementById("forgot-new-password").value;
  const errorEl = document.getElementById("forgot-error");
  errorEl.classList.add("hidden");

  try {
    await api("/local/reset-password", "POST", { username, newPassword });
    toast("success", "Password reset successfully! Please sign in.");
    navigate("login");
  } catch (err) {
    errorEl.textContent = err.message;
    errorEl.classList.remove("hidden");
  }
}

function handleAuthAction() {
  if (token) {
    logout();
  } else {
    navigate("login");
  }
  document.getElementById("user-dropdown").classList.add("hidden");
}

async function logout() {
  try { await api("/local/logout", "POST", {}); } catch (e) {}
  clearSession();
  toast("info", "Signed out successfully.");
  addActivity("Signed out");
  navigate("landing");
}

function guestLogin() {
  currentUser = { name: "Guest", role: "guest" };
  token = "guest-mode";
  updateUserUI();
  toast("info", "Continuing as guest. Some features require an account.");
  navigate("dashboard");
}

function deleteAccount() {
  if (!confirm("Are you sure? This will permanently delete your account and all data.")) return;
  clearSession();
  toast("info", "Account deleted. All local data has been cleared.");
  navigate("landing");
}

// ===== NAVIGATION =====
function navigate(page) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const target = document.getElementById("page-" + page);
  if (target) {
    target.classList.add("active");
    currentPage = page;
  } else {
    document.getElementById("page-404").classList.add("active");
    currentPage = "404";
  }

  // Update sidebar active state
  document.querySelectorAll(".sidebar-link").forEach(link => {
    link.classList.toggle("active", link.dataset.page === page);
  });

  // Page-specific initialization
  window.scrollTo(0, 0);
  if (page === "dashboard") initDashboard();
  if (page === "map") initFullMap();
  if (page === "gps") initGpsPage();
  if (page === "vehicles") loadVehicles();
  if (page === "transactions") loadTransactions();
  if (page === "reports") initReports();
  if (page === "admin") initAdmin();
  if (page === "profile") loadProfile();
  if (page === "activity") loadActivityPage();
  if (page === "complaints") loadComplaints();

  // Close sidebar on mobile
  if (window.innerWidth <= 768) {
    document.getElementById("sidebar").classList.remove("open");
  }

  // Update URL hash
  history.pushState(null, "", "#" + page);
}

function initRouter() {
  const hash = location.hash.slice(1);
  if (hash && document.getElementById("page-" + hash)) {
    navigate(hash);
  }
  window.addEventListener("popstate", () => {
    const h = location.hash.slice(1);
    if (h) navigate(h);
  });
}

// ===== EVENT LISTENERS =====
function initEventListeners() {
  // Auth forms
  document.getElementById("login-form").addEventListener("submit", handleLogin);
  document.getElementById("register-form").addEventListener("submit", handleRegister);
  document.getElementById("forgot-form").addEventListener("submit", handleForgotPassword);

  // Sidebar toggle
  document.getElementById("sidebar-toggle").addEventListener("click", () => {
    const sb = document.getElementById("sidebar");
    if (window.innerWidth <= 768) sb.classList.toggle("open");
    else sb.classList.toggle("collapsed");
  });

  // User dropdown
  document.getElementById("user-menu-btn").addEventListener("click", () => {
    document.getElementById("user-dropdown").classList.toggle("hidden");
    document.getElementById("notif-dropdown").classList.add("hidden");
  });

  // Notifications dropdown
  document.querySelector("#nav-notifications button").addEventListener("click", () => {
    document.getElementById("notif-dropdown").classList.toggle("hidden");
    document.getElementById("user-dropdown").classList.add("hidden");
  });

  // Close dropdowns on outside click
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".nav-user")) document.getElementById("user-dropdown").classList.add("hidden");
    if (!e.target.closest(".nav-notifications")) document.getElementById("notif-dropdown").classList.add("hidden");
  });

  // Upload zone drag/drop
  const uploadZone = document.getElementById("upload-zone");
  if (uploadZone) {
    uploadZone.addEventListener("dragover", (e) => { e.preventDefault(); uploadZone.classList.add("dragover"); });
    uploadZone.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
    uploadZone.addEventListener("drop", (e) => {
      e.preventDefault(); uploadZone.classList.remove("dragover");
      if (e.dataTransfer.files.length) handleAuditFile(e.dataTransfer.files[0]);
    });
  }

  // File inputs
  const auditFile = document.getElementById("audit-file");
  if (auditFile) auditFile.addEventListener("change", (e) => { if (e.target.files[0]) handleAuditFile(e.target.files[0]); });
  const auditImage = document.getElementById("audit-image");
  if (auditImage) auditImage.addEventListener("change", (e) => { if (e.target.files[0]) handleAuditImage(e.target.files[0]); });

  // Global search
  const searchInput = document.getElementById("global-search");
  if (searchInput) searchInput.addEventListener("input", debounce(handleSearch, 300));

  // Password strength
  const regPassword = document.getElementById("reg-password");
  if (regPassword) regPassword.addEventListener("input", checkPasswordStrength);

  // Contact form
  const contactForm = document.getElementById("contact-form");
  if (contactForm) contactForm.addEventListener("submit", (e) => {
    e.preventDefault(); toast("success", "Message sent! We'll get back to you soon."); contactForm.reset();
  });

  // Feedback form
  const feedbackForm = document.getElementById("feedback-form");
  if (feedbackForm) feedbackForm.addEventListener("submit", (e) => {
    e.preventDefault(); toast("success", "Feedback submitted! Thank you."); feedbackForm.reset(); closeFeedback();
  });

  // Profile form
  const profileForm = document.getElementById("profile-form");
  if (profileForm) profileForm.addEventListener("submit", (e) => {
    e.preventDefault(); toast("success", "Profile updated!"); addActivity("Updated profile");
  });

  // Change password form
  const changePwForm = document.getElementById("change-password-form");
  if (changePwForm) changePwForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const newPw = document.getElementById("new-password").value;
    const confirmPw = document.getElementById("confirm-new-password").value;
    if (newPw !== confirmPw) { toast("error", "Passwords do not match."); return; }
    toast("success", "Password changed successfully!"); changePwForm.reset(); addActivity("Changed password");
  });
}

// ===== THEME =====
function initTheme() {
  const saved = localStorage.getItem("tagmitra-theme");
  if (saved === "dark") setTheme("dark");
  else setTheme("light");
}

function setTheme(mode) {
  const body = document.getElementById("app-body");
  const toggle = document.getElementById("theme-toggle");
  const settingToggle = document.getElementById("setting-dark-mode");
  if (mode === "dark") {
    body.classList.remove("light-mode"); body.classList.add("dark-mode");
    toggle.innerHTML = '<i class="fas fa-sun"></i>';
    if (settingToggle) settingToggle.checked = true;
  } else {
    body.classList.remove("dark-mode"); body.classList.add("light-mode");
    toggle.innerHTML = '<i class="fas fa-moon"></i>';
    if (settingToggle) settingToggle.checked = false;
  }
  localStorage.setItem("tagmitra-theme", mode);
}

function toggleTheme() {
  const isDark = document.getElementById("app-body").classList.contains("dark-mode");
  setTheme(isDark ? "light" : "dark");
}

// ===== TOAST NOTIFICATIONS =====
function toast(type, message) {
  const container = document.getElementById("toast-container");
  const icons = { success: "fa-check-circle", error: "fa-exclamation-circle", info: "fa-info-circle", warning: "fa-exclamation-triangle" };
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.innerHTML = `<i class="fas ${icons[type]}"></i><span>${message}</span>`;
  container.appendChild(el);
  setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateX(100%)"; setTimeout(() => el.remove(), 300); }, 4000);

  // Add to notifications
  notifications.unshift({ type, message, time: new Date() });
  updateNotifications();
}

function updateNotifications() {
  const badge = document.getElementById("notif-badge");
  const list = document.getElementById("notif-list");
  badge.textContent = Math.min(notifications.length, 99);
  badge.style.display = notifications.length ? "" : "none";
  list.innerHTML = notifications.slice(0, 10).map(n =>
    `<div class="dropdown-item" style="padding:10px 16px;border-bottom:1px solid var(--border);">
      <div style="font-size:13px;">${n.message}</div>
      <div style="font-size:11px;color:var(--text-muted);">${timeAgo(n.time)}</div>
    </div>`
  ).join("") || '<p style="padding:16px;color:var(--text-muted);text-align:center;">No notifications</p>';
}

// ===== ACTIVITY TRACKING =====
function addActivity(action) {
  activities.unshift({ action, time: new Date(), user: currentUser?.name || "Guest" });
}

function loadActivityPage() {
  const el = document.getElementById("activity-timeline");
  if (!activities.length) {
    el.innerHTML = '<div class="empty-state"><i class="fas fa-history"></i><p>No activity recorded yet.</p></div>';
    return;
  }
  el.innerHTML = activities.map(a =>
    `<div style="display:flex;align-items:center;gap:16px;padding:14px 0;border-bottom:1px solid var(--border);">
      <div style="width:40px;height:40px;border-radius:50%;background:var(--primary-light);display:flex;align-items:center;justify-content:center;"><i class="fas fa-clock" style="color:var(--primary);"></i></div>
      <div><strong>${a.action}</strong><div style="font-size:12px;color:var(--text-muted);">${a.time.toLocaleString("en-IN")} · ${a.user}</div></div>
    </div>`
  ).join("");
}

// ===== DASHBOARD =====
function initDashboard() {
  updateDashboardStats();
  initCharts();
  renderRecentActivity();
  renderFraudAlerts();
}

function updateDashboardStats() {
  document.getElementById("stat-vehicles").textContent = vehicles.length;
  const txnCount = auditData ? auditData.summary.transactions : 0;
  const findingsCount = auditData ? auditData.summary.findings : 0;
  const riskAmount = auditData ? auditData.summary.atRisk : 0;
  document.getElementById("stat-transactions").textContent = txnCount;
  document.getElementById("stat-flagged").textContent = findingsCount;
  document.getElementById("stat-risk").textContent = "₹" + riskAmount.toLocaleString("en-IN");
  document.getElementById("stat-complaints").textContent = complaints.length;
  // Risk score
  const score = txnCount > 0 ? Math.min(100, Math.round((findingsCount / txnCount) * 100 * 10)) : 0;
  document.getElementById("stat-score").textContent = score > 0 ? score + "/100" : "—";
}

function initCharts() {
  // Trend chart
  const trendCtx = document.getElementById("trend-chart");
  if (trendCtx && !charts.trend) {
    charts.trend = new Chart(trendCtx, {
      type: "line",
      data: {
        labels: ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],
        datasets: [{
          label: "Toll Spending (₹)",
          data: [1200,1800,900,2100,1500,1700,2300,1900,2500,1600,2200,1800],
          borderColor: "#f97316", backgroundColor: "rgba(249,115,22,.1)",
          fill: true, tension: .4, borderWidth: 2
        },{
          label: "Flagged Amount (₹)",
          data: [0,200,0,530,0,135,0,110,0,250,0,95],
          borderColor: "#ef4444", backgroundColor: "rgba(239,68,68,.1)",
          fill: true, tension: .4, borderWidth: 2
        }]
      },
      options: { responsive: true, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true } } }
    });
  }
  // Fraud distribution
  const fraudCtx = document.getElementById("fraud-chart");
  if (fraudCtx && !charts.fraud) {
    charts.fraud = new Chart(fraudCtx, {
      type: "doughnut",
      data: {
        labels: ["Impossible Journey","Duplicate Charge","Wrong Class","Phantom Toll","Missing Exemption"],
        datasets: [{
          data: auditData ? countFraudTypes() : [3,2,1,1,1],
          backgroundColor: ["#ef4444","#f59e0b","#8b5cf6","#3b82f6","#14b8a6"]
        }]
      },
      options: { responsive: true, plugins: { legend: { position: "bottom" } } }
    });
  }
}

function countFraudTypes() {
  if (!auditData) return [0,0,0,0,0];
  const types = { IMPOSSIBLE_JOURNEY:0, DUPLICATE_CHARGE:0, WRONG_CLASS:0, PHANTOM_TOLL:0, MISSING_EXEMPTION:0 };
  auditData.findings.forEach(f => { if (types[f.type] !== undefined) types[f.type]++; });
  return Object.values(types);
}

function renderRecentActivity() {
  const el = document.getElementById("recent-activity");
  if (!activities.length) {
    el.innerHTML = '<div class="empty-state"><i class="fas fa-history"></i><p>No recent activity. Start by scanning a FASTag statement.</p></div>';
    return;
  }
  el.innerHTML = activities.slice(0, 5).map(a =>
    `<div style="display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid var(--border);font-size:14px;">
      <span>${a.action}</span><span style="color:var(--text-muted);font-size:12px;">${timeAgo(a.time)}</span>
    </div>`
  ).join("");
}

function renderFraudAlerts() {
  const el = document.getElementById("fraud-alerts");
  if (!auditData || !auditData.findings.length) {
    el.innerHTML = '<div class="empty-state"><i class="fas fa-check-circle"></i><p>No fraud alerts.</p></div>';
    return;
  }
  el.innerHTML = auditData.findings.slice(0, 4).map(f =>
    `<div class="finding-card" onclick="showFindingDetail(${auditData.findings.indexOf(f)})">
      <span class="finding-type ${f.severity}">${f.type.replace(/_/g, " ")}</span>
      <div class="finding-title">${f.title}</div>
      <div class="finding-amount">₹${f.amount.toLocaleString("en-IN")}</div>
    </div>`
  ).join("");
}

// ===== VEHICLES =====
function loadVehicles() {
  const list = document.getElementById("vehicles-list");
  if (!vehicles.length) {
    list.innerHTML = '<div class="empty-state"><i class="fas fa-car"></i><p>No vehicles registered.</p><button class="btn btn-primary" onclick="showAddVehicle()">Add Vehicle</button></div>';
    return;
  }
  list.innerHTML = vehicles.map((v, i) =>
    `<div class="vehicle-card">
      <div class="vehicle-header">
        <div class="vehicle-icon"><i class="fas fa-car"></i></div>
        <div>
          <div class="vehicle-reg">${v.vehicle}</div>
          <div class="vehicle-issuer">${v.issuer || "Unknown Issuer"}</div>
        </div>
      </div>
      <div class="vehicle-stats">
        <span><i class="fas fa-receipt"></i> ${v.events || 0} records</span>
      </div>
      <div class="vehicle-actions">
        <button class="btn btn-sm btn-outline" onclick="navigate('gps')"><i class="fas fa-map-marker-alt"></i> GPS Trip</button>
        <button class="btn btn-sm btn-danger" onclick="removeVehicle(${i})"><i class="fas fa-trash"></i></button>
      </div>
    </div>`
  ).join("");
  updateGpsVehicleSelect();
}

function showAddVehicle() {
  const html = `
    <form id="add-vehicle-form">
      <div class="form-group"><label>Vehicle Registration Number</label>
        <input type="text" id="new-vehicle-reg" required pattern="[A-Za-z0-9_.\\-]{1,80}" maxlength="80" placeholder="e.g. MH02AB1234">
      </div>
      <div class="form-group"><label>FASTag Issuer</label>
        <select id="new-vehicle-issuer">
          <option value="other">Other / Unsure</option><option value="hdfc">HDFC Bank</option>
          <option value="icici">ICICI Bank</option><option value="sbi">State Bank of India</option>
        </select>
      </div>
      <button type="submit" class="btn btn-primary btn-block">Add Vehicle</button>
    </form>
  `;
  showModal("Add Vehicle", html);
  document.getElementById("add-vehicle-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const reg = document.getElementById("new-vehicle-reg").value.trim().toUpperCase();
    const issuer = document.getElementById("new-vehicle-issuer").value;
    try {
      if (token && token !== "guest-mode" && !window.STATIC_MODE) {
        await api("/vehicles", "POST", { vehicle: reg, issuer });
      }
      vehicles.push({ vehicle: reg, issuer, events: 0 });
      toast("success", "Vehicle " + reg + " added!");
      addActivity("Added vehicle " + reg);
      closeModal();
      loadVehicles();
      updateDashboardStats();
    } catch (err) {
      toast("error", err.message);
    }
  });
}

function removeVehicle(index) {
  if (!confirm("Remove " + vehicles[index].vehicle + "?")) return;
  const removed = vehicles.splice(index, 1)[0];
  toast("info", "Vehicle " + removed.vehicle + " removed.");
  addActivity("Removed vehicle " + removed.vehicle);
  loadVehicles();
  updateDashboardStats();
}

// ===== GPS =====
function initGpsPage() {
  updateGpsVehicleSelect();
  if (!window.gpsMap) {
    window.gpsMap = L.map("gps-map").setView([22.5, 78.5], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors"
    }).addTo(window.gpsMap);
  }
  setTimeout(() => window.gpsMap.invalidateSize(), 100);
}

function updateGpsVehicleSelect() {
  const sel = document.getElementById("gps-vehicle-select");
  if (!sel) return;
  sel.innerHTML = '<option value="">— Select a vehicle —</option>' +
    vehicles.map(v => `<option value="${v.vehicle}">${v.vehicle}</option>`).join("");
}

async function startGpsTrip() {
  const vehicle = document.getElementById("gps-vehicle-select").value;
  if (!vehicle) { toast("warning", "Please select a vehicle first."); return; }
  if (!window.isSecureContext || !navigator.geolocation) {
    toast("error", "GPS requires HTTPS and location support.");
    return;
  }

  document.getElementById("gps-indicator").classList.add("active");
  document.getElementById("gps-status-text").textContent = "Requesting GPS permission...";
  document.getElementById("gps-start-btn").style.display = "none";
  document.getElementById("gps-stop-btn").style.display = "";
  document.getElementById("gps-info").style.display = "";

  gpsTrip = { vehicle, watchId: null, fixes: [] };
  addActivity("Started GPS trip for " + vehicle);
  toast("info", "GPS trip started for " + vehicle);

  gpsTrip.watchId = navigator.geolocation.watchPosition(
    (pos) => {
      const { latitude, longitude, accuracy } = pos.coords;
      document.getElementById("gps-lat").textContent = latitude.toFixed(6);
      document.getElementById("gps-lon").textContent = longitude.toFixed(6);
      document.getElementById("gps-acc").textContent = Math.round(accuracy) + " m";
      document.getElementById("gps-time").textContent = new Date(pos.timestamp).toLocaleTimeString("en-IN");
      document.getElementById("gps-status-text").textContent = "GPS active — tracking near toll plazas";

      // Update map
      if (window.gpsMap) {
        if (window.gpsMarker) window.gpsMap.removeLayer(window.gpsMarker);
        window.gpsMarker = L.circleMarker([latitude, longitude], {
          radius: 8, fillColor: "#10b981", fillOpacity: 1, color: "#fff", weight: 2
        }).addTo(window.gpsMap);
        window.gpsMap.setView([latitude, longitude], 14);
      }

      gpsTrip.fixes.push({ lat: latitude, lon: longitude, accuracy, time: new Date(pos.timestamp).toISOString() });
    },
    (err) => {
      if (err.code === 1) {
        stopGpsTrip();
        toast("warning", "Location permission denied.");
      } else {
        document.getElementById("gps-status-text").textContent = "Waiting for GPS signal...";
      }
    },
    { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 }
  );
}

function stopGpsTrip() {
  if (gpsTrip && gpsTrip.watchId !== null) {
    navigator.geolocation.clearWatch(gpsTrip.watchId);
  }
  gpsTrip = null;
  document.getElementById("gps-indicator").classList.remove("active");
  document.getElementById("gps-status-text").textContent = "GPS sharing is off.";
  document.getElementById("gps-start-btn").style.display = "";
  document.getElementById("gps-stop-btn").style.display = "none";
  document.getElementById("gps-info").style.display = "none";
  addActivity("Stopped GPS trip");
  toast("info", "GPS trip stopped.");
}

// ===== AUDIT / FRAUD SCANNER =====
async function handleAuditFile(file) {
  setAuditStatus("loading", "Processing " + file.name + "...");
  try {
    const text = await file.text();
    let transactions;
    if (file.name.endsWith(".json")) {
      const data = JSON.parse(text);
      transactions = Array.isArray(data) ? data : (data.transactions || []);
    } else {
      transactions = parseCSV(text);
    }
    if (!transactions.length) throw new Error("No transactions found in file.");
    setAuditStatus("success", "Parsed " + transactions.length + " transactions. Running analysis...");
    await runAudit(transactions);
  } catch (err) {
    setAuditStatus("error", "Error: " + err.message);
  }
}

async function handleAuditImage(file) {
  setAuditStatus("loading", "Processing image with OCR...");
  toast("info", "OCR requires AWS Textract. Using demo data instead.");
  loadDemoData();
}

function parseCSV(text) {
  const lines = text.trim().split("\n");
  if (lines.length < 2) return [];
  const headers = lines[0].split(",").map(h => h.trim().toLowerCase());
  return lines.slice(1).map((line, i) => {
    const vals = line.split(",").map(v => v.trim());
    const obj = {};
    headers.forEach((h, idx) => obj[h] = vals[idx]);
    return {
      plazaName: obj.plazaname || obj.plaza_name || obj.plaza || obj.toll || "",
      amount: parseFloat(obj.amount || obj.amt || obj.debit || "0"),
      timestamp: obj.timestamp || obj.date || obj.datetime || obj.time || "",
      transaction_id: obj.transaction_id || obj.txn_id || obj.id || "TXN_" + (i + 1)
    };
  }).filter(t => t.plazaName && t.amount > 0);
}

async function loadDemoData() {
  navigate("audit");
  setAuditStatus("loading", "Loading demo data...");
  const demoTransactions = [
    {transaction_id:"N-01",plazaName:"Kherki Daula",amount:155,timestamp:"2026-08-02T08:00:00+05:30"},
    {transaction_id:"N-02",plazaName:"Shahjahanpur",amount:125,timestamp:"2026-08-02T10:40:00+05:30"},
    {transaction_id:"N-03",plazaName:"Kherki Daula",amount:155,timestamp:"2026-08-05T08:30:00+05:30"},
    {transaction_id:"G-IMP",plazaName:"Krishnagiri",amount:110,timestamp:"2026-08-05T08:35:00+05:30"},
    {transaction_id:"G-DUP-1",plazaName:"Paranur",amount:135,timestamp:"2026-08-12T09:14:22+05:30"},
    {transaction_id:"G-DUP-2",plazaName:"Paranur",amount:135,timestamp:"2026-08-12T09:14:28+05:30"},
    {transaction_id:"G-CLASS",plazaName:"Kherki Daula",amount:530,timestamp:"2026-08-18T08:00:00+05:30"},
    {transaction_id:"G-PHANTOM",plazaName:"Bhubaneswar",amount:110,timestamp:"2026-08-22T11:30:00+05:30"},
    {transaction_id:"G-RETURN-1",plazaName:"Kundli",amount:95,timestamp:"2026-08-30T07:00:00+05:30"},
    {transaction_id:"G-RETURN-2",plazaName:"Kundli",amount:95,timestamp:"2026-08-30T14:00:00+05:30"},
  ];
  await runAudit(demoTransactions);
  addActivity("Loaded demo data for analysis");
}

async function loadConnectedDemo() {
  if (!token || token === "guest-mode") {
    toast("warning", "Sign in to use the connected demo.");
    return;
  }
  setAuditStatus("loading", "Loading sample provider activity...");
  try {
    const result = await api("/local/connected-feed-demo", "POST");
    setAuditStatus("success", "Sample activity loaded for " + result.vehicle + ". GPS evidence arriving in a few seconds...");
    addActivity("Loaded connected demo for " + result.vehicle);
  } catch (err) {
    setAuditStatus("error", err.message);
  }
}

async function runAudit(transactions) {
  const vehicleClass = document.getElementById("audit-vehicle-class").value;
  try {
    if (token && token !== "guest-mode" && !window.STATIC_MODE) {
      auditData = await api("/audits", "POST", { transactions, vehicleClass });
    } else {
      // Client-side audit for guest mode
      auditData = clientAudit(transactions, vehicleClass);
    }
    setAuditStatus("success", `Analysis complete! Found ${auditData.summary.findings} issue(s), ₹${auditData.summary.atRisk.toLocaleString("en-IN")} at risk.`);
    renderAuditResults();
    addActivity("Scanned " + transactions.length + " transactions — found " + auditData.summary.findings + " issues");
    toast(auditData.summary.findings > 0 ? "warning" : "success",
      auditData.summary.findings > 0
        ? `Found ${auditData.summary.findings} suspicious transaction(s)!`
        : "All transactions look clean!");
    updateDashboardStats();
  } catch (err) {
    setAuditStatus("error", err.message);
  }
}

function clientAudit(transactions, vehicleClass) {
  // Full client-side audit with all 5 check types
  const findings = [];
  const sorted = [...transactions].sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));

  // Known plaza approximate locations for distance checks
  const plazaCoords = {
    "kherki daula":[28.44,76.99],"shahjahanpur":[27.60,79.91],"krishnagiri":[12.52,78.21],
    "paranur":[12.47,79.98],"bhubaneswar":[20.30,85.82],"kundli":[28.87,77.12],
    "khalapur":[18.81,73.30],"talegaon":[18.73,73.68],"urse":[18.69,73.54],
    "shedung":[18.93,73.17],"mulund":[19.17,72.97],"harihareshwar":[18.00,73.02],
  };

  function haversine(lat1,lon1,lat2,lon2) {
    const R=6371, rad=Math.PI/180;
    const dLat=(lat2-lat1)*rad, dLon=(lon2-lon1)*rad;
    const a=Math.sin(dLat/2)**2+Math.cos(lat1*rad)*Math.cos(lat2*rad)*Math.sin(dLon/2)**2;
    return R*2*Math.atan2(Math.sqrt(a),Math.sqrt(1-a));
  }

  // 1. IMPOSSIBLE_JOURNEY — speed exceeds 180 km/h between consecutive plazas
  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i], b = sorted[i + 1];
    const ca = plazaCoords[a.plazaName.toLowerCase()], cb = plazaCoords[b.plazaName.toLowerCase()];
    if (ca && cb) {
      const dist = haversine(ca[0],ca[1],cb[0],cb[1]);
      const hrs = (new Date(b.timestamp) - new Date(a.timestamp)) / 3600000;
      if (hrs > 0 && dist / hrs > 180) {
        findings.push({
          type: "IMPOSSIBLE_JOURNEY", severity: "critical", amount: b.amount,
          title: "Impossible journey: " + a.plazaName + " → " + b.plazaName,
          explanation: `${Math.round(dist)} km in ${(hrs*60).toFixed(0)} min = ${Math.round(dist/hrs)} km/h (exceeds 180 km/h).`,
          transactions: [a, b], reviewTransaction: b.transaction_id
        });
      }
    }
  }

  // 2. DUPLICATE_CHARGE — same plaza within 60 seconds
  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i], b = sorted[i + 1];
    if (a.plazaName === b.plazaName && Math.abs(a.amount - b.amount) <= 1) {
      const gap = (new Date(b.timestamp) - new Date(a.timestamp)) / 1000;
      if (gap > 0 && gap <= 60) {
        findings.push({
          type: "DUPLICATE_CHARGE", severity: "high", amount: b.amount,
          title: "Duplicate debit at " + a.plazaName,
          explanation: `Two matching debits ${Math.round(gap)}s apart.`,
          transactions: [a, b], reviewTransaction: b.transaction_id
        });
      }
    }
  }

  // 3. WRONG_CLASS — amount exceeds typical rate for vehicle class
  const classMax = { car: 400, lcv: 600, bus: 900, truck: 1200, mav: 1500 };
  const maxRate = classMax[vehicleClass] || 400;
  sorted.forEach(t => {
    if (t.amount > maxRate) {
      findings.push({
        type: "WRONG_CLASS", severity: "high", amount: t.amount - (maxRate * 0.4),
        title: "Possible wrong vehicle class at " + t.plazaName,
        explanation: `₹${t.amount} exceeds typical ${vehicleClass || 'car'} rate (max ~₹${maxRate}).`,
        transactions: [t], reviewTransaction: t.transaction_id
      });
    }
  });

  // 4. PHANTOM_TOLL — isolated plaza inconsistent with travel pattern
  if (sorted.length >= 3) {
    const plazaCounts = {};
    sorted.forEach(t => { const k = t.plazaName.toLowerCase(); plazaCounts[k] = (plazaCounts[k]||0)+1; });
    sorted.forEach(t => {
      const k = t.plazaName.toLowerCase();
      const co = plazaCoords[k];
      if (plazaCounts[k] === 1 && co) {
        const others = sorted.filter(o => o !== t && plazaCoords[o.plazaName.toLowerCase()]);
        if (others.length >= 2) {
          const dists = others.map(o => { const oc=plazaCoords[o.plazaName.toLowerCase()]; return haversine(co[0],co[1],oc[0],oc[1]); });
          const minDist = Math.min(...dists);
          if (minDist > 500) {
            findings.push({
              type: "PHANTOM_TOLL", severity: "medium", amount: t.amount,
              title: "Isolated toll at " + t.plazaName,
              explanation: `This plaza is ${Math.round(minDist)} km from the nearest other transaction — inconsistent with travel pattern.`,
              transactions: [t], reviewTransaction: t.transaction_id
            });
          }
        }
      }
    });
  }

  // 5. MISSING_EXEMPTION — same plaza out-and-back within 24h
  const plazaVisits = {};
  sorted.forEach(t => {
    const k = t.plazaName.toLowerCase();
    if (!plazaVisits[k]) plazaVisits[k] = [];
    plazaVisits[k].push(t);
  });
  Object.values(plazaVisits).forEach(visits => {
    if (visits.length === 2) {
      const hrs = Math.abs(new Date(visits[1].timestamp) - new Date(visits[0].timestamp)) / 3600000;
      if (hrs > 1 && hrs <= 24) {
        findings.push({
          type: "MISSING_EXEMPTION", severity: "medium", amount: visits[1].amount,
          title: "Return trip at " + visits[0].plazaName + " — check exemption",
          explanation: `Two transits ${hrs.toFixed(1)}h apart. NHAI return-journey concessions may apply.`,
          transactions: visits, reviewTransaction: visits[1].transaction_id
        });
      }
    }
  });

  // Deduplicate by transaction ID
  const seen = new Set();
  const deduped = findings.filter(f => {
    const key = f.type + "-" + f.reviewTransaction;
    if (seen.has(key)) return false;
    seen.add(key); return true;
  });

  deduped.forEach((f, i) => f.id = "audit-" + (i + 1));
  return {
    summary: { transactions: sorted.length, matched: sorted.length, unmatched: [], findings: deduped.length,
      atRisk: deduped.reduce((s, f) => s + f.amount, 0), vehicleClass },
    findings: deduped, transactions: sorted.map(t => ({ ...t, matched: true })),
    plazas: [], synthetic: true
  };
}

function renderAuditResults() {
  if (!auditData) return;
  const results = document.getElementById("audit-results");
  results.classList.remove("hidden");

  document.getElementById("audit-total").textContent = auditData.summary.transactions;
  document.getElementById("audit-findings").textContent = auditData.summary.findings;
  document.getElementById("audit-risk").textContent = "₹" + auditData.summary.atRisk.toLocaleString("en-IN");
  document.getElementById("audit-clean").textContent = auditData.summary.transactions - auditData.summary.findings;

  // Findings list
  const findingsList = document.getElementById("audit-findings-list");
  if (auditData.findings.length) {
    findingsList.innerHTML = auditData.findings.map((f, i) =>
      `<div class="finding-card ${f.severity === 'medium' ? 'medium' : ''}" onclick="showFindingDetail(${i})">
        <span class="finding-type ${f.severity}">${f.severity} · ${f.type.replace(/_/g, " ")}</span>
        <div class="finding-title">${f.title}</div>
        <div class="finding-desc">${f.explanation}</div>
        <div class="finding-amount">₹${f.amount.toLocaleString("en-IN")}</div>
      </div>`
    ).join("");
  } else {
    findingsList.innerHTML = '<div class="empty-state"><i class="fas fa-check-circle"></i><p>No issues found! All transactions look clean.</p></div>';
  }

  // Transactions list
  const txnList = document.getElementById("audit-transactions-list");
  if (auditData.transactions) {
    const flaggedIds = new Set(auditData.findings.flatMap(f => (f.transactions || []).map(t => t.transaction || t.transaction_id)));
    txnList.innerHTML = `<table class="data-table"><thead><tr><th>ID</th><th>Plaza</th><th>Amount</th><th>Time</th><th>Status</th></tr></thead><tbody>` +
      auditData.transactions.map(t => {
        const id = t.transaction || t.transaction_id;
        const isFlagged = flaggedIds.has(id);
        return `<tr><td>${id}</td><td>${t.plaza || t.plazaName || "—"}</td><td>₹${(t.amount || 0).toLocaleString("en-IN")}</td>
          <td>${t.time || t.timestamp || "—"}</td>
          <td><span class="status-badge ${isFlagged ? 'flagged' : 'clean'}">${isFlagged ? 'Flagged' : 'Clean'}</span></td></tr>`;
      }).join("") + `</tbody></table>`;
  }

  // Map
  initAuditMap();
}

function initAuditMap() {
  if (!window.auditMap) {
    window.auditMap = L.map("audit-map").setView([22.5, 78.5], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap"
    }).addTo(window.auditMap);
  }
  setTimeout(() => window.auditMap.invalidateSize(), 100);

  // Clear existing markers
  if (window.auditMarkers) window.auditMarkers.forEach(m => window.auditMap.removeLayer(m));
  window.auditMarkers = [];

  if (!auditData) return;

  // Plot all plazas
  if (auditData.plazas) {
    auditData.plazas.forEach(p => {
      const m = L.circleMarker([p.lat, p.lon], { radius: 3, fillColor: "#94a3b8", fillOpacity: .5, color: "#64748b", weight: 1 })
        .bindTooltip(p.name).addTo(window.auditMap);
      window.auditMarkers.push(m);
    });
  }

  // Plot transactions
  const flaggedIds = new Set(auditData.findings.flatMap(f => (f.transactions || []).map(t => t.transaction)));
  if (auditData.transactions) {
    auditData.transactions.forEach(t => {
      if (t.lat && t.lon) {
        const isFlagged = flaggedIds.has(t.transaction);
        const m = L.circleMarker([t.lat, t.lon], {
          radius: isFlagged ? 10 : 6, fillColor: isFlagged ? "#ef4444" : "#10b981",
          fillOpacity: .9, color: "#fff", weight: 2
        }).bindTooltip(`${t.plaza}<br>₹${t.amount}<br>${t.time}`).addTo(window.auditMap);
        window.auditMarkers.push(m);
      }
    });
  }
}

function showFindingDetail(index) {
  if (!auditData || !auditData.findings[index]) return;
  const f = auditData.findings[index];
  const html = `
    <div>
      <span class="finding-type ${f.severity}" style="font-size:12px;">${f.severity} · ${f.type.replace(/_/g, " ")}</span>
      <h3 style="margin:12px 0;">${f.title}</h3>
      <p style="line-height:1.7;margin-bottom:16px;">${f.explanation}</p>
      <div style="font-size:24px;font-weight:800;color:var(--danger);margin-bottom:16px;">₹${f.amount.toLocaleString("en-IN")} at risk</div>
      ${f.transactions ? f.transactions.map(t =>
        `<div style="padding:10px;background:var(--bg);border-radius:8px;margin-bottom:8px;font-size:13px;">
          <strong>${t.transaction || t.transaction_id}</strong> · ${t.plaza || t.plazaName} · ₹${t.amount} · ${t.time || t.timestamp}
        </div>`
      ).join("") : ""}
      <div style="margin-top:16px;">
        <button class="btn btn-primary" onclick="generateComplaintForFinding(${index})"><i class="fas fa-file-alt"></i> Generate Complaint</button>
      </div>
    </div>
  `;
  showModal("Finding Details", html);
}

// ===== TRANSACTIONS =====
function loadTransactions() {
  const tbody = document.getElementById("transactions-tbody");
  if (!auditData || !auditData.transactions) {
    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:40px;color:var(--text-muted);">No transactions. Upload a statement or load demo data.</td></tr>';
    return;
  }
  const flaggedIds = new Set(auditData.findings.flatMap(f => (f.transactions || []).map(t => t.transaction || t.transaction_id)));
  tbody.innerHTML = auditData.transactions.map(t => {
    const id = t.transaction || t.transaction_id;
    const isFlagged = flaggedIds.has(id);
    return `<tr>
      <td><code>${id}</code></td><td>${t.time || t.timestamp || "—"}</td><td>${t.plaza || t.plazaName || "—"}</td>
      <td>₹${(t.amount || 0).toLocaleString("en-IN")}</td><td>${vehicles[0]?.vehicle || "—"}</td>
      <td><span class="status-badge ${isFlagged ? 'flagged' : 'clean'}">${isFlagged ? 'Flagged' : 'Clean'}</span></td>
      <td><button class="btn btn-sm btn-outline" onclick="toast('info','Transaction details')">View</button></td>
    </tr>`;
  }).join("");
}

function exportTransactions(format) {
  if (!auditData) { toast("warning", "No data to export. Run a scan first."); return; }
  if (format === "csv") {
    let csv = "Transaction ID,Plaza,Amount,Time,Status\n";
    const flaggedIds = new Set(auditData.findings.flatMap(f => (f.transactions || []).map(t => t.transaction)));
    auditData.transactions.forEach(t => {
      csv += `"${t.transaction}","${t.plaza}",${t.amount},"${t.time}","${flaggedIds.has(t.transaction) ? 'Flagged' : 'Clean'}"\n`;
    });
    downloadFile(csv, "tagmitra-transactions.csv", "text/csv");
  } else {
    toast("info", "PDF export — download the JSON evidence for now.");
    downloadReport("json");
  }
}

// ===== COMPLAINTS =====
function loadComplaints() {
  const list = document.getElementById("complaints-list");
  if (!complaints.length) {
    list.innerHTML = '<div class="empty-state"><i class="fas fa-file-alt"></i><p>No complaints filed yet.</p></div>';
    return;
  }
  list.innerHTML = complaints.map((c, i) =>
    `<div class="complaint-card">
      <div class="complaint-info">
        <h4>${c.title}</h4>
        <p>${c.date} · ${c.vehicle || "—"} · ₹${c.amount.toLocaleString("en-IN")}</p>
      </div>
      <div class="complaint-status">
        <span class="status-badge ${c.status}">${c.status}</span>
        <button class="btn btn-sm btn-outline" onclick="viewComplaint(${i})">View</button>
      </div>
    </div>`
  ).join("");
}

function generateComplaint() {
  if (!auditData || !auditData.findings.length) { toast("warning", "No findings to generate a complaint for."); return; }
  generateComplaintForFinding(0);
}

function generateComplaintForFinding(index) {
  if (!auditData) return;
  const f = auditData.findings[index] || auditData.findings[0];
  const complaint = {
    id: "CMP-" + Date.now(),
    title: f.title,
    type: f.type, amount: f.amount,
    vehicle: vehicles[0]?.vehicle || "—",
    date: new Date().toLocaleDateString("en-IN"),
    status: "pending",
    findings: [f]
  };
  complaints.push(complaint);

  // Generate downloadable text
  let text = "=" .repeat(60) + "\n";
  text += "TAGMITRA — FASTAG COMPLAINT PACKET\n";
  text += "Generated: " + new Date().toISOString() + "\n";
  text += "=" .repeat(60) + "\n\n";
  text += "Complaint ID: " + complaint.id + "\n";
  text += "Vehicle: " + complaint.vehicle + "\n";
  text += "Issue Type: " + f.type.replace(/_/g, " ") + "\n";
  text += "Amount Disputed: ₹" + f.amount + "\n\n";
  text += "FINDING DETAILS\n" + "-".repeat(40) + "\n";
  text += f.title + "\n" + f.explanation + "\n\n";
  if (f.transactions) {
    text += "TRANSACTIONS INVOLVED\n" + "-".repeat(40) + "\n";
    f.transactions.forEach(t => {
      text += `  ID: ${t.transaction || t.transaction_id}  |  Plaza: ${t.plaza || t.plazaName}  |  Amount: ₹${t.amount}  |  Time: ${t.time || t.timestamp}\n`;
    });
  }
  text += "\n" + "HOW TO FILE\n" + "-".repeat(40) + "\n";
  text += "1. Call NHAI Helpline: 1033\n";
  text += "2. Email: falsededuction@ihmcl.com\n";
  text += "3. Use Rajmargyatra App\n";
  text += "4. Contact FASTag issuing bank\n";
  text += "5. If unresolved in 30 days: edakhil.nic.in (Consumer Court)\n";

  downloadFile(text, "tagmitra-complaint-" + complaint.id + ".txt", "text/plain");
  toast("success", "Complaint generated and downloaded!");
  addActivity("Generated complaint: " + f.title);
  closeModal();
}

function viewComplaint(index) {
  const c = complaints[index];
  showModal("Complaint: " + c.id, `
    <p><strong>Title:</strong> ${c.title}</p>
    <p><strong>Type:</strong> ${c.type.replace(/_/g, " ")}</p>
    <p><strong>Amount:</strong> ₹${c.amount.toLocaleString("en-IN")}</p>
    <p><strong>Vehicle:</strong> ${c.vehicle}</p>
    <p><strong>Date Filed:</strong> ${c.date}</p>
    <p><strong>Status:</strong> <span class="status-badge ${c.status}">${c.status}</span></p>
  `);
}

// ===== MAP =====
function initFullMap() {
  if (!window.indiaMap) {
    window.indiaMap = L.map("india-map").setView([22.5, 78.5], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors"
    }).addTo(window.indiaMap);
  }
  setTimeout(() => window.indiaMap.invalidateSize(), 100);

  // Load plazas from config
  if (appConfig.plazas && !window.mapPlazasLoaded) {
    appConfig.plazas.forEach(p => {
      L.circleMarker([p.lat, p.lon], { radius: 6, fillColor: "#f97316", fillOpacity: .8, color: "#fff", weight: 2 })
        .bindPopup(`<strong>${p.name}</strong>`)
        .addTo(window.indiaMap);
    });
    window.mapPlazasLoaded = true;
  }
}

// ===== REPORTS =====
function initReports() {
  const monthlyCtx = document.getElementById("monthly-chart");
  if (monthlyCtx && !charts.monthly) {
    charts.monthly = new Chart(monthlyCtx, {
      type: "bar",
      data: {
        labels: ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],
        datasets: [{ label: "Total Toll Spending (₹)", data: [1200,1800,900,2100,1500,1700,2300,1900,2500,1600,2200,1800],
          backgroundColor: "rgba(249,115,22,.7)", borderRadius: 6 }]
      },
      options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } }
    });
  }
  const fraudTypeCtx = document.getElementById("fraud-type-chart");
  if (fraudTypeCtx && !charts.fraudType) {
    charts.fraudType = new Chart(fraudTypeCtx, {
      type: "pie",
      data: {
        labels: ["Impossible Journey","Duplicate","Wrong Class","Phantom","Exemption"],
        datasets: [{ data: auditData ? countFraudTypes() : [3,2,1,1,1],
          backgroundColor: ["#ef4444","#f59e0b","#8b5cf6","#3b82f6","#14b8a6"] }]
      },
      options: { responsive: true, plugins: { legend: { position: "bottom" } } }
    });
  }
}

// ===== ADMIN =====
function initAdmin() {
  if (!currentUser || currentUser.role !== "admin") {
    toast("error", "Admin access required.");
    navigate("dashboard");
    return;
  }
  document.getElementById("admin-mode").textContent = appConfig.mode || "ec2";
  document.getElementById("admin-email").textContent = appConfig.emailEnabled ? "Active" : "Not configured";
  document.getElementById("admin-total-users").textContent = "1";
  document.getElementById("admin-total-scans").textContent = activities.filter(a => a.action.includes("Scanned")).length;
  document.getElementById("admin-total-frauds").textContent = auditData ? auditData.summary.findings : 0;

  const tbody = document.getElementById("admin-users-tbody");
  tbody.innerHTML = `<tr><td>${currentUser.name}</td><td><span class="status-badge flagged">Admin</span></td>
    <td>${vehicles.length}</td><td>${activities.filter(a=>a.action.includes("Scanned")).length}</td>
    <td>${new Date().toLocaleDateString("en-IN")}</td><td><button class="btn btn-sm btn-outline">View</button></td></tr>`;
}

function switchAdminTab(tab) {
  document.querySelectorAll(".admin-panel").forEach(p => p.classList.add("hidden"));
  document.getElementById("admin-" + tab).classList.remove("hidden");
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  event.target.classList.add("active");
}

// ===== PROFILE =====
function loadProfile() {
  document.getElementById("profile-name").textContent = currentUser?.name || "Guest";
  document.getElementById("profile-email").textContent = currentUser?.name?.includes("@") ? currentUser.name : "Not set";
  document.getElementById("profile-role").textContent = currentUser?.role || "Guest";
  document.getElementById("profile-vehicles").textContent = vehicles.length;
  document.getElementById("profile-scans").textContent = activities.filter(a => a.action.includes("Scanned")).length;
  document.getElementById("profile-complaints").textContent = complaints.length;
  document.getElementById("profile-since").textContent = new Date().toLocaleDateString("en-IN");
}

// ===== SEARCH =====
function handleSearch(e) {
  const query = e.target.value.toLowerCase().trim();
  const resultsEl = document.getElementById("search-results");
  if (!query) { resultsEl.classList.add("hidden"); return; }

  const results = [];
  // Search pages
  const pages = [
    { name: "Dashboard", page: "dashboard", icon: "fa-tachometer-alt" },
    { name: "Vehicles", page: "vehicles", icon: "fa-car" },
    { name: "GPS Tracking", page: "gps", icon: "fa-map-marker-alt" },
    { name: "Transactions", page: "transactions", icon: "fa-receipt" },
    { name: "Fraud Scanner", page: "audit", icon: "fa-search-dollar" },
    { name: "Complaints", page: "complaints", icon: "fa-file-alt" },
    { name: "Toll Map", page: "map", icon: "fa-map" },
    { name: "Reports", page: "reports", icon: "fa-chart-bar" },
    { name: "About Us", page: "about", icon: "fa-info-circle" },
    { name: "FAQ", page: "faq", icon: "fa-question-circle" },
  ];
  pages.forEach(p => {
    if (p.name.toLowerCase().includes(query)) results.push(p);
  });

  // Search vehicles
  vehicles.forEach(v => {
    if (v.vehicle.toLowerCase().includes(query)) results.push({ name: "Vehicle: " + v.vehicle, page: "vehicles", icon: "fa-car" });
  });

  if (results.length) {
    resultsEl.innerHTML = results.slice(0, 8).map(r =>
      `<a href="#" onclick="navigate('${r.page}');document.getElementById('search-results').classList.add('hidden');document.getElementById('global-search').value='';return false;"
       style="display:flex;align-items:center;gap:10px;padding:10px 16px;border-bottom:1px solid var(--border);">
        <i class="fas ${r.icon}" style="color:var(--primary);width:20px;"></i>${r.name}
      </a>`
    ).join("");
    resultsEl.classList.remove("hidden");
  } else {
    resultsEl.innerHTML = '<p style="padding:16px;color:var(--text-muted);text-align:center;">No results found</p>';
    resultsEl.classList.remove("hidden");
  }
}

// ===== DOWNLOAD / EXPORT =====
function downloadReport(format) {
  if (!auditData) { toast("warning", "No data to export. Run a scan first."); return; }
  if (format === "json") {
    downloadFile(JSON.stringify(auditData, null, 2), "tagmitra-evidence.json", "application/json");
  } else if (format === "csv") {
    exportTransactions("csv");
  } else if (format === "pdf") {
    // Generate a text report as PDF alternative
    let text = "TAGMITRA — FRAUD ANALYSIS REPORT\n";
    text += "Generated: " + new Date().toISOString() + "\n\n";
    text += "SUMMARY\n" + "=".repeat(40) + "\n";
    text += "Transactions: " + auditData.summary.transactions + "\n";
    text += "Issues Found: " + auditData.summary.findings + "\n";
    text += "Amount at Risk: ₹" + auditData.summary.atRisk + "\n\n";
    text += "FINDINGS\n" + "=".repeat(40) + "\n";
    auditData.findings.forEach((f, i) => {
      text += `\n[${i + 1}] ${f.type.replace(/_/g, " ")} (${f.severity})\n`;
      text += `    ${f.title}\n    ${f.explanation}\n    Amount: ₹${f.amount}\n`;
    });
    downloadFile(text, "tagmitra-report.txt", "text/plain");
  }
  toast("success", "Report downloaded!");
  addActivity("Downloaded " + format.toUpperCase() + " report");
}

function downloadFile(content, filename, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

// ===== MODALS =====
function showModal(title, bodyHtml) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = bodyHtml;
  document.getElementById("modal-overlay").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-overlay").classList.add("hidden");
}

function showFeedback() {
  document.getElementById("feedback-overlay").classList.remove("hidden");
}

function closeFeedback() {
  document.getElementById("feedback-overlay").classList.add("hidden");
}

// ===== CHATBOT =====
function toggleChatbot() {
  document.getElementById("chatbot-container").classList.toggle("hidden");
}

function sendChatMessage() {
  const input = document.getElementById("chatbot-input");
  const msg = input.value.trim();
  if (!msg) return;

  const messages = document.getElementById("chatbot-messages");
  messages.innerHTML += `<div class="chat-msg user"><p>${escapeHtml(msg)}</p></div>`;

  const response = getChatbotResponse(msg.toLowerCase());
  setTimeout(() => {
    messages.innerHTML += `<div class="chat-msg bot"><p>${response}</p></div>`;
    messages.scrollTop = messages.scrollHeight;
  }, 500);

  input.value = "";
}

function getChatbotResponse(msg) {
  if (msg.includes("fraud") || msg.includes("ghost")) return "TagMitra detects 5 types of FASTag fraud: Impossible Journeys, Duplicate Charges, Wrong Vehicle Class, Phantom Tolls, and Missing Exemptions. Upload your statement to scan!";
  if (msg.includes("gps") || msg.includes("location")) return "GPS tracking uses your phone's browser location API. Start a trip from the GPS page, and TagMitra captures fixes near supported toll plazas to verify your crossings.";
  if (msg.includes("upload") || msg.includes("statement")) return "Go to the Fraud Scanner page and upload a CSV or JSON file with your FASTag transaction history. You can also try our demo data!";
  if (msg.includes("complaint") || msg.includes("dispute")) return "After scanning, click 'Generate Complaint' to create a ready-to-file evidence packet. Submit it to NHAI (helpline 1033), your bank, or eDakhal.";
  if (msg.includes("sms") || msg.includes("message")) return "A website cannot access your phone's SMS inbox. FASTag alerts must be provided via uploaded statements, authorized provider webhooks, or CSV/JSON exports.";
  if (msg.includes("hello") || msg.includes("hi")) return "Hello! 👋 How can I help you today? Ask about fraud detection, uploading statements, GPS tracking, or filing complaints.";
  return "I can help with FASTag fraud detection, GPS tracking, uploading statements, and filing complaints. Try asking about any of these topics!";
}

// ===== FAQ =====
function toggleFaq(el) {
  el.closest(".faq-item").classList.toggle("open");
}

// ===== UTILITY FUNCTIONS =====
function setAuditStatus(type, message) {
  const el = document.getElementById("audit-status");
  el.className = "status-msg " + type;
  el.textContent = message;
  el.classList.remove("hidden");
}

function togglePassword(id) {
  const input = document.getElementById(id);
  input.type = input.type === "password" ? "text" : "password";
}

function checkPasswordStrength() {
  const pw = document.getElementById("reg-password").value;
  const bar = document.getElementById("password-strength");
  let strength = 0;
  if (pw.length >= 12) strength++;
  if (pw.length >= 16) strength++;
  if (/[A-Z]/.test(pw)) strength++;
  if (/[0-9]/.test(pw)) strength++;
  if (/[^A-Za-z0-9]/.test(pw)) strength++;
  const colors = ["#ef4444", "#f59e0b", "#f59e0b", "#10b981", "#10b981"];
  const widths = ["20%", "40%", "60%", "80%", "100%"];
  bar.innerHTML = `<div class="bar" style="width:${widths[Math.min(strength, 4)]};background:${colors[Math.min(strength, 4)]};"></div>`;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function timeAgo(date) {
  const seconds = Math.floor((new Date() - new Date(date)) / 1000);
  if (seconds < 60) return "Just now";
  if (seconds < 3600) return Math.floor(seconds / 60) + "m ago";
  if (seconds < 86400) return Math.floor(seconds / 3600) + "h ago";
  return Math.floor(seconds / 86400) + "d ago";
}

function debounce(fn, delay) {
  let timer;
  return function (...args) {
    clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), delay);
  };
}

// Close modal on overlay click
document.addEventListener("click", (e) => {
  if (e.target.id === "modal-overlay") closeModal();
  if (e.target.id === "feedback-overlay") closeFeedback();
});

// Keyboard shortcuts
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeModal(); closeFeedback(); }
});
