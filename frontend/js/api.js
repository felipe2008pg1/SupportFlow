// API base URL is hardcoded for local development (see nginx.conf CSP connect-src).
const API_BASE_URL = "http://localhost:8000";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// The access token lives only in memory: never in localStorage/sessionStorage,
// so XSS cannot read a persisted token. The refresh token is an HttpOnly cookie.
let accessToken = null;
let refreshing = null;
let onSessionExpired = () => {};

export function setOnSessionExpired(fn) {
  onSessionExpired = fn;
}

function messageFrom(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  }
  return `Error ${status}`;
}

async function send(path, { method = "GET", json, query, auth = true } = {}) {
  const url = new URL(API_BASE_URL + path);
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== "" && v != null && v !== false) url.searchParams.set(k, String(v));
  }
  const headers = {};
  if (json !== undefined) headers["Content-Type"] = "application/json";
  if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  try {
    return await fetch(url, {
      method,
      headers,
      body: json !== undefined ? JSON.stringify(json) : undefined,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "Could not reach the API.");
  }
}

async function parse(res) {
  if (res.status === 204) return null;
  let body = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, res.status));
  return body;
}

// Single-flight: concurrent 401s share one refresh. The server rotates refresh
// tokens and treats reuse as theft, so parallel refreshes would log the user out.
export function refreshSession() {
  refreshing ??= (async () => {
    try {
      const res = await send("/auth/refresh", { method: "POST", auth: false });
      if (!res.ok) {
        accessToken = null;
        return false;
      }
      accessToken = (await res.json()).access_token;
      return true;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function request(path, opts = {}) {
  let res = await send(path, opts);
  if (res.status === 401 && opts.auth !== false) {
    if (await refreshSession()) res = await send(path, opts);
    else onSessionExpired();
  }
  return parse(res);
}

// Fetches a file with the in-memory token (a plain link could not send it) and offers it
// as a download. Resolves to { total, truncated } read from the response headers.
export async function download(path, opts = {}) {
  let res = await send(path, opts);
  if (res.status === 401) {
    if (await refreshSession()) res = await send(path, opts);
    else onSessionExpired();
  }
  if (!res.ok) await parse(res); // throws ApiError with the server's message
  const blob = await res.blob();
  const filename = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "download.csv";
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return {
    total: Number(res.headers.get("X-Total-Count")),
    truncated: res.headers.get("X-Export-Truncated") === "true",
  };
}

// Resolves to { user }, { mfaToken } (second factor needed) or { enrollmentToken } (staff must enrol MFA first).
export async function login(email, password) {
  const res = await send("/auth/login", { method: "POST", json: { email, password }, auth: false });
  const body = await parse(res);
  if (body.mfa_required) return { mfaToken: body.mfa_token };
  if (body.mfa_enrollment_required) return { enrollmentToken: body.enrollment_token };
  accessToken = body.access_token;
  return { user: await request("/users/me") };
}

export async function loginWithMfa(mfaToken, code) {
  const res = await send("/auth/login/mfa", { method: "POST", json: { mfa_token: mfaToken, code }, auth: false });
  accessToken = (await parse(res)).access_token;
  return request("/users/me");
}

export async function startEnrollment(enrollmentToken) {
  const res = await send("/auth/mfa-enrollment/setup", { method: "POST", json: { enrollment_token: enrollmentToken }, auth: false });
  return parse(res);
}

// Confirms the first code: the server enables MFA and opens the session in the same call.
export async function finishEnrollment(enrollmentToken, code) {
  const res = await send("/auth/mfa-enrollment/enable", {
    method: "POST",
    json: { enrollment_token: enrollmentToken, code },
    auth: false,
  });
  const body = await parse(res);
  accessToken = body.access_token;
  return { user: await request("/users/me"), recoveryCodes: body.recovery_codes };
}

export async function restoreSession() {
  if (!(await refreshSession())) return null;
  return request("/users/me");
}

export async function logout() {
  try {
    await send("/auth/logout", { method: "POST", auth: false });
  } finally {
    accessToken = null;
  }
}
