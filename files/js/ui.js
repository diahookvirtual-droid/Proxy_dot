export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const $ = (s, r = document) => r.querySelector(s);
export const money = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
export const when = (t) => (t ? new Date(t).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");
export const label = (s) => String(s || "—").replace(/_/g, " ").toLowerCase();
export const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
export const maskId = (v) => { const d = String(v ?? "").replace(/\D/g, ""); return d.length >= 4 ? `XXXX-XXXX-${d.slice(-4)}` : v ? String(v) : "Not on file"; };
const TONE = { COMPLETED: "emerald", ACTIVE: "emerald", ACCEPTED: "sky", IN_PROGRESS: "sky", PENDING_RUNNER: "amber", CANCELLED: "rose", SUSPENDED: "rose", INACTIVE: "slate" };
export const badge = (s) => { const t = TONE[s] || "slate"; return `<span class="inline-flex items-center rounded-full bg-${t}-50 px-2.5 py-0.5 text-xs font-semibold text-${t}-700 ring-1 ring-inset ring-${t}-200"><i class="dot ${s === "IN_PROGRESS" ? "pulse" : ""}"></i>${esc(label(s))}</span>`; };
export const empty = (m) => `<div class="rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-6 text-center text-sm text-slate-500"><div class="mb-1 text-xl" aria-hidden="true">📭</div>${esc(m)}</div>`;
export const spinner = (m = "Loading…") => `<div role="status" aria-label="${esc(m)}" class="grid gap-2 p-2"><div class="skeleton h-4 w-2/3"></div><div class="skeleton h-4 w-full"></div><div class="skeleton h-4 w-1/2"></div></div>`;
export const kpi = (k, v, icon = "•") => `<div class="card p-4"><div class="flex items-center gap-2"><span class="kpi-ic" aria-hidden="true">${icon}</span><p class="text-xs font-medium text-slate-500">${esc(k)}</p></div><p class="mt-2 text-2xl font-extrabold tracking-tight text-slate-900">${esc(v)}</p></div>`;
export function spy(links, targets) {
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) links.forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id)); }), { rootMargin: "-35% 0px -55% 0px" });
  targets.forEach((t) => t && io.observe(t));
}
export function toast(msg, kind = "ok") {
  let box = $("#toasts");
  if (!box) { box = document.createElement("div"); box.id = "toasts"; box.className = "fixed inset-x-3 bottom-3 z-[1000] flex flex-col items-end gap-2"; box.setAttribute("role", "status"); document.body.append(box); }
  const t = document.createElement("div");
  t.className = `toast card flex max-w-sm items-start gap-2 px-4 py-3 text-sm shadow-xl ${kind === "err" ? "border-rose-300 text-rose-800" : "border-emerald-300 text-emerald-800"}`;
  t.innerHTML = `<span aria-hidden="true">${kind === "err" ? "⚠️" : "✅"}</span><span></span>`; t.lastChild.textContent = msg; box.append(t); setTimeout(() => t.remove(), 5000);
}
export function mapAt(el, c = [29.9457, 78.1642], z = 12) {
  const m = L.map(el).setView(c, z);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(m);
  return m;
}
export function mediaHtml(list) {
  if (!list?.length) return empty("No photo or video proof yet.");
  return `<div class="grid grid-cols-2 gap-2">${list.map((m) => { const u = safeUrl(m.signed_url); const cap = m.description ? `<p class="text-xs text-slate-500">${esc(m.description)}</p>` : "";
    return `<figure>${m.media_type === "video" ? `<video controls preload="metadata" class="w-full rounded-lg border" src="${u}"></video>` : `<a href="${u}" target="_blank" rel="noopener"><img loading="lazy" class="aspect-video w-full rounded-lg border object-cover" src="${u}" alt="Proof photo"></a>`}${cap}<figcaption class="text-xs text-slate-400">${esc(when(m.uploaded_at))}</figcaption></figure>`; }).join("")}</div>`;
}
const row = (k, v) => (v || v === 0) ? `<div><dt class="text-xs text-slate-500">${esc(k)}</dt><dd class="text-sm">${v}</dd></div>` : "";
export function taskDetails(b) {
  const p = b.parsed_request || {}, pin = p.location_pin || {}, cat = p.category;
  const wa = String(b.customer_whatsapp || "").replace(/\D/g, "");
  const rows = [row("Category", esc(label(cat))), row("Summary", esc(p.summary)), row("Target", esc(p.target_entity)), row("Locality", esc(p.locality)),
    pin.maps_url || pin.latitude != null ? row("Map pin", `<a class="text-emerald-700 underline" target="_blank" rel="noopener" href="${pin.maps_url ? safeUrl(pin.maps_url) : `https://www.google.com/maps?q=${encodeURIComponent(pin.latitude + "," + pin.longitude)}`}">${esc(pin.name || pin.address || "Open in Maps")}</a>`) : "",
    row("Customer", wa ? `<a class="text-emerald-700 underline" target="_blank" rel="noopener" href="https://wa.me/${wa}">${esc(b.customer_whatsapp)}</a>` : ""),
    row("Date / time", esc([p.requested_date, p.requested_time || p.time_window].filter(Boolean).join(" · "))), row("Est. duration", p.est_duration_minutes ? `${esc(p.est_duration_minutes)} min` : ""),
    ...(cat === "OPD_TOKEN" ? [row("Patient", esc([p.patient_name, p.patient_age && `${p.patient_age} yrs`].filter(Boolean).join(", "))), row("Patient phone", esc(p.patient_phone)), row("Doctor / dept", esc(p.department_or_doctor)), row("Visit type", esc(p.visit_type)), row("UHID / card", esc(p.uhid_or_card))] : []),
    ...(cat === "NICHE_SOURCING" || p.item_details || p.needs_purchase ? [row("Item details", esc(p.item_details)), row("Purchase needed", p.needs_purchase ? "Yes: runner pays, customer reimburses" : "")] : []),
    row("Missing details", esc((p.missing_details || []).join(", ")))].join("");
  return `<dl class="grid gap-3 sm:grid-cols-2">${rows}</dl>`;
}
export function bindForm(form, fn) {
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault(); const b = form.querySelector("button[type=submit]"); b.disabled = true;
    try { await fn(new FormData(form)); } catch (err) { toast(err.message, "err"); } finally { b.disabled = false; }
  });
}
