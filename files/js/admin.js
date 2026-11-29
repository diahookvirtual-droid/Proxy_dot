import { api } from "./api.js";
import { adminToken, saveAdmin, clearAuth } from "./auth.js";
import { STATUSES, ACCOUNT_STATUSES, SERVICES } from "./config.js";
import {
  kpi,
  spy,
  esc,
  $,
  money,
  when,
  badge,
  label,
  empty,
  spinner,
  toast,
  mapAt,
  mediaHtml,
  bindForm,
  maskId,
  taskDetails,
} from "./ui.js";

let runners = [],
  bookings = [],
  allBookings = [],
  map,
  layer,
  pollTimer = null;

$("#bs").innerHTML =
  `<option value="">Any status</option>` +
  STATUSES.map((s) => `<option value="${s}">${esc(label(s))}</option>`).join("");

$("#bc").innerHTML =
  `<option value="">Any category</option>` +
  SERVICES.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join(
    ""
  );

const show = (on) => {
  $("#login-view").classList.toggle("hidden", on);
  $("#dash").classList.toggle("hidden", !on);
};

bindForm($("#alogin"), async (f) => {
  const res = await api.adminLogin({
    username: f.get("username"),
    password: f.get("password"),
  });
  saveAdmin(res);
  if (!adminToken()) {
    throw new Error("Login succeeded, but server returned no admin token.");
  }
  init();
});

$("#aout").onclick = () => {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  clearAuth("admin");
  $("#dash").innerHTML = "";
  location.replace("index.html");
};

const recheck = () => {
  if (!adminToken()) location.replace("index.html");
};
window.addEventListener("pageshow", (e) => {
  if (e.persisted) recheck();
});
window.addEventListener("storage", (e) => {
  if (e.key === "pd_admin") recheck();
});

const cat = (b) => b.parsed_request?.category,
  lastLoc = (r) => r.latest_location;

function kpis() {
  const done = allBookings.filter((b) => b.status === "COMPLETED"),
    sum = (k) => done.reduce((a, b) => a + (b.quote?.[k] || 0), 0);
  $("#akpi").innerHTML = [
    [
      "Runners (active / total)",
      `${runners.filter((r) => r.account_status === "ACTIVE").length} / ${runners.length}`,
      "🏃",
    ],
    ["Total bookings", allBookings.length, "📦"],
    ["Completed", done.length, "✅"],
    ["Gross revenue", money(sum("total")), "💳"],
    ["Runner payouts", money(sum("runner_payout")), "🤝"],
    ["Platform margin", money(sum("platform_margin")), "📈"],
  ]
    .map(([k, v, i]) => kpi(k, v, i))
    .join("");
}

function fleet() {
  map ??= mapAt($("#fmap"));
  layer?.remove();
  layer = L.layerGroup().addTo(map);
  const pts = [];
  for (const r of runners) {
    const l = lastLoc(r);
    if (!l) continue;
    const p = [l.latitude, l.longitude];
    pts.push(p);
    L.marker(p)
      .addTo(layer)
      .bindPopup(
        `<b>${esc(r.runner_name)}</b><br>${esc(r.runner_phone)}<br>${esc(
          label(r.account_status)
        )}<br>Booking: ${esc(
          r.active_booking_ref || "none"
        )}<br>±${Math.round(l.accuracy || 0)} m<br>Seen ${esc(
          when(l.timestamp)
        )}`
      );
  }
  if (pts.length) map.fitBounds(pts, { padding: [30, 30], maxZoom: 15 });
}

function runnerRows() {
  $("#rt").innerHTML =
    runners
      .map(
        (r) =>
          `<tr class="border-t"><td><b>${esc(
            r.runner_name
          )}</b><br><span class="text-xs text-slate-500">${esc(
            r.runner_id
          )} · ${esc(
            r.runner_phone
          )}</span></td><td class="font-mono text-xs text-slate-600">${esc(
            maskId(r.aadhaar_number ?? r.aadhaar_masked)
          )}</td><td>${badge(r.account_status)}</td><td>${esc(
            r.completed_tasks ?? r.completed_count ?? 0
          )}</td><td>${
            lastLoc(r) ? esc(when(lastLoc(r).timestamp)) : "—"
          }</td><td><select data-rid="${esc(
            r.runner_id
          )}" class="inp w-auto" aria-label="Status for ${esc(
            r.runner_name
          )}">${ACCOUNT_STATUSES.map(
            (s) =>
              `<option ${
                s === r.account_status ? "selected" : ""
              }>${s}</option>`
          ).join("")}</select></td></tr>`
      )
      .join("") ||
    `<tr><td colspan="6">${empty("No runners yet.")}</td></tr>`;
}

$("#rt").addEventListener("change", async (e) => {
  const s = e.target.closest("[data-rid]");
  if (!s) return;
  try {
    await api.setRunnerStatus(s.dataset.rid, s.value);
    toast("Runner status updated.");
    loadAll();
  } catch (err) {
    toast(err.message, "err");
    loadAll();
  }
});

