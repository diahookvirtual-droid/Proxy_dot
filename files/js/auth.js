const K = { runner: "pd_runner", admin: "pd_admin" };

const read = (k) => {
  try {
    return JSON.parse(localStorage.getItem(k));
  } catch {
    return null;
  }
};

const valid = (s) =>
  Boolean(s?.access_token) &&
  (!s.expires_at || new Date(s.expires_at) > new Date());

const resolveExpiry = (r) =>
  r?.expires_at ??
  (r?.expires_in
    ? new Date(Date.now() + Number(r.expires_in) * 1000).toISOString()
    : null);

export const getRunner = () => {
  const s = read(K.runner);
  return valid(s) ? s : null;
};

export const runnerToken = () => getRunner()?.access_token || null;

export const adminToken = () => {
  const s = read(K.admin);
  return valid(s) ? s.access_token : null;
};

export const saveRunner = (r) =>
  localStorage.setItem(
    K.runner,
    JSON.stringify({
      access_token: r?.access_token ?? r?.token ?? null,
      expires_at: resolveExpiry(r),
      runner: r?.runner ?? null,
    })
  );

export const saveAdmin = (r) =>
  localStorage.setItem(
    K.admin,
    JSON.stringify({
      access_token: r?.access_token ?? r?.token ?? null,
      expires_at: resolveExpiry(r),
    })
  );

export const clearAuth = (who) => localStorage.removeItem(K[who]);

export const guardRunner = () => {
  if (runnerToken()) return true;
  clearAuth("runner");
  location.replace("runner-auth.html");
  return false;
};