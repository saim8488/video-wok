import { useEffect, useMemo, useRef, useState } from 'react'
import Icon from '../Icon'
import ProgressBar from '../ProgressBar'
import * as api from '../../lib/api'

const PLACEMENT_LABELS = {
  on: ['On it', 'Sits on the object, sized to it'],
  above: ['Above', 'Just over the top of it'],
  beside: ['Beside', 'Next to it, to the right'],
  fill: ['Cover it', 'Warped over the whole box, e.g. a screen or a sign'],
}

/**
 * Put an image on your video: the client's footage as it is, full length, with
 * an image stuck to something in it (`backend/brand/overlay.py`).
 *
 * Home's prompt can open this with the clip, the image and the object already
 * named, and the start card opens it with nothing chosen. Either way **the box
 * is drawn here, by the person**: the model never places one, because a wrong
 * box is an image sliding off the cake in a file that rendered fine, and no
 * check could report that.
 *
 * **One box per shot.** The clip's cuts are measured on the server and every
 * track stops at its shot's edges, so a video with three shots wants three
 * boxes. The shot list says which shots have one; "Box it" jumps to a shot.
 *
 * Every number on the page is the server's. The still comes back with the index
 * of the frame actually decoded (`X-Frame`), and the box is tracked from that
 * frame, not from the slider's value — the decoder-versus-clock trap recorded
 * for match-move. Placement, blend and nudge are saved as they change and the
 * preview frame is redrawn by the server with the real compositor.
 */
