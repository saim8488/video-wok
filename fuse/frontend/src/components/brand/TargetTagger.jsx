import { useEffect, useRef, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

/**
 * Tag a region of a client's clip — Phase 7's ingest half, in the browser.
 *
 * Until this existed a target was four fractions typed into a script by
 * somebody who already knew where the box went. A person with a new kit needs
 * to scrub to a frame, drag a box over the thing, say what kind of thing it is,
 * and see whether the track held. That is this panel, and every number in it is
 * the server's:
 *
 * - **The frame is the decoder's.** The still arrives with the index of the
 *   frame actually drawn (`X-Frame`), and the tag starts *there* — not at the
 *   slider's value. CLAUDE.md records the clock-versus-decoder trap for this
 *   module; a box drawn on one frame and tracked from its neighbour is that
 *   trap arriving through the UI.
 * - **The box is fractions of the frame**, measured against the image as shown,
 *   so the size the still is displayed at never reaches the tag.
 * - **The verdict is the server's.** A rejected box answers with the reason
 *   ("enlarge the box") and keeps its box, and the track strip shows how far it
 *   got — which is the explanation of the rejection.
 */
export default function TargetTagger({ brand, clip, onClose, onTagged }) {
  const frames = clip.frames || Math.max(1, Math.round((clip.seconds || 1) * (clip.fps || 30)))
  const fps = clip.fps || 30

  const [frame,   setFrame]   = useState(0)           // the slider
  const [still,   setStill]   = useState(null)        // { url, frame } — the decoder's frame
  const [box,     setBox]     = useState(null)        // [l, t, r, b] in fractions
  const [drag,    setDrag]    = useState(null)        // the corner a drag started from
  const [name,    setName]    = useState('')
  const [kind,    setKind]    = useState('surface')
  const [finish,  setFinish]  = useState('')          // '' lets ingest derive it
  const [targets, setTargets] = useState([])
  const [result,  setResult]  = useState(null)        // the last tag's answer
  const [bust,    setBust]    = useState(0)
  const [busy,    setBusy]    = useState(false)
  const [error,   setError]   = useState('')
  const stage = useRef(null)

  const loadTargets = () => api.getBrandTargets(brand, clip.id)
    .then(r => setTargets(r.targets || []))
    .catch(e => setError(e.message))

  useEffect(() => { loadTargets() }, [brand, clip.id])   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // The still follows the slider, debounced: a scrub is dozens of values and
  // each one is a decode.
  useEffect(() => {
    let live = true
    const timer = setTimeout(async () => {
      try {
        const next = await api.brandClipFrame(brand, clip.id, frame)
        if (live) setStill(prev => { if (prev) URL.revokeObjectURL(prev.url); return next })
        else URL.revokeObjectURL(next.url)
      } catch (e) {
        if (live) setError(e.message)
      }
    }, 150)
    return () => { live = false; clearTimeout(timer) }
  }, [brand, clip.id, frame])

  useEffect(() => () => { if (still) URL.revokeObjectURL(still.url) }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const at = (e) => {
    const rect = stage.current.getBoundingClientRect()
    return [Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)),
            Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height))]
  }
  const down = (e) => {
    e.preventDefault()
    const p = at(e)
    setDrag(p)
    setBox([p[0], p[1], p[0], p[1]])
    setResult(null)
  }
  const move = (e) => {
    if (!drag) return
    const p = at(e)
    setBox([Math.min(drag[0], p[0]), Math.min(drag[1], p[1]),
            Math.max(drag[0], p[0]), Math.max(drag[1], p[1])])
  }
  const up = () => setDrag(null)

  const big = box && box[2] - box[0] > 0.01 && box[3] - box[1] > 0.01
  const cleanName = name.trim().toLowerCase()
  const taken = targets.some(t => t.id === cleanName)

  const track = async () => {
    setError(''); setBusy(true); setResult(null)
    try {
      const r = await api.tagBrandTarget(brand, clip.id, {
        target: cleanName, box: box.map(v => Number(v.toFixed(5))), kind,
        finish: finish || null,
        // The frame the still IS, not the slider's value — see the header.
        start: still?.frame ?? frame,
        frames: Math.max(1, frames - (still?.frame ?? frame)),
      })
      setResult(r.target)
      setBust(b => b + 1)
      await loadTargets()
      onTagged?.(r.target)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id) => {
    setError('')
    try {
      await api.deleteBrandTarget(brand, clip.id, id)
      if (result?.id === id) setResult(null)
      await loadTargets()
      onTagged?.(null)
    } catch (e) {
      setError(e.message)
    }
  }

  // Show an existing tag where it was drawn: jump to its frame, outline its box.
  const show = (t) => {
    setFrame(t.start)
    setBox(t.box)
    setName(t.id)
    setKind(t.kind)
    setResult(t)
  }

  const pct = (v) => `${(v * 100).toFixed(2)}%`

  return (
    <div className="loupe-backdrop" onClick={onClose}>
      <div className="loupe critique tagger" onClick={e => e.stopPropagation()}>
        <header className="row-between loupe-head">
          <div className="row" style={{ gap: 10 }}>
            <h3 className="loupe-title"><Icon name="tag" size={15} /> Tag a region of {clip.id}</h3>
            <span className="badge badge-muted">{frames} frames · {fps}fps</span>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}><Icon name="x" size={14} /></button>
        </header>

        <div className="critique-body">
          {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}

          <p className="muted-note">
            Scrub to a frame where the thing is clearly visible, drag a box over it, and name
            {' '}it. The whole thing, generously — a box with little texture in it is refused,
            {' '}and a mark is placed <em>relative</em> to the box, so it does not have to be
            {' '}where the mark will sit.
          </p>

          <div
            ref={stage} className="tagger-stage"
            // The image sizes the stage once it has arrived, so the box's
            // fractions are fractions of the picture and nothing else. Until
            // then the clip's own shape holds the space.
            style={still ? undefined
                         : { aspectRatio: clip.size ? `${clip.size[0]} / ${clip.size[1]}` : '16 / 9' }}
            onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}
          >
            {still && <img src={still.url} alt="" draggable={false} />}
            {box && (
              <div className={`tagger-box${result ? (result.usable ? ' ok' : ' bad') : ''}`}
                   style={{ left: pct(box[0]), top: pct(box[1]),
                            width: pct(box[2] - box[0]), height: pct(box[3] - box[1]) }} />
            )}
          </div>

          <label className="field">
            <span className="field-label">
              Frame {still ? still.frame : frame}
              <span className="field-hint"> · {((still ? still.frame : frame) / fps).toFixed(2)}s — the track runs forward from here</span>
            </span>
            <input className="input" type="range" min={0} max={frames - 1} step={1}
                   value={frame} onChange={e => setFrame(Number(e.target.value))} />
          </label>

          <div className="grid-2">
            <label className="field">
              <span className="field-label">
                Name<span className="field-hint"> · what a beat's mark will point at, e.g. van_side</span>
              </span>
              <input className="input" value={name} spellCheck={false}
                     onChange={e => setName(e.target.value)} />
            </label>
            <label className="field">
              <span className="field-label">Finish<span className="field-hint"> · how the mark blends</span></span>
              <select className="input" value={finish} onChange={e => setFinish(e.target.value)}>
                <option value="">measure it from the pixels</option>
                <option value="matte">matte — printed on (multiply)</option>
                <option value="glossy">glossy</option>
                <option value="emissive">emissive — a screen or a lit sign</option>
              </select>
            </label>
          </div>

          <div className="field">
            <span className="field-label">What is it</span>
            <div className="row" style={{ gap: 8 }}>
              <button className={`btn btn-sm ${kind === 'surface' ? 'btn-primary' : 'btn-ghost'}`}
                      onClick={() => setKind('surface')}>Surface</button>
              <button className={`btn btn-sm ${kind === 'subject' ? 'btn-primary' : 'btn-ghost'}`}
                      onClick={() => setKind('subject')}>Subject</button>
            </div>
            <span className="field-hint">
              {kind === 'surface'
                ? 'Something flat — a wall, a box, a sign. The mark bends with it as it turns.'
                : 'A person or an animal. The mark rides along with it and does not bend — a surface\'s warp would shear it off a face.'}
            </span>
          </div>

          <div className="row" style={{ gap: 8 }}>
            <button className="btn btn-primary" disabled={busy || !big || !cleanName} onClick={track}>
              {busy ? <><div className="spinner" />Tracking…</>
                    : <><Icon name="tag" size={14} />{taken ? 'Re-tag it' : 'Track it'}</>}
            </button>
            {!big && <span className="field-hint">drag a box on the frame first</span>}
            {big && !cleanName && <span className="field-hint">name it first</span>}
            {taken && cleanName && (
              <span className="field-hint">
                replaces the tag called {cleanName} — every beat using it moves with the new box
              </span>
            )}
          </div>

          {result && (
            <>
              {result.usable ? (
                <div className="info-panel">
                  <Icon name="check" size={14} /> <strong>{result.id}</strong> tracks for
                  {' '}{result.seconds.toFixed(1)}s from {result.starts_at.toFixed(2)}s
                  {' '}· {result.feature_count} features · {result.tracker}, {result.blend}
                </div>
              ) : (
                <div className="warn-banner">
                  <Icon name="alert" size={15} />
                  <span><strong>{result.id}</strong> was not usable: {result.rejected}</span>
                </div>
              )}
              <img className="contact-sheet"
                   src={api.brandTrackStripUrl(brand, clip.id, result.id, bust)}
                   alt="The solved track across the clip" />
              <span className="field-hint">
                The outline is the solved track. If it slides off the thing you meant, draw a
                {' '}bigger box or pick a frame where it is clearer.
              </span>
            </>
          )}

          {targets.length > 0 && (
            <>
              <h4 className="report-heading">Tagged on this clip</h4>
              {targets.map(t => (
                <div key={t.id} className="report-line">
                  <Icon name={t.usable ? 'check' : 'alert'} size={13} />
                  <span style={{ flex: 1 }}>
                    <strong>{t.id}</strong> · {t.kind} · frame {t.start}
                    {t.usable ? ` · ${t.seconds.toFixed(1)}s` : ` · ${t.rejected}`}
                  </span>
                  <button className="btn btn-ghost btn-sm" onClick={() => show(t)}>Show</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => remove(t.id)}>
                    <Icon name="x" size={12} />
                  </button>
                </div>
              ))}
            </>
          )}

          <div className="row" style={{ gap: 8 }}>
            <button className="btn btn-ghost" style={{ marginLeft: 'auto' }} onClick={onClose}>Done</button>
          </div>
        </div>
      </div>
    </div>
  )
}
