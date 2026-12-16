// Shared helpers for all three dashboard views. No build step, no framework —
// this is a static site that reads the committed JSON state directly.

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

// News/filing URLs come from external sources; only ever link http(s) URLs,
// and always escape + set rel="noopener noreferrer" so a malicious feed can't
// inject script or a javascript: URL into the dashboard.
function safeLink(url, label) {
  const text = esc(label);
  if (typeof url === "string" && /^https?:\/\//i.test(url)) {
    return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${text}</a>`;
  }
  return text;
}

async function loadJSON(name) {
  const base = window.ANCHORLINE_DATA_BASE || "../data/";
  try {
    const resp = await fetch(`${base}${name}.json`, { cache: "no-store" });
    if (!resp.ok) return name === "rules" ? {} : [];
    return await resp.json();
  } catch (err) {
    console.warn(`could not load ${name}.json`, err);
    return name === "rules" ? {} : [];
  }
}

async function loadAll() {
  const [trades, equity, sources, decisions, rules, ruleChanges, emails, families, runs, costs] =
    await Promise.all([
      "trades", "equity", "sources", "decisions", "rules", "rule_changes",
      "emails", "families", "runs", "costs",
    ].map(loadJSON));
  return { trades, equity, sources, decisions, rules, ruleChanges, emails, families, runs, costs };
}

function fmtUSD(n, opts = {}) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD",
    maximumFractionDigits: opts.cents ? 2 : 0,
  }).format(n);
}

// For returns and P&L, where the sign is meaningful.
function fmtPct(n, digits = 2) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${(n * 100).toFixed(digits)}%`;
}

// For plain shares/weights (cash %, exposure %, position size) — never signed, never colored.
function fmtShare(n, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${(n * 100).toFixed(digits)}%`;
}

function pnlClass(n) {
  if (n === null || n === undefined) return "muted";
  return n > 0 ? "up" : n < 0 ? "down" : "muted";
}

function fmtDate(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata", day: "2-digit", month: "short",
      hour: "2-digit", minute: "2-digit",
    }) + " IST";
  } catch {
    return iso;
  }
}

function latestEquity(equity) {
  if (!equity.length) return null;
  return equity[equity.length - 1];
}

function openPositions(trades) {
  return trades.filter((t) => t.status === "open");
}

function closedTrades(trades) {
  return trades.filter((t) => t.status !== "open");
}

function totalPnl(trades) {
  return closedTrades(trades).reduce((sum, t) => sum + (t.pnl || 0), 0);
}

function pillForAction(action) {
  const cls = action === "buy" ? "buy" : action === "skip" ? "skip" : "neutral";
  return `<span class="pill ${cls}">${esc(action)}</span>`;
}

function pillForStatus(status) {
  const cls = status === "open" ? "open" : "closed";
  return `<span class="pill ${cls}">${esc(status)}</span>`;
}

function setActiveNav() {
  const page = location.pathname.split("/").pop() || "index.html";
  document.querySelectorAll(".nav a").forEach((a) => {
    if (a.getAttribute("href") === page) a.classList.add("active");
  });
}

// Theme: two choices, white background or black background. The choice is
// applied as early as possible (see the inline snippet in each page's <head>)
// to avoid a flash of the wrong theme; this just wires up the toggle buttons
// and keeps them in sync with whatever is currently applied.
const THEME_KEY = "anchorline-theme";

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  try { localStorage.setItem(THEME_KEY, theme); } catch (err) { /* private browsing, etc. */ }
  document.querySelectorAll(".theme-toggle button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.theme === theme);
  });
}

function initThemeToggle() {
  let saved = "light";
  try { saved = localStorage.getItem(THEME_KEY) || "light"; } catch (err) { /* ignore */ }
  document.querySelectorAll(".theme-toggle button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.theme === saved);
    btn.addEventListener("click", () => applyTheme(btn.dataset.theme));
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setActiveNav();
  initThemeToggle();
});
