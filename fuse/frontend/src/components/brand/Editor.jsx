import { useState, useEffect, useRef, useMemo } from 'react'
import Icon from '../Icon'
import Inspector from './Inspector'
import Critique from './Critique'
import SaveFormat from './SaveFormat'
import * as api from '../../lib/api'

const RATIOS = [['9:16', 9, 15], ['4:5', 11, 14], ['1:1', 13, 13], ['16:9', 17, 10]]
const OVERLAY_KEY = 'fuse.brand.editor.overlays'

const loadOverlays = () => {
  try { return { safe: true, caption: true, ...JSON.parse(localStorage.getItem(OVERLAY_KEY) || '{}') } }
  catch { return { safe: true, caption: true } }
}

/**
 * The storyboard editor (Phase 15): the light table and the loupe as one screen.
 *
 * Beats run down the left as a script — on-screen copy and spoken line side by
 * side, because they have to agree. A large player sits in the middle with the
 * safe area and the caption band drawn over it from the same boxes the linter
 * measures against. One inspector on the right holds every control the loupe
 * had. A timeline underneath shows lengths, cuts and the voice, so a line
 * running into the next beat is visible before the report says so.
 *
 * **Nothing the two old screens could do was dropped**: lock, reroll (with the
 * confirm naming the hand work it costs), restyle, voice, ratio, accent, caption
 * band, save as format, AI review, preview, the report with its two halves, and
 * in the inspector every edit key, both option grids and match-move tagging.
 * The existing gates re-run unchanged as the proof that the backend underneath
 * did not move. `brand_editor_demo.py` checks the carry-over itself.
 */
