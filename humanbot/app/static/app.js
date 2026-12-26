const api = async (p, o = {}) => {
  const r = await fetch(p, { headers: { "Content-Type": "application/json" }, ...o });
  if (r.status === 401) { location.href = "/login"; throw new Error("401"); }
  return r.json();
};
const v = id => document.getElementById(id).value.trim();
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function login() {
  const r = await fetch("/api/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: document.getElementById("pw").value }),
  });
  if (r.ok) location.href = "/"; else alert("كلمة المرور خاطئة");
}
const logout = () => api("/api/logout", { method: "POST" }).then(() => location.href = "/login");

async function addAccount() {
  const b = { label: v("a-label"), token: v("a-token"), daily_budget: +v("a-budget") || 400, name: v("a-name"), style: v("a-style") };
  if (!b.label || !b.token) return alert("الاسم والتوكن مطلوبان");
  await api("/api/accounts", { method: "POST", body: JSON.stringify(b) });
  render();
}

const setBudget = async (id, val) => { await api(`/api/accounts/${id}`, { method: "PATCH", body: JSON.stringify({ daily_budget: +val }) }); render(); };
const setTarget = async (tid, val) => { await api(`/api/tasks/${tid}`, { method: "PATCH", body: JSON.stringify({ daily_target: +val }) }); render(); };
const toggle = async (id, on) => { await api(`/api/accounts/${id}/${on ? "start" : "stop"}`, { method: "POST" }); setTimeout(render, 1200); };
const resetToday = async id => { await api(`/api/accounts/${id}/reset`, { method: "POST" }); render(); };
const forget = async id => { if (confirm("محو كل ما تعلّمه هذا الحساب؟")) { await api(`/api/accounts/${id}/forget`, { method: "POST" }); render(); } };
const delAccount = async id => { if (confirm("حذف الحساب؟")) { await api(`/api/accounts/${id}`, { method: "DELETE" }); render(); } };
const setLearn = async (id, on) => { await api(`/api/accounts/${id}`, { method: "PATCH", body: JSON.stringify({ learning: on ? 1 : 0 }) }); render(); };

async function toggleLearnBox(id, gid, el) {
  const d = await api(`/api/learn/${id}/${gid}`);
  const box = el.nextElementSibling;
  box.classList.toggle("hidden");
  box.innerHTML = `<b>نسخة ${d.count} — إيقاع: ${d.vibe.avg_len} حرف / إيموجي ${d.vibe.emoji_rate}%</b>
    <div class="learnbox">${esc(d.note || "لم يتعلّم بعد — يحتاج محادثات أكثر")}</div>
    <div class="tags">${d.vocab.map(t => `<span class="tag">${esc(t)}</span>`).join("")}</div>`;
}

async function addTask(id) {
  const guild = prompt("آي دي السيرفر"); if (!guild) return;
  const target = +(prompt("هدف الرسائل", "100") || 100);
  const chans = (prompt("آي دي القنوات (فارغ = الكل)", "") || "").split(",").map(s => s.trim()).filter(Boolean).map(Number);
  const mode = (prompt("reactive أو proactive", "reactive") || "reactive").trim();
  await api("/api/tasks", { method: "POST", body: JSON.stringify({ account_id: id, guild_id: +guild, daily_target: target, channels: chans, mode }) });
  render();
}

async function savePersona(id) {
  const g = k => document.querySelector(`[data-p="${id}-${k}"]`).value;
  await api(`/api/personas/${id}`, {
    method: "PATCH",
    body: JSON.stringify({
      style: g("style"), bio: g("bio"), temperature: +g("temperature"), max_chars: +g("max_chars"),
      skip_rate: +g("skip_rate"), active_from: +g("active_from"), active_to: +g("active_to"),
    }),
  });
  alert("تم الحفظ");
}

