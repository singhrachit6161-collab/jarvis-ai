import { createHash, timingSafeEqual } from "node:crypto";

export function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json" },
  });
}

// Ignore case, spaces and dashes so a code typed on a phone still matches.
const normalize = (s) => String(s || "").toLowerCase().replace(/[\s-]+/g, "");
const digest = (s) => createHash("sha256").update(normalize(s)).digest();

// Optional protection: if ACCESS_CODE is set on Vercel, every request must
// send it in the x-access-code header (the page asks for it once).
export function checkAccess(request) {
  const code = process.env.ACCESS_CODE;
  if (!code) return null;
  const given = request.headers.get("x-access-code");
  if (given && timingSafeEqual(digest(given), digest(code))) return null;
  return json({ error: "access_code_required" }, 401);
}
