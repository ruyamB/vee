# Spec 1: Architecture plan

Builds on spec0: a text-only web chatbot for consenting adults.

## Stack
- **Frontend (Node/TypeScript):** Vite + React chat UI. Streams tokens over SSE.
- **Backend (Python, FastAPI):** auth, sessions, memory, safety checks, model proxy.
- **Storage:** SQLite (stdlib sqlite3) to start. Move to Postgres if it needs to scale.
- **Model layer:** one `ModelProvider` interface with an OpenAI-compatible HTTP client.
  Provider, base URL, model name and API key come from env/config, so swapping costs nothing.
  No GPU on the server, so inference is always a remote API.

## Model provider
- It must explicitly permit adult sexual content in its ToS. Claude/Anthropic does not, so it can't be used here.
- Candidates are hosted open-weights endpoints or aggregators that list permissive models. Verify each ToS yourself.
- Later option: rent serverless GPU and self-host an open-weights model, using the same trait.

## Features
1. **Accounts:** email + password (argon2) or magic link. Sessions via httpOnly cookie.
2. **Age gate:** 18+ self-attestation at signup, stored with a timestamp. Consider real verification before any public launch (legal requirements vary by jurisdiction).
3. **Explicit opt-in:** the user turns on adult mode in settings. Default is off, and the bot stays SFW until then.
4. **No fixed persona:** the user creates and edits personas (name, personality, style, boundaries). Each conversation uses one.
5. **Memory across sessions:**
   - Full message history per conversation.
   - Per-user "memory facts" (preferences, names, boundaries), extracted periodically by the model and editable or deletable by the user.
   - A rolling summary of old messages keeps the context window small.
6. **Controls:** stop word or button that ends the scene, reset a conversation, delete all data.

## Safety (non-negotiable)
- Hard block on anything involving minors, non-consent, or real people, enforced by both an input/output classifier and the system prompt.
- Persona and user text can't override the safety layer.
- Rate limits per account. Don't log message content to third-party analytics.
- Privacy: messages are sensitive. Encrypt at rest where practical, and give users full export and delete.

## Layout
```
filth-bot/
  specs/
  backend/       # Python (FastAPI)
    app/{main,auth,db,memory,safety}.py
    app/model/{base,openai_compat}.py
  web/           # Vite + React + TS
  .env.example   # MODEL_BASE_URL, MODEL_NAME, MODEL_API_KEY, DATABASE_URL
```

## Milestones
1. Server skeleton + SQLite schema + auth + age gate.
2. `/chat` streaming endpoint with the model interface, tested against any provider.
3. Web UI: login, chat, persona editor.
4. Memory: history, summaries, facts.
5. Safety layer and user controls.

## Open questions
- Which model provider (decide after checking ToS and pricing)?
- Hosting target for the Rust server?
- Is this private/personal use or a public product? Public means age verification and legal review come first.
