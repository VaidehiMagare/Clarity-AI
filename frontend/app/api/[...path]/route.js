import { createHash } from "node:crypto";
import { NextResponse } from "next/server";

const backend = (process.env.CLARITY_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const cookie = "clarity_session";
const noStore = { "Cache-Control": "no-store" };
const routes = {
  GET: /^(conversations(?:\/[a-f0-9-]{36})?|health|auth\/me|documents(?:\/[a-f0-9-]{36}(?:\/(?:versions?|content))?)?)$/,
  POST: /^(conversations|auth\/(login|register|logout)|chat(?:\/stream)?|search|documents\/(upload|[a-f0-9-]{36}\/version))$/,
  PATCH: /^conversations\/[a-f0-9-]{36}$/,
  DELETE: /^(documents|conversations)\/[a-f0-9-]{36}$/,
};

function fail(status, detail) {
  return NextResponse.json({ detail }, { status, headers: noStore });
}

function setSession(response, token, seconds, url) {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  response.cookies.set(cookie, token, {
    httpOnly: true, sameSite: "strict", path: "/api",
    secure: !local || url.protocol === "https:", maxAge: seconds,
  });
  return response;
}

async function proxy(req, context) {
  const path = (await context.params).path.join("/");
  if (!routes[req.method].test(path)) return fail(404, "Unknown endpoint.");
  const origin = req.headers.get("origin");
  if ((origin && new URL(req.url).protocol + "//" + req.headers.get("host") !== origin)
      || (req.method !== "GET" && req.headers.get("x-clarity-client") !== "web"))
    return fail(403, "Invalid request origin.");

  const login = path === "auth/login";
  const publicRoute = login || path === "auth/register" || path === "health";
  const token = publicRoute ? null : req.cookies.get(cookie)?.value;
  const session = token && createHash("sha256").update(token).digest("hex");
  const expected = req.headers.get("x-clarity-session");
  if (!publicRoute && (expected || path !== "auth/me") && expected !== session)
    return fail(401, "Session changed. Reload to sign in again.");
  if (path === "auth/logout")
    return setSession(new NextResponse(null, {status: 204, headers: noStore}), "", 0, req.nextUrl);
  if (!publicRoute && !token) return fail(401, "Please sign in.");

  const headers = new Headers();
  for (const name of ["accept", "content-type"]) {
    if (req.headers.has(name)) headers.set(name, req.headers.get(name));
  }
  if (token) headers.set("Authorization", "Bearer " + token);
  try {
    const url = new URL(backend + "/" + path);
    if (path === "conversations" && req.method === "GET") {
      for (const key of ["limit", "offset"]) {
        const value = req.nextUrl.searchParams.get(key);
        if (value !== null) url.searchParams.set(key, value);
      }
    }
    const upstream = await fetch(url, {
      method: req.method, headers, signal: req.signal, cache: "no-store",
      redirect: "error", ...(req.body ? {body: req.body, duplex: "half"} : {}),
    });
    if (login && upstream.ok) {
      const { access_token, expires_in } = await upstream.json();
      if (typeof access_token !== "string" || !access_token ||
          !Number.isSafeInteger(expires_in) || expires_in <= 0)
        return fail(502, "Invalid sign-in response.");
      return setSession(NextResponse.json({signed_in:true}, {headers:noStore}),
        access_token, expires_in, req.nextUrl);
    }
    if (path === "auth/me" && upstream.ok) {
      const profile = await upstream.json();
      // FastAPI has authenticated this exact token. Use exp only for the UI timer.
      const { exp } = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
      if (!Number.isFinite(exp)) return fail(401, "Invalid session.");
      return NextResponse.json({ ...profile, session, expiresAt: exp * 1000 }, { headers: noStore });
    }
    const outgoing = new Headers(noStore);
    for (const name of ["content-type", "retry-after", "www-authenticate", "x-accel-buffering", "cache-control"]) {
      if (upstream.headers.has(name)) outgoing.set(name, upstream.headers.get(name));
    }
    return new Response(upstream.body, {status: upstream.status, headers: outgoing});
  } catch {
    return fail(502, "Cannot reach ClarityAI. Check that FastAPI is running.");
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
