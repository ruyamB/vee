import { useEffect, useRef } from 'react'
import * as THREE from 'three'

// Six stations on a track. The message travels along it; the camera follows.
const X = (i: number) => (i - 2.5) * 3.2
const CORAL = new THREE.Color('#ff7a59'), CREAM = new THREE.Color('#f3e9dd'), DIM = new THREE.Color('#9a8f86')

function rng(seed: number) {
  return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}

function pointMaterial(scale: number) {
  return new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uScale: { value: scale } },
    vertexShader: `attribute vec3 aColor; attribute float aSize; attribute float aAlpha; varying vec3 vC; varying float vA; uniform float uScale;
      void main(){ vC=aColor; vA=aAlpha; vec4 mv=modelViewMatrix*vec4(position,1.); gl_PointSize=aSize*uScale/-mv.z; gl_Position=projectionMatrix*mv; }`,
    fragmentShader: `varying vec3 vC; varying float vA;
      void main(){ float d=length(gl_PointCoord-.5); if(d>.5) discard; gl_FragColor=vec4(vC, smoothstep(.5,.05,d)*vA); }`,
  })
}

function points(n: number, mat: THREE.ShaderMaterial) {
  const pos = new Float32Array(n * 3), col = new Float32Array(n * 3), size = new Float32Array(n), alpha = new Float32Array(n)
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('aColor', new THREE.BufferAttribute(col, 3))
  g.setAttribute('aSize', new THREE.BufferAttribute(size, 1)); g.setAttribute('aAlpha', new THREE.BufferAttribute(alpha, 1))
  const o = new THREE.Points(g, mat)
  o.frustumCulled = false
  return { o, g, pos, col, size, alpha, touch: () => { for (const k of ['position', 'aColor', 'aSize', 'aAlpha']) g.attributes[k].needsUpdate = true } }
}

function cluster(seed: number, n: number, radius: number) {
  const r = rng(seed)
  return Array.from({ length: n }, () => {
    const v = new THREE.Vector3(r() - 0.5, r() - 0.5, r() - 0.5).normalize().multiplyScalar(radius * Math.cbrt(r()))
    return v.setY(v.y * 0.8)
  })
}

