const SESSION_KEY = "atlas_web_session_id";

function getSessionId() {
  let id = localStorage.getItem(SESSION_KEY);
  if (!id) {
    id = "web-" + crypto.randomUUID();
    localStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

let userId = getSessionId();
document.getElementById("sessionLabel").textContent = "session — " + userId.slice(0, 14) + "…";

const messagesEl = document.getElementById("messages");
const form = document.getElementById("composer");
const input = document.getElementById("input");
const sendBtn = document.getElementById("sendBtn");
const resetBtn = document.getElementById("resetBtn");

function addBubble(role, text) {
  const wrap = document.createElement("div");
  wrap.className = "msg " + role;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrap.appendChild(bubble);
  messagesEl.appendChild(wrap);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return wrap;
}

function addTyping() {
  const wrap = document.createElement("div");
  wrap.className = "msg assistant";
  wrap.id = "typingIndicator";
  wrap.innerHTML = `<div class="bubble typing"><span></span><span></span><span></span></div>`;
  messagesEl.appendChild(wrap);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function removeTyping() {
  const el = document.getElementById("typingIndicator");
  if (el) el.remove();
}

async function sendMessage(text) {
  addBubble("user", text);
  input.value = "";
  sendBtn.disabled = true;
  addTyping();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, message: text }),
    });
    const data = await res.json();
    removeTyping();
    if (data.error) {
      addBubble("system", "Error: " + data.error);
    } else {
      addBubble("assistant", data.reply);
    }
  } catch (err) {
    removeTyping();
    addBubble("system", "Couldn't reach the assistant — is the server running?");
  } finally {
    sendBtn.disabled = false;
    input.focus();
    refreshState();
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  sendMessage(text);
});

resetBtn.addEventListener("click", () => {
  if (!confirm("Start a brand new session? This creates a fresh, unpersonalized user for testing.")) return;
  localStorage.removeItem(SESSION_KEY);
  location.reload();
});

// ---------- Sidebar state (profile / watchlist / alerts / integrations) ----------
async function refreshState() {
  try {
    const res = await fetch(`/api/state?user_id=${encodeURIComponent(userId)}`);
    const s = await res.json();

    const profileEl = document.getElementById("profileBody");
    if (s.role || (s.sectors_followed && s.sectors_followed.length) || s.briefing_time) {
      profileEl.classList.remove("muted");
      profileEl.innerHTML = [
        s.role ? `<div class="row"><span class="name">Role</span><span class="val">${escapeHtml(s.role)}</span></div>` : "",
        s.sectors_followed && s.sectors_followed.length ? `<div class="row"><span class="name">Follows</span><span class="val">${escapeHtml(s.sectors_followed.join(", "))}</span></div>` : "",
        s.briefing_time ? `<div class="row"><span class="name">Briefing</span><span class="val">${escapeHtml(s.briefing_time)}</span></div>` : "",
      ].join("");
    } else {
      profileEl.classList.add("muted");
      profileEl.textContent = "Not set up yet — just start chatting.";
    }

    const wlEl = document.getElementById("watchlistBody");
    if (s.watchlist && s.watchlist.length) {
      wlEl.classList.remove("muted");
      wlEl.innerHTML = s.watchlist.map(w => {
        const dotClass = w.change_pct == null ? "neutral" : (w.change_pct >= 0 ? "up" : "down");
        const valClass = w.change_pct == null ? "" : (w.change_pct >= 0 ? "up" : "down");
        const val = w.change_pct == null ? w.kind : `${w.change_pct >= 0 ? "+" : ""}${w.change_pct}%`;
        return `<div class="row"><span class="name"><span class="dot ${dotClass}"></span>${escapeHtml(w.symbol_or_topic)}</span><span class="val ${valClass}">${escapeHtml(String(val))}</span></div>`;
      }).join("");
    } else {
      wlEl.classList.add("muted");
      wlEl.textContent = "Nothing tracked yet.";
    }

    const alertsEl = document.getElementById("alertsBody");
    const items = [
      ...(s.alerts || []).map(a => `<div class="row"><span class="name">🚨 ${escapeHtml(a.description)}</span></div>`),
      ...(s.reminders || []).map(r => `<div class="row"><span class="name">⏰ ${escapeHtml(r.description)}</span></div>`),
    ];
    if (items.length) {
      alertsEl.classList.remove("muted");
      alertsEl.innerHTML = items.join("");
    } else {
      alertsEl.classList.add("muted");
      alertsEl.textContent = "None set.";
    }

    const integEl = document.getElementById("integrationsBody");
    if (s.integrations && s.integrations.length) {
      integEl.classList.remove("muted");
      integEl.innerHTML = s.integrations.map(i =>
        `<div class="row"><span class="name"><span class="dot ${i.status === "connected" ? "up" : "neutral"}"></span>${escapeHtml(i.provider.replace("_", " "))}</span><span class="val">${escapeHtml(i.status)}</span></div>`
      ).join("");
    } else {
      integEl.classList.add("muted");
      integEl.textContent = "Gmail · Calendar · Drive · Sheets — none connected yet.";
    }
  } catch (err) {
    // sidebar refresh failing shouldn't break chat
    console.warn("state refresh failed", err);
  }
}

// ---------- Ticker tape ----------
async function refreshTicker() {
  try {
    const res = await fetch("/api/market");
    const data = await res.json();
    const track = document.getElementById("tickerTrack");
    const parts = (data.indices || []).map(i => {
      const cls = i.change_pct == null ? "" : (i.change_pct >= 0 ? "up" : "down");
      const chg = i.change_pct == null ? "—" : `${i.change_pct >= 0 ? "+" : ""}${i.change_pct}%`;
      return `<span><span class="sym">${escapeHtml(i.name)}</span><span class="${cls}">${i.price != null ? i.price.toFixed(2) : "—"} (${chg})</span></span>`;
    });
    track.innerHTML = parts.concat(parts).join(""); // duplicate for seamless loop
  } catch (err) {
    console.warn("ticker refresh failed", err);
  }
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

// ---------- Load history on first paint ----------
async function loadHistory() {
  try {
    const res = await fetch(`/api/history?user_id=${encodeURIComponent(userId)}`);
    const data = await res.json();
    if (data.messages && data.messages.length) {
      messagesEl.innerHTML = "";
      data.messages.forEach(m => addBubble(m.role === "user" ? "user" : "assistant", m.content));
    }
  } catch (err) {
    console.warn("history load failed", err);
  }
}

loadHistory();
refreshState();
refreshTicker();
setInterval(refreshTicker, 60000);
input.focus();