async function render() {
  const s = await api("/api/state");
  const f = await api("/api/logs?limit=60");
  document.getElementById("feed").innerHTML = f.logs
    .map(l => `<div class="${l.direction}">${l.direction === "in" ? "←" : "→"} ${esc(l.content)}</div>`).join("");

  document.getElementById("accounts").innerHTML = s.accounts.map(a => {
    const p = s.personas[a.id] || {};
    const sent = s.stats[a.id] || 0;
    const pct = Math.min(100, Math.round(sent / Math.max(a.daily_budget, 1) * 100));
    const st = s.status[a.id] || "offline";
    const tasks = s.tasks.filter(t => t.account_id === a.id);
    return `<div class="card">
      <div class="row">
        <div><strong>${esc(a.label)}</strong>
          <span class="pill ${st === "online" ? "on" : ""}">${st}</span>
          ${a.learning ? '<span class="pill learn">تعلّم مفعّل</span>' : '<span class="pill">بلا تعلّم</span>'}
        </div>
        <div>
          <button class="sm" onclick="toggle(${a.id},${st === "offline"})">${st === "offline" ? "تشغيل" : "إيقاف"}</button>
          <button class="sm ghost" onclick="setLearn(${a.id},${a.learning ? 0 : 1})">${a.learning ? "إيقاف التعلّم" : "تشغيل التعلّم"}</button>
          <button class="sm ghost" onclick="resetToday(${a.id})">تصفير اليوم</button>
          <button class="sm ghost" onclick="forget(${a.id})">محو التعلّم</button>
          <button class="sm bad" onclick="delAccount(${a.id})">حذف</button>
        </div>
      </div>
      <div class="row">
        <div class="muted">${sent} مرسلة اليوم — الحصة <b>${a.daily_budget}</b></div>
        <input class="num" type="number" min="0" value="${a.daily_budget}" onchange="setBudget(${a.id}, this.value)">
      </div>
      <div class="bar"><i style="width:${pct}%"></i></div>

      <h2>البذرة</h2>
      <div class="grid">
        <input data-p="${a.id}-style" value="${esc(p.style || "")}" placeholder="الأسلوب">
        <input data-p="${a.id}-bio" value="${esc(p.bio || "")}" placeholder="نبذة">
        <input data-p="${a.id}-temperature" type="number" step="0.05" value="${p.temperature ?? 0.95}">
        <input data-p="${a.id}-max_chars" type="number" value="${p.max_chars ?? 220}">
        <input data-p="${a.id}-skip_rate" type="number" step="0.05" value="${p.skip_rate ?? 0.2}">
        <input data-p="${a.id}-active_from" type="number" value="${p.active_from ?? 10}">
        <input data-p="${a.id}-active_to" type="number" value="${p.active_to ?? 24}">
        <button onclick="savePersona(${a.id})">حفظ</button>
      </div>

      <h2>ما تعلّمه</h2>
      <table>${tasks.map(t => `<tr>
        <td>${t.guild_id}</td>
        <td><input class="num" type="number" min="0" value="${t.daily_target}" onchange="setTarget(${t.id}, this.value)"></td>
        <td>${t.mode}</td>
        <td class="muted">${t.channels.length ? t.channels.join(", ") : "كل القنوات"}</td>
        <td><button class="sm ghost" onclick="toggleLearnBox(${a.id},${t.guild_id},this)">عرض</button></td>
        <td><button class="sm ghost" onclick="api('/api/tasks/${t.id}',{method:'DELETE'}).then(render)">حذف</button></td>
      </tr><tr><td colspan="6"><div class="hidden"></div></td></tr>`).join("")}</table>
      <button class="sm ghost" style="margin-top:8px" onclick="addTask(${a.id})">إضافة مهمة</button>
    </div>`;
  }).join("");
}

(async () => {
  if (location.pathname === "/login") { document.getElementById("login").classList.remove("hidden"); return; }
  document.getElementById("app").classList.remove("hidden");
  await render();
  setInterval(render, 6000);
})();
