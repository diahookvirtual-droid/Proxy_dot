import { SERVICES } from "./config.js";
import { api } from "./api.js";
import { spy, esc, $, money, when, badge, empty, spinner, mapAt, mediaHtml, bindForm, taskDetails, toast, safeUrl } from "./ui.js";
$("#bento").innerHTML = SERVICES.map((s, i) => `<article class="card card-hover p-5 ${i === 0 ? "lg:col-span-2" : ""}"><div class="flex items-start justify-between gap-2"><h3 class="font-bold">${esc(s.name)}</h3><span class="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">from ${money(s.rate)}</span></div><p class="mt-2 text-sm text-slate-600">${esc(s.desc)}</p><p class="mt-3 text-xs text-slate-500">Usually ${esc(s.dur)}</p></article>`).join("");
let wa = "", map, marker, timer;
const item = (b) => `<button data-ref="${esc(b.ref)}" class="card card-hover min-h-[44px] w-full p-4 text-left"><div class="flex items-center justify-between gap-2"><b>${esc(b.ref)}</b>${badge(b.status)}</div><p class="mt-1 text-sm text-slate-600">${esc(b.parsed_request?.summary || b.parsed_request?.category || "")}</p><p class="text-xs text-slate-500">${esc(when(b.created_at))}</p></button>`;
async function show(ref) {
  clearInterval(timer); const d = $("#detail"); d.classList.remove("hidden"); d.innerHTML = spinner();
  try {
    const { booking: b } = await api.booking(ref, wa);
    const live = !/COMPLETED|CANCELLED/.test(b.status), canCancel = ["PENDING_RUNNER", "ACCEPTED"].includes(b.status);
    d.innerHTML = `<div class="flex items-center justify-between gap-2"><h3 class="text-lg font-bold">${esc(b.ref)}</h3>${badge(b.status)}</div>
    <p class="mt-2 text-sm"><b>Runner:</b> ${b.runner_name ? `${esc(b.runner_name)}${b.runner_contact ? ` · <a class="text-emerald-700 underline" href="tel:${esc(b.runner_contact)}">${esc(b.runner_contact)}</a>` : ""}` : "Waiting for a runner to accept"}</p>
    ${b.status === "CANCELLED" ? `<p class="mt-1 text-sm text-rose-700">Cancelled${b.cancellation_reason ? `: ${esc(b.cancellation_reason)}` : ""}</p>` : ""}
    <div class="mt-4">${taskDetails(b)}</div>${b.quote ? `<p class="mt-3 text-sm"><b>Quote:</b> ${money(b.quote.total)}</p>` : ""}
    <div id="cmap" class="mt-4 h-64 rounded-xl border"></div><p id="cnote" class="mt-1 text-xs text-slate-500"></p>
    <h4 class="mb-2 mt-5 font-semibold">Proof</h4><div id="cmedia">${spinner()}</div>
    ${canCancel ? `<button id="cancel" class="btn btn-d mt-5">Cancel booking</button>` : ""}`;
    map = mapAt($("#cmap")); marker = null;
    const upd = async () => {
      try {
        const r = await api.location(ref, wa), l = r.location;
        if (!l) { $("#cnote").textContent = r.tracking_active ? "Waiting for the runner's first location update." : "Live location appears once the runner starts the task."; return; }
        const p = [l.latitude, l.longitude]; marker ? marker.setLatLng(p) : (marker = L.marker(p).addTo(map)); map.setView(p, 15);
        $("#cnote").textContent = `${r.tracking_active ? "Live" : "Last known"} position · ${when(l.timestamp)} · ±${Math.round(l.accuracy || 0)} m. Updates only while the runner's page is open.`;
        if (!r.tracking_active) clearInterval(timer);
      } catch (e) { $("#cnote").textContent = e.message; }
    };
    await upd(); if (live) timer = setInterval(upd, 10000);
    api.media(ref, wa).then((m) => ($("#cmedia").innerHTML = mediaHtml(m.media))).catch((e) => ($("#cmedia").innerHTML = empty(e.message)));
    $("#cancel")?.addEventListener("click", async () => { const reason = prompt("Why are you cancelling?"); if (!reason) return; try { await api.cancel(ref, reason, wa); toast("Booking cancelled."); show(ref); } catch (e) { toast(e.message, "err"); } });
  } catch (e) { d.innerHTML = `<p class="text-rose-700">${esc(e.status === 404 ? "No booking with that ref and WhatsApp number." : e.message)}</p>`; }
}
bindForm($("#lookup"), async (f) => {
  wa = f.get("wa").trim(); const ref = f.get("ref").trim(); $("#detail").classList.add("hidden"); $("#results").innerHTML = spinner();
  if (ref) { $("#results").innerHTML = ""; return show(ref); }
  const { bookings } = await api.customerBookings(wa);
  $("#results").innerHTML = bookings?.length ? bookings.map(item).join("") : empty("No bookings found for this WhatsApp number.");
});
$("#results").addEventListener("click", (e) => { const b = e.target.closest("[data-ref]"); if (b) { show(b.dataset.ref); $("#detail").scrollIntoView({ behavior: "smooth" }); } });

spy([...document.querySelectorAll(".nav-link[href^='#']")], ["services", "how", "track"].map((i) => document.getElementById(i)));
