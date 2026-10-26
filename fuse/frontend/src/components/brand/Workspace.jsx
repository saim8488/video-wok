import { useState, useEffect, useRef } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

const AXES = ['trend', 'templates', 'plates', 'voice', 'structure']
const AXIS_LABEL = { trend: 'Trend', templates: 'Templates', plates: 'Backgrounds', voice: 'Voice', structure: 'Structure' }
const AXES_KEY = 'fuse.brand.directions.axes'

// Which axes the person last had on. A per-viewer convenience, so a blocked or
// empty store simply falls back to the lane's default pair.
const loadAxes = () => {
  try {
    const saved = JSON.parse(localStorage.getItem(AXES_KEY) || 'null')
    if (Array.isArray(saved) && saved.length && saved.every(a => AXES.includes(a))) return saved
  } catch { /* storage unavailable */ }
  return ['trend', 'templates']
}
const saveAxes = (axes) => { try { localStorage.setItem(AXES_KEY, JSON.stringify(axes)) } catch { /* ignore */ } }

/**
 * Directions: the kit on the left, and several versions of the video that
 * actually differ (Phase 14; the layer itself is Phase 10's workspace).
 *
 * Four "options" used to come back as the same video whenever the kit had
 * nothing to rotate. Now the person picks what may vary (trend, templates,
 * backgrounds, voice, structure), the server never returns two candidates that
 * are the same video, and every card names what makes it different. An axis
 * that cannot vary this video is greyed out with the server's reason, and a
 * line-up that comes back short says which axis would give more.
 *
 * **Still a layer in front of the editor, not a replacement for it.** Picking
 * a card drops into the storyboard editor with every per-beat control
 * intact, and the drag-and-drop from the rail is the same ordinary edit it was.
 *
 * ### Things it is careful about
 *
 * 1. **The incumbent is in the line-up**, first, so choosing is comparing.
 * 2. **A still cannot show a cut**, so each card writes its cuts out as words,
 *    and **hovering a card plays it**. The clip is rendered on the first hover
 *    and kept, so the second hover is instant; nothing renders until then,
 *    because four preview renders cost sixteen seconds and a generate costs two.
 * 3. **Vary subtle / Vary strong** re-generate around one card, which stays in
 *    the line-up beside its variations. They are presets over the same axes.
 */
