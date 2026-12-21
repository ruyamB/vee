export type Me = { id: string; email: string; adult_mode: boolean; onboarded: boolean }
export type Step = { done: true } | { done: false; step: number; total: number; question: string; options: string[] }
export type Fact = { id: number; content: string }
export type Memory = { id: string; kind: string; content: string }
export type Persona = { id: string; name: string }
export type Msg = { role: 'user' | 'assistant'; content: string }

export async function api<T = void>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const r = await fetch('/api' + path, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!r.ok) throw new Error(await errorText(r))
  return (r.status === 204 ? undefined : await r.json()) as T
}

async function errorText(r: Response) {
  const d = (await r.json().catch(() => null))?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((e) => e.msg).join('. ')
  return `request failed (${r.status})`
}

export type AccountInfo = {
  since: string; today: string; year: number
  days: Record<string, number>; total: number; active_days: number; streak: number; longest: number
  locked_for: number; in_scene: boolean
}

export type ChatResult = { kind: 'reply'; text: string } | { kind: 'blocked'; text: string }
  | { kind: 'locked'; text: string; seconds: number }

export async function chat(
  message: string, personaId: string | null, signal: AbortSignal, onText: (t: string) => void,
): Promise<ChatResult> {
  const r = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, persona_id: personaId, tz: new Date().getTimezoneOffset() }),
    signal,
  })
  if (!r.ok || !r.body) throw new Error(await errorText(r))
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = '', text = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) throw new Error('connection closed before the reply finished')
    buf += value
    let i
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const event = /^event: (.*)$/m.exec(block)?.[1]
      const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? '{}')
      if (event === 'token') onText((text += data.text))
      else if (event === 'done') return { kind: 'reply', text }
      else if (event === 'blocked') return { kind: 'blocked', text: data.message }
      else if (event === 'locked') return { kind: 'locked', text: data.message, seconds: data.seconds }
      else if (event === 'error') throw new Error(data.message)
    }
  }
}
