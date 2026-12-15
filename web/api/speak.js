import { checkAccess, json } from "./_util.js";

const VOICE_ID = process.env.ELEVENLABS_VOICE_ID || "JBFqnCBsd6RMkjVDRZzb"; // George
const MODEL = process.env.ELEVENLABS_MODEL || "eleven_turbo_v2_5";
const LANGUAGE = process.env.ELEVENLABS_LANGUAGE ?? "hi"; // Hindi pronunciation

export async function POST(request) {
  const denied = checkAccess(request);
  if (denied) return denied;

  const key = process.env.ELEVENLABS_API_KEY;
  if (!key) return json({ error: "ELEVENLABS_API_KEY is not set on the server." }, 500);

  let text = "";
  try {
    text = String((await request.json())?.text || "");
  } catch {
    return json({ error: "Invalid JSON body." }, 400);
  }
  // Don't read code blocks aloud; cap length to save credits.
  text = text.replace(/```[\s\S]*?```/g, " (code shown on screen) ").replace(/[*#`_>]/g, "").trim();
  if (!text) return json({ error: "No text." }, 400);
  text = text.slice(0, 1200);

  const r = await fetch(
    `https://api.elevenlabs.io/v1/text-to-speech/${VOICE_ID}?output_format=mp3_44100_128`,
    {
      method: "POST",
      headers: { "content-type": "application/json", "xi-api-key": key },
      body: JSON.stringify({
        text,
        model_id: MODEL,
        ...(LANGUAGE ? { language_code: LANGUAGE } : {}),
      }),
    }
  );
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    return json({ error: `ElevenLabs error: ${err?.detail?.message || `HTTP ${r.status}`}` }, 502);
  }
  return new Response(r.body, { headers: { "content-type": "audio/mpeg", "cache-control": "no-store" } });
}
