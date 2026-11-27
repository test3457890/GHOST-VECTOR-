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

const gvAudio = (() => {
  let ctx = null;
  let muted = false;
  try {
    muted = window.localStorage && window.localStorage.getItem("gv_muted") === "1";
  } catch (_e) {}

  function ensureCtx() {
    if (muted) return null;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!ctx) ctx = new AC();
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  }

  function tone(freq, dur, type = "square", vol = 0.03, delay = 0) {
    const c = ensureCtx();
    if (!c) return;
    const t = c.currentTime + delay;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    gain.gain.setValueAtTime(vol, t);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(gain);
    gain.connect(c.destination);
    osc.start(t);
    osc.stop(t + dur);
  }

  function noise(dur, vol = 0.02, delay = 0) {
    const c = ensureCtx();
    if (!c) return;
    const len = Math.max(1, Math.floor(c.sampleRate * dur));
    const buf = c.createBuffer(1, len, c.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
    const src = c.createBufferSource();
    src.buffer = buf;
    const gain = c.createGain();
    const t = c.currentTime + delay;
    gain.gain.setValueAtTime(vol, t);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    src.connect(gain);
    gain.connect(c.destination);
    src.start(t);
  }

  function dialupBurst() {
    // Retro modem / telemetry carrier chirps + static burst
    const freqs = [1200, 2400, 1650, 2100, 1200, 2400, 980, 1850];
    freqs.forEach((f, i) => tone(f, 0.055, "sawtooth", 0.022, i * 0.055));
    noise(0.32, 0.018, 0.12);
  }

  function powerOn() {
    tone(140, 0.18, "sawtooth", 0.025, 0);
    tone(880, 0.08, "square", 0.025, 0.16);
  }

  function lineBeep(idx) {
    if (idx === 3 || idx === 5) {
      dialupBurst();
    } else {
      tone(660 + idx * 90, 0.045, "square", 0.02, 0);
    }
  }

  function toggleMute() {
    muted = !muted;
    try {
      if (window.localStorage) window.localStorage.setItem("gv_muted", muted ? "1" : "0");
    } catch (_e) {}
    if (!muted) tone(880, 0.06, "square", 0.025, 0);
    return muted;
  }

  function isMuted() {
    return muted;
  }

  return { ensureCtx, powerOn, lineBeep, dialupBurst, toggleMute, isMuted };
})();

function initBootSequence() {
  const overlay = document.getElementById("boot-overlay");
  const logEl = document.getElementById("boot-log");
  const skipBtn = document.getElementById("boot-skip");
  const soundBtn = document.getElementById("boot-sound");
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

  if (soundBtn) {
    soundBtn.textContent = gvAudio.isMuted() ? "AUDIO: OFF" : "AUDIO: ON";
    soundBtn.addEventListener("click", () => {
      const m = gvAudio.toggleMute();
      soundBtn.textContent = m ? "AUDIO: OFF" : "AUDIO: ON";
    });
  }

  function unlockAudio() {
    gvAudio.ensureCtx();
  }
  overlay.addEventListener("pointerdown", unlockAudio, { once: true });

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
  gvAudio.powerOn();

  lines.forEach((line, idx) => {
    const id = setTimeout(() => {
      if (closed) return;
      logEl.textContent += (idx > 0 ? "\n" : "") + line;
      gvAudio.lineBeep(idx);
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