export default function PipelineScene({ chapter }: { chapter: number }) {
  const host = useRef<HTMLDivElement>(null)
  const live = useRef(chapter)
  live.current = chapter

  useEffect(() => {
    const el = host.current!
    let renderer: THREE.WebGLRenderer
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' }) } catch { return }
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    el.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100)
    const mat = pointMaterial(1000 * renderer.getPixelRatio())
    const disposables: { dispose(): void }[] = [mat]

    // the track and its six stops
    const trackGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(X(0) - 4, -1.05, 0), new THREE.Vector3(X(5) + 4, -1.05, 0)])
    const track = new THREE.Line(trackGeo, new THREE.LineBasicMaterial({ color: '#4a3f38', transparent: true, opacity: 0.8 }))
    scene.add(track); disposables.push(trackGeo)
    const stops = points(6, mat)
    for (let i = 0; i < 6; i++) { stops.pos.set([X(i), -1.05, 0], i * 3); stops.col.set([CORAL.r, CORAL.g, CORAL.b], i * 3); stops.size[i] = 0.07 }
    scene.add(stops.o)

    const group = (i: number) => { const g = new THREE.Group(); g.position.x = X(i); scene.add(g); return g }
    const fades: ((a: number, t: number) => void)[] = [] // one per station: update with its activity 0..1

    // 0: the message, as a bubble
    {
      const g = group(0)
      const bubble = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.4, 0.06), new THREE.MeshBasicMaterial({ color: CORAL, transparent: true }))
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.95, 0.98, 64), new THREE.MeshBasicMaterial({ color: CORAL, transparent: true, depthWrite: false }))
      bubble.position.set(0, 0.8, 0); g.add(bubble, ring); disposables.push(bubble.geometry, ring.geometry)
      fades[0] = (a, t) => {
        ;(bubble.material as THREE.MeshBasicMaterial).opacity = 0.25 + 0.7 * a
        const p = still ? 0.5 : (t % 2) / 2
        ring.scale.setScalar(0.3 + p * 1.1); ;(ring.material as THREE.MeshBasicMaterial).opacity = a * (1 - p) * 0.8
      }
    }

    // 1 and 4: a gate the message must pass through
    const gate = (i: number, tint: THREE.Color) => {
      const g = group(i)
      const rings = [-0.35, 0.35].map((x) => {
        const m = new THREE.Mesh(new THREE.TorusGeometry(0.8, 0.018, 8, 72), new THREE.MeshBasicMaterial({ color: tint, transparent: true }))
        m.rotation.y = Math.PI / 2; m.position.x = x; g.add(m); disposables.push(m.geometry); return m
      })
      const scan = new THREE.Mesh(new THREE.PlaneGeometry(1.6, 1.6), new THREE.MeshBasicMaterial({ color: tint, transparent: true, blending: THREE.AdditiveBlending, side: THREE.DoubleSide, depthWrite: false }))
      scan.rotation.y = Math.PI / 2; g.add(scan); disposables.push(scan.geometry)
      const lamps = [0, 1, 2].map((k) => {
        const m = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 12), new THREE.MeshBasicMaterial({ color: tint, transparent: true }))
        m.position.set(0, -1.25, (k - 1) * 0.3); g.add(m); disposables.push(m.geometry); return m
      })
      fades[i] = (a, t) => {
        rings.forEach((m) => { (m.material as THREE.MeshBasicMaterial).opacity = 0.2 + 0.6 * a })
        scan.position.x = Math.sin(still ? 1 : t * 2.2) * 0.35
        ;(scan.material as THREE.MeshBasicMaterial).opacity = a * (0.1 + 0.12 * Math.abs(Math.sin(t * 2.2)))
        lamps.forEach((m, k) => { (m.material as THREE.MeshBasicMaterial).opacity = 0.2 + 0.8 * a * (still ? 1 : Math.min(1, Math.max(0, ((t * 0.9) % 3) - k * 0.6))) })
      }
    }
    gate(1, CORAL); gate(4, CREAM)

    // 2: recall. A small map; the nearest notes light up and tie back to the message.
    {
      const g = group(2), pts = points(70, mat), spots = cluster(5, 70, 1.35)
      const order = spots.map((v, i) => ({ i, d: v.distanceToSquared(new THREE.Vector3(0.1, 0.1, 0.1)) })).sort((a, b) => a.d - b.d)
      const near = order.slice(0, 4).map((x) => x.i), nearSet = new Set(near)
      spots.forEach((v, i) => pts.pos.set([v.x, v.y + 0.15, v.z], i * 3))
      const lg = new THREE.BufferGeometry(); lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(near.length * 6), 3))
      const lines = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: CORAL, transparent: true, opacity: 0 }))
      near.forEach((n, k) => { lg.attributes.position.setXYZ(k * 2, 0, 0, 0); lg.attributes.position.setXYZ(k * 2 + 1, spots[n].x, spots[n].y + 0.15, spots[n].z) })
      g.add(pts.o, lines); disposables.push(pts.g, lg)
      fades[2] = (a, t) => {
        spots.forEach((_, i) => {
          const hit = nearSet.has(i), c = hit ? CORAL : DIM
          pts.col.set([c.r, c.g, c.b], i * 3)
          pts.size[i] = hit ? 0.1 + 0.03 * a : 0.045
          pts.alpha[i] = hit ? 0.35 + 0.65 * a : 0.15 + 0.3 * a
        })
        pts.touch(); g.rotation.y = still ? 0.6 : t * 0.25
        ;(lines.material as THREE.LineBasicMaterial).opacity = a * 0.85
      }
    }

    // 3: she writes. Tokens stream out of the message, one after another.
    {
      const g = group(3), M = 80, tok = points(M, mat)
      g.add(tok.o)
      fades[3] = (a, t) => {
        for (let k = 0; k < M; k++) {
          const ph = still ? k / M : (t * 0.55 + k / M) % 1
          tok.pos.set([-0.6 + ph * 2.6, 0.25 * Math.sin(ph * 9 + k) * 0.8 + 0.05, 0.2 * Math.cos(k)], k * 3)
          const c = ph < 0.5 ? CORAL : CREAM
          tok.col.set([c.r, c.g, c.b], k * 3)
          tok.size[k] = 0.05 + 0.02 * Math.sin(k)
          tok.alpha[k] = a * Math.sin(ph * Math.PI)
        }
        tok.touch()
      }
    }

    // 5: learned. A new note is born in a small map, with a ring to show it can be removed.
    {
      const g = group(5), pts = points(61, mat), spots = cluster(9, 60, 1.3)
      spots.forEach((v, i) => pts.pos.set([v.x, v.y + 0.15, v.z], i * 3))
      pts.pos.set([0.1, 0.3, 0.1], 60 * 3)
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.28, 0.3, 48), new THREE.MeshBasicMaterial({ color: CORAL, transparent: true, depthWrite: false, side: THREE.DoubleSide }))
      ring.position.set(0.1, 0.3, 0.1); g.add(pts.o, ring); disposables.push(pts.g, ring.geometry)
      fades[5] = (a, t) => {
        for (let i = 0; i < 60; i++) { pts.col.set([DIM.r, DIM.g, DIM.b], i * 3); pts.size[i] = 0.045; pts.alpha[i] = 0.2 + 0.3 * a }
        pts.col.set([CORAL.r, CORAL.g, CORAL.b], 60 * 3); pts.size[60] = 0.05 + 0.14 * a; pts.alpha[60] = a
        pts.touch(); g.rotation.y = still ? 0.6 : t * 0.2
        const p = still ? 0.5 : (t % 1.6) / 1.6
        ring.scale.setScalar(0.5 + p * 2); ;(ring.material as THREE.MeshBasicMaterial).opacity = a * (1 - p) * 0.9
        ring.quaternion.copy(camera.quaternion)
      }
    }

    // the message itself, riding the track
    const packet = points(1, mat)
    packet.col.set([CREAM.r, CREAM.g, CREAM.b], 0); packet.size[0] = 0.2; packet.alpha[0] = 1
    packet.pos.set([X(0), 0, 0], 0); scene.add(packet.o)

    const act = [0.2, 0.2, 0.2, 0.2, 0.2, 0.2]
    const look = new THREE.Vector3(X(0), 0, 0), cam = new THREE.Vector3(X(0), 0.9, 5.2), px = { x: X(0) }
    let visible = true, raf = 0, last = performance.now(), t = 0

    function resize() {
      const w = el.clientWidth || 1, h = el.clientHeight || 1
      renderer.setSize(w, h, false); camera.aspect = w / h
      camera.zoom = w / h < 0.8 ? 0.66 : 1; camera.updateProjectionMatrix()
    }
    resize()
    const ro = new ResizeObserver(resize); ro.observe(el)
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) loop() }); io.observe(el)

    function frame(dt: number) {
      const ch = live.current
      const k = still ? 1 : 1 - Math.exp(-dt * 3)
      t += dt
      for (let i = 0; i < 6; i++) { act[i] += ((i === ch ? 1 : i < ch ? 0.5 : 0.18) - act[i]) * k; fades[i](act[i], t) }

      px.x += (X(ch) - px.x) * (still ? 1 : 1 - Math.exp(-dt * 2.4))
      packet.pos.set([px.x, 0.05 + 0.04 * Math.sin(t * 3), 0], 0)
      packet.size[0] = ch === 3 ? 0.12 : 0.2
      packet.touch()

      const wide = camera.aspect > 1.2
      const tx = X(ch) - (wide ? 1.3 : 0), ty = camera.aspect < 0.8 ? -0.9 : 0
      look.x += (tx - look.x) * k; look.y += (ty - look.y) * k
      cam.x += (tx - cam.x) * k; cam.y = 0.9 + look.y * 0.5 + Math.sin(t * 0.4) * (still ? 0 : 0.08)
      camera.position.copy(cam); camera.lookAt(look.x + 0.4, look.y, 0)
      renderer.render(scene, camera)
    }
    function loop() {
      cancelAnimationFrame(raf)
      const now = performance.now(), dt = Math.min(0.05, (now - last) / 1000); last = now
      frame(dt)
      if (visible && !still) raf = requestAnimationFrame(loop)
    }
    last = performance.now(); loop()
    const poll = still ? window.setInterval(() => frame(0.016), 250) : 0

    return () => {
      cancelAnimationFrame(raf); clearInterval(poll); ro.disconnect(); io.disconnect()
      disposables.forEach((d) => d.dispose()); renderer.dispose(); renderer.domElement.remove()
    }
  }, [])

  return <div className="scene-host" ref={host} aria-hidden="true" />
}