export default function Editor({ state, setState: setStateRaw, vocab, assets, onRender, onBack, backLabel = 'Directions' }) {
  const beats = state.beats || []
  const [sel,     setSel]     = useState(() => beats[0]?.id || null)
  const [tab,     setTab]     = useState('design')
  const [busy,    setBusy]    = useState('')
  const [error,   setError]   = useState('')
  const [banner,  setBanner]  = useState(null)   // what the last whole-video action did
  const [review,  setReview]  = useState(false)
  const [saving,  setSaving]  = useState(false)
  // null follows the counts (open when there are errors); a click on the
  // health pill makes it the person's choice from then on.
  const [report,  setReport]  = useState(null)
  const [settings, setSettings] = useState(false)
  const [packs,   setPacks]   = useState([])
  const [pending, setPending] = useState(false)  // the inspector has unapplied edits
  // The player. `beat` shows the selected beat (a scrubbable still or its clip),
  // `video` the low-res whole-video preview with a playhead on the timeline.
  const [mode,    setMode]    = useState('beat')
  const [moving,  setMoving]  = useState(false)
  const [at,      setAt]      = useState(0.9)
  const [shot,    setShot]    = useState('')     // the inspector's draft-mark frame
  const [preview, setPreview] = useState(null)
  const [clock,   setClock]   = useState(0)
  const [overlays, setOverlays] = useState(loadOverlays)
  const video = useRef(null)

  useEffect(() => {
    let live = true
    api.getBrandPacks().then(p => live && setPacks(p.packs || [])).catch(() => {})
    return () => { live = false }
  }, [])

  // A preview belongs to the document that produced it, like a render: leaving
  // a player up that no longer matches the timeline under it is the Studio
  // lane's cached-audio bug wearing a different hat.
  const setState = (next) => {
    setPreview(null); setMode(m => (m === 'video' ? 'beat' : m))
    setStateRaw(next)
  }

  // A selection that no longer exists (the beat was dropped, or a reroll
  // renamed it) falls back to the first beat rather than to nothing.
  useEffect(() => {
    if (!beats.some(b => b.id === sel)) setSel(beats[0]?.id || null)
  }, [beats, sel])

  const current = beats.find(b => b.id === sel) || null
  const errors = state.counts?.errors || 0
  const warnings = state.counts?.warnings || 0
  const locked = beats.filter(b => b.locked).length
  const atRisk = beats.filter(b => !b.locked && (state.edited_beats || []).includes(b.id))

  // Switching beats with unapplied edits would throw them away silently.
  const choose = (id) => {
    if (id === sel) return
    if (pending && !window.confirm(`You have unapplied changes to ${sel}. Discard them?`)) return
    setSel(id); setAt(0.9); setMoving(false)
    if (mode === 'video' && video.current) {
      const beat = beats.find(b => b.id === id)
      if (beat) video.current.currentTime = beat.start + 0.01
    }
  }

  // Up and down walk the script when nothing is being typed into.
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
      const i = beats.findIndex(b => b.id === sel)
      const next = beats[Math.max(0, Math.min(beats.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]
      if (next) { e.preventDefault(); choose(next.id) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const guard = async (tag, run) => {
    setError(''); setBusy(tag)
    try { const next = await run(); if (next) setState(next); return next }
    catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  const reroll = () => {
    if (atRisk.length && !window.confirm(
      `Rerolling replaces every unlocked beat, including your edits to ` +
      `${atRisk.map(b => b.id).join(', ')}. Lock a beat to keep it. Reroll anyway?`)) return
    guard('reroll', async () => {
      const next = await api.rerollBrandJob(state.job_id)
      const kept = next.kept || []
      setBanner({ kind: 'info', text: kept.length
        ? `Rerolled everything except ${kept.join(', ')}, which stayed locked.`
        : 'Rerolled every beat. Lock the ones you want to keep before the next roll.' })
      return next
    })
  }

  // A restyle is a reroll that holds the variant, so an unlocked hand edit is
  // re-derived — the same cost, the same confirm.
  const restyle = (pack) => {
    if (atRisk.length && !window.confirm(
      `Changing the trend re-derives every unlocked beat, including your edits to ` +
      `${atRisk.map(b => b.id).join(', ')}. Lock a beat to keep it. Change it anyway?`)) return
    guard('doc', async () => {
      const next = await api.restyleBrandJob(state.job_id, pack)
      const over = next.overwritten || []
      setBanner({ kind: 'info', text: `${pack ? `Now wearing ${pack}.` : "Back to the format's own cuts."} `
        + `Templates, plates and lengths are unchanged`
        + (over.length ? `; your edits to ${over.join(', ')} were re-derived.` : '.') })
      return next
    })
  }

  // Voicing costs one model call per line not on disk, then fits each unlocked
  // beat to its line; the answer names what was voiced and what failed.
  const voiceAll = () => guard('voice', async () => {
    const next = await api.voiceBrandJob(state.job_id)
    const v = next.voiced || {}
    const failed = Object.entries(v.failed || {})
    setBanner({ kind: failed.length ? 'warn' : 'info',
      text: `Voiced ${v.voiced?.length || 0} new line(s)`
        + (v.cached?.length ? `, ${v.cached.length} already on disk` : '')
        + ', and fitted the unlocked beats to them.',
      lines: [...failed.map(([b, why]) => `${b}: ${why}`), ...(next.fit_notes || [])] })
    return next
  })

  const setDoc = (patch) => guard('doc', () => api.setBrandDocument(state.job_id, patch))

  // Not through `guard`: a preview answers with its own artifact, not the job.
  const runPreview = async () => {
    setError(''); setBusy('preview')
    try { setPreview(await api.previewBrandJob(state.job_id)); setMode('video') }
    catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  const toggleOverlay = (key) => setOverlays(o => {
    const next = { ...o, [key]: !o[key] }
    try { localStorage.setItem(OVERLAY_KEY, JSON.stringify(next)) } catch { /* ignore */ }
    return next
  })

  // In video mode the playhead decides which beat the script highlights.
  const playing = mode === 'video' ? beats.find(b => clock >= b.start && clock < b.end)?.id : null
  const lead = state.narration?.lead ?? 0.25
  const [w, h] = state.size || [9, 16]
  const frame = state.frame || {}
  const band = frame.caption

  const unvoiced = (state.narration?.lines || 0) - (state.narration?.voiced || 0)

  // Keyed on everything the inspector's draft starts from, so an applied edit,
  // a reroll or a voice fit hands it a fresh draft. `say` and the line are in
  // here and not in the thumbnail's hash, which is why the thumbnail alone is
  // not a key.
  const inspectorKey = current ? JSON.stringify([current.id, current.template, current.slots, current.bg,
    current.transition_out, current.duration, current.say, current.voiced, current.mark, current.locked]) : ''

  return (
    <div className="st-ed fade-up">
      <header className="st-ed-top">
        <button className="btn btn-ghost btn-sm" onClick={onBack}>← {backLabel}</button>
        <div className="st-ed-title">
          <b>{state.title || 'Untitled video'}</b>
          <span className="st-muted">
            {state.format || 'no format'} · {beats.length} beats · {state.duration?.toFixed(1)}s
            {locked > 0 && ` · ${locked} locked`}{state.variant > 0 && ` · reroll ${state.variant}`}
          </span>
        </div>
        <span className="st-grow" />
        <div className="st-ratios" title="Aspect ratio — every beat re-lays out, nothing is cropped">
          {RATIOS.map(([r, rw, rh]) => (
            <button key={r} className={`st-ratio ${state.ratio === r ? 'on' : ''}`} disabled={!!busy}
                    onClick={() => state.ratio !== r && setDoc({ ratio: r })} title={r}>
              <span style={{ width: rw, height: rh }} />
            </button>
          ))}
        </div>
        {packs.length > 0 && (
          <label className="st-chip" title="Trend: cuts, moves over stills and sound only">
            Trend
            <select value={state.trend_pack || ''} disabled={!!busy} onChange={e => restyle(e.target.value)}>
              <option value="">none</option>
              {packs.map(p => <option key={p.id} value={p.id}>{p.label || p.id}</option>)}
            </select>
          </label>
        )}
        {(vocab?.voices || []).length > 0 && (
          <label className="st-chip" title="Lines are re-voiced on the next Voice lines">
            Voice
            <select value={state.voice || ''} disabled={!!busy} onChange={e => setDoc({ voice: e.target.value })}>
              {vocab.voices.map(v => <option key={v} value={v}>{v}</option>)}
            </select>
          </label>
        )}
        <div className="st-pop-wrap">
          <button className={`btn btn-ghost btn-sm ${settings ? 'on' : ''}`} onClick={() => setSettings(s => !s)}>
            <Icon name="type" size={13} />Accent & band
          </button>
          {settings && (
            <div className="st-pop">
              <label className="st-field">
                <span className="st-label">Accent <em> · blank samples it per beat from the asset on screen</em></span>
                <input className="input" type="text" placeholder="#C43E2A" defaultValue={state.accent || ''}
                       onBlur={e => (e.target.value || '') !== (state.accent || '') && setDoc({ accent: e.target.value || '' })} />
              </label>
              <label className="st-field">
                <span className="st-label">Caption band <em> · reserves space; nothing burns captions yet</em></span>
                <select className="input" value={state.caption_band || 'none'} disabled={!!busy}
                        onChange={e => setDoc({ captions: { band: e.target.value } })}>
                  {['none', 'bottom', 'middle', 'top'].map(b => <option key={b} value={b}>{b}</option>)}
                </select>
              </label>
            </div>
          )}
        </div>
        <button className={`st-health ${errors ? 'error' : warnings ? 'warning' : 'ok'}`} onClick={() => setReport(r => !(r ?? errors > 0))}
                title="Open the report">
          <span className="st-dot" />{errors ? `${errors} error${errors > 1 ? 's' : ''}` : warnings ? `${warnings} warning${warnings > 1 ? 's' : ''}` : 'Clean'}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={reroll} disabled={!!busy}
                title="Re-cast every unlocked beat from the same brief">
          {busy === 'reroll' ? <><div className="spinner" />Rerolling…</> : <><Icon name="shuffle" size={13} />Reroll unlocked</>}
        </button>
        {vocab?.ai && (
          <button className="btn btn-ghost btn-sm" onClick={() => setReview(true)} disabled={!!busy}>
            <Icon name="sparkles" size={13} />AI review
          </button>
        )}
        <button className="btn btn-ghost btn-sm" onClick={() => setSaving(true)} disabled={!!busy}>
          <Icon name="save" size={13} />Save as format
        </button>
        <button className="btn btn-primary btn-sm" onClick={onRender} disabled={!!busy}>
          <Icon name="film" size={13} />Export
        </button>
      </header>

      {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}
      {banner && (
        <div className={banner.kind === 'warn' ? 'warn-banner' : 'info-panel'}>
          <Icon name="info" size={14} />
          <span>{banner.text}{(banner.lines || []).map((l, i) => <div key={i}>{l}</div>)}</span>
          <button className="st-link" style={{ marginLeft: 'auto' }} onClick={() => setBanner(null)}><Icon name="x" size={12} /></button>
        </div>
      )}

      <div className="st-ed-main">
        {/* The script: what each beat says on screen and out loud, together. */}
        <section className="st-script">
          {beats.map((beat, i) => {
            const bad = beat.issues.some(x => x.severity === 'error')
            const meh = !bad && beat.issues.length > 0
            const words = Object.values(beat.slots).map(v => Array.isArray(v) ? v.join(' · ') : v).filter(Boolean).join(' · ')
            return (
              <div key={beat.id} role="button" tabIndex={0}
                   className={`st-beat ${beat.id === sel ? 'on' : ''} ${beat.id === playing ? 'playing' : ''}`}
                   onClick={() => choose(beat.id)} onKeyDown={e => e.key === 'Enter' && choose(beat.id)}>
                <div className="st-beat-thumb" style={{ aspectRatio: `${w} / ${h}` }}>
                  <img src={beat.thumb_url} alt="" loading="lazy" />
                  {(bad || meh) && <span className={`st-beat-flag ${bad ? 'error' : 'warning'}`}>{beat.issues.length}</span>}
                </div>
                <div className="st-beat-text">
                  <div className="st-beat-top">
                    <b>{i + 1} · {beat.id}</b>
                    <span className="st-muted">{beat.duration.toFixed(1)}s</span>
                    {(state.edited_beats || []).includes(beat.id) && <span className="st-edited" title="Hand-edited since the cast">edited</span>}
                    <button className={`st-lock ${beat.locked ? 'on' : ''}`} disabled={!!busy}
                            title={beat.locked ? 'Unlock — a reroll may replace this beat' : 'Lock — a reroll will leave this beat alone'}
                            onClick={e => { e.stopPropagation(); guard(`lock-${beat.id}`, () => api.lockBrandBeat(state.job_id, beat.id, !beat.locked)) }}>
                      <Icon name={beat.locked ? 'lock' : 'unlock'} size={12} />
                    </button>
                  </div>
                  <span className="st-beat-screen">{words || <em className="st-muted">no copy</em>}</span>
                  {beat.say
                    ? <span className={`st-beat-say ${beat.voiced ? '' : 'unvoiced'}`}>“{beat.say}”{!beat.voiced && ' · not voiced'}</span>
                    : <span className="st-beat-say none">no spoken line</span>}
                </div>
              </div>
            )
          })}
          {unvoiced > 0 && (
            <button className="btn btn-outline btn-sm" onClick={voiceAll} disabled={!!busy}>
              {busy === 'voice' ? <><div className="spinner" />Voicing…</> : <><Icon name="mic" size={13} />Voice {unvoiced} line{unvoiced > 1 ? 's' : ''}</>}
            </button>
          )}
        </section>

        {/* The player, with the boxes the linter measures against drawn over it. */}
        <section className="st-stage">
          <div className="st-stage-frame" style={{ aspectRatio: `${w} / ${h}` }}>
            {mode === 'video' && preview ? (
              <video ref={video} key={preview.url} src={preview.url} controls autoPlay loop muted playsInline
                     onTimeUpdate={e => setClock(e.currentTarget.currentTime)} />
            ) : current && moving ? (
              <video key={api.brandClipUrl(state.job_id, current.id)} src={api.brandClipUrl(state.job_id, current.id)}
                     autoPlay loop muted playsInline controls />
            ) : current ? (
              <img src={shot || api.brandStillUrl(state.job_id, current.id, at, 2)} alt={`${current.id} at ${Math.round(at * 100)}%`} />
            ) : null}
            {overlays.safe && frame.safe && <Box cls="st-ov-safe" box={frame.safe} label="safe area" />}
            {overlays.caption && band && <Box cls="st-ov-band" box={band} label={`${state.caption_band} caption band`} />}
          </div>

          <div className="st-stage-bar">
            <div className="st-seg">
              <button className={mode === 'beat' && !moving ? 'on' : ''} onClick={() => { setMode('beat'); setMoving(false) }}>Still</button>
              <button className={mode === 'beat' && moving ? 'on' : ''} onClick={() => { setMode('beat'); setMoving(true) }} disabled={!current}>Play beat</button>
              <button className={mode === 'video' ? 'on' : ''} disabled={busy === 'preview'}
                      onClick={() => (preview ? setMode('video') : runPreview())}
                      title="The whole video at a third of the size — its own file, never the render's">
                {busy === 'preview' ? <><div className="spinner" />Rendering…</> : 'Whole video'}
              </button>
            </div>
            <span className="st-grow" />
            <button className={`st-chip plain ${overlays.safe ? 'on' : ''}`} onClick={() => toggleOverlay('safe')}>Safe area</button>
            <button className={`st-chip plain ${overlays.caption && band ? 'on' : ''}`} disabled={!band}
                    onClick={() => toggleOverlay('caption')}
                    title={band ? '' : 'No caption band is reserved — set one under Accent & band'}>Caption band</button>
          </div>

          {mode === 'beat' && !moving && current && (
            <div className="st-scrub">
              <input className="st-range" type="range" min="0" max="1" step="0.02" value={at}
                     onChange={e => setAt(Number(e.target.value))} />
              <span className="mono-value">{(at * current.duration).toFixed(2)} / {current.duration.toFixed(2)}s</span>
            </div>
          )}
          {mode === 'video' && preview && (
            <p className="st-muted st-small st-center">
              {preview.size?.[0]}×{preview.size?.[1]} · {preview.fps}fps · the same layout and length as the render,
              {' '}type a few percent smaller. Click a beat to jump to it.
            </p>
          )}
        </section>

        {current && (
          <Inspector
            key={inspectorKey} state={state} beat={current} vocab={vocab} assets={assets}
            tab={tab} setTab={setTab} at={at} moving={moving || mode === 'video'}
            onChanged={setState} onPending={setPending} onShot={setShot}
            onVoiceAll={voiceAll} busyAll={busy === 'voice'}
          />
        )}
      </div>

      <Timeline state={state} sel={sel} choose={choose} lead={lead}
                clock={mode === 'video' && preview ? clock : null} />

      {(report ?? errors > 0) && <Report state={state} />}

      {saving && <SaveFormat state={state} onClose={() => setSaving(false)} />}
      {review && <Critique state={state} onChanged={setState} onClose={() => setReview(false)} />}
    </div>
  )
}

function Box({ cls, box, label }) {
  const [l, t, r, b] = box
  return (
    <div className={`st-ov ${cls}`} style={{ left: `${l * 100}%`, top: `${t * 100}%`,
                                             width: `${(r - l) * 100}%`, height: `${(b - t) * 100}%` }}>
      <span>{label}</span>
    </div>
  )
}

/**
 * Lengths, cuts and the voice on one time axis. A voice segment is drawn where
 * `compose.narrated` will place it — the beat's start plus the lead — so a line
 * longer than its beat visibly runs past the beat's edge.
 */
function Timeline({ state, sel, choose, lead, clock }) {
  const beats = state.beats || []
  const total = state.duration || beats.reduce((s, b) => s + b.duration, 0) || 1
  const ticks = useMemo(() => {
    const step = total > 40 ? 10 : total > 16 ? 5 : 2
    return Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step)
  }, [total])
  const cutLabel = (id) => (id || 'cut').replace(/_/g, ' ')
  const pct = (s) => `${(s / total) * 100}%`

  return (
    <section className="st-tl">
      <div className="st-tl-ruler">
        <span className="st-tl-name" />
        <div className="st-tl-track">{ticks.map(t => <i key={t} style={{ left: pct(t) }}>{t}s</i>)}</div>
      </div>
      <div className="st-tl-lane">
        <span className="st-tl-name">Beats</span>
        <div className="st-tl-track">
          {beats.map((b, i) => (
            <button key={b.id} className={`st-tl-beat ${b.id === sel ? 'on' : ''} ${b.locked ? 'locked' : ''}`}
                    style={{ left: pct(b.start), width: pct(b.duration), backgroundImage: `url(${b.thumb_url})` }}
                    onClick={() => choose(b.id)} title={`${b.id} · ${b.label} · ${b.duration.toFixed(2)}s`}>
              <span>{b.id}</span>
              {b.locked && <Icon name="lock" size={10} />}
              {i < beats.length - 1 && <em className="st-tl-cut" title={`cut: ${cutLabel(b.transition_out)}`}>{cutLabel(b.transition_out)}</em>}
            </button>
          ))}
        </div>
      </div>
      <div className="st-tl-lane">
        <span className="st-tl-name">Voice</span>
        <div className="st-tl-track">
          {beats.map(b => {
            if (!b.say) return null
            const secs = b.voiced && b.line_seconds ? b.line_seconds : null
            const spill = secs && lead + secs > b.duration
            return (
              <button key={b.id} className={`st-tl-line ${secs ? '' : 'unvoiced'} ${spill ? 'spill' : ''}`}
                      style={{ left: pct(b.start + lead), width: pct(secs || Math.max(0.4, b.duration - lead)) }}
                      onClick={() => choose(b.id)}
                      title={secs ? `${b.id}: ${secs.toFixed(2)}s line in a ${b.duration.toFixed(2)}s beat${spill ? ' — runs into the next beat' : ''}`
                                  : `${b.id}: not voiced yet`}>
                {secs ? <Wave seed={b.id} /> : <span>not voiced</span>}
              </button>
            )
          })}
          {!beats.some(b => b.say) && <span className="st-tl-empty">No spoken lines — write one on a beat's Voice tab.</span>}
        </div>
      </div>
      <div className="st-tl-lane">
        <span className="st-tl-name">Sound</span>
        <div className="st-tl-track">
          <span className="st-tl-empty">
            {state.audio?.bed ? `Bed: ${state.audio.bed}${state.audio.duck ? ' · ducked under the voice' : ''}`
              : `No bed${state.trend_pack ? ` · ${state.trend_pack} ships without one` : ''}`}
          </span>
        </div>
      </div>
      {clock !== null && <div className="st-tl-head" style={{ left: `calc(12px + var(--tl-name) + (100% - 24px - var(--tl-name)) * ${Math.min(1, clock / total)})` }} />}
    </section>
  )
}

/** A decorative waveform, stable per beat so it does not shimmer on re-render. */
function Wave({ seed }) {
  const bars = useMemo(() => {
    let x = [...String(seed)].reduce((a, c) => a * 31 + c.charCodeAt(0), 7) >>> 0
    return Array.from({ length: 28 }, () => { x = (x * 1103515245 + 12345) >>> 0; return 25 + (x % 70) })
  }, [seed])
  return <span className="st-wave">{bars.map((v, i) => <i key={i} style={{ height: `${v}%` }} />)}</span>
}

/**
 * The document-level report. Two halves with different lifetimes: the linter's
 * issues are measured from the document on screen; a cast note describes a
 * decision made before anyone touched it. An edited document says which half is
 * history. A beat's own issues sit in its inspector and on its script row, so
 * "nothing here" is not "every check passes" — the counts are the document's.
 */
function Report({ state }) {
  const issues = state.issues || []
  const notes = state.notes || []
  const onBeats = (state.counts?.errors || 0) + (state.counts?.warnings || 0)
  const beatIssues = (state.beats || []).reduce((n, b) => n + b.issues.length, 0)
  return (
    <section className="st-report">
      <h3>Report</h3>
      <p className="st-muted st-small">Mechanical checks over the document as it stands. Nothing here blocks a
        {' '}render — it tells you what a viewer would notice.</p>
      {issues.map((issue, i) => (
        <div key={`i${i}`} className={`report-line ${issue.severity}`}>
          <Icon name={issue.severity === 'error' ? 'alert' : 'info'} size={13} />
          <span><code>{issue.element}</code> {issue.message}</span>
        </div>
      ))}
      {!issues.length && (
        <div className="report-line note">
          <Icon name="check" size={13} />
          <span>{onBeats > 0 || beatIssues > 0
            ? `Nothing at the document level — ${beatIssues} issue(s) are on the beats, flagged in the script.`
            : 'Every check passes on the current document.'}</span>
        </div>
      )}
      {notes.length > 0 && (
        <>
          <h4 className="report-heading">From casting{state.variant > 0 ? ` · reroll ${state.variant}` : ''}</h4>
          <p className="st-muted st-small">
            {state.edited
              ? 'What the caster could not honour. The document has been edited since, so some of these may already be resolved — the checks above are the live ones.'
              : 'What the caster could not honour from the brief.'}
          </p>
          {notes.map((note, i) => (
            <div key={`n${i}`} className="report-line note"><Icon name="info" size={13} /><span>{note}</span></div>
          ))}
        </>
      )}
    </section>
  )
}
