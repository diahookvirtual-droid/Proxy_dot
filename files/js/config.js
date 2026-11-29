<<<<<<< HEAD
// export const API_BASE_URL = window.PROXY_DOT_API_BASE_URL || "http://localhost:8000";
export const STATUSES = ["PENDING_RUNNER", "ACCEPTED", "IN_PROGRESS", "COMPLETED", "CANCELLED"];
export const ACCOUNT_STATUSES = ["ACTIVE", "SUSPENDED", "INACTIVE"];
export const SERVICES = [
  { id: "CIVIC_QUEUE", name: "Civic queue", rate: 100, dur: "2–3 hrs", desc: "We stand in line at municipal, tehsil or utility offices so you don't have to." },
  { id: "OPD_TOKEN", name: "OPD token", rate: 75, dur: "1–2 hrs", desc: "Hospital OPD registration and token collection before you arrive." },
  { id: "DOCUMENT_RUN", name: "Document run", rate: 50, dur: "1 hr", desc: "Pick up, drop off or submit documents anywhere in Haridwar." },
  { id: "NICHE_SOURCING", name: "Niche sourcing", rate: 150, dur: "3–4 hrs", desc: "Hard-to-find items, tracked down in local markets and shops." },
  { id: "SITE_INSPECTION", name: "Site inspection", rate: 150, dur: "2 hrs", desc: "A runner visits a site and reports back with photos and video." },
];
export const API_BASE_URL = "https://proxy-dot-api.onrender.com";
=======
export const API_BASE_URL =
  window.PROXY_DOT_API_BASE_URL || "https://proxy-dot-api.onrender.com";

export const STATUSES = [
  "PENDING_RUNNER",
  "ACCEPTED",
  "IN_PROGRESS",
  "COMPLETED",
  "CANCELLED",
];

export const ACCOUNT_STATUSES = ["ACTIVE", "SUSPENDED", "INACTIVE"];

export const SERVICES = [
  {
    id: "CIVIC_QUEUE",
    name: "Civic queue",
    rate: 100,
    dur: "2–3 hrs",
    desc: "We stand in line at municipal, tehsil or utility offices so you don't have to.",
  },
  {
    id: "OPD_TOKEN",
    name: "OPD token",
    rate: 75,
    dur: "1–2 hrs",
    desc: "Hospital OPD registration and token collection before you arrive.",
  },
  {
    id: "DOCUMENT_RUN",
    name: "Document run",
    rate: 50,
    dur: "1 hr",
    desc: "Pick up, drop off or submit documents anywhere in Haridwar.",
  },
  {
    id: "NICHE_SOURCING",
    name: "Niche sourcing",
    rate: 150,
    dur: "3–4 hrs",
    desc: "Hard-to-find items, tracked down in local markets and shops.",
  },
  {
    id: "SITE_INSPECTION",
    name: "Site inspection",
    rate: 150,
    dur: "2 hrs",
    desc: "A runner visits a site and reports back with photos and video.",
  },
];
>>>>>>> ddaac17 (frontend admin login bug fix)
