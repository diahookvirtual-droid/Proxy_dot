import { api } from "./api.js";
import { guardRunner, getRunner, runnerToken, clearAuth } from "./auth.js";
import { startTracking, stopTracking } from "./gps.js";
import { STATUSES } from "./config.js";
import { kpi, spy, esc, $, money, when, badge, label, empty, spinner, toast, mediaHtml, taskDetails } from "./ui.js";
if (!guardRunner()) throw new Error("redirecting");
const me = getRunner().runner || {};
$("#who").innerHTML = `${esc(me.runner_name)} · ${esc(me.runner_id)} ${badge(me.account_status || "ACTIVE")}`;
$("#fs").innerHTML = `<option value="">All statuses</option>` + STATUSES.map((s) => `<option value="${s}">${esc(label(s))}</option>`).join("");
const logout = () => {
  stopTracking(); clearAuth("runner");
  document.querySelector("main").innerHTML = ""; // wipe task data from the DOM
  location.replace("index.html"); // replace, so Back doesn't return to the dashboard
};
$("#out").onclick = logout;
// If the page is restored from the back/forward cache or another tab logs out, re-check credentials.
const recheck = () => { if (!runnerToken()) { stopTracking(); document.querySelector("main").innerHTML = ""; location.replace("index.html"); } };
window.addEventListener("pageshow", (e) => { if (e.persisted) recheck(); });
window.addEventListener("storage", (e) => { if (e.key === "pd_runner") recheck(); });
const LIVE = ["ACCEPTED", "IN_PROGRESS"], pay = (b) => b.quote?.runner_payout ?? 0;
let tasks = [], availCount = 0, openRef = null;
const gps = (state, msg) => { const el = $("#gps"); if (el) el.innerHTML = `<span class="${{ live: "text-emerald-700", error: "text-rose-700" }[state] || "text-slate-500"}"><i class="dot ${state === "live" ? "pulse" : ""}"></i>${esc(label(state))}: ${esc(msg)}</span>`; };
async function loadMedia(ref, el) { try { el.innerHTML = mediaHtml((await api.media(ref)).media); } catch (e) { el.innerHTML = empty(e.message); } }
function renderKpis() {
  const done = tasks.filter((t) => t.status === "COMPLETED");
  $("#kpis").innerHTML = [["Available", availCount, "📋"], ["Completed", done.length, "✅"], ["Earned", money(done.reduce((a, t) => a + pay(t), 0)), "💰"]].map(([k, v, i]) => kpi(k, v, i)).join("");
}
function renderActive() {
  const t = tasks.find((x) => LIVE.includes(x.status)), box = $("#active");
  if (!t) { stopTracking(); openRef = null; box.innerHTML = empty("No active task. Accept one below."); return; }
  if (openRef === t.ref) { return; }
  openRef = t.ref;
  box.innerHTML = `<div class="flex items-center justify-between gap-2"><h3 class="font-bold">${esc(t.ref)}</h3>${badge(t.status)}</div><div class="mt-3">${taskDetails(t)}</div><p class="mt-3 text-sm"><b>Your payout:</b> ${money(pay(t))}</p>
  <p id="gps" class="mt-3 text-sm"></p><p class="text-xs text-slate-500">Location sharing works only while this page is open and the screen is on. It stops when you complete the task, or if it's cancelled.</p>
  <div class="mt-4 grid gap-2 sm:grid-cols-[1fr_1fr]"><label class="lbl">Photo or video<input id="file" type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime" class="inp mt-1"></label><label class="lbl">Description (optional)<input id="desc" class="inp mt-1" maxlength="200"></label></div>
  <div class="mt-3 flex flex-wrap gap-2"><button id="up" class="btn btn-o">Upload proof</button><button id="done" class="btn btn-p">Complete task</button></div><div id="am" class="mt-4"></div>`;
  startTracking(t.ref, gps); loadMedia(t.ref, $("#am"));
  $("#up").onclick = async (ev) => { const f = $("#file").files[0]; if (!f) return toast("Choose a photo or video first.", "err"); ev.target.disabled = true; try { await api.upload(t.ref, f, $("#desc").value.trim()); toast("Proof uploaded."); $("#file").value = ""; $("#desc").value = ""; loadMedia(t.ref, $("#am")); } catch (e) { toast(e.message, "err"); } ev.target.disabled = false; };
  $("#done").onclick = async (ev) => { if (!confirm("Mark this task complete? The customer will be notified.")) return; ev.target.disabled = true; try { stopTracking(); await api.complete(t.ref); toast("Task completed. Customer notified on WhatsApp."); openRef = null; load(); } catch (e) { toast(e.message, "err"); ev.target.disabled = false; startTracking(t.ref, gps); } };
}
function renderHist() {
  const s = $("#fs").value, q = $("#fq").value.toLowerCase();
  const list = tasks.filter((t) => (!s || t.status === s) && (!q || `${t.ref} ${t.parsed_request?.category} ${t.parsed_request?.summary}`.toLowerCase().includes(q)));
  $("#hist").innerHTML = list.length ? list.map((t) => `<details data-ref="${esc(t.ref)}" class="card p-4"><summary class="flex min-h-[44px] cursor-pointer flex-wrap items-center justify-between gap-2"><span><b>${esc(t.ref)}</b> · ${esc(label(t.parsed_request?.category))}</span>${badge(t.status)}</summary><p class="mt-1 text-sm text-slate-500">${esc(when(t.created_at))} · payout ${money(pay(t))}</p><div class="body mt-3"></div></details>`).join("") : empty("No tasks match.");
}
$("#hist").addEventListener("toggle", async (e) => {
  const d = e.target; if (!d.open || d.dataset.loaded) return; d.dataset.loaded = 1; const body = $(".body", d), t = tasks.find((x) => x.ref === d.dataset.ref); body.innerHTML = spinner();
  const [h, m] = await Promise.allSettled([api.history(t.ref), api.media(t.ref)]), pts = h.value?.history || [];
  body.innerHTML = `${taskDetails(t)}<details class="mt-3"><summary class="cursor-pointer text-sm font-semibold">parsed_request (raw)</summary><pre class="mt-2 overflow-x-auto rounded-lg bg-slate-50 p-3 text-xs">${esc(JSON.stringify(t.parsed_request, null, 2))}</pre></details>
  <p class="mt-3 text-sm"><b>GPS history:</b> ${pts.length} points${pts.length ? ` · ${esc(when(pts[0].timestamp))} to ${esc(when(pts[pts.length - 1].timestamp))}` : ""}</p>
  <div class="mt-3">${m.status === "fulfilled" ? mediaHtml(m.value.media) : empty(m.reason.message)}</div>`;
}, true);
async function loadAvail() {
  try { const { bookings } = await api.available(); availCount = bookings.length; renderKpis();
    $("#avail").innerHTML = bookings.length ? bookings.map((b) => `<div class="card card-hover p-4"><div class="flex justify-between gap-2"><b>${esc(label(b.parsed_request?.category))}</b><span class="font-semibold text-emerald-700">${money(pay(b))}</span></div><p class="text-xs text-slate-500">${esc(b.ref)} · ${esc(when(b.created_at))}</p><p class="mt-2 text-sm">${esc(b.parsed_request?.summary)}</p><p class="text-xs text-slate-500">${esc(b.parsed_request?.locality)}</p><button data-acc="${esc(b.ref)}" class="btn btn-p mt-3 w-full">Accept task</button></div>`).join("") : empty("No open tasks right now. This list refreshes every 20 seconds.");
  } catch (e) { $("#avail").innerHTML = empty(e.message); }
}
async function load() {
  try { tasks = (await api.myTasks()).bookings || []; } catch (e) { toast(e.message, "err"); }
  renderKpis(); renderActive(); renderHist(); loadAvail();
}
$("#avail").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-acc]"); if (!b) return; b.disabled = true;
  try { await api.accept(b.dataset.acc); toast("Task accepted. The customer was notified on WhatsApp."); load(); }
  catch (err) { toast(err.status === 409 ? "Another runner accepted this task first." : err.message, "err"); loadAvail(); }
});
$("#refresh").onclick = load; $("#fs").onchange = renderHist; $("#fq").oninput = renderHist;
setInterval(() => { if (document.visibilityState === "visible") { openRef ? api.myTasks().then((r) => { const was = tasks.find((x) => x.ref === openRef); tasks = r.bookings; if (was && !LIVE.includes(tasks.find((x) => x.ref === was.ref)?.status)) { toast(`${was.ref} is no longer active. Tracking stopped.`, "err"); stopTracking(); openRef = null; renderActive(); renderHist(); renderKpis(); } }).catch(() => {}) : null; loadAvail(); } }, 20000);
window.addEventListener("pagehide", stopTracking);
load();

spy([...document.querySelectorAll(".bnav a")], ["sec-active", "sec-avail", "sec-hist"].map((i) => document.getElementById(i)));