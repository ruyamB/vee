import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Account, lockText } from './Account'
import { Landing } from './Landing'
import { api, chat, type AccountInfo, type Fact, type Me, type Memory, type Msg, type Persona, type Step } from './api'

export function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [auth, setAuth] = useState<'login' | 'signup' | null>(null)
  const load = () => api<Me>('/me').then(setMe, () => setMe(null))
  useEffect(() => { load() }, [])
  if (me === undefined) return null
  if (me) return me.onboarded
    ? <Main me={me} reload={load} />
    : <Onboarding onDone={load} onLogout={async () => { await api('/logout', 'POST'); setAuth(null); load() }} />
  return auth
    ? <Auth mode={auth} setMode={setAuth} onDone={load} />
    : <Landing go={setAuth} />
}

function Auth({ mode, setMode, onDone }: {
  mode: 'login' | 'signup'; setMode: (m: 'login' | 'signup' | null) => void; onDone: () => void
}) {
  const signup = mode === 'signup'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [adult, setAdult] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(''); setBusy(true)
    try {
      await api(signup ? '/signup' : '/login', 'POST',
        signup ? { email, password, confirm_18_plus: adult } : { email, password })
      onDone()
    } catch (err) { setError((err as Error).message); setBusy(false) }
  }

  return (
    <div className="center">
      <form className="card" onSubmit={submit}>
        <button type="button" className="link back" onClick={() => setMode(null)}>← back</button>
        <span className="logo">filth-bot</span>
        <h1>{signup ? 'make it official.' : 'she kept your seat.'}</h1>
        <p className="dim">{signup ? 'Email, a password, and a promise that you\'re an adult.' : 'Log in and pick up where you left off.'}</p>
        <label>Email
          <input type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>Password
          <input type="password" required minLength={signup ? 8 : 1} value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </label>
        {signup && (
          <label className="row">
            <input type="checkbox" required checked={adult} onChange={(e) => setAdult(e.target.checked)} />
            I'm 18 or older, and I know Vee is an AI
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <button className="primary" disabled={busy}>{signup ? 'Create account' : 'Log in'}</button>
        <button type="button" className="link" onClick={() => { setMode(signup ? 'login' : 'signup'); setError('') }}>
          {signup ? 'I already have an account' : 'Create an account'}
        </button>
      </form>
    </div>
  )
}

function Onboarding({ onDone, onLogout }: { onDone: () => void; onLogout: () => void }) {
  const [step, setStep] = useState<Step | null>(null)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const started = useRef(false)

  async function run(fn: () => Promise<Step>) {
    setBusy(true); setError('')
    try {
      const next = await fn()
      if (next.done) return onDone()
      setStep(next); setDraft('')
    } catch (e) { setError((e as Error).message) }
    setBusy(false)
  }
  const fetchStep = () => run(() => api<Step>('/onboarding'))
  useEffect(() => {
    if (started.current) return
    started.current = true
    fetchStep()
  }, [])

  function answer(text: string) {
    const a = text.trim()
    if (!a || busy) return
    run(async () => {
      try { return await api<Step>('/onboarding', 'POST', { answer: a }) }
      catch (e) {
        // the answer may have been stored even if writing the next question failed
        setStep(null)
        throw e
      }
    })
  }

  const q = step && !step.done ? step : null
  return (
    <div className="center">
      <div className="card onboard">
        {q && <div className="progress">{Array.from({ length: q.total }, (_, i) => <i key={i} className={i < q.step ? 'on' : ''} />)}</div>}
        <div className="who"><span className="avatar small">V</span><span>Vee is getting to know you</span></div>
        {busy ? <div className="dots"><i /><i /><i /></div> : q ? (
          <div className="step" key={q.step}>
            <h1>{q.question}</h1>
            <div className="options">
              {q.options.map((o) => <button key={o} onClick={() => answer(o)}>{o}</button>)}
            </div>
            <form className="own" onSubmit={(e) => { e.preventDefault(); answer(draft) }}>
              <input maxLength={500} placeholder="or say it yourself" value={draft} onChange={(e) => setDraft(e.target.value)} />
              <button className="primary" disabled={!draft.trim()}>Next</button>
            </form>
            {q.step === q.total && <p className="hint">last one. After this her setup is locked in until you refresh your account data.</p>}
          </div>
        ) : null}
        {error && <><p className="error">{error}</p><button onClick={fetchStep}>Try again</button></>}
        <button className="link" onClick={onLogout}>Log out</button>
      </div>
    </div>
  )
}

function Main({ me, reload }: { me: Me; reload: () => void }) {
  const [personas, setPersonas] = useState<Persona[] | null>(null)
  const [active, setActive] = useState<string | null>(null)
  const [view, setView] = useState<'chat' | 'memory' | 'refresh' | 'account'>('chat')
  const [error, setError] = useState('')
  useEffect(() => {
    api<Persona[]>('/personas').then((ps) => {
      setPersonas(ps)
      setActive((ps.find((p) => p.name === 'Vee') ?? ps[0])?.id ?? null)
    }, (e) => setError(e.message))
  }, [])

  async function act(fn: () => Promise<unknown>) {
    setError('')
    try { await fn() } catch (e) { setError((e as Error).message) }
  }

  const persona = personas?.find((p) => p.id === active)
  return (
    <div className="layout">
      <aside>
        <span className="logo">filth-bot</span>
        <h2>Chats</h2>
        {personas?.map((p) => (
          <button key={p.id} className={view === 'chat' && p.id === active ? 'item on' : 'item'}
            onClick={() => { setActive(p.id); setView('chat') }}>
            <span className="avatar small">{p.name[0]}</span>{p.name}
          </button>
        ))}
        <h2>You</h2>
        <button className={view === 'account' ? 'item on' : 'item'} onClick={() => setView('account')}>Your account</button>
        <button className={view === 'memory' ? 'item on' : 'item'} onClick={() => setView('memory')}>What she knows</button>
        <button className={view === 'refresh' ? 'item on' : 'item'} onClick={() => setView('refresh')}>Refresh account data</button>
        <div className="bottom">
          {error && <p className="error">{error}</p>}
          <label className="row">
            <input type="checkbox" checked={me.adult_mode} onChange={(e) => {
              const enabled = e.target.checked
              act(async () => { await api('/settings/adult-mode', 'POST', { enabled }); reload() })
            }} />
            Adult mode
          </label>
          <button className="link who" onClick={() => setView('account')} title="Your account">{me.email}</button>
          <button onClick={() => act(async () => { await api('/logout', 'POST'); reload() })}>Log out</button>
        </div>
      </aside>
      <main>
        {view === 'account' && persona && <Account me={me} personaId={persona.id} name={persona.name} />}
        {view === 'memory' && <Facts />}
        {view === 'refresh' && <Refresh onDone={reload} />}
        {persona && (
          <div className="pane" hidden={view !== 'chat'}>
            <Chat key={persona.id} personaId={persona.id} name={persona.name} />
          </div>
        )}
      </main>
    </div>
  )
}

function Refresh({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    try { await api('/account/refresh', 'POST', { password }); onDone() }
    catch (err) { setError((err as Error).message) }
  }
  return (
    <form className="card page" onSubmit={submit}>
      <h1>refresh account data</h1>
      <p className="dim">Your preferences are locked in from onboarding. To change them, refresh your account data and answer her questions again.</p>
      <p className="warn">This permanently deletes your chats, everything she remembers about you, and your current setup. Your login stays.</p>
      <label>Enter your password to confirm
        <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      {error && <p className="error">{error}</p>}
      <div><button className="primary" disabled={!password}>Delete and start over</button></div>
    </form>
  )
}

const MEMORY_KINDS: [string, string][] = [
  ['active', 'going on right now'],
  ['relationship', 'you and her'],
  ['narrative', 'things that happened'],
  ['style', 'what works on you'],
  ['persona', "what she's told you about herself"],
]

function Facts() {
  const [facts, setFacts] = useState<Fact[]>([])
  const [memories, setMemories] = useState<Memory[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const load = () => Promise.all([api<Fact[]>('/facts'), api<Memory[]>('/memories')])
    .then(([f, m]) => { setFacts(f); setMemories(m) }, (e) => setError(e.message))
  useEffect(() => { load() }, [])

  async function act(fn: () => Promise<unknown>) {
    setError('')
    try { await fn(); await load() } catch (e) { setError((e as Error).message) }
  }
  return (
    <div className="card page">
      <h1>what she knows</h1>
      {!facts.length && !memories.length && <p className="dim">Nothing yet. She picks things up as you talk, or you can add them.</p>}
      {facts.length > 0 && <h2>facts</h2>}
      {facts.map((f) => (
        <div key={f.id} className="fact">
          <span>{f.content}</span>
          <button onClick={() => act(() => api(`/facts/${f.id}`, 'DELETE'))}>Forget</button>
        </div>
      ))}
      {MEMORY_KINDS.map(([kind, label]) => {
        const items = memories.filter((m) => m.kind === kind)
        return items.length > 0 && (
          <div key={kind}>
            <h2>{label}</h2>
            {items.map((m) => (
              <div key={m.id} className="fact">
                <span>{m.content}</span>
                <button onClick={() => act(() => api(`/memories/${m.id}`, 'DELETE'))}>Forget</button>
              </div>
            ))}
          </div>
        )
      })}
      <form className="own" onSubmit={(e) => {
        e.preventDefault()
        const content = draft.trim()
        if (content) act(async () => { await api('/facts', 'POST', { content }); setDraft('') })
      }}>
        <input maxLength={300} placeholder="Add something to remember" value={draft}
          onChange={(e) => setDraft(e.target.value)} />
        <button className="primary">Add</button>
      </form>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

// Messages sent in quick succession go to the server as one turn.
const MERGE_QUIET_MS = 2000
const MERGE_MAX_MS = 8000

function Chat({ personaId, name }: { personaId: string; name: string }) {
  const [messages, setMessages] = useState<Msg[]>([])
  const [draft, setDraft] = useState('')
  const [partial, setPartial] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const [pending, setPending] = useState<string[]>([])
  const queue = useRef<string[]>([])
  const timer = useRef<number | undefined>(undefined)
  const deadline = useRef(0)
  const end = useRef<HTMLDivElement>(null)
  const [lockedUntil, setLockedUntil] = useState(0)
  const [now, setNow] = useState(Date.now())
  const query = `?persona_id=${personaId}`
  const load = () => api<Msg[]>('/history' + query).then(setMessages, (e) => setNotice(e.message))
  useEffect(() => { load(); return () => { abort.current?.abort(); clearTimeout(timer.current) } }, [])
  useEffect(() => {
    api<AccountInfo>(`/account?persona_id=${personaId}&tz=${new Date().getTimezoneOffset()}`)
      .then((a) => { if (a.locked_for > 0) setLockedUntil(Date.now() + a.locked_for * 1000) }, () => {})
  }, [])
  useEffect(() => {
    if (lockedUntil <= Date.now()) return
    const t = window.setInterval(() => { setNow(Date.now()); if (Date.now() >= lockedUntil) setLockedUntil(0) }, 15000)
    return () => clearInterval(t)
  }, [lockedUntil])
  const lockedFor = lockedUntil > now - 1 ? Math.max(0, Math.ceil((lockedUntil - Date.now()) / 1000)) : 0
  useEffect(() => { end.current?.scrollIntoView() }, [messages, pending, partial, busy])

  async function wipe(keepMemories: boolean) {
    if (!confirm(keepMemories
      ? `Clear your messages with ${name}? She'll still remember what she's learned about you.`
      : `Delete your whole conversation with ${name}, and everything she remembers from it?`)) return
    try { await api('/history' + query + (keepMemories ? '&keep_memories=true' : ''), 'DELETE'); setMessages([]); setNotice('') }
    catch (e) { setNotice((e as Error).message) }
  }

  async function exportChat() {
    try {
      const res = await fetch('/api/history/export' + query + `&name=${encodeURIComponent(name)}&tz=${new Date().getTimezoneOffset()}`, { credentials: 'include' })
      if (!res.ok) throw new Error('couldn\'t export the chat')
      const url = URL.createObjectURL(await res.blob())
      const a = document.createElement('a')
      a.href = url
      const d = new Date(), p = (n: number) => String(n).padStart(2, '0')
      a.download = `${name} chat ${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}${p(d.getMinutes())}.txt`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) { setNotice((e as Error).message) }
  }

  function schedule() {
    clearTimeout(timer.current)
    timer.current = window.setTimeout(flush, Math.max(0, Math.min(MERGE_QUIET_MS, deadline.current - Date.now())))
  }

  function send() {
    const text = draft.trim()
    if (!text || busy) return
    setDraft(''); setNotice('')
    // The safeword never waits, and nothing queued goes with it.
    if (text.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase() === 'red') {
      clearTimeout(timer.current)
      queue.current = []; setPending([])
      deliver(text)
      return
    }
    if (!queue.current.length) deadline.current = Date.now() + MERGE_MAX_MS
    queue.current = [...queue.current, text]
    setPending(queue.current)
    schedule()
  }

  function flush() {
    clearTimeout(timer.current)
    const text = queue.current.join('\n').slice(0, 8000)
    queue.current = []; setPending([])
    if (text) deliver(text)
  }

  async function deliver(text: string) {
    const history: Msg[] = [...messages, { role: 'user', content: text }]
    setMessages(history); setBusy(true)
    const ctl = (abort.current = new AbortController())
    const undo = () => { setMessages(messages); setDraft((d) => (d ? text + '\n' + d : text)) }
    try {
      const res = await chat(text, personaId, ctl.signal, setPartial)
      if (res.kind === 'reply') setMessages([...history, { role: 'assistant', content: res.text }])
      else if (res.kind === 'locked') { undo(); setNow(Date.now()); setLockedUntil(Date.now() + res.seconds * 1000) }
      else { undo(); setNotice(res.text) }
    } catch (e) {
      undo()
      if (ctl.signal.aborted) load()
      else setNotice((e as Error).message)
    } finally { setPartial(''); setBusy(false) }
  }

  const shown: Msg[] = partial ? [...messages, { role: 'assistant', content: partial }]
    : pending.length ? [...messages, { role: 'user', content: pending.join('\n') }] : messages
  return (
    <>
      <header>
        <span className="avatar">{name[0]}</span>
        <div className="title">
          <strong>{name}</strong>
          <small>{busy ? 'typing…' : 'online'}</small>
        </div>
        <button disabled={!messages.length} onClick={exportChat}>Export</button>
        <button disabled={busy || pending.length > 0 || !messages.length} onClick={() => wipe(true)}>Clear chat</button>
        <button disabled={busy || pending.length > 0} onClick={() => wipe(false)}>Reset</button>
      </header>
      <div className="messages">
        <div className="column">
          {!shown.length && !busy && (
            <div className="empty"><span className="avatar large">{name[0]}</span><h3>{name}</h3><p>say something. she doesn't bite first.</p></div>
          )}
          {shown.map((m, i) => (
            <div key={i} className={`group ${m.role}${shown[i - 1]?.role === m.role ? ' cont' : ''}`}>
              {m.content.split(/\n+/).filter(Boolean).map((line, j) => <div key={j} className="msg">{line}</div>)}
            </div>
          ))}
          {busy && !partial && <div className="group assistant"><div className="msg dots"><i /><i /><i /></div></div>}
          <div ref={end} />
        </div>
      </div>
      {notice && <p className="error notice">{notice}</p>}
      {lockedFor > 0 && <p className="locked" role="status">{name} isn't talking to you right now. Back in {lockText(lockedFor)}.</p>}
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send() }}>
        <textarea rows={1} maxLength={8000} placeholder={lockedFor > 0 ? `${name.toLowerCase()} needs space…` : `message ${name.toLowerCase()}…`} value={draft} disabled={busy || lockedFor > 0}
          onChange={(e) => { setDraft(e.target.value); if (queue.current.length) schedule() }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() }
          }} />
        {busy
          ? <button type="button" onClick={() => abort.current?.abort()}>Stop</button>
          : <button className="primary" disabled={!draft.trim() || lockedFor > 0}>Send</button>}
      </form>
      <p className="safeword">18+ · {name} is an AI · type <b>red</b> to stop, any time</p>
    </>
  )
}
