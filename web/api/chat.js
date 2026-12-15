import { SYSTEM_PROMPT } from "./_persona.js";
import { checkAccess, json } from "./_util.js";

const MODELS = (process.env.GEMINI_MODELS || "gemini-2.5-flash,gemini-3.1-flash-lite")
  .split(",")
  .map((m) => m.trim())
  .filter(Boolean);

export async function POST(request) {
  const denied = checkAccess(request);
  if (denied) return denied;

  const key = process.env.GEMINI_API_KEY;
  if (!key) return json({ error: "GEMINI_API_KEY is not set on the server." }, 500);

  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "Invalid JSON body." }, 400);
  }
  const messages = Array.isArray(body?.messages) ? body.messages.slice(-30) : [];
  if (!messages.length) return json({ error: "No messages." }, 400);

  const contents = messages
    .filter((m) => typeof m?.content === "string" && m.content.trim())
    .map((m) => ({
      role: m.role === "assistant" ? "model" : "user",
      parts: [{ text: m.content.slice(0, 20000) }],
    }));

  let lastError = "Unknown error";
  // Try each model in turn: the free tier is often busy (503) or rate-limited (429).
  for (const model of MODELS) {
    const r = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
      {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": key },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
          contents,
          generationConfig: { maxOutputTokens: 16384, temperature: 0.7 },
        }),
      }
    );
    const data = await r.json().catch(() => ({}));
    if (r.ok) {
      const cand = data.candidates?.[0];
      const text = (cand?.content?.parts || [])
        .map((p) => p.text || "")
        .join("")
        .trim();
      if (text) return json({ reply: text, model });
      lastError = `Empty reply (${cand?.finishReason || "no candidate"})`;
    } else {
      lastError = data?.error?.message || `HTTP ${r.status}`;
      if (![429, 500, 503].includes(r.status)) break;
    }
  }
  return json({ error: `Gemini error: ${lastError}` }, 502);
}
