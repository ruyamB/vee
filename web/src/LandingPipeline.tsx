import { lazy, Suspense } from 'react'
import { useChapter } from './useChapter'

const PipelineScene = lazy(() => import('./PipelineScene'))

const STEPS = [
  { title: 'you send.', body: 'A message, however messy. Typos, three texts in a row, all of it goes in as one turn.' },
  { title: 'checked.', body: 'Pattern checks first, then a model check. Prompt tricks, attempts to read her instructions, and signs you might be under 18 stop here. She never sees them.' },
  { title: 'recalled.', body: 'Your message is matched against her notes by meaning, and the nearest few come along. Not everything she knows about you, only what matters now.' },
  { title: 'she writes.', body: 'A language model writes the reply in her voice, one token at a time, with those notes in front of it.' },
  { title: 'checked again.', body: 'Her reply gets the same scrutiny before you see it. Leaked instructions, secrets, or anything out of character gets replaced.' },
  { title: 'learned.', body: "What's worth keeping becomes a note, filed in the right layer. You can read it, and you can delete it." },
] as const

export function Pipeline() {
  const { chapter, bind } = useChapter()
  return (
    <section className="story pipeline" id="how" aria-label="How a message becomes a reply">
      <div className="story-intro">
        <h2 className="lp-h">six steps between your message and her reply.</h2>
        <p className="lp-sub">The flirting is the model. The checks around it are what keep it safe to be honest with her.</p>
      </div>
      <div className="story-stage">
        <Suspense fallback={null}><PipelineScene chapter={chapter} /></Suspense>
        <ol className="story-dots" aria-hidden="true">
          {STEPS.map((s, i) => <li key={s.title} className={i === chapter ? 'on' : ''}><span>{i + 1}. {s.title}</span></li>)}
        </ol>
      </div>
      <div className="story-chapters">
        {STEPS.map((s, i) => (
          <article key={s.title} {...bind(i)} className={i === chapter ? 'on' : ''}>
            <div className="story-card">
              <span className="step-no" aria-hidden="true">{i + 1} / {STEPS.length}</span>
              <h3 className="lp-h">{s.title}</h3>
              <p>{s.body}</p>
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}