export default function Overlay({ initial, notes = [], onHome, onVideos }) {
  const [ov,      setOv]      = useState(initial)
  const [kit,     setKit]     = useState(null)
  const [frame,   setFrame]   = useState(initial?.boxes?.[0]?.start || 0)
  const [still,   setStill]   = useState(null)        // { url, frame }
  const [drawing, setDrawing] = useState(!initial?.boxes?.length)
  const [box,     setBox]     = useState(null)
  const [drag,    setDrag]    = useState(null)
  const [kind,    setKind]    = useState(initial?.boxes?.[0]?.kind || 'surface')
  const [busy,    setBusy]    = useState('')
  const [error,   setError]   = useState('')
  const stage = useRef(null)

  useEffect(() => {
    if (!ov?.brand) return
    let live = true
    api.getBrandKit(ov.brand).then(k => live && setKit(k)).catch(e => live && setError(e.message))
    return () => { live = false }
  }, [ov?.brand])

  const clips  = useMemo(() => (kit?.assets_detail || []).filter(a => a.kind === 'video'), [kit])
  const images = useMemo(() => (kit?.assets_detail || []).filter(a => a.kind !== 'video'), [kit])
  const facts  = ov?.clip_facts
  const cov    = ov?.coverage
  const frames = cov?.frames || facts?.frames || 1
  const fps    = cov?.fps || facts?.fps || 30
  const shots  = cov?.shots || []
  const shown  = still?.frame ?? frame
  const shotNo = Math.max(0, shots.findIndex(s => s.first <= shown && shown <= s.last))
  const shot   = shots[shotNo]
  const boxes  = ov?.boxes || []
  const shotBox = (s) => boxes.find(b => s && s.first <= b.start && b.start <= s.last)
  const here   = shotBox(shot)
  const tracked = boxes.some(b => b.track?.usable)

  // The preview depends on everything the server draws with. Keyed so a saved
  // nudge or a new box redraws the frame, and nothing else does.
  const look = JSON.stringify([ov?.clip, ov?.image, ov?.placement, ov?.blend, ov?.offset, ov?.scale,
                               boxes.map(b => [b.box, b.start]), drawing])
  useEffect(() => {
    if (!ov?.clip) { setStill(null); return }
    let live = true
    const timer = setTimeout(async () => {
      try {
        const next = await api.overlayFrame(ov.id, frame, !drawing)
        if (live) setStill(prev => { if (prev) URL.revokeObjectURL(prev.url); return next })
        else URL.revokeObjectURL(next.url)
      } catch (e) { if (live) setError(e.message) }
    }, 140)
    return () => { live = false; clearTimeout(timer) }
  }, [ov?.id, frame, look])   // eslint-disable-line react-hooks/exhaustive-deps

  const patch = async (p) => {
    setError('')
    try { setOv(await api.patchOverlay(ov.id, p)) } catch (e) { setError(e.message) }
  }

  // Sliders save when they settle, not on every step: each save redraws a frame.
  const [nudge, setNudge] = useState({ dx: ov?.offset?.[0] || 0, dy: ov?.offset?.[1] || 0, scale: ov?.scale || 1 })
  const settle = useRef(null)
  const moveNudge = (next) => {
    setNudge(next)
    clearTimeout(settle.current)
    settle.current = setTimeout(() => patch({ offset: [next.dx, next.dy], scale: next.scale }), 280)
  }

  // ── The box ──────────────────────────────────────────────────────────────
  const at = (e) => {
    const r = stage.current.getBoundingClientRect()
    return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
            Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]
  }
  const down = (e) => { if (!drawing) return; e.preventDefault(); const p = at(e); setDrag(p); setBox([p[0], p[1], p[0], p[1]]) }
  const move = (e) => {
    if (!drag) return
    const p = at(e)
    setBox([Math.min(drag[0], p[0]), Math.min(drag[1], p[1]), Math.max(drag[0], p[0]), Math.max(drag[1], p[1])])
  }
  const up = () => setDrag(null)
  const big = box && box[2] - box[0] > 0.01 && box[3] - box[1] > 0.01

  // Go to a shot and get ready to box the object in it.
  const boxShot = (s) => {
    const b = shotBox(s)
    setFrame(b ? b.start : Math.round((s.first + s.last) / 2))
    setBox(b ? b.box : null)
    if (b) setKind(b.kind)
    setDrawing(true)
  }

  const runTrack = async (force = false) => {
    setError(''); setBusy('track')
    try {
      const next = await api.trackOverlay(ov.id, {
        box: box.map(v => Number(v.toFixed(5))), kind, force,
        start: shown,                          // the frame the still IS — see the header
      })
      setOv(next)
      const mine = (next.boxes || []).find(b => b.start === shown)
      if (mine?.track?.usable) { setDrawing(false); setBox(null) }
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  const removeBox = async (b) => {
    setError('')
    try { setOv(await api.removeOverlayBox(ov.id, b.index)) } catch (e) { setError(e.message) }
  }

  const render = async () => {
    setError(''); setBusy('render')
    try { setOv(await api.renderOverlay(ov.id)) } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  if (!ov) return null
  const pct = (v) => `${(v * 100).toFixed(2)}%`
  const imageName = ov.image || 'an image'
  const aspect = facts?.size ? `${facts.size[0]} / ${facts.size[1]}` : '16 / 9'
  const unboxed = shots.filter(s => !s.boxed).length

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>Put {imageName} on {ov.object || 'something in your video'}</h1>
          <p>
            {ov.prompt ? <>“{ov.prompt}” · </> : null}
            Your video comes back full length and otherwise untouched: same frames, same sound, the image riding on the thing you box.
          </p>
        </div>
        <span className="st-grow" />
        <button className="btn btn-ghost btn-sm" onClick={onHome}><Icon name="home" size={14} /> Home</button>
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={16} /><span>{error}</span></div>}
      {notes.length > 0 && (
        <div className="st-card">{notes.map((n, i) => <div key={i} className="st-hl"><span className="st-dot warning" />{n}</div>)}</div>
      )}

      <div className="st-iov">
        <div className="st-iov-main">
          {ov.clip ? (
            <div ref={stage} className={`st-iov-stage ${drawing ? 'drawing' : ''}`}
                 style={{ aspectRatio: aspect }}
                 onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}>
              {still && <img src={still.url} alt="" draggable={false} />}
              {drawing && box && (
                <div className={`st-iov-box ${here && !here.track?.usable && here.start === shown ? 'bad' : ''}`}
                     style={{ left: pct(box[0]), top: pct(box[1]), width: pct(box[2] - box[0]), height: pct(box[3] - box[1]) }} />
              )}
              {drawing && !box && <span className="st-iov-hint">Drag a box around {ov.object || 'the object'}{shots.length > 1 ? ` in shot ${shotNo + 1}` : ''}</span>}
            </div>
          ) : (
            <div className="st-empty">Choose your video on the right{clips.length ? '' : ' (attach one on Home, or upload on Brands)'}.</div>
          )}

          {ov.clip && (
            <>
              <div className="st-iov-scrub">
                <input type="range" min={0} max={Math.max(0, frames - 1)} step={1} value={frame}
                       onChange={e => { setFrame(Number(e.target.value)); if (drawing) setBox(null) }} aria-label="Frame" />
                <span className="st-muted">
                  {(shown / fps).toFixed(2)}s{shots.length > 1 ? ` · shot ${shotNo + 1} of ${shots.length}` : ''}
                </span>
              </div>
              <div className="st-iov-cover" title="Green: where the image is drawn. Ticks: cuts.">
                {(cov?.spans || []).map(([a, b]) => (
                  <i key={a} style={{ left: pct(a / frames), width: pct((b - a + 1) / frames) }} />
                ))}
                {shots.slice(1).map(s => <em key={s.first} style={{ left: pct(s.first / frames) }} />)}
                <u style={{ left: pct(shown / frames) }} />
              </div>
            </>
          )}

          {ov.url && (
            <div className="st-card">
              <span className="st-label">Your video</span>
              <video src={ov.url} controls style={{ width: '100%', borderRadius: 10, maxHeight: 520, background: '#000' }} />
              <div className="st-row">
                <a className="btn btn-primary btn-sm" href={ov.url} download={`${ov.clip}-${ov.image}.mp4`}>
                  <Icon name="download" size={14} /> Download
                </a>
                <button className="btn btn-ghost btn-sm" onClick={onVideos}>All videos</button>
              </div>
            </div>
          )}
        </div>

        <aside className="st-iov-side">
          <div className="st-card">
            <span className="st-label">1 · Your video</span>
            <label className="st-chip" style={{ alignSelf: 'flex-start' }}>Video
              <select value={ov.clip || ''} onChange={e => { setFrame(0); setBox(null); setDrawing(true); patch({ clip: e.target.value }) }}
                      aria-label="Video">
                <option value="">Choose…</option>
                {clips.map(c => <option key={c.id} value={c.id} disabled={!c.usable}>{c.id} · {c.seconds}s</option>)}
              </select>
            </label>
            {facts && <span className="st-muted" style={{ fontSize: '0.78rem' }}>
              {facts.size[0]}×{facts.size[1]} · {cov?.seconds ?? facts.seconds}s · {shots.length} shot{shots.length === 1 ? '' : 's'}
            </span>}
            {ov.shot_note && <span className="st-muted" style={{ fontSize: '0.74rem' }}>{ov.shot_note}</span>}
          </div>

          <div className="st-card">
            <span className="st-label">2 · The image</span>
            {images.length ? (
              <div className="st-tiles st-tiles-3">
                {images.map(a => (
                  <button key={a.id} className={`st-tile st-tile-pic ${ov.image === a.id ? 'on' : ''}`}
                          onClick={() => patch({ image: a.id })} title={`${a.id} · ${a.role}`}>
                    {a.url ? <img src={a.url} alt="" /> : null}<span>{a.id}</span>
                  </button>
                ))}
              </div>
            ) : <span className="st-muted" style={{ fontSize: '0.8rem' }}>No images in this brand yet. Add a logo on the Brands page.</span>}
          </div>

          <div className="st-card">
            <span className="st-label">3 · Box {ov.object || 'it'}{shots.length > 1 ? ' in each shot' : ''}</span>
            <input className="input" placeholder="the cake" defaultValue={ov.object || ''} key={ov.id}
                   onBlur={e => e.target.value !== (ov.object || '') && patch({ object: e.target.value })}
                   aria-label="What the image goes on" />
            <div className="st-row">
              <button className={`btn btn-sm ${kind === 'surface' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setKind('surface')}>Flat thing</button>
              <button className={`btn btn-sm ${kind === 'subject' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setKind('subject')}>Person or round thing</button>
            </div>
            <span className="st-muted" style={{ fontSize: '0.76rem', lineHeight: 1.45 }}>
              {kind === 'surface'
                ? 'A box, a wall, a sign, a screen, the top of a cake. The image tilts with it. Keep the box on the surface: anything behind it pulls the track.'
                : 'A face, a body, a car, a ball. The image rides along with it and does not bend. Box the biggest part that moves as one.'}
            </span>

            {shots.length > 1 && (
              <div className="st-iov-shots">
                {shots.map((s, i) => {
                  const b = shotBox(s)
                  const t = b?.track
                  return (
                    <div key={s.first} className={`st-iov-shot ${i === shotNo ? 'on' : ''}`}>
                      <span className={`st-dot ${!b || !t ? '' : t.usable ? (t.whole_shot ? 'ok' : 'warning') : 'error'}`} />
                      <span className="st-iov-shot-t">
                        <b>Shot {i + 1}</b> {s.from_s}–{s.to_s}s
                        <small>{!b ? 'no box: the image is not drawn here'
                               : !t ? 'box not tracked yet'
                               : !t.usable ? 'box refused'
                               : t.whole_shot ? 'tracked the whole shot'
                               : `tracked ${t.from_s}–${t.to_s}s`}</small>
                      </span>
                      <button className="st-link" onClick={() => boxShot(s)}>{b ? 'Redraw' : 'Box it'}</button>
                      {b && <button className="st-link" onClick={() => removeBox(b)} aria-label={`Remove shot ${i + 1}'s box`}><Icon name="x" size={12} /></button>}
                    </div>
                  )
                })}
              </div>
            )}

            {drawing ? (
              <div className="st-row">
                <button className="btn btn-primary btn-sm" disabled={!!busy || !big || !ov.clip} onClick={() => runTrack(false)}>
                  {busy === 'track' ? <><div className="spinner" />Tracking…</>
                    : <><Icon name="tag" size={14} />Track it{shots.length > 1 ? ` in shot ${shotNo + 1}` : ''}</>}
                </button>
                {tracked && <button className="btn btn-ghost btn-sm" onClick={() => { setDrawing(false); setBox(null) }}>Done boxing</button>}
                {!big && ov.clip && <span className="st-muted" style={{ fontSize: '0.76rem' }}>scrub to a clear frame, then drag a box</span>}
              </div>
            ) : shots.length <= 1 ? (
              <button className="btn btn-ghost btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => shot && boxShot(shot)}>
                <Icon name="pencil" size={13} /> Redraw the box
              </button>
            ) : null}
            {busy === 'track' && <ProgressBar estimate={Math.max(4, (shot ? shot.last - shot.first : frames) / 60)} label="Tracking" jobId={ov.id} />}
            {here?.track && <Verdict track={here.track} shot={shots.length > 1 ? shotNo + 1 : null}
                                     onForce={drawing && big && !busy ? () => runTrack(true) : null} />}
            {tracked && unboxed > 0 && !drawing && (
              <span className="st-muted" style={{ fontSize: '0.76rem' }}>
                {unboxed} shot{unboxed === 1 ? ' has' : 's have'} no box, so the image is not drawn there. Box {unboxed === 1 ? 'it' : 'them'} if the object is in {unboxed === 1 ? 'it' : 'them'}.
              </span>
            )}
          </div>

          <div className="st-card">
            <span className="st-label">4 · Where on it</span>
            <div className="st-tiles st-tiles-2">
              {(ov.choices?.placements || []).map(p => (
                <button key={p} className={`st-tile st-tile-text ${ov.placement === p ? 'on' : ''}`} onClick={() => patch({ placement: p })}>
                  <b>{PLACEMENT_LABELS[p]?.[0] || p}</b><small>{PLACEMENT_LABELS[p]?.[1]}</small>
                </button>
              ))}
            </div>
            <div className="st-row">
              <button className={`st-chip plain ${ov.blend === 'normal' ? 'on' : ''}`} onClick={() => patch({ blend: 'normal' })}><b>Pasted on</b></button>
              <button className={`st-chip plain ${ov.blend === 'multiply' ? 'on' : ''}`} onClick={() => patch({ blend: 'multiply' })}
                      title="The object's own light and shadow show through. Disappears on dark objects."><b>Printed on</b></button>
            </div>
            {ov.placement !== 'fill' && (
              <>
                <Slider label="Left / right" min={-1.5} max={1.5} value={nudge.dx} onChange={v => moveNudge({ ...nudge, dx: v })} />
                <Slider label="Up / down" min={-1.5} max={1.5} value={nudge.dy} onChange={v => moveNudge({ ...nudge, dy: v })} />
                <Slider label="Size" min={0.2} max={2.5} value={nudge.scale} onChange={v => moveNudge({ ...nudge, scale: v })} />
              </>
            )}
          </div>

          <div className="st-card">
            <span className="st-label">5 · Render</span>
            <button className="btn btn-primary" disabled={!!busy || !tracked || !ov.image} onClick={render}>
              {busy === 'render' ? <><div className="spinner" />Rendering…</> : <><Icon name="film" size={15} />{ov.url ? 'Render again' : 'Render the video'}</>}
            </button>
            {busy === 'render' && <ProgressBar estimate={Math.max(6, frames / 25)} label="Rendering" jobId={ov.id} />}
            {!tracked && <span className="st-muted" style={{ fontSize: '0.76rem' }}>Box and track the object first.</span>}
            {tracked && !ov.image && <span className="st-muted" style={{ fontSize: '0.76rem' }}>Choose the image first.</span>}
            {ov.stale && !busy && <span className="st-muted" style={{ fontSize: '0.76rem' }}>You changed something since the last render. Render again to see it.</span>}
          </div>
        </aside>
      </div>
    </div>
  )
}

