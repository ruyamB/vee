import { useEffect, useRef, useState } from 'react'

/** Which chapter is in the middle of the screen. Chapters are elements with data-i. */
export function useChapter() {
  const [chapter, setChapter] = useState(0)
  const refs = useRef<(HTMLElement | null)[]>([])
  useEffect(() => {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setChapter(Number((e.target as HTMLElement).dataset.i))
    }, { rootMargin: '-45% 0px -45% 0px' })
    refs.current.forEach((r) => r && io.observe(r))
    return () => io.disconnect()
  }, [])
  return { chapter, bind: (i: number) => ({ 'data-i': i, ref: (el: HTMLElement | null) => { refs.current[i] = el } }) }
}
