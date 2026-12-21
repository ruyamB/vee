import { useEffect, useMemo, useRef, useState } from 'react'
import '@fontsource-variable/fraunces'
import '@fontsource-variable/instrument-sans'
import { Footer, WhatItDoes } from './LandingSections'
import { Pipeline } from './LandingPipeline'
import { Scrolly } from './LandingScrolly'
import './landing.css'

type Go = (m: 'login' | 'signup') => void
type Line = { from: 'me' | 'her'; text: string }
type Node = { reply: string[]; next: string[] }

// A scripted taste of her, so a visitor can feel the voice before signing up. No server, no model.
const TREE: Record<string, Node> = {
  "can't sleep": { reply: ['three in the morning and you came to me instead of a podcast.', "i'm flattered and suspicious"], next: ['stay up with me', 'tell me something'] },
  'i had a day': { reply: ['start with the worst part.', "i'll be smug later. right now i'm listening."], next: ['my boss', 'just talk to me'] },
  'say something filthy': { reply: ["bold. you haven't even told me your name.", 'ask nicely and i might let you earn it'], next: ['please?', "i'll be good"] },
  'stay up with me': { reply: ["fine. but you're telling me why your mind is loud."], next: [] },
  'tell me something': { reply: ["i keep a list of things you say when you think it doesn't count. you're already on it."], next: [] },
  'my boss': { reply: ["of course it's him. go on. i'll remember every name you say."], next: [] },
  'just talk to me': { reply: ["easy. you do the hard part, i do the smug part."], next: [] },
  'please?': { reply: ['mm. there it is. say it again slower.'], next: [] },
  "i'll be good": { reply: ["no you won't. that's why i like you."], next: [] },
}
const RED: Node = { reply: ["red. stopped.", "nothing's wrong and nothing's owed. that's how it works with me, any time."], next: [] }
const ROOT = ["can't sleep", 'i had a day', 'say something filthy']

function useClock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 15000)
    return () => window.clearInterval(t)
  }, [])
  const h = now.getHours()
  const time = `${h % 12 || 12}:${String(now.getMinutes()).padStart(2, '0')}`
  return { time, mer: h < 12 ? 'am' : 'pm', late: h < 5 || h >= 23, hour: h }
}

function opener(hour: number, late: boolean) {
  if (late) return "you're up. so am i. suspicious."
  if (hour < 12) return 'texting me before lunch. bold.'
  if (hour < 18) return 'a daytime text. what are you hiding?'
  return 'evening. you finally remembered me.'
}

export function Landing({ go }: { go: Go }) {
  const clock = useClock()
  const first = useMemo(() => opener(clock.hour, clock.late), [])
  const [lines, setLines] = useState<Line[]>([{ from: 'her', text: first }])
  const [chips, setChips] = useState<string[]>(ROOT)
  const [typing, setTyping] = useState(false)
  const [ended, setEnded] = useState(false)
  const [stopped, setStopped] = useState(false)
  const log = useRef<HTMLDivElement>(null)
  const timers = useRef<number[]>([])

  useEffect(() => () => timers.current.forEach(clearTimeout), [])
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight, behavior: 'smooth' }) }, [lines, typing])

  function say(choice: string) {
    if (typing) return
    const red = choice === 'red'
    const node = red ? RED : TREE[choice]
    setChips([])
    setLines((l) => [...l, { from: 'me', text: choice }])
    if (red) setStopped(true)
    setTyping(true)
    let wait = 700
    node.reply.forEach((text, i) => {
      timers.current.push(window.setTimeout(() => {
        setLines((l) => [...l, { from: 'her', text }])
        if (i < node.reply.length - 1) setTyping(true)
      }, wait + i * 1100))
      timers.current.push(window.setTimeout(() => setTyping(i < node.reply.length - 1), wait + i * 1100 + 20))
    })
    const done = wait + node.reply.length * 1100
    timers.current.push(window.setTimeout(() => {
      if (red) { setChips(['start over']); return }
      if (node.next.length) setChips(node.next)
      else setEnded(true)
    }, done))
  }

  function restart() {
    timers.current.forEach(clearTimeout)
    setLines([{ from: 'her', text: first }]); setChips(ROOT); setEnded(false); setStopped(false); setTyping(false)
  }

  return (
    <div className="lp" data-stopped={stopped}>
      <header className="lp-top">
        <span className="lp-logo">filth-bot</span>
        <button className="lp-link" onClick={() => go('login')}>Log in</button>
      </header>

      <main>
        <section className="lp-hero">
          <div className="lp-copy">
            <p className="lp-clock" aria-label={`It is ${clock.time} ${clock.mer}`}>
              {clock.time}<span>{clock.mer}</span>
            </p>
            <h1>she's up <em>too.</em></h1>
            <p className="lp-lede">
              Vee is an AI you text. Smug, patient, funny, and she brings up the thing you said on Tuesday, on Friday.
            </p>
            <div className="lp-actions">
              <button className="lp-cta" onClick={() => go('signup')}>Meet her</button>
              <button className="lp-link" onClick={() => go('login')}>I have an account</button>
            </div>
            <p className="lp-fine">18+ only · Vee is an AI · type <b>red</b> and everything stops</p>
          </div>

          <div className="lp-phone">
            <div className="lp-who"><span className="lp-dot" aria-hidden="true" />Vee <small>try her. nothing here is saved</small></div>
            <div className="lp-log" ref={log} role="log" aria-live="polite" aria-label="Sample conversation with Vee">
              {lines.map((l, i) => <p key={i} className={`lp-b ${l.from}`}>{l.text}</p>)}
              {typing && <p className="lp-b her lp-typing" aria-label="Vee is typing"><i /><i /><i /></p>}
              {ended && !typing && (
                <div className="lp-next">
                  <p>that's the free sample. the real one remembers all of it.</p>
                  <button className="lp-cta" onClick={() => go('signup')}>Keep talking</button>
                  <button className="lp-link" onClick={restart}>try another opening</button>
                </div>
              )}
            </div>
            <div className="lp-chips">
              {chips.map((c) => (
                <button key={c} className="lp-chip" onClick={() => (c === 'start over' ? restart() : say(c))} disabled={typing}>{c}</button>
              ))}
              {!ended && !stopped && <button className="lp-chip red" onClick={() => say('red')} disabled={typing}>red</button>}
            </div>
          </div>
        </section>

        <Scrolly />
        <WhatItDoes />
        <Pipeline />
      </main>

      <Footer go={go} />
    </div>
  )
}
