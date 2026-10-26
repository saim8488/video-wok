import { useState, useEffect, useMemo } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'
import TargetTagger from './TargetTagger'

export const TABS = [
  ['design',   'Design'],
  ['backdrop', 'Backdrop'],
  ['cut',      'Cut'],
  ['voice',    'Voice'],
  ['mark',     'Mark'],
]

/** A beat as the inspector's draft starts from it. */
const draftOf = (beat) => ({
  slots: { ...beat.slots },
  template: beat.template,
  bg: beat.bg?.asset || '',
  motion: beat.bg?.motion || '',
  transition_out: beat.transition_out || 'cut',
  seconds: beat.duration,
  // The spoken line (Phase 12). Copy, so it lives beside the slots, but not a
  // slot — nothing draws it, and it survives a template switch untouched.
  say: beat.say || '',
  // null when this beat has no mark. The nudge travels as part of it because it
  // is part of one field: a mark is an asset, a target, a placement and the
  // correction somebody made after looking at where it landed.
  mark: beat.mark ? {
    asset: beat.mark.asset, target: beat.mark.target,
    placement: beat.mark.placement,
    offset: [...(beat.mark.offset || [0, 0])], scale: beat.mark.scale ?? 1,
  } : null,
})

/**
 * One inspector for the selected beat (Phase 15), replacing the loupe.
 *
 * Every control the loupe had is here, grouped by what it changes: Design
 * (template and copy), Backdrop (plate and move), Cut (the transition out and
 * the length), Voice (the spoken line) and Mark (a mark stuck to tracked
 * footage). The controls are still exactly `critique.EDIT_KEYS` — the same
 * vocabulary a model gets, enforced by the same function on the way in — and
 * there is still no control for a coordinate, a font size or a scrim.
 *
 * Edits are still batched behind Apply. One round trip per intent means the
 * report you read belongs to the document you have, and a half-typed headline
 * never re-lays out the beat under the cursor. The draft survives switching
 * tabs, so a template change and the copy it needs go out as one edit — the
 * ordinary case `critique.apply` checks copy against the template the beat will
 * HAVE for.
 */