function bookingRows() {
  $("#bt").innerHTML =
    bookings
      .map(
        (b) =>
          `<tr tabindex="0" role="button" data-ref="${esc(
            b.ref
          )}" class="cursor-pointer border-t hover:bg-slate-50"><td class="font-semibold">${esc(
            b.ref
          )}</td><td>${esc(label(cat(b)))}</td><td>${badge(
            b.status
          )}</td><td>${esc(b.runner_name || "—")}</td><td>${money(
            b.quote?.total
          )}</td><td>${esc(when(b.created_at))}</td></tr>`
      )
      .join("") ||
    `<tr><td colspan="6">${empty("No bookings match these filters.")}</td></tr>`;
}

const closeDrawer = () => {
  $("#drawer").classList.add("hidden");
  $("#backdrop").classList.add("hidden");
};
$("#backdrop").onclick = closeDrawer;
document.addEventListener("keydown", (e) => e.key === "Escape" && closeDrawer());

async function drawer(ref) {
  const d = $("#drawer"),
    b = bookings.find((x) => x.ref === ref);
  d.classList.remove("hidden");
  $("#backdrop").classList.remove("hidden");
  d.innerHTML = spinner();
  const [h, m] = await Promise.allSettled([
      api.history(ref, 200),
      api.media(ref),
    ]),
    pts = h.value?.history || [],
    q = b.quote || {};
  d.innerHTML = `<div class="flex items-center justify-between"><h3 class="text-lg font-bold">${esc(
    b.ref
  )}</h3><button id="close" class="btn btn-o">Close</button></div><p class="mt-1">${badge(
    b.status
  )}</p>
  <dl class="mt-3 grid gap-1 text-sm"><div><b>Customer:</b> ${esc(
    b.customer_whatsapp
  )}</div><div><b>Runner:</b> ${esc(b.runner_name || "—")} ${esc(
    b.runner_id || ""
  )} ${esc(b.runner_contact || "")}</div><div><b>Created:</b> ${esc(
    when(b.created_at)
  )}</div><div><b>Accepted:</b> ${esc(
    when(b.accepted_at)
  )}</div><div><b>Completed:</b> ${esc(when(b.completed_at))}</div>${
    b.cancelled_at
      ? `<div><b>Cancelled:</b> ${esc(when(b.cancelled_at))}: ${esc(
          b.cancellation_reason
        )}</div>`
      : ""
  }<div><b>Notifications:</b> accept ${esc(
    b.accept_status || "—"
  )}, complete ${esc(b.complete_status || "—")}</div></dl>
  <h4 class="mt-4 font-semibold">Request</h4><div class="mt-2">${taskDetails(
    b
  )}</div><details class="mt-2"><summary class="cursor-pointer text-sm font-semibold">Full parsed_request JSON</summary><pre class="mt-2 overflow-x-auto rounded-lg bg-slate-50 p-3 text-xs">${esc(
    JSON.stringify(b.parsed_request, null, 2)
  )}</pre></details>
  <h4 class="mt-4 font-semibold">Quote</h4><table class="mt-1 w-full text-sm">${[
    "base",
    "time_charge",
    "distance_charge",
    "total",
    "runner_payout",
    "platform_margin",
  ]
    .map(
      (k) =>
        `<tr><td class="text-slate-500">${esc(
          label(k)
        )}</td><td class="text-right ${
          k === "total" ? "font-bold" : ""
        }">${money(q[k])}</td></tr>`
    )
    .join("")}</table>
  <h4 class="mt-4 font-semibold">Location trail (${
    pts.length
  })</h4><ol class="max-h-40 overflow-y-auto text-xs text-slate-600">${
    pts
      .map(
        (p) =>
          `<li>${esc(when(p.timestamp))}: ${esc(p.latitude)}, ${esc(
            p.longitude
          )} (±${Math.round(p.accuracy || 0)} m)</li>`
      )
      .join("") || "<li>No GPS points recorded.</li>"
  }</ol>
  <h4 class="mb-2 mt-4 font-semibold">Proof</h4>${
    m.status === "fulfilled"
      ? mediaHtml(m.value.media)
      : empty(m.reason.message)
  }`;
  $("#close").onclick = closeDrawer;
}

$("#bt").addEventListener("click", (e) => {
  const r = e.target.closest("[data-ref]");
  if (r) drawer(r.dataset.ref);
});
$("#bt").addEventListener("keydown", (e) => {
  if (e.key === "Enter") e.target.click();
});

async function loadBookings() {
  try {
    bookings =
      (
        await api.adminBookings({
          status: $("#bs").value,
          category: $("#bc").value,
        })
      ).bookings || [];
    bookingRows();
    allBookings =
      $("#bs").value || $("#bc").value
        ? (await api.adminBookings()).bookings || []
        : bookings;
    kpis();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function loadAll() {
  try {
    runners = (await api.adminRunners()).runners || [];
    runnerRows();
    fleet();
  } catch (e) {
    toast(e.message, "err");
  }
  await loadBookings();
}

$("#bs").onchange = $("#bc").onchange = loadBookings;

function init() {
  if (!adminToken()) {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    return show(false);
  }
  show(true);
  loadAll();
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(() => {
    if (document.visibilityState === "visible") loadAll();
  }, 30000);
}

init();

spy(
  [...document.querySelectorAll(".nav-link[href^='#']")],
  ["a-over", "a-fleet", "a-runners", "a-book"].map((i) =>
    document.getElementById(i)
  )
);