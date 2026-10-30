// Cloudflare Pages: every request to the phone page (site/) must carry the username and password set in the Pages
// project (Settings > Variables and Secrets: SITE_USER, and SITE_PASSWORD as a secret). While they are not set,
// nobody gets in. Free on the Pages plan; no card needed.
function same(a, b) {
  // compare without stopping at the first difference
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export async function onRequest({ request, env, next }) {
  const user = env.SITE_USER, pass = env.SITE_PASSWORD;
  if (!user || !pass) {
    return new Response("Locked: set SITE_USER and SITE_PASSWORD in the Cloudflare Pages project settings.", { status: 503 });
  }
  const [scheme, encoded] = (request.headers.get("Authorization") || "").split(" ");
  if (scheme === "Basic" && encoded) {
    let decoded = "";
    try { decoded = atob(encoded); } catch (e) { decoded = ""; }
    const i = decoded.indexOf(":");
    if (i > 0 && same(decoded.slice(0, i), user) && same(decoded.slice(i + 1), pass)) {
      const res = await next();
      const out = new Response(res.body, res);
      out.headers.set("Cache-Control", "private, no-store");
      out.headers.set("X-Robots-Tag", "noindex, nofollow");
      return out;
    }
  }
  return new Response("Login required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="NSE research", charset="UTF-8"', "Cache-Control": "no-store" },
  });
}
