import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { KINDS } from './kinds'

type Target = {
  reveal: number; layer: number; color: number; find: number; taste: number; dim: number
  cam: [number, number, number]; look: [number, number, number]; query: number
}
// One target per chapter. The scene eases toward whichever chapter is on screen.
const CHAPTERS: Target[] = [
  { reveal: 0, layer: 0, color: 0, find: 0, taste: 0, dim: 1, cam: [0, 0.3, 7.5], look: [0, 0, 0], query: 1 },
  { reveal: 1, layer: 0, color: 0, find: 0, taste: 0, dim: 1, cam: [0.6, 0.7, 6.4], look: [0, 0, 0], query: 0.6 },
  { reveal: 1, layer: 0, color: 0, find: 1, taste: 0, dim: 0.14, cam: [1.8, 0.9, 4.4], look: [0.5, 0.2, 0.2], query: 1 },
  { reveal: 1, layer: 1, color: 1, find: 0, taste: 0, dim: 1, cam: [5.6, 2.2, 8.4], look: [0, 0, 0], query: 0 },
  { reveal: 1, layer: 1, color: 1, find: 0, taste: 1, dim: 0.16, cam: [3.4, 1.6, 4.8], look: [0, 0.8, 0], query: 0 },
  { reveal: 1, layer: 1, color: 1, find: 0, taste: 0, dim: 1, cam: [0.2, 1.8, 9], look: [0, 0, 0], query: 0 },
]
const GAP = 1.15
const N = 520
const FORGET = 7 // the style-layer point that gets erased in the last chapter

function rng(seed: number) {
  return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}

