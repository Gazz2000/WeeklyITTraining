// Naylor bot front end: renders state, streams chat over SSE, shows markdown + mermaid.
const $ = (s) => document.querySelector(s);
const chat = $("#chat");
let busy = false;

mermaid.initialize({ startOnLoad: false, theme: "neutral", securityLevel: "strict" });

function render(el, md) {
  el.innerHTML = DOMPurify.sanitize(marked.parse(md));
  el.querySelectorAll("pre code.language-mermaid").forEach((code) => {
    const div = document.createElement("div");
    div.className = "mermaid";
    div.textContent = code.textContent;
    code.parentElement.replaceWith(div);
  });
}

async function drawDiagrams(el) {
  const nodes = el.querySelectorAll(".mermaid:not([data-processed])");
  if (nodes.length) { try { await mermaid.run({ nodes }); } catch (e) { console.warn(e); } }
}

function addMsg(role, text) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "user") div.textContent = text; else render(div, text);
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

function esc(t) {
  return String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function toast(text) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = text;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 6000);
}

async function loadState() {
  const r = await fetch("/api/state");
  if (!r.ok) { chat.innerHTML = `<div class="empty">${(await r.json()).detail}</div>`; return null; }
  const s = await r.json();
  $("#week").textContent = `Week ${s.week}`;
  $("#pack-title").textContent = s.title;
  $("#streak").textContent = s.progress.streak;
  $("#minutes").textContent = s.progress.minutes_this_week;
  $("#modules").innerHTML = s.modules.map((m) =>
    `<li class="${m.status}">${m.title}<small>${m.track} · ${m.kind} · ${m.minutes} min · ${m.status}</small></li>`).join("");
  const brief = s.in_brief || [];
  $("#brief-section").hidden = !brief.length;
  $("#brief").innerHTML = brief.map((b) =>
    `<li><a href="${encodeURI(b.url)}" target="_blank" rel="noopener">${esc(b.headline)}</a><span class="muted">${esc(b.takeaway)}</span></li>`).join("");
  const mastery = Object.entries(s.progress.mastery);
  $("#mastery").innerHTML = mastery.length ? mastery.map(([id, v]) =>
    `<li>${s.track_names[id] || id} <span class="muted">${v}</span><div class="bar"><i class="${v < 60 ? "weak" : ""}" style="width:${v}%"></i></div></li>`).join("")
    : `<li class="muted">Builds up as you answer checks.</li>`;
  $("#achievements").innerHTML = s.progress.achievements.length ? s.progress.achievements.map((a) =>
    `<li>🏅<b>${a.name}</b><span class="muted">${a.desc}</span></li>`).join("")
    : `<li class="muted">None yet. Your first lecture earns one.</li>`;
  return s;
}

async function send(text) {
  if (busy || !text.trim()) return;
  busy = true; $("#send").disabled = true;
  chat.querySelector(".empty")?.remove();
  addMsg("user", text);
  const out = addMsg("assistant", "…");
  let acc = "";
  try {
    const r = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop();
      for (const p of parts) {
        if (!p.startsWith("data: ")) continue;
        const ev = JSON.parse(p.slice(6));
        if (ev.type === "text") { acc += ev.text; render(out, acc); chat.scrollTop = chat.scrollHeight; }
        else if (ev.type === "achievement") toast(`🏅 Achievement unlocked: ${ev.name} (${ev.desc})`);
        else if (ev.type === "error") addMsg("error", ev.text);
      }
    }
  } catch (e) {
    addMsg("error", `Connection problem: ${e}`);
  }
  if (!acc) out.remove(); else await drawDiagrams(out);
  busy = false; $("#send").disabled = false;
  loadState();
}

$("#composer").addEventListener("submit", (e) => { e.preventDefault(); const t = $("#input").value; $("#input").value = ""; send(t); });
$("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#composer").requestSubmit(); } });
document.querySelectorAll("[data-say]").forEach((b) => b.addEventListener("click", () => send(b.dataset.say)));

(async () => {
  const s = await loadState();
  if (!s) return;
  if (s.transcript.length) {
    s.transcript.forEach((m) => addMsg(m.role, m.text));
    await drawDiagrams(chat);
  } else {
    chat.innerHTML = `<div class="empty"><h2>${s.title}</h2><p>${s.summary}</p>
      <button id="start">Start this week's lecture</button></div>`;
    $("#start").onclick = () => send("Morning Mr Naylor, I've got a quiet half hour. Let's start this week's lesson.");
  }
})();
