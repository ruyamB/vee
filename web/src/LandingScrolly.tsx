import { lazy, Suspense, useState } from 'react'
import { KINDS } from './kinds'
import { useChapter } from './useChapter'

const MemoryScene = lazy(() => import('./MemoryScene'))

const CHAPTERS = [
  {
    title: 'you say it.',
    body: "Every message you send becomes a point: a list of numbers that captures what you meant, not the words you used. 'my interview is friday' and 'big day on friday' land in nearly the same place.",
  },
  {
    title: 'meaning has a place.',
    body: "Notes about the same thing end up close together. 'interview friday' sits beside 'nervous', and far from 'dog: biscuit'. That map is a vector database, and every note she keeps is a point on it.",
  },
  {
    title: "she finds what's close.",
    body: "When you text her, your message is dropped into the map and she reaches for its nearest neighbours. Not everything she knows about you, just the few notes that matter right now. The rest stays quiet.",
  },
  {
    title: 'five kinds of memory.',
    body: "She keeps them in separate layers, so a joke from Tuesday never gets filed as a fact about you.",
    legend: true,
  },
  {
    title: 'she learns your taste.',
    body: "One layer tracks what lands: the teasing you answer, the pace you like, the lines that go nowhere. It's a direction in the map. She reads those notes before she writes, which is how she gets better at you.",
  },
  {
    title: 'you hold the eraser.',
    body: "Forget a note and its point is deleted from the map, not hidden. She can't find it again, because it isn't there.",
    forget: true,
  },
] as const

export function Scrolly() {
  const { chapter, bind } = useChapter()
  const [forgotten, setForgotten] = useState(false)

  return (
    <section className="story" id="story" aria-label="How her memory works">
      <div className="story-stage">
        <Suspense fallback={null}><MemoryScene chapter={chapter} forgotten={forgotten} /></Suspense>
        <ol className="story-dots" aria-hidden="true">
          {CHAPTERS.map((c, i) => <li key={c.title} className={i === chapter ? 'on' : ''}><span>{c.title}</span></li>)}
        </ol>
      </div>
      <div className="story-chapters">
        {CHAPTERS.map((c, i) => (
          <article key={c.title} {...bind(i)} className={i === chapter ? 'on' : ''}>
            <div className="story-card">
              <h2 className="lp-h">{c.title}</h2>
              <p>{c.body}</p>
              {'legend' in c && (
                <ul className="story-legend">
                  {KINDS.map((k) => <li key={k.id}><i style={{ background: k.color }} />{k.label}</li>)}
                </ul>
              )}
              {'forget' in c && (
                <button className="lp-chip" onClick={() => setForgotten((f) => !f)}>
                  {forgotten ? 'bring it back (demo)' : 'forget one note'}
                </button>
              )}
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}