export default function Inspector({ state, beat, vocab, assets, tab, setTab, at, moving,
                                    onChanged, onPending, onShot, onVoiceAll, busyAll }) {
  const [draft,   setDraft]   = useState(() => draftOf(beat))
  const [busy,    setBusy]    = useState(false)
  const [error,   setError]   = useState('')
  const [refused, setRefused] = useState([])
  // Which choice is showing its option grid, if any. One at a time: the grids
  // are eight and five clips playing at once.
  const [grid,    setGrid]    = useState('')
  const [options, setOptions] = useState({})
  const [loading, setLoading] = useState('')
  // Targets for a plate that is drafted but not applied. Empty for the saved
  // one, which arrives on the state and needs no request.
  const [drafted, setDrafted] = useState([])
  // Targets re-read after tagging in the browser (Phase 7b): the state's
  // `beat.targets` was read before the tag existed.
  const [retagged, setRetagged] = useState(null)
  const [tagging,  setTagging]  = useState(false)

  const spec = useMemo(
    () => vocab?.templates?.find(t => t.id === draft.template) || null,
    [vocab, draft.template])
  const accepts = spec?.slots || beat.accepts || []
  const needs   = spec?.needs || beat.needs || []

  const stills = (assets || []).filter(a => a.usable && a.kind === 'image')
  // Clips are a separate group rather than a second class: a clip has a length
  // it can be outlasted by, and it brings its own move.
  const clips = (assets || []).filter(a => a.usable && a.kind === 'video')
  const bgIsClip = !!draft.bg && clips.some(a => `brand:${a.id}` === draft.bg)

  // A drafted plate's targets, or the saved plate's. Reading only the saved
  // ones made the panel answer for the old plate while its enabled state
  // answered for the new one.
  const plateChangedFromSaved = draft.bg !== (beat.bg?.asset || '')
  const targets = retagged ?? (plateChangedFromSaved ? drafted : (beat.targets || []))
  const clipAsset = bgIsClip ? clips.find(a => `brand:${a.id}` === draft.bg) : null

  // The last beat's transition has nothing to cut to.
  const isLast = state.beats?.[state.beats.length - 1]?.id === beat.id

  const markChanged = JSON.stringify(draft.mark || null) !== JSON.stringify(
    beat.mark ? { asset: beat.mark.asset, target: beat.mark.target,
                  placement: beat.mark.placement,
                  offset: [...(beat.mark.offset || [0, 0])], scale: beat.mark.scale ?? 1 } : null)

  // Only what actually differs goes in the edit. An edit naming every field
  // would rewrite the beat on every Apply, which makes "what did I change"
  // unanswerable from the document and turns a no-op into a diff.
  const edit = () => {
    const out = { beat: beat.id }
    const copy = {}
    for (const slot of accepts) {
      const now = draft.slots[slot]
      const was = beat.slots[slot]
      const nowText = Array.isArray(now) ? now.join('\n') : (now ?? '')
      const wasText = Array.isArray(was) ? was.join('\n') : (was ?? '')
      if (nowText !== wasText) {
        copy[slot] = slot === 'items'
          ? nowText.split('\n').map(s => s.trim()).filter(Boolean)
          : nowText.trim()
      }
    }
    // A slot the new template does not read is blanked rather than carried: the
    // loader would drop it anyway and report a repair, and a repair caused by
    // the editor is the editor's bug.
    for (const slot of Object.keys(beat.slots)) {
      if (!accepts.includes(slot)) copy[slot] = ''
    }
    if (Object.keys(copy).length) out.copy = copy
    if (draft.template !== beat.template) out.template = draft.template
    if (draft.transition_out !== (beat.transition_out || 'cut')) out.transition_out = draft.transition_out
    if (draft.say.trim() !== (beat.say || '')) out.say = draft.say.trim()
    if (Math.abs(Number(draft.seconds) - beat.duration) > 0.005) out.seconds = Number(draft.seconds)
    // Plate and move are one `bg` field. A clip's move is derived, so it is not
    // a value to send — the loader would rewrite it and report a repair.
    const plateChanged = draft.bg !== (beat.bg?.asset || '')
    const motion = bgIsClip ? 'hold' : draft.motion
    const motionChanged = motion !== (beat.bg?.motion || '')
    if (plateChanged && !draft.bg) {
      out.bg = 'none'
    } else if (plateChanged || motionChanged) {
      out.bg = {}
      if (plateChanged)  out.bg.asset  = draft.bg
      if (motionChanged) out.bg.motion = motion
    }
    // The mark goes whole or not at all; `critique.apply` merges it and checks
    // it against the plate the beat will HAVE.
    if (markChanged) out.mark = draft.mark ? { ...draft.mark } : 'none'
    return out
  }

  const changes = Object.keys(edit()).filter(k => k !== 'beat')
  const pending = changes.length > 0
  useEffect(() => { onPending(pending) }, [pending])   // eslint-disable-line react-hooks/exhaustive-deps

  // A drafted mark is rendered as a still for the player, debounced: a nudge
  // slider fires on every pixel of travel and the answer is a decode, a warp
  // and a PNG. Only while the draft differs — otherwise the plain still is
  // cheaper, cached and scrubbable.
  useEffect(() => {
    if (!markChanged || moving) { onShot(''); return }
    let url = ''
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        url = await api.brandMarkStill(state.job_id, beat.id, draft.mark, draft.bg, at, 2)
        if (cancelled) { URL.revokeObjectURL(url); return }
        onShot(url)
      } catch { /* a preview frame failing is not worth the panel; Apply reports */ }
    }, 260)
    return () => {
      cancelled = true
      clearTimeout(timer)
      if (url) URL.revokeObjectURL(url)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [markChanged, moving, at, JSON.stringify(draft.mark), draft.bg, state.job_id, beat.id])
  useEffect(() => () => onShot(''), [])   // eslint-disable-line react-hooks/exhaustive-deps

  // A re-read target list belongs to the plate it was read for; a drafted plate
  // fetches its own and clears a mark measured in the plate that is leaving.
  useEffect(() => { setRetagged(null) }, [draft.bg])
  useEffect(() => {
    if (!plateChangedFromSaved) { setDrafted([]); return }
    setDraft(d => (d.mark ? { ...d, mark: null } : d))
    if (!bgIsClip || !state.brand) { setDrafted([]); return }
    let live = true
    api.getBrandTargets(state.brand, draft.bg.replace(/^brand:/, ''))
      .then(res => { if (live) setDrafted(res.targets || []) })
      .catch(() => { if (live) setDrafted([]) })
    return () => { live = false }
  }, [plateChangedFromSaved, bgIsClip, draft.bg, state.brand])

  const run = async (fn) => {
    setError(''); setRefused([]); setBusy(true)
    try { return await fn() }
    catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  const apply = () => run(async () => {
    const next = await api.editBrandBeats(state.job_id, [edit()])
    setRefused(next.refused || [])
    onChanged(next)
  })
  const drop = () => {
    if (!window.confirm(`Drop ${beat.id}? Every later beat moves up to close the gap.`)) return
    run(async () => onChanged(await api.editBrandBeats(state.job_id, [{ beat: beat.id, drop: true }])))
  }
  const toggleLock = () => run(async () => onChanged(await api.lockBrandBeat(state.job_id, beat.id, !beat.locked)))
  const revert = () => { setDraft(draftOf(beat)); setRefused([]); setError('') }

  // Opening a grid renders every candidate server-side, so it is a click rather
  // than automatic: thirteen clips on every selection would make the common
  // case pay for the rare one.
  const openGrid = async (kind) => {
    if (grid === kind) { setGrid(''); return }
    setGrid(kind); setError('')
    if (options[kind]) return
    setLoading(kind)
    try {
      const res = await api.brandBeatOptions(state.job_id, beat.id, kind)
      setOptions(o => ({ ...o, [kind]: res.options }))
    } catch (e) {
      setError(e.message); setGrid('')
    } finally { setLoading('') }
  }

  const marks = stills.map(a => ({ ...a, ref: `brand:${a.id}` }))
  const nudgeRange = vocab?.mark_nudge || [-1.5, 1.5]
  const scaleRange = vocab?.mark_scale || [0.2, 2.5]
  const setMark = (patch) => setDraft(d => ({
    ...d,
    mark: patch === null ? null : {
      placement: vocab?.placements?.[0] || 'on', offset: [0, 0], scale: 1,
      ...(d.mark || {}), ...patch,
    },
  }))
  const setSlot = (slot, value) => setDraft(d => ({ ...d, slots: { ...d.slots, [slot]: value } }))
  const text = (slot) => {
    const v = draft.slots[slot]
    return Array.isArray(v) ? v.join('\n') : (v ?? '')
  }

  // What each template would do with the copy as drafted. The template is
  // scored from the copy (`cast._eligible`), so the tiles say what switching
  // costs rather than showing ten pictures to pick the prettiest from — that
  // grid was rejected in Phase 6 for inviting exactly the choice the scoring
  // exists to prevent.
  const filled = Object.entries(draft.slots)
    .filter(([, v]) => (Array.isArray(v) ? v.join('').trim() : String(v ?? '').trim()))
    .map(([k]) => k)
  const fits = (vocab?.templates || []).map(t => {
    const drops = filled.filter(s => !t.slots.includes(s))
    const missing = t.needs.filter(s => !filled.includes(s))
    return { ...t, drops, missing, rank: missing.length ? 2 : drops.length ? 1 : 0 }
  }).sort((a, b) => a.rank - b.rank)

  const lead = state.narration?.lead ?? 0.25
  const tail = state.narration?.tail ?? 0.3
  const spills = beat.voiced && beat.line_seconds && lead + beat.line_seconds + tail > beat.duration + 0.01
  const locked = beat.locked

  return (
    <aside className="st-insp">
      <header className="st-insp-head">
        <div>
          <b>{beat.id}</b>
          <span className="st-muted">{beat.label} · {beat.duration.toFixed(2)}s</span>
        </div>
        <button className={`btn btn-sm ${locked ? 'btn-primary' : 'btn-outline'}`} onClick={toggleLock} disabled={busy}
                title={locked ? 'Unlock: a reroll may replace this beat, and it can be edited'
                              : 'Lock: a reroll leaves this beat alone, and edits are refused'}>
          <Icon name={locked ? 'lock' : 'unlock'} size={13} />{locked ? 'Locked' : 'Lock'}
        </button>
      </header>

      <nav className="st-tabs st-insp-tabs">
        {TABS.map(([id, label]) => (
          <button key={id} className={`st-tab ${tab === id ? 'on' : ''}`} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </nav>

      <div className="st-insp-body">
        {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}
        {refused.length > 0 && (
          <div className="warn-banner"><Icon name="info" size={15} />
            <span>{refused.map((r, i) => <div key={i}>{r}</div>)}</span></div>
        )}
        {locked && (
          <div className="info-panel"><Icon name="lock" size={13} /> Locked. Unlock to edit — an edit
            {' '}against a locked beat is refused, not silently applied.</div>
        )}
        {beat.issues.length > 0 && (
          <div className="st-insp-issues">
            {beat.issues.map((issue, i) => (
              <div key={i} className={`report-line ${issue.severity}`}>
                <Icon name={issue.severity === 'error' ? 'alert' : 'info'} size={13} />
                <span>{issue.message}</span>
              </div>
            ))}
          </div>
        )}

        {tab === 'design' && (
          <>
            <div className="st-field">
              <span className="st-label">Template · {fits.filter(t => t.rank === 0).length} read all of this copy</span>
              <div className="st-tiles st-tiles-2">
                {fits.map(t => (
                  <button key={t.id} disabled={locked}
                          className={`st-tile st-tile-text ${draft.template === t.id ? 'on' : ''} ${t.rank ? 'weak' : ''}`}
                          onClick={() => setDraft(d => ({ ...d, template: t.id }))}
                          title={t.rank === 2 ? `Needs ${t.missing.join(', ')}, which this beat has no copy for`
                               : t.rank === 1 ? `Would not draw ${t.drops.join(', ')}` : 'Reads all of this copy'}>
                    <b>{t.label}</b>
                    <small>{t.rank === 2 ? `needs ${t.missing.join(', ')}`
                          : t.rank === 1 ? `drops ${t.drops.join(', ')}` : t.slots.join(' · ')}</small>
                  </button>
                ))}
              </div>
            </div>
            {accepts.map(slot => (
              <label key={slot} className="st-field">
                <span className="st-label">
                  {slot.replace(/_/g, ' ')}
                  {needs.includes(slot) && <em> · required</em>}
                  {slot === 'items' && <em> · one per line</em>}
                </span>
                {slot === 'items'
                  ? <textarea className="textarea" rows={3} disabled={locked}
                              value={text(slot)} onChange={e => setSlot(slot, e.target.value)} />
                  : <input className="input" disabled={locked}
                           value={text(slot)} onChange={e => setSlot(slot, e.target.value)} />}
              </label>
            ))}
          </>
        )}

        {tab === 'backdrop' && (
          <>
            <div className="st-field">
              <span className="st-label">Plate</span>
              <div className="st-tiles st-tiles-3">
                <button className={`st-tile st-tile-pic none ${!draft.bg ? 'on' : ''}`} disabled={locked}
                        onClick={() => setDraft(d => ({ ...d, bg: '' }))}>
                  <span>None</span>
                </button>
                {[...stills, ...clips].map(a => {
                  const ref = `brand:${a.id}`
                  return (
                    <button key={a.id} className={`st-tile st-tile-pic ${draft.bg === ref ? 'on' : ''}`} disabled={locked}
                            onClick={() => setDraft(d => ({ ...d, bg: ref }))} title={`${a.role} / ${a.id}`}>
                      {a.kind === 'video'
                        ? <video src={a.url} muted playsInline preload="metadata"
                                 onMouseEnter={e => e.currentTarget.play().catch(() => {})}
                                 onMouseLeave={e => e.currentTarget.pause()} />
                        : <img src={a.url} alt={a.id} loading="lazy" />}
                      <span>{a.id}{a.kind === 'video' && a.seconds ? ` · ▶ ${a.seconds.toFixed(1)}s` : ''}</span>
                    </button>
                  )
                })}
              </div>
              {!stills.length && !clips.length && (
                <p className="st-muted st-small">This kit has no usable plates. Add b-roll on the Brands page.</p>
              )}
              {bgIsClip && (
                <p className="st-muted st-small">Footage. Past its last frame the beat holds that frame — the
                  {' '}report says by how much.</p>
              )}
            </div>
            <div className="st-field">
              <span className="st-label">Move {bgIsClip && <em> · the footage supplies its own</em>}</span>
              <div className="st-tiles st-tiles-3">
                {(vocab?.motions || []).map(m => (
                  <button key={m} className={`st-tile st-tile-text ${!bgIsClip && draft.motion === m ? 'on' : ''}`}
                          disabled={locked || !draft.bg || bgIsClip}
                          onClick={() => setDraft(d => ({ ...d, motion: m }))}>
                    <b>{m.replace(/_/g, ' ')}</b>
                  </button>
                ))}
              </div>
              <OptionGrid kind="motion" label="See the moves" state={state} grid={grid} options={options}
                          loading={loading} openGrid={openGrid}
                          disabled={locked || !draft.bg || bgIsClip}
                          why={!draft.bg ? 'No backdrop, so no move to see' : bgIsClip ? 'Footage supplies its own move' : ''}
                          chosen={draft.motion} onPick={v => { setDraft(d => ({ ...d, motion: v })); setGrid('') }} />
            </div>
          </>
        )}

        {tab === 'cut' && (
          <>
            <div className="st-field">
              <span className="st-label">Cut into the next beat {isLast && <em> · the last beat has nothing to cut to</em>}</span>
              <div className="st-tiles st-tiles-2">
                {(vocab?.transitions || []).map(t => (
                  <button key={t.id} className={`st-tile st-tile-text ${draft.transition_out === t.id ? 'on' : ''}`}
                          disabled={locked || isLast}
                          onClick={() => setDraft(d => ({ ...d, transition_out: t.id }))}>
                    <b>{t.label}</b>
                  </button>
                ))}
              </div>
              <OptionGrid kind="transition" label="See the cuts" state={state} grid={grid} options={options}
                          loading={loading} openGrid={openGrid} disabled={locked || isLast}
                          why={isLast ? 'The last beat has nothing to cut to' : ''}
                          chosen={draft.transition_out}
                          onPick={v => { setDraft(d => ({ ...d, transition_out: v })); setGrid('') }} />
            </div>
            <label className="st-field">
              <span className="st-label">Length <em> · every later beat shifts to keep the cut</em></span>
              <div className="st-row">
                <input className="st-range" type="range" min={vocab?.beat_seconds?.[0] || 1.2} max="8" step="0.05"
                       disabled={locked} value={draft.seconds}
                       onChange={e => setDraft(d => ({ ...d, seconds: Number(e.target.value) }))} />
                <span className="mono-value">{Number(draft.seconds).toFixed(2)}s</span>
              </div>
              {beat.voiced && beat.line_seconds > 0 && (
                <span className="st-muted st-small">
                  The line needs {(lead + beat.line_seconds + tail).toFixed(2)}s with its lead-in and breath.
                </span>
              )}
            </label>
          </>
        )}

        {tab === 'voice' && (
          <>
            <label className="st-field">
              <span className="st-label">Spoken line <em> · what the voice says over this beat</em></span>
              <textarea className="textarea" rows={3} disabled={locked}
                        placeholder="Your coffee is going stale faster than you think."
                        value={draft.say} onChange={e => setDraft(d => ({ ...d, say: e.target.value }))} />
            </label>
            <div className="st-voice-state">
              {!beat.say
                ? <span className="st-muted">No line on this beat yet.</span>
                : beat.voiced
                  ? <span className={spills ? 'st-bad' : 'st-muted'}>
                      Voiced in <b>{state.voice}</b>: {beat.line_seconds?.toFixed(2)}s of a {beat.duration.toFixed(2)}s beat
                      {spills && ' — it runs into the next beat. Voice lines again to refit, or lengthen the beat.'}
                    </span>
                  : <span className="st-warn">Not voiced yet in {state.voice}.</span>}
            </div>
            {beat.line_url && draft.say.trim() === (beat.say || '') && (
              <audio controls preload="none" src={beat.line_url} className="st-audio" />
            )}
            <div className="st-row">
              <button className="btn btn-outline btn-sm" onClick={onVoiceAll} disabled={busyAll || !state.narration?.lines}
                      title="Voice every line not voiced yet, then fit each unlocked beat to its line">
                {busyAll ? <><div className="spinner" />Voicing…</>
                  : <><Icon name="mic" size={13} />Voice lines · {state.narration?.voiced || 0}/{state.narration?.lines || 0}</>}
              </button>
              <span className="st-muted st-small">Applies to the whole video. Apply this line first if you changed it.</span>
            </div>
          </>
        )}

        {tab === 'mark' && (
          <div className="st-field">
            <span className="st-label">
              Mark on the footage
              {bgIsClip && clipAsset && state.brand && (
                <button type="button" className="st-link" style={{ marginLeft: 8 }} onClick={() => setTagging(true)}>
                  <Icon name="tag" size={12} /> Tag a region…
                </button>
              )}
            </span>
            {bgIsClip && targets.length > 0 && marks.length > 0 ? (
              <>
                <div className="grid-2">
                  <select className="input" disabled={locked} value={draft.mark?.target || ''}
                          onChange={e => setMark(e.target.value
                            ? { target: e.target.value, asset: draft.mark?.asset || marks[0]?.ref || '' }
                            : null)}>
                    <option value="">— no mark —</option>
                    {targets.map(t => (
                      <option key={t.id} value={t.id} disabled={!t.usable} title={t.rejected || ''}>
                        {t.id} · {t.kind}{t.usable ? ` · ${t.seconds.toFixed(1)}s` : ' · not trackable'}
                      </option>
                    ))}
                  </select>
                  <select className="input" disabled={locked || !draft.mark} value={draft.mark?.asset || ''}
                          onChange={e => setMark({ asset: e.target.value })}>
                    {marks.map(a => <option key={a.ref} value={a.ref}>{a.role} / {a.id}</option>)}
                  </select>
                </div>
                {draft.mark && (
                  <>
                    <div className="st-row" style={{ marginTop: 8 }}>
                      {(vocab?.placements || ['on']).map(p => (
                        <button key={p} disabled={locked} onClick={() => setMark({ placement: p })}
                                className={`btn btn-sm ${draft.mark.placement === p ? 'btn-primary' : 'btn-ghost'}`}>{p}</button>
                      ))}
                    </div>
                    {/* The drift correction, in target widths so a nudge reads the
                        same at every ratio, bounded by the server's own range. */}
                    {[['across', 0], ['down', 1]].map(([label, axis]) => (
                      <label key={label} className="st-field st-field-tight">
                        <span className="st-label">{label}</span>
                        <div className="st-row">
                          <input className="st-range" type="range" disabled={locked}
                                 min={nudgeRange[0]} max={nudgeRange[1]} step="0.01" value={draft.mark.offset[axis]}
                                 onChange={e => setMark({ offset: draft.mark.offset.map(
                                   (v, i) => i === axis ? Number(e.target.value) : v) })} />
                          <span className="mono-value">{draft.mark.offset[axis] >= 0 ? '+' : ''}{draft.mark.offset[axis].toFixed(2)}</span>
                        </div>
                      </label>
                    ))}
                    <label className="st-field st-field-tight">
                      <span className="st-label">size</span>
                      <div className="st-row">
                        <input className="st-range" type="range" disabled={locked}
                               min={scaleRange[0]} max={scaleRange[1]} step="0.05" value={draft.mark.scale}
                               onChange={e => setMark({ scale: Number(e.target.value) })} />
                        <span className="mono-value">{draft.mark.scale.toFixed(2)}x</span>
                      </div>
                    </label>
                    <span className="st-muted st-small">The player shows the draft; nothing is written until Apply.</span>
                  </>
                )}
              </>
            ) : (
              <p className="st-muted st-small">
                {!bgIsClip
                  ? 'A mark tracks a region of moving footage. Put a clip behind this beat on the Backdrop tab and its tagged targets appear here.'
                  : !targets.length
                  ? 'Nothing tagged on this clip yet. "Tag a region" draws one on a frame of the clip.'
                  : 'This kit has footage to stick something to and nothing to stick. Add a cutout to logo/ or product/.'}
              </p>
            )}
          </div>
        )}
      </div>

      <footer className="st-insp-foot">
        <button className="btn btn-primary btn-sm" onClick={apply} disabled={busy || locked || !pending}>
          {busy ? <><div className="spinner" />Applying…</>
            : <><Icon name="check" size={13} />Apply{pending ? ` ${changes.length} change${changes.length > 1 ? 's' : ''}` : ''}</>}
        </button>
        <button className="btn btn-ghost btn-sm" onClick={revert} disabled={busy || !pending}>Revert</button>
        <span className="st-grow" />
        <button className="btn btn-ghost btn-sm st-danger" onClick={drop} disabled={busy || locked}>
          <Icon name="trash" size={13} />Drop beat
        </button>
      </footer>

      {tagging && clipAsset && (
        <TargetTagger
          brand={state.brand} clip={clipAsset}
          onClose={() => setTagging(false)}
          onTagged={() => api.getBrandTargets(state.brand, clipAsset.id)
            .then(r => setRetagged(r.targets || []))
            .catch(() => {})}
        />
      )}
    </aside>
  )
}

/**
 * The same vocabulary as pictures: every option rendered against this beat.
 * Nobody knows what `push_up` looks like against this pair of beats until they
 * see it. A click, never automatic. Picking only moves the draft; Apply is still
 * the one way in.
 */
function OptionGrid({ kind, label, state, grid, options, loading, openGrid, disabled, why, chosen, onPick }) {
  const [w, h] = state.size || [9, 16]
  return (
    <>
      <button className={`btn btn-sm ${grid === kind ? 'btn-primary' : 'btn-ghost'}`} style={{ alignSelf: 'flex-start' }}
              onClick={() => openGrid(kind)} disabled={disabled || loading === kind} title={why}>
        {loading === kind ? <><div className="spinner" />Rendering…</> : <><Icon name="film" size={13} />{label}</>}
      </button>
      {grid === kind && options[kind] && (
        <div className="option-grid st-option-grid">
          {options[kind].map(option => (
            <button key={option.id} className={`option-tile${chosen === option.id ? ' chosen' : ''}`}
                    title={`Use ${option.label}`} aria-label={`Use ${option.label}`}
                    aria-pressed={chosen === option.id} onClick={() => onPick(option.id)}>
              <video src={option.url} autoPlay loop muted playsInline style={{ aspectRatio: `${w} / ${h}` }} />
              <span className="option-label">
                {option.label}
                {option.current && <span className="badge badge-muted">now</span>}
              </span>
            </button>
          ))}
        </div>
      )}
    </>
  )
}
