// GHOST VECTOR recovery terminal & Mission Control client script.
"use strict";

function csrfToken() {
  return (document.body && document.body.dataset && document.body.dataset.csrf) || "";
}

async function post(url, body) {
  try {
    const headers = { "Content-Type": "application/json" };
    const tok = csrfToken();
    if (tok) headers["X-CSRF-Token"] = tok;
    const r = await fetch(url, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      credentials: "same-origin",
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, message: data.message || "ACCESS DENIED (" + r.status + ")" };
    return data;
  } catch (e) {
    return { ok: false, message: "LINK DOWN. Check your connection." };
  }
}

function show(el, res) {
  el.className = "msg " + (res.ok ? "ok" : "bad");
  el.textContent = "> " + res.message;
}

function busy(el, text) {
  el.className = "msg warn";
  el.textContent = "> " + text;
}

function on(id, fn) {
  const el = document.getElementById(id);
  if (el) el.addEventListener("click", fn);
}

function onEnter(id, fn) {
  const el = document.getElementById(id);
  if (el) el.addEventListener("keydown", (e) => { if (e.key === "Enter") fn(); });
}

async function uplink() {
  const m = document.getElementById("m");
  busy(m, "transmitting...");
  const res = await post("/api/uplink", { flag: document.getElementById("flag").value });
  show(m, res);
  if (res.ok && res.next) setTimeout(() => { window.location.href = res.next; }, 1500);
}

async function lockMarkers() {
  const codes = [0, 1, 2, 3].map((i) => document.getElementById("c" + i).value);
  const m = document.getElementById("m1");
  busy(m, "aligning...");
  const res = await post("/api/handshake", { codes });
  let s = res.message;
  if (res.results) s += "  [" + res.results.map((r, i) => "V" + (i + 1) + (r ? ":OK" : ":X")).join(" ") + "]";
  show(m, { ok: res.ok, message: s });
}

async function transmit() {
  const m = document.getElementById("m2");
  busy(m, "transmitting...");
  const res = await post("/api/transmit", { coordinate: document.getElementById("coord").value });
  show(m, res);
  const box = document.getElementById("flagbox");
  if (res.ok && res.flag && box) {
    box.hidden = false;
    document.getElementById("finalflag").textContent = res.flag;
  }
}

async function submitChallengeFlag(btn) {
  const cid = parseInt(btn.dataset.chalId, 10);
  const input = document.getElementById("flag-input-" + cid);
  const msg = document.getElementById("chal-msg-" + cid);
  if (!input || !msg) return;
  busy(msg, "verifying signature...");
  const res = await post("/api/board/submit", { challenge_id: cid, flag: input.value });
  show(msg, res);
  if (res.ok) setTimeout(() => { window.location.reload(); }, 900);
}

async function unlockHint(btn) {
  const hid = parseInt(btn.dataset.hintId, 10);
  const cost = parseInt(btn.dataset.cost || "0", 10);
  if (cost > 0 && !window.confirm("Unlock this hint for " + cost + " points?")) return;
  const res = await post("/api/board/hint", { hint_id: hid });
  if (res.ok) {
    const box = document.getElementById("hint-text-" + hid);
    if (box) {
      box.textContent = res.content;
      btn.remove();
    }
    const sc = document.getElementById("player-score");
    if (sc && typeof res.score === "number") sc.textContent = String(res.score);
  }
}

function updateCountdown() {
  const el = document.getElementById("comp-timer");
  if (!el || !el.dataset.end) return;
  const target = Date.parse(el.dataset.end);
  if (Number.isNaN(target)) return;
  const diff = Math.max(0, Math.floor((target - Date.now()) / 1000));
  const h = String(Math.floor(diff / 3600)).padStart(2, "0");
  const m = String(Math.floor((diff % 3600) / 60)).padStart(2, "0");
  const s = String(diff % 60).padStart(2, "0");
  el.textContent = diff > 0 ? (h + ":" + m + ":" + s) : "00:00:00 (ENDED)";
}

document.addEventListener("DOMContentLoaded", () => {
  on("send-uplink", uplink);
  onEnter("flag", uplink);
  on("lock", lockMarkers);
  on("tx", transmit);
  onEnter("coord", transmit);

  document.querySelectorAll(".js-submit-flag").forEach((btn) => {
    btn.addEventListener("click", () => submitChallengeFlag(btn));
  });
  document.querySelectorAll(".js-flag-input").forEach((inp) => {
    inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const cid = inp.dataset.chalId;
        const btn = document.querySelector('.js-submit-flag[data-chal-id="' + cid + '"]');
        if (btn) submitChallengeFlag(btn);
      }
    });
  });
  document.querySelectorAll(".js-unlock-hint").forEach((btn) => {
    btn.addEventListener("click", () => unlockHint(btn));
  });

  updateCountdown();
  if (document.getElementById("comp-timer")) {
    setInterval(updateCountdown, 1000);
  }
  initBootSequence();
});

function initBootSequence() {
  const overlay = document.getElementById("boot-overlay");
  const logEl = document.getElementById("boot-log");
  const skipBtn = document.getElementById("boot-skip");
  if (!overlay || !logEl) return;

  const params = new URLSearchParams(window.location.search);
  const forceBoot = params.get("boot") === "1";
  const path = window.location.pathname;
  const isEntryPage = path === "/" || path === "/board" || path === "/login" || path === "/register";
  const alreadySeen = window.sessionStorage && window.sessionStorage.getItem("gv_boot_seen") === "1";

  if (!forceBoot && (!isEntryPage || alreadySeen)) return;

  const lines = [
    "[00.00] ASTROSEC BIOS v4.11 // INITIALIZING TERMINAL 7...",
    "[00.38] TELEMETRY INTERFACE .............. ONLINE",
    "[00.78] HYDROGEN LINE RX (1420.400 MHz) ... LOCKED",
    "[01.18] ALERT: ANOMALOUS CARRIER ON DEAD DOWNLINK",
    "[01.58] CALLSIGN: GHOST-01 (DECLARED LOST 11 YRS AGO)",
    "[01.98] DECRYPTING STREAM [##########] 100% // READY",
  ];

  let closed = false;
  let timerIds = [];

  function closeBoot() {
    if (closed) return;
    closed = true;
    timerIds.forEach((id) => clearTimeout(id));
    if (window.sessionStorage) window.sessionStorage.setItem("gv_boot_seen", "1");
    overlay.classList.add("boot-fade");
    setTimeout(() => { overlay.hidden = true; }, 460);
    if (forceBoot && window.history && window.history.replaceState) {
      window.history.replaceState({}, "", path);
    }
  }

  overlay.hidden = false;
  logEl.textContent = "";

  lines.forEach((line, idx) => {
    const id = setTimeout(() => {
      if (closed) return;
      logEl.textContent += (idx > 0 ? "\n" : "") + line;
    }, idx * 650);
    timerIds.push(id);
  });

  timerIds.push(setTimeout(closeBoot, lines.length * 650 + 4500));

  if (skipBtn) skipBtn.addEventListener("click", closeBoot);
  document.addEventListener("keydown", (e) => {
    if (!closed && (e.key === "Escape" || e.key === "Enter" || e.key === " ")) {
      closeBoot();
    }
  });
}
