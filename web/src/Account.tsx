import { useEffect, useMemo, useState } from 'react'
import { api, type AccountInfo } from './api'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const iso = (d: Date) => d.toISOString().slice(0, 10)
const utc = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)) }
const level = (n: number) => (n <= 0 ? 0 : n < 5 ? 1 : n < 15 ? 2 : n < 30 ? 3 : 4)

type Cell = { day: string; n: number; hide: boolean }

function grid(year: number, since: string, today: string, days: Record<string, number>) {
  const first = utc(`${year}-01-01`)
  const begin = iso(first) < since ? utc(since) : first
  const end = utc(`${year}-12-31`)
  const start = new Date(begin); start.setUTCDate(start.getUTCDate() - start.getUTCDay())
  const weeks: Cell[][] = []
  const labels: { week: number; text: string }[] = []
  let lastMonth = -1
  for (let d = new Date(start); d <= end; ) {
    const week: Cell[] = []
    for (let i = 0; i < 7; i++, d.setUTCDate(d.getUTCDate() + 1)) {
      const day = iso(d)
      week.push({ day, n: days[day] ?? 0, hide: d < begin || d > end || day > today })
    }
    const real = week.filter((c) => !c.hide)
    if (real.length) {
      const m = utc(real[real.length - 1].day).getUTCMonth()
      if (m !== lastMonth) { labels.push({ week: weeks.length, text: MONTHS[m] }); lastMonth = m }
    }
    weeks.push(week)
  }
  return { weeks, labels }
}

export function lockText(seconds: number) {
  const h = Math.floor(seconds / 3600), m = Math.ceil((seconds % 3600) / 60)
  return h > 0 ? `${h}h ${m}m` : `${Math.max(1, m)}m`
}

export function Account({ me, personaId, name }: { me: { email: string }; personaId: string; name: string }) {
  const [year, setYear] = useState(0)
  const [info, setInfo] = useState<AccountInfo | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    setError('')
    api<AccountInfo>(`/account?persona_id=${personaId}&year=${year}&tz=${new Date().getTimezoneOffset()}`)
      .then((a) => { setInfo(a); if (!year) setYear(a.year) }, (e) => setError(e.message))
  }, [personaId, year])

  const g = useMemo(() => info && grid(info.year, info.since, info.today, info.days), [info])
  if (error) return <div className="card page account"><p className="error">{error}</p></div>
  if (!info || !g) return <div className="card page account"><p className="dim">loading…</p></div>

  const first = Number(info.since.slice(0, 4)), last = Number(info.today.slice(0, 4))
  const inYear = Object.values(info.days).reduce((a, b) => a + b, 0)

  return (
    <div className="card page account">
      <div>
        <h1>{me.email.split('@')[0]}</h1>
        <p className="dim">{me.email}</p>
      </div>

      {info.locked_for > 0 && <p className="warn">{name} isn't talking to you. Back in {lockText(info.locked_for)}.</p>}

      <section aria-label="Your messages per day">
        <div className="year-bar">
          <h2>{inYear.toLocaleString()} message{inYear === 1 ? '' : 's'} in {info.year}</h2>
          <div className="years">
            <button aria-label="Previous year" disabled={info.year <= first} onClick={() => setYear(info.year - 1)}>‹</button>
            <span>{info.year}</span>
            <button aria-label="Next year" disabled={info.year >= last} onClick={() => setYear(info.year + 1)}>›</button>
          </div>
        </div>
        <div className="heat-scroll">
          <div className="heat" style={{ ['--weeks' as string]: g.weeks.length, ['--cell' as string]: g.weeks.length <= 14 ? '20px' : '12px' }}>
            <div className="heat-months">
              {g.labels.map((l) => <span key={l.week} style={{ gridColumn: l.week + 1 }}>{l.text}</span>)}
            </div>
            <div className="heat-cells" role="grid">
              {g.weeks.map((w, wi) => w.map((c, di) => (
                <i key={c.day} role="gridcell" className={`cell l${level(c.n)}${c.hide ? ' hide' : ''}${c.day === info.today ? ' today' : ''}`}
                  style={{ gridColumn: wi + 1, gridRow: di + 1 }}
                  title={c.hide ? undefined : `${c.n} message${c.n === 1 ? '' : 's'} on ${c.day}`} />
              )))}
            </div>
          </div>
        </div>
        <div className="heat-foot">
          <span className="hint">Counting since Dec 2026.</span>
          <span className="legend" aria-hidden="true">less {[0, 1, 2, 3, 4].map((l) => <i key={l} className={`cell l${l}`} />)} more</span>
        </div>
      </section>

      <section className="stats" aria-label="Totals">
        <div><b>{info.total.toLocaleString()}</b><span>messages</span></div>
        <div><b>{info.active_days}</b><span>days written</span></div>
        <div><b>{info.streak}</b><span>day streak</span></div>
        <div><b>{info.longest}</b><span>longest streak</span></div>
      </section>
    </div>
  )
}
