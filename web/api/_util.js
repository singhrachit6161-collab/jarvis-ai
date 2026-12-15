export function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json" },
  });
}

// Optional protection: if ACCESS_CODE is set on Vercel, every request must
// send it in the x-access-code header (the page asks for it once).
export function checkAccess(request) {
  const code = process.env.ACCESS_CODE;
  if (!code) return null;
  if (request.headers.get("x-access-code") === code) return null;
  return json({ error: "access_code_required" }, 401);
}
