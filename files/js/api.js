// import { API_BASE_URL } from "./config.js";
// import { runnerToken, adminToken, clearAuth } from "./auth.js";

// export class ApiError extends Error {
//   constructor(status, msg, data) {
//     super(msg);
//     this.status = status;
//     this.data = data;
//   }
// }

// const isAdminPage = () =>
//   /(?:^|\/)admin(?:\.html)?\/?$/.test(location.pathname);

// const tok = () => (isAdminPage() ? adminToken() : runnerToken());

// async function req(path, { method = "GET", body, form, auth = true } = {}) {
//   const headers = {};
//   const token = auth ? tok() : null;

//   if (auth && isAdminPage() && !token) {
//     throw new ApiError(401, "Admin session missing. Please sign in again.");
//   }

//   if (token) headers.Authorization = `Bearer ${token}`;

//   let payload = form;
//   if (body !== undefined) {
//     headers["Content-Type"] = "application/json";
//     payload = JSON.stringify(body);
//   }

//   let res;
//   try {
//     res = await fetch(API_BASE_URL + path, { method, headers, body: payload });
//   } catch {
//     throw new ApiError(
//       0,
//       "Can't reach the server. Check your connection and try again."
//     );
//   }

//   const data = await res.json().catch(() => null);
//   if (!res.ok) {
//     if (res.status === 401 && token) {
//       clearAuth(isAdminPage() ? "admin" : "runner");
//       if (location.pathname.endsWith("runner-app.html")) {
//         location.replace("runner-auth.html");
//       } else if (isAdminPage()) {
//         location.reload();
//       }
//     }
//     const d = data?.detail;
//     throw new ApiError(
//       res.status,
//       typeof d === "string"
//         ? d
//         : Array.isArray(d)
//         ? d.map((x) => x.msg).join("; ")
//         : `Request failed (${res.status})`,
//       data
//     );
//   }

//   return data;
// }

// const e = encodeURIComponent;

// export const api = {
//   runnerRegister: (b) =>
//     req("/runners/register", { method: "POST", body: b, auth: false }),
//   runnerLogin: (b) =>
//     req("/runners/login", { method: "POST", body: b, auth: false }),
//   available: () => req("/bookings/available"),
//   myTasks: () => req("/bookings/my-tasks"),
//   customerBookings: (wa) =>
//     req(`/bookings/customer/${e(wa)}`, { auth: false }),
//   booking: (ref, wa) =>
//     req(`/bookings/${e(ref)}` + (wa ? `?customer_whatsapp=${e(wa)}` : ""), {
//       auth: !wa,
//     }),
//   accept: (ref) => req(`/bookings/${e(ref)}/accept`, { method: "POST" }),
//   complete: (ref) => req(`/bookings/${e(ref)}/complete`, { method: "POST" }),
//   cancel: (ref, reason, wa) =>
//     req(`/bookings/${e(ref)}/cancel`, {
//       method: "POST",
//       body: { reason, ...(wa ? { customer_whatsapp: wa } : {}) },
//       auth: !wa,
//     }),
//   postLocation: (ref, p) =>
//     req(`/bookings/${e(ref)}/location`, { method: "POST", body: p }),
//   location: (ref, wa) =>
//     req(
//       `/bookings/${e(ref)}/location` +
//         (wa ? `?customer_whatsapp=${e(wa)}` : ""),
//       { auth: !wa }
//     ),
//   history: (ref, limit = 100) =>
//     req(`/bookings/${e(ref)}/location/history?limit=${limit}`),
//   media: (ref, wa) =>
//     req(
//       `/bookings/${e(ref)}/media` + (wa ? `?customer_whatsapp=${e(wa)}` : ""),
//       { auth: !wa }
//     ),
//   upload: (ref, file, description) => {
//     const f = new FormData();
//     f.append("file", file);
//     if (description) f.append("description", description);
//     return req(`/bookings/${e(ref)}/media`, { method: "POST", form: f });
//   },
//   adminLogin: (b) =>
//     req("/admin/login", { method: "POST", body: b, auth: false }),
//   adminRunners: () => req("/admin/runners"),
//   adminBookings: (p = {}) => {
//     const s = new URLSearchParams(
//       Object.entries(p).filter(([, v]) => v)
//     ).toString();
//     return req("/admin/bookings" + (s ? "?" + s : ""));
//   },
//   setRunnerStatus: (id, account_status) =>
//     req(`/admin/runners/${e(id)}/status`, {
//       method: "PATCH",
//       body: { account_status },
//     }),
// };













