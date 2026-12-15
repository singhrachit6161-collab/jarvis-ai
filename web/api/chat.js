import { SYSTEM_PROMPT } from "./_persona.js";
import { json } from "./_util.js";

// "[[open: https://...]]" lines the model adds when the user asks to open a site.
const OPEN_TAG = /\[\[\s*open\s*:\s*([^\]\s]+)\s*\]\]/gi;
// "[[play: song or video name]]" when the user asks to play something.
const PLAY_TAG = /\[\[\s*play\s*:\s*([^\]\n]{1,150})\]\]/gi;
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;

export function extractActions(text) {
  const actions = [];
  for (const m of text.matchAll(OPEN_TAG)) {
    try {
      const u = new URL(m[1]);
      if ((u.protocol === "https:" || u.protocol === "http:") && u.hostname.includes(".") && m[1].length <= 2000 && !actions.length)
        actions.push({ type: "open_url", url: u.href, label: u.hostname.replace(/^www\./, "") });
    } catch { /* not a URL: ignore */ }
  }
  let play = null;
  for (const m of text.matchAll(PLAY_TAG)) if (!play) play = m[1].trim();
  return { reply: text.replace(OPEN_TAG, "").replace(PLAY_TAG, "").trim(), actions, play };
}

const searchUrl = (q) => "https://www.youtube.com/results?search_query=" + encodeURIComponent(q).replace(/%20/g, "+");

// Find up to 5 videos for a search. Uses the YouTube Data API when YOUTUBE_API_KEY is
// set (only embeddable videos); otherwise reads YouTube's public results page.
export async function findVideos(q) {
  const key = process.env.YOUTUBE_API_KEY;
  if (key) {
    const u = new URL("https://www.googleapis.com/youtube/v3/search");
    Object.entries({ part: "snippet", type: "video", videoEmbeddable: "true", maxResults: "5", q, key })
      .forEach(([k, v]) => u.searchParams.set(k, v));
    const r = await fetch(u, { signal: AbortSignal.timeout(6000) });
    const d = await r.json().catch(() => ({}));
    return (d.items || []).map((i) => ({ id: i.id?.videoId, title: i.snippet?.title || q }))
      .filter((v) => VIDEO_ID.test(v.id || ""));
  }
  const r = await fetch(searchUrl(q), {
    signal: AbortSignal.timeout(6000),
    headers: { "accept-language": "en-IN,en;q=0.9,hi;q=0.8", "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36" },
  });
  if (!r.ok) return [];
  const html = await r.text();
  return parseResults(html);
}

export function parseResults(html) {
  const out = [];
  const re = /"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"[\s\S]{0,4000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"/g;
  for (const m of html.matchAll(re)) {
    if (out.some((v) => v.id === m[1])) continue;
    let title = m[2];
    try { title = JSON.parse('"' + title + '"'); } catch {}
    out.push({ id: m[1], title: title.slice(0, 200) });
    if (out.length >= 5) break;
  }
  return out;
}

async function playAction(q) {
  try {
    const videos = await findVideos(q);
    if (videos.length) return { type: "play_youtube", query: q, videos, url: "https://www.youtube.com/watch?v=" + videos[0].id, label: videos[0].title };
  } catch (e) { console.warn("YouTube lookup failed:", e?.message); }
  return null;
}

const MODELS = (process.env.GEMINI_MODELS || "gemini-2.5-flash,gemini-3.1-flash-lite")
  .split(",")
  .map((m) => m.trim())
  .filter(Boolean);

export async function POST(request) {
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
      if (text) {
        let { reply, actions, play } = extractActions(text);
        if (play) {
          const a = await playAction(play);
          if (a) { actions = [a]; reply = reply || `Playing ${play}, Sir.`; }
          else {
            // Could not find a video: be honest and open the search page instead.
            actions = [{ type: "open_url", url: searchUrl(play), label: "youtube.com" }];
            reply = `I couldn't start the player, Sir. Opening YouTube results for ${play}.`;
          }
        }
        return json({ reply: reply || (actions.length ? "Opening it now, Sir." : "I could not open that link, Sir."), actions, model });
      }
      lastError = `Empty reply (${cand?.finishReason || "no candidate"})`;
    } else {
      lastError = data?.error?.message || `HTTP ${r.status}`;
      if (![429, 500, 503].includes(r.status)) break;
    }
  }
  return json({ error: `Gemini error: ${lastError}` }, 502);
}
