# Permissions and paid services

## Everything works for free

The core needs no paid service: Ollama (local model), faster-whisper and Piper (local voice), DuckDuckGo search,
Open-Meteo weather, a free Supabase project or your own PostgreSQL.

## Optional services that may cost money

| Service | Used for | Cost |
|---|---|---|
| Google Gemini API | cloud fallback brain | free tier with rate limits; paid beyond it |
| Groq | cloud fallback brain | free tier with rate limits |
| OpenRouter | cloud fallback brain | some free models; most are pay per token |
| Tavily | alternative web search | free tier; paid plans |
| Supabase | hosted database + auth | free plan: 2 active projects, pauses after inactivity; Pro is paid |
| Apple Developer Program | installing on iPhones beyond 7-day test installs, App Store, **push notifications** | USD 99 per year |
| Google Play Console | publishing on Play Store | one-time USD 25 |
| VPS / domain | reaching the server from anywhere | varies; Cloudflare Tunnel and Tailscale have free tiers |

## Permissions each feature asks for

### Windows PC (desktop agent)
| Feature | What happens |
|---|---|
| Microphone | Windows asks the first time. The agent records **only** after the hotkey, the mic button, or the wake word. |
| Wake word "Hey JARVIS" | **Off by default.** When on, the microphone stays open and audio is analysed locally by openWakeWord; nothing is recorded or sent until the wake word is heard. |
| Keyboard and mouse control | **Off by default** (Settings → Automation). Each action asks for confirmation. |
| Screen understanding | asks every time; analysed by a local model; the image is not saved. |
| Files | read-only search in allowed folders (Documents, Desktop, Downloads by default); deleting asks. |
| Administrator actions | never performed without your explicit approval; power actions are local-only and confirmed. |

### Android
| Feature | Permission | Granted by |
|---|---|---|
| Voice | Microphone (`RECORD_AUDIO`) | runtime dialog, only while the app is open |
| Notifications | `POST_NOTIFICATIONS` (Android 13+) | runtime dialog |
| Stay connected | foreground service (`specialUse`) | you switch it on; a permanent notification shows it is running |
| Floating bubble | "Display over other apps" | system settings screen (the app cannot grant it itself) |
| Phone actions | Accessibility service | Settings → Accessibility, after an in-app explanation; global actions only, no screen reading |

Android does **not** allow an app to listen in the background without a visible notification. JARVIS never
listens in the background: voice starts only from the app, the tile, the bubble or the notification's *Ask* button.

### iPhone
| Feature | Permission |
|---|---|
| Voice | Microphone + Speech Recognition (asked at first use) |
| Siri / Shortcuts | none; the phrases appear automatically after the first launch |
| Widgets, share extension | none (App Group shared container) |
| Push notifications | notification permission; needs the paid Apple Developer Program and an APNs key on the server |

iOS does not allow third-party "always listening" wake words. Use Siri: "Talk to JARVIS".