import { API_BASE_URL } from "./config.js";
import { runnerToken, adminToken, clearAuth } from "./auth.js";

export class ApiError extends Error {
  constructor(status, msg, data) {
    super(msg);
    this.status = status;
    this.data = data;
  }
}

const isAdminPage = () =>
  /(?:^|\/)admin(?:\.html)?\/?$/.test(location.pathname);

const tok = () => (isAdminPage() ? adminToken() : runnerToken());

async function req(path, { method = "GET", body, form, auth = true } = {}) {
  const headers = {};
  const token = auth ? tok() : null;

  if (auth && isAdminPage() && !token) {
    throw new ApiError(401, "Admin session missing. Please sign in again.");
  }

  if (token) headers.Authorization = `Bearer ${token}`;

  let payload = form;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(API_BASE_URL + path, { method, headers, body: payload });
  } catch {
    throw new ApiError(
      0,
      "Can't reach the server. Check your connection and try again."
    );
  }

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && token) {
      if (!isAdminPage()) {
        clearAuth("runner");
        if (location.pathname.endsWith("runner-app.html")) {
          location.replace("runner-auth.html");
        }
      } else if (path.startsWith("/admin/")) {
        clearAuth("admin");
        location.reload();
      }
    }
    const d = data?.detail;
    throw new ApiError(
      res.status,
      typeof d === "string"
        ? d
        : Array.isArray(d)
        ? d.map((x) => x.msg).join("; ")
        : `Request failed (${res.status})`,
      data
    );
  }

  return data;
}

const e = encodeURIComponent;

export const api = {
  runnerRegister: (b) =>
    req("/runners/register", { method: "POST", body: b, auth: false }),
  runnerLogin: (b) =>
    req("/runners/login", { method: "POST", body: b, auth: false }),
  available: () => req("/bookings/available"),
  myTasks: () => req("/bookings/my-tasks"),
  customerBookings: (wa) =>
    req(`/bookings/customer/${e(wa)}`, { auth: false }),
  booking: (ref, wa) =>
    req(`/bookings/${e(ref)}` + (wa ? `?customer_whatsapp=${e(wa)}` : ""), {
      auth: !wa,
    }),
  accept: (ref) => req(`/bookings/${e(ref)}/accept`, { method: "POST" }),
  complete: (ref) => req(`/bookings/${e(ref)}/complete`, { method: "POST" }),
  cancel: (ref, reason, wa) =>
    req(`/bookings/${e(ref)}/cancel`, {
      method: "POST",
      body: { reason, ...(wa ? { customer_whatsapp: wa } : {}) },
      auth: !wa,
    }),
  postLocation: (ref, p) =>
    req(`/bookings/${e(ref)}/location`, { method: "POST", body: p }),
  location: (ref, wa) =>
    req(
      `/bookings/${e(ref)}/location` +
        (wa ? `?customer_whatsapp=${e(wa)}` : ""),
      { auth: !wa }
    ),
  history: (ref, limit = 100) =>
    req(`/bookings/${e(ref)}/location/history?limit=${limit}`),
  media: (ref, wa) =>
    req(
      `/bookings/${e(ref)}/media` + (wa ? `?customer_whatsapp=${e(wa)}` : ""),
      { auth: !wa }
    ),
  upload: (ref, file, description) => {
    const f = new FormData();
    f.append("file", file);
    if (description) f.append("description", description);
    return req(`/bookings/${e(ref)}/media`, { method: "POST", form: f });
  },
  adminLogin: (b) =>
    req("/admin/login", { method: "POST", body: b, auth: false }),
  adminRunners: () => req("/admin/runners"),
  adminBookings: (p = {}) => {
    const s = new URLSearchParams(
      Object.entries(p).filter(([, v]) => v)
    ).toString();
    return req("/admin/bookings" + (s ? "?" + s : ""));
  },
  setRunnerStatus: (id, account_status) =>
    req(`/admin/runners/${e(id)}/status`, {
      method: "PATCH",
      body: { account_status },
    }),
};