function Verdict({ track, shot, onForce }) {
  const where = shot ? `shot ${shot}` : 'the video'
  if (!track.usable) {
    return (
      <>
        <div className="st-hl"><span className="st-dot error" />{track.rejected || 'This box could not be tracked.'}</div>
        {track.can_force && onForce && (
          <div className="st-row">
            <button className="btn btn-outline btn-sm" onClick={onForce}>Track it anyway</button>
            <span className="st-muted" style={{ fontSize: '0.74rem' }}>A solid object can hold with fewer. Watch the result.</span>
          </div>
        )}
      </>
    )
  }
  return (
    <>
      <div className="st-hl">
        <span className={`st-dot ${track.whole_shot ? 'ok' : 'warning'}`} />
        {track.whole_shot ? `Tracked all of ${where}.`
          : `Tracked ${track.from_s}s to ${track.to_s}s of ${where}. The image fades out where the track ends.`}
      </div>
      {track.lost_before && <div className="st-hl"><span className="st-dot warning" />Before {track.from_s}s: {track.lost_before}.</div>}
      {track.lost_after && <div className="st-hl"><span className="st-dot warning" />After {track.to_s}s: {track.lost_after}.</div>}
      {track.forced && <div className="st-hl"><span className="st-dot warning" />Tracked from only {track.feature_count} details because you asked. Watch the preview for slipping.</div>}
      {track.weak && <div className="st-hl"><span className="st-dot warning" />The object bends or changes shape more than the tracker can follow, so the image may wobble. Check the preview.</div>}
    </>
  )
}

function Slider({ label, min, max, value, onChange }) {
  return (
    <label className="st-iov-slider">
      <span>{label}</span>
      <input type="range" min={min} max={max} step={0.01} value={value} onChange={e => onChange(Number(e.target.value))} />
      <small>{value.toFixed(2)}</small>
    </label>
  )
}