export default function Workspace({ state, setState, assets, vocab, onOpenEditor, onBack }) {
  const [gallery, setGallery] = useState(null)
  const [busy,    setBusy]    = useState('')
  const [error,   setError]   = useState('')
  const [axes,    setAxes]    = useState(loadAxes)
  const [drop,    setDrop]    = useState(null)   // { key, beat } under the cursor
  const [applied, setApplied] = useState([])
  const dragged = useRef(null)
  // Which generate is the latest one asked for. Two can be in flight at once (a
  // slow Structure generate, then a click), and only the newest may paint: the
  // server keeps the newest line-up's folders and sweeps older ones, so a late
  // answer from an older request would show cards whose buttons 404.
  const asked = useRef(0)

  // Generated on arrival rather than behind a button. The page with no
  // candidates in it is an empty screen with one control, and the thing it would
  // be waiting for costs two seconds.
  useEffect(() => { generate({ axes }) }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const generate = async ({ axes: on = axes, mode = null, base = null, count = null } = {}) => {
    const mine = ++asked.current
    setError(''); setBusy(mode ? `vary-${base}-${mode}` : 'generate'); setApplied([])
    try {
      const size = count || (base ? 5 : 4)
      const next = await api.brandGallery(state.job_id, size, mode ? { mode, base } : { axes: on, base })
      if (mine === asked.current) setGallery(next)
    } catch (e) {
      if (mine === asked.current) setError(e.message)
    } finally {
      if (mine === asked.current) setBusy('')
    }
  }

  const toggle = (axis) => {
    const next = axes.includes(axis) ? axes.filter(a => a !== axis) : AXES.filter(a => a === axis || axes.includes(a))
    if (!next.length) return          // at least one axis, or there is nothing to vary
    setAxes(next); saveAxes(next)
    generate({ axes: next })
  }

  const adopt = async (key) => {
    setError(''); setBusy(`adopt-${key}`)
    try {
      setState(await api.adoptBrandCandidate(state.job_id, key))
      onOpenEditor()
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  // A drop is an ordinary edit against the job's document, which means it can
  // only ever apply to the candidate that IS the document. Dropping on any other
  // card adopts it first — otherwise the edit would land on a document the
  // operator is not looking at, which is the one thing an editor must never do.
  const onDrop = async (key, beatId, role) => {
    setDrop(null)
    const asset = dragged.current
    dragged.current = null
    if (!asset) return
    if (!role) {
      // Refused before it costs a request. The backend refuses it too — that is
      // the one enforcement point — but a control that lets you complete a
      // gesture it is going to reject has taught you nothing about why.
      setApplied([`refused - ${beatId} does not draw a ${asset.role}. `
                  + `${drawnBy(asset.role).join(' or ') || 'No template'} does.`])
      return
    }
    setError(''); setBusy(`drop-${beatId}`)
    try {
      let next = state
      const isCurrent = gallery?.candidates?.find(c => c.key === key)?.current
      if (!isCurrent) next = await api.adoptBrandCandidate(state.job_id, key)
      const edit = role === 'bg'
        ? { beat: beatId, bg: { asset: `brand:${asset.id}` } }
        : { beat: beatId, assets: { [role]: `brand:${asset.id}` } }
      next = await api.editBrandBeats(state.job_id, [edit])
      setState(next)
      // The regenerate comes first and it clears the note list, so what the edit
      // did is set *after* it. The other order wipes the one line that says
      // whether the drop landed — which for a refusal is the whole answer.
      await generate({ axes })
      setApplied([...(next.applied || []),
                  ...(next.refused || []).map(r => `refused - ${r}`)])
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  const candidates = gallery?.candidates || []
  const avail = gallery?.available || {}
  const can = (axis) => avail[axis]?.available !== false
  const canSubtle = can('plates')
  const canStrong = can('trend') || can('templates')
  const offOn = AXES.filter(a => !axes.includes(a) && avail[a]?.available)
  const based = gallery?.base ? candidates.find(c => c.key === gallery.base) : null
  const [w, h] = state?.size || [9, 16]

  // Which templates draw a given asset role, from the same catalog the linter
  // and the edit vocabulary read. A UI with its own copy of this is the second
  // source of truth that makes a drop accepted here and dropped by the linter.
  const drawnBy = (role) =>
    (vocab?.templates || []).filter(t => (t.assets || []).includes(role)).map(t => t.label || t.id)

  return (
    <div className="workspace">
      <aside className="rail">
        <div className="rail-head">
          <span className="rail-title">{state.brand || 'No kit'}</span>
          <span className="rail-sub">{assets.length} asset{assets.length === 1 ? '' : 's'} · drag onto a beat</span>
        </div>
        <div className="rail-assets">
          {assets.filter(a => a.usable).map(a => (
            <figure
              key={a.id} className={`rail-asset ${a.kind === 'video' ? 'is-clip' : ''}`}
              draggable onDragStart={() => { dragged.current = a }}
              onDragEnd={() => { dragged.current = null; setDrop(null) }}
              title={`${a.role} / ${a.id}${a.seconds ? ` · ${a.seconds.toFixed(1)}s` : ''}`}
            >
              {a.kind === 'video'
                ? <video src={a.url} muted playsInline preload="metadata" />
                : <img src={a.url} alt={a.id} loading="lazy" />}
              <figcaption>
                {a.id}
                {a.kind === 'video' && <span className="rail-clip">clip</span>}
              </figcaption>
            </figure>
          ))}
          {!assets.filter(a => a.usable).length && (
            <p className="muted-note">
              This kit has no usable assets, so every beat renders on its palette
              ground. Add b-roll on the Brands page and Backgrounds can vary too.
            </p>
          )}
        </div>
      </aside>

      <div className="st-page">
        <div className="st-head">
          <div>
            <h1>Directions</h1>
            <p>
              {state.format} · {Number(state.duration || 0).toFixed(1)}s ·{' '}
              {candidates.length
                ? `${candidates.length} versions of this video that differ on what you switch on. Hover a card to play it.`
                : 'Casting…'}
            </p>
          </div>
          <span className="st-grow" />
          <button className="btn btn-outline btn-sm" onClick={onBack}>
            <Icon name="pencil" size={13} />Edit the brief
          </button>
          <button className="btn btn-outline btn-sm" onClick={() => generate({ axes })} disabled={!!busy}>
            {busy === 'generate'
              ? <><div className="spinner" />Casting…</>
              : <><Icon name="refresh" size={13} />{gallery?.base ? 'All directions' : 'Make them again'}</>}
          </button>
        </div>

        <div className="st-row st-axes">
          <span className="st-label">Vary</span>
          {AXES.map(axis => {
            const on = axes.includes(axis)
            const dead = gallery && !can(axis)
            return (
              <button
                key={axis}
                className={`st-axis ${on ? 'on' : ''} ${dead ? 'dead' : ''}`}
                onClick={() => toggle(axis)} disabled={!!busy}
                title={dead ? avail[axis].why : on ? `${AXIS_LABEL[axis]} varies between cards` : `Let ${AXIS_LABEL[axis].toLowerCase()} vary`}
              >
                {AXIS_LABEL[axis]}
              </button>
            )
          })}
          {gallery?.locked?.length > 0 && (
            <span className="st-muted st-small">
              <Icon name="lock" size={11} /> {gallery.locked.join(', ')} stay{gallery.locked.length === 1 ? 's' : ''} identical in every direction
            </span>
          )}
        </div>

        {based && (
          <div className="st-based">
            Varying <b>{based.letter ? `${based.letter} · ` : ''}{based.trend.label}</b>
            {' '}— {gallery.mode === 'subtle' ? 'same trend and templates, new backgrounds' : 'new trend and templates, same backgrounds'}.
            <button className="st-link" onClick={() => generate({ axes })}>Back to all directions</button>
          </div>
        )}
        {gallery?.short?.length > 0 && (
          <div className="st-short">
            {gallery.short.map((line, i) => <p key={i}>{line}</p>)}
            {offOn.length > 0 && (
              <div className="st-row">
                {offOn.map(a => (
                  <button key={a} className="btn btn-outline btn-sm" onClick={() => toggle(a)} disabled={!!busy}>
                    <Icon name="plus" size={12} />Vary {AXIS_LABEL[a].toLowerCase()}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {gallery?.edited_beats?.length > 0 && (
          <p className="muted-note ws-warn">
            Taking a different direction overwrites your edits to{' '}
            <b>{gallery.edited_beats.join(', ')}</b>. Lock a beat to keep it.
          </p>
        )}
        {error && <div className="error-banner">{error}</div>}
        {applied.length > 0 && (
          <ul className="ws-applied">{applied.map((a, i) => <li key={i}>{a}</li>)}</ul>
        )}

        <div className={`st-dirs ${busy === 'generate' ? 'is-busy' : ''}`}>
          {candidates.map(cand => (
            <DirectionCard
              key={cand.key} cand={cand} jobId={state.job_id} ratio={`${w} / ${h}`}
              busy={busy} canSubtle={canSubtle} canStrong={canStrong}
              whySubtle={avail.plates?.why} whyStrong={avail.trend?.why || avail.templates?.why}
              onUse={() => cand.current ? onOpenEditor() : adopt(cand.key)}
              onVary={(mode) => generate({ mode, base: cand.key })}
              strip={cand.beats.slice(1).map(beat => (
                <BeatDrop
                  key={beat.beat} beat={beat} cardKey={cand.key}
                  dragged={dragged} drawnBy={drawnBy}
                  over={drop?.key === cand.key && drop?.beat === beat.beat}
                  setOver={setDrop} onDrop={onDrop}
                  busy={busy === `drop-${beat.beat}`}
                />
              ))}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

/**
 * One direction. The first beat is the hero still and, on hover, the video.
 *
 * The clip URL answers only once the preview is rendered (about four seconds
 * the first time, then instant), so the still stays up with a spinner until
 * the video has a frame to show. A short delay before asking keeps a mouse
 * crossing the grid from starting four renders.
 */
function DirectionCard({ cand, jobId, ratio, busy, canSubtle, canStrong, whySubtle, whyStrong,
                         onUse, onVary, strip }) {
  const [play,  setPlay]  = useState(false)
  const [ready, setReady] = useState(false)
  const timer = useRef(null)

  const enter = () => { clearTimeout(timer.current); timer.current = setTimeout(() => setPlay(true), 280) }
  const leave = () => { clearTimeout(timer.current); setPlay(false); setReady(false) }
  useEffect(() => () => clearTimeout(timer.current), [])

  const hero = cand.beats[0]
  const name = cand.current ? 'Current' : `${cand.letter} · ${cand.trend.label}`
  const counts = cand.counts || {}
  const health = counts.errors ? 'error' : counts.warnings ? 'warning' : 'ok'

  return (
    <section className={`st-dir ${cand.current ? 'is-current' : ''} ${cand.pinned ? 'is-pinned' : ''}`}>
      <header className="st-dir-head">
        <b>{name}</b>
        <span className="st-dir-health" title={`${counts.errors || 0} error(s), ${counts.warnings || 0} warning(s)`}>
          <span className={`st-dot ${health}`} />
          {counts.errors ? `${counts.errors} error${counts.errors > 1 ? 's' : ''}`
            : counts.warnings ? `${counts.warnings} warning${counts.warnings > 1 ? 's' : ''}` : 'clean'}
        </span>
      </header>

      <div className="st-dir-hero" style={{ aspectRatio: ratio }}
           onMouseEnter={enter} onMouseLeave={leave}>
        {hero && <img src={hero.url} alt={hero.beat} />}
        {play && (
          <video
            src={api.brandGalleryClipUrl(jobId, cand.key)} autoPlay loop muted playsInline
            onLoadedData={() => setReady(true)} className={ready ? 'ready' : ''}
          />
        )}
        {play && !ready && <div className="st-dir-loading"><div className="spinner" />Rendering preview…</div>}
        {!play && (
          <button className="st-dir-play" onClick={() => setPlay(true)} aria-label="Play this direction">
            <Icon name="play" size={12} />
          </button>
        )}
        {hero?.locked && <span className="st-dir-lock"><Icon name="lock" size={11} /> {hero.beat}</span>}
        <span className="st-dir-len">{cand.seconds}s</span>
      </div>

      {strip.length > 0 && <div className="cand-strip st-dir-strip">{strip}</div>}

      {/* A still cannot show a cut, so the cuts are written out. */}
      <div className="st-cuts" title="The cut out of each beat">
        {cand.cuts.map((c, i) => (
          <span key={i}>{i > 0 && <em>→</em>}<i>{c.replace(/_/g, ' ')}</i></span>
        ))}
      </div>

      <div className="st-diffs">
        {cand.current
          ? <><span>{cand.trend.label}</span><span>{cand.format.label}</span>{cand.voice && <span>voice {cand.voice}</span>}</>
          : cand.differences.map((d, i) => <span key={i}>{d}</span>)}
      </div>

      <div className="st-row st-dir-act">
        <button className={`btn btn-sm ${cand.current ? 'btn-outline' : 'btn-primary'}`} onClick={onUse} disabled={!!busy}>
          {busy === `adopt-${cand.key}` ? <><div className="spinner" />Taking…</> : cand.current ? 'Open' : 'Use this'}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => onVary('subtle')} disabled={!!busy || !canSubtle}
                title={canSubtle ? 'Same trend and templates, new backgrounds' : whySubtle}>
          {busy === `vary-${cand.key}-subtle` ? <div className="spinner" /> : null}Subtle
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => onVary('strong')} disabled={!!busy || !canStrong}
                title={canStrong ? 'New trend and templates, same backgrounds' : whyStrong}>
          {busy === `vary-${cand.key}-strong` ? <div className="spinner" /> : null}Strong
        </button>
      </div>
    </section>
  )
}

/**
 * One beat in a candidate, and a drop target.
 *
 * What a drop means is decided by the beat's **template**, which is the only
 * thing that knows: every template draws a backdrop, exactly one draws a product
 * and one a logo, and the rest ignore an asset they are handed — silently, which
 * is why the linter learned to report it. So the target offers `bg` always, and
 * `product`/`logo` only where the picture would actually appear.
 */
function BeatDrop({ beat, cardKey, dragged, drawnBy, over, setOver, onDrop, busy }) {
  const [role, setRole] = useState('bg')

  // b-roll -> the backdrop, on any beat; product/logo -> that role, but only
  // where this template draws it; anything else -> nothing, and the label names
  // the template that would. A logo dropped on a stat card *could* become a
  // full-bleed backdrop and that is almost never what the gesture meant.
  const decide = (asset) => {
    if (!asset) return 'bg'
    if (asset.role === 'broll' || asset.kind === 'video') return 'bg'
    return (beat.draws || []).includes(asset.role) ? asset.role : ''
  }

  const label = () => {
    if (beat.locked) return 'locked'
    if (role) return `as ${role === 'bg' ? 'backdrop' : role}`
    const who = drawnBy(dragged.current?.role || '')
    return who.length ? `needs ${who.join(' or ')}` : 'cannot go here'
  }

  return (
    <figure
      className={`cand-beat ${over ? 'over' : ''} ${beat.locked ? 'locked' : ''} ${over && !role ? 'refuses' : ''}`}
      title={`${beat.beat} · ${beat.template} · ${beat.seconds}s`}
      onDragOver={e => {
        e.preventDefault()
        if (!over) { setRole(decide(dragged.current)); setOver({ key: cardKey, beat: beat.beat }) }
      }}
      onDragLeave={() => over && setOver(null)}
      onDrop={e => { e.preventDefault(); onDrop(cardKey, beat.beat, beat.locked ? '' : role) }}
    >
      <img src={beat.url} alt={beat.beat} loading="lazy" />
      {busy && <div className="cand-beat-busy"><div className="spinner" /></div>}
      {over && <div className="cand-beat-drop">{label()}</div>}
    </figure>
  )
}