export default function MemoryScene({ chapter, forgotten }: { chapter: number; forgotten: boolean }) {
  const host = useRef<HTMLDivElement>(null)
  const live = useRef({ chapter, forgotten })
  live.current = { chapter, forgotten }

  useEffect(() => {
    const el = host.current!
    let renderer: THREE.WebGLRenderer
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' }) }
    catch { return }
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    el.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100)
    const world = new THREE.Group()
    scene.add(world)

    // --- the points: where each sits in the meaning map (cloud) and on its own layer (layers)
    const r = rng(11)
    const gauss = () => (r() + r() + r() - 1.5) * 0.8
    const centers = KINDS.map((_, k) => {
      const a = (k / 5) * Math.PI * 2 + 0.4
      return new THREE.Vector3(Math.cos(a) * 1.9, Math.sin(k * 1.7) * 0.9, Math.sin(a) * 1.9)
    })
    const kind = new Uint8Array(N), cloud = new Float32Array(N * 3), layer = new Float32Array(N * 3)
    const sub = KINDS.map((_, k) => [0, 1, 2].map(() => centers[k].clone().add(new THREE.Vector3(gauss(), gauss(), gauss()).multiplyScalar(1.1))))
    for (let i = 0; i < N; i++) {
      const k = i % 5
      kind[i] = k
      const c = sub[k][Math.floor(r() * 3)]
      const x = c.x + gauss() * 0.7, y = c.y + gauss() * 0.7, z = c.z + gauss() * 0.7
      cloud.set([x, y, z], i * 3)
      layer.set([x * 0.95, (k - 2) * GAP + gauss() * 0.06, z * 0.95], i * 3)
    }
    // The message she's looking up sits inside the "narrative" cloud; its nearest notes are what she recalls.
    const anchor = new THREE.Vector3().fromArray(cloud, 2 * 3)
    const query = anchor.clone().add(new THREE.Vector3(0.12, 0.1, 0.1))
    const nearest = Array.from({ length: N }, (_, i) => i)
      .map((i) => ({ i, d: query.distanceToSquared(new THREE.Vector3().fromArray(cloud, i * 3)) }))
      .sort((a, b) => a.d - b.d).slice(0, 7).map((x) => x.i)
    const near = new Set(nearest)

    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3), size = new Float32Array(N), alpha = new Float32Array(N)
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
    geo.setAttribute('aColor', new THREE.BufferAttribute(col, 3))
    geo.setAttribute('aSize', new THREE.BufferAttribute(size, 1))
    geo.setAttribute('aAlpha', new THREE.BufferAttribute(alpha, 1))
    const mat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uScale: { value: 1000 * renderer.getPixelRatio() } },
      vertexShader: `attribute vec3 aColor; attribute float aSize; attribute float aAlpha; varying vec3 vC; varying float vA; uniform float uScale;
        void main(){ vC=aColor; vA=aAlpha; vec4 mv=modelViewMatrix*vec4(position,1.); gl_PointSize=aSize*uScale/-mv.z; gl_Position=projectionMatrix*mv; }`,
      fragmentShader: `varying vec3 vC; varying float vA;
        void main(){ float d=length(gl_PointCoord-.5); if(d>.5) discard; float a=smoothstep(.5,.05,d); gl_FragColor=vec4(vC, a*vA); }`,
    })
    world.add(new THREE.Points(geo, mat))

    // the message itself
    const qGeo = new THREE.BufferGeometry()
    qGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(3), 3))
    qGeo.setAttribute('aColor', new THREE.BufferAttribute(new Float32Array([1, 0.95, 0.88]), 3))
    qGeo.setAttribute('aSize', new THREE.BufferAttribute(new Float32Array([0.14]), 1))
    qGeo.setAttribute('aAlpha', new THREE.BufferAttribute(new Float32Array([1]), 1))
    const qPts = new THREE.Points(qGeo, mat)
    world.add(qPts)
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.9, 0.94, 64), new THREE.MeshBasicMaterial({ color: '#ff7a59', transparent: true, depthWrite: false, side: THREE.DoubleSide }))
    scene.add(ring) // outside the rotating map, so it always faces the camera

    // lines from the message to the notes she recalls
    const lineGeo = new THREE.BufferGeometry()
    lineGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(nearest.length * 6), 3))
    const lines = new THREE.LineSegments(lineGeo, new THREE.LineBasicMaterial({ color: '#ff7a59', transparent: true, opacity: 0, depthWrite: false }))
    world.add(lines)

    // five layers
    const planes: THREE.Mesh[] = [], edges: THREE.LineSegments[] = []
    KINDS.forEach((k, i) => {
      const g = new THREE.PlaneGeometry(4.8, 4.8)
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: k.color, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }))
      m.rotation.x = -Math.PI / 2
      const e = new THREE.LineSegments(new THREE.EdgesGeometry(g), new THREE.LineBasicMaterial({ color: k.color, transparent: true, opacity: 0 }))
      e.rotation.x = -Math.PI / 2
      m.position.y = e.position.y = (i - 2) * GAP - 0.06
      world.add(m, e); planes.push(m); edges.push(e)
    })

    // taste: a direction from the middle of the map toward the "what works on you" layer
    const styleMid = new THREE.Vector3()
    for (let i = 0; i < N; i++) if (kind[i] === 3) styleMid.add(new THREE.Vector3().fromArray(layer, i * 3))
    styleMid.divideScalar(N / 5)
    const dir = styleMid.clone().sub(new THREE.Vector3(0, -0.2, 0))
    const arrow = new THREE.ArrowHelper(dir.clone().normalize(), new THREE.Vector3(0, -0.2, 0), dir.length(), 0xb58cff, 0.32, 0.18)
    ;[arrow.line.material, arrow.cone.material].forEach((m) => { (m as THREE.Material).transparent = true; (m as THREE.Material).opacity = 0 })
    world.add(arrow)

    // --- state eased toward the chapter's target
    // the recall chapter frames the message itself, wherever it sits in the map
    const qr = Math.hypot(query.x, query.z), face = -Math.atan2(query.x, query.z)
    const chapters = CHAPTERS.map((c, i) => i === 2 ? { ...c, cam: [0, query.y + 0.5, qr + 3.6] as [number, number, number], look: [0.7, query.y, qr] as [number, number, number] } : c)
    const cur = { ...chapters[0], cam: [...chapters[0].cam], look: [...chapters[0].look] } as Target & { forget: number }
    cur.forget = 0
    const lookAt = new THREE.Vector3(...cur.look)
    const tmp = new THREE.Vector3(), c = new THREE.Color()
    const kc = KINDS.map((k) => new THREE.Color(k.color))
    const neutral = new THREE.Color('#d9cfc6')
    let visible = true, raf = 0, last = performance.now(), t = 0

    function size_() {
      const w = el.clientWidth || 1, h = el.clientHeight || 1
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix()
      // on a tall phone screen, back the camera off so the map still fits
      camera.zoom = w / h < 0.8 ? 0.62 : 1; camera.updateProjectionMatrix()
    }
    size_()
    const ro = new ResizeObserver(size_); ro.observe(el)
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) loop() }); io.observe(el)
    let px = 0, py = 0
    const move = (e: PointerEvent) => { px = (e.clientX / innerWidth - 0.5); py = (e.clientY / innerHeight - 0.5) }
    addEventListener('pointermove', move)

    function frame(dt: number) {
      const tg = chapters[live.current.chapter] ?? chapters[0]
      const k = still ? 1 : 1 - Math.exp(-dt * 2.6)
      for (const key of ['reveal', 'layer', 'color', 'find', 'taste', 'dim', 'query'] as const) cur[key] += (tg[key] - cur[key]) * k
      for (let i = 0; i < 3; i++) { cur.cam[i] += (tg.cam[i] - cur.cam[i]) * k; cur.look[i] += (tg.look[i] - cur.look[i]) * k }
      cur.forget += ((live.current.forgotten ? 1 : 0) - cur.forget) * (still ? 1 : 1 - Math.exp(-dt * 4))
      t += dt

      const auto = still ? 0.5 : (t * 0.07) % (Math.PI * 2)
      let diff = face - auto; diff = Math.atan2(Math.sin(diff), Math.cos(diff))
      world.rotation.y = auto + diff * cur.find
      world.position.x += ((camera.aspect > 1.2 ? 1.5 : 0) - world.position.x) * (still ? 1 : 0.08)
      world.rotation.x = py * 0.12 * (1 - cur.find)
      camera.position.set(cur.cam[0] + px * 0.5, cur.cam[1], cur.cam[2])
      lookAt.set(cur.look[0], cur.look[1], cur.look[2]); camera.lookAt(lookAt)

      const style = 3
      for (let i = 0; i < N; i++) {
        const j = i * 3
        pos[j] = cloud[j] + (layer[j] - cloud[j]) * cur.layer
        pos[j + 1] = cloud[j + 1] + (layer[j + 1] - cloud[j + 1]) * cur.layer
        pos[j + 2] = cloud[j + 2] + (layer[j + 2] - cloud[j + 2]) * cur.layer
        c.copy(neutral).lerp(kc[kind[i]], cur.color)
        col[j] = c.r; col[j + 1] = c.g; col[j + 2] = c.b
        const focus = near.has(i) ? cur.find : kind[i] === style ? cur.taste : 0
        const base = 0.05 + 0.02 * Math.sin(t * 1.2 + i)
        size[i] = base + focus * 0.09
        let a = cur.reveal * (cur.dim + (1 - cur.dim) * focus)
        if (kind[i] === style && cur.taste > 0.01) a = cur.reveal * (cur.dim + (1 - cur.dim) * cur.taste)
        alpha[i] = a * 0.85 + focus * 0.15
      }
      // the erased note: a style-layer point shrinks to nothing
      const gone = style + 5 * FORGET
      size[gone] *= 1 - cur.forget; alpha[gone] *= 1 - cur.forget
      for (const name of ['position', 'aColor', 'aSize', 'aAlpha'] as const) geo.attributes[name].needsUpdate = true

      qPts.position.copy(query)
      ;(qGeo.attributes.aAlpha as THREE.BufferAttribute).setX(0, cur.query)
      qGeo.attributes.aAlpha.needsUpdate = true
      ring.position.copy(world.localToWorld(query.clone()))
      ring.quaternion.copy(camera.quaternion)
      const pulse = still ? 0.5 : (t % 2) / 2
      ring.scale.setScalar(0.15 + pulse * 1.1 + cur.find * 0.3)
      ;(ring.material as THREE.MeshBasicMaterial).opacity = cur.query * (1 - pulse) * 0.7

      const lp = lineGeo.attributes.position as THREE.BufferAttribute
      nearest.forEach((n, i) => {
        tmp.fromArray(pos, n * 3)
        lp.setXYZ(i * 2, query.x, query.y, query.z); lp.setXYZ(i * 2 + 1, tmp.x, tmp.y, tmp.z)
      })
      lp.needsUpdate = true
      ;(lines.material as THREE.LineBasicMaterial).opacity = cur.find * 0.7 * (1 - cur.layer)

      planes.forEach((p, i) => {
        ;(p.material as THREE.MeshBasicMaterial).opacity = cur.layer * (cur.taste > 0.5 && i !== style ? 0.015 : 0.06)
        ;(edges[i].material as THREE.LineBasicMaterial).opacity = cur.layer * (cur.taste > 0.5 && i !== style ? 0.1 : 0.45)
      })
      const pulseT = still ? 1 : 0.75 + 0.25 * Math.sin(t * 2.4)
      ;[arrow.line.material, arrow.cone.material].forEach((m) => { (m as THREE.Material).opacity = cur.taste * pulseT })
      renderer.render(scene, camera)
    }
    function loop() {
      cancelAnimationFrame(raf)
      const now = performance.now(); const dt = Math.min(0.05, (now - last) / 1000); last = now
      frame(dt)
      if (visible && !still) raf = requestAnimationFrame(loop)
    }
    last = performance.now(); loop()
    // reduced motion renders on demand
    let poll = 0
    if (still) poll = window.setInterval(() => frame(0.016), 250)

    return () => {
      cancelAnimationFrame(raf); clearInterval(poll); ro.disconnect(); io.disconnect(); removeEventListener('pointermove', move)
      geo.dispose(); qGeo.dispose(); lineGeo.dispose(); mat.dispose(); renderer.dispose(); renderer.domElement.remove()
    }
  }, [])

  return <div className="scene-host" ref={host} aria-hidden="true" />
}
