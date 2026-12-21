import { useEffect, useState } from 'react'

type Go = (m: 'login' | 'signup') => void

const NOTES = ['dog: biscuit. hates the vet.', "interview on friday. nervous, won't admit it", 'monday meetings are a personal insult']

export function WhatItDoes() {
  const [gone, setGone] = useState<Set<number>>(new Set())
  return (
    <section className="lp-what" id="what">
      <h2 className="lp-h">what she actually does.</h2>
      <div className="lp-rows">
        <article>
          <h3>she asks first.</h3>
          <p>Six questions before the first message. Her personality, her pace and her limits are written from your answers, so you're not getting everyone's Vee. You're getting yours.</p>
        </article>
        <article>
          <h3>she remembers you.</h3>
          <p>Your dog, your boss, the thing you keep saying isn't a big deal. She keeps notes and uses them days later. Open the list whenever you like. Anything you delete, she forgets.</p>
          <ul className="lp-mem">
            {NOTES.map((n, i) => (
              <li key={n} data-gone={gone.has(i)}>
                <span>{gone.has(i) ? 'gone. actually gone.' : n}</span>
                {!gone.has(i) && <button className="lp-link" onClick={() => setGone(new Set(gone).add(i))} aria-label={`Forget: ${n}`}>forget</button>}
              </li>
            ))}
          </ul>
        </article>
        <article>
          <h3>she stops when you say red.</h3>
          <p>One word, any time. The scene ends. No pushback, no guilt, no "are you sure". Try it in the chat up there.</p>
        </article>
        <article>
          <h3>it stays between you two.</h3>
          <p>Messages are encrypted before they're stored. Export the whole chat, clear it, or wipe her memory of you whenever you want. It's your conversation.</p>
        </article>
      </div>
    </section>
  )
}

// ---- footer -----------------------------------------------------------------------------------

export function Footer({ go }: { go: Go }) {
  const [t, setT] = useState(() => new Date())
  useEffect(() => { const i = window.setInterval(() => setT(new Date()), 30000); return () => window.clearInterval(i) }, [])
  const h = t.getHours()
  const time = `${h % 12 || 12}:${String(t.getMinutes()).padStart(2, '0')} ${h < 12 ? 'am' : 'pm'}`
  return (
    <footer className="lp-foot">
      <div className="foot-cta">
        <h2>go on. she's awake.</h2>
        <button className="lp-cta" onClick={() => go('signup')}>Meet her</button>
      </div>
      <div className="foot-cols">
        <div>
          <h4>Vee</h4>
          <a href="#what">what she does</a>
          <a href="#how">how she works</a>
        </div>
        <div>
          <h4>Account</h4>
          <button className="lp-link" onClick={() => go('signup')}>Create account</button>
          <button className="lp-link" onClick={() => go('login')}>Log in</button>
        </div>
        <div>
          <h4>The rules</h4>
          <span>18+ only. No exceptions.</span>
          <span>Vee is an AI and will say so if you ask.</span>
          <span>Type <b>red</b> and it stops.</span>
        </div>
      </div>
      <p className="foot-word" aria-hidden="true">filth-bot</p>
      <p className="foot-fine">
        <span>It's {time} where you are. She's still up.</span>
        <span>For adults. Vee stays in character and talks as if she's human; she isn't.</span>
      </p>
    </footer>
  )
}
