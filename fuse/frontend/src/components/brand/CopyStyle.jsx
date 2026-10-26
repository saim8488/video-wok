import { useEffect, useRef, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'
import { slugify } from './SaveFormat'

/**
 * Copy a style (Phase 16): a reel in, a format out — BRANDS.md Phase 8, as a
 * page rather than a panel under a dropdown.
 *
 * Every tool in this category has an "ad clone", and every one of them is a
 * black box. This one measures every cut to the frame, which is worth showing,
 * so the measurement is the centre of the page: the reel's shots at their real
 * lengths with the kind of cut between each pair, grouped into the beats a
 * template can hold, one row per beat to label.
 *
 * Three things carried over from the panel, unchanged:
 *
 * **Measured, then labelled — never the other way round.** The beat rows come
 * from the measurement and cannot be added, removed or retimed here. What a
 * person (or the vision model) fills in is what measuring cannot see.
 *
 * **The preview is the save.** "What gets saved" is the same endpoint with
 * `dry_run`, so what is on screen is exactly what lands on disk.
 *
 * **Only the shape travels.** The reel was deleted the moment it was measured;
 * no field carries its words, and the notes say what stayed behind.
 */
export default function CopyStyle({ vocab, onSaved, onFormats }) {
  const [ref,      setRef]      = useState(null)
  const [labels,   setLabels]   = useState(null)
  const [recent,   setRecent]   = useState(null)
  const [guidance, setGuidance] = useState('')
  const [slug,     setSlug]     = useState('from-a-reel')
  const [label,    setLabel]    = useState('')
  const [desc,     setDesc]     = useState('')
  const [preview,  setPreview]  = useState(null)
  const [busy,     setBusy]     = useState('')        // '', 'upload', 'read', 'save', 'open'
  const [error,    setError]    = useState('')
  const [saved,    setSaved]    = useState(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef(null)

  const templates = vocab?.templates || []

  useEffect(() => {
    let live = true
    api.listBrandReferences().then(r => live && setRecent(r.references || [])).catch(() => live && setRecent([]))
    return () => { live = false }
  }, [saved])

  const adopt = (state, name = '') => {
    setRef(state); setLabels(state.labels); setSaved(null); setPreview(null)
    setSlug(slugify((name || state.name || '').replace(/\.[^.]+$/, '')) || 'from-a-reel')
  }

  const upload = async (file) => {
    if (!file) return
    setError(''); setBusy('upload')
    try { adopt(await api.uploadBrandReference(file), file.name) }
    catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  const open = async (id) => {
    setError(''); setBusy('open')
    try { adopt(await api.getBrandReference(id)) }
    catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  const read = async () => {
    setError(''); setBusy('read')
    try {
      const state = await api.readBrandReference(ref.id, guidance)
      setRef(state); setLabels(state.labels)
    } catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  // The preview follows the labels and the name — both change the derivation —
  // and not the label or the description, which are display text. Debounced,
  // because a role name is typed a character at a time.
  useEffect(() => {
    if (!ref || !labels || saved) return
    const clean = slugify(slug)
    if (!clean) { setPreview(null); return }
    let live = true
    const timer = setTimeout(async () => {
      try {
        const r = await api.deriveBrandReference(ref.id, clean, { labels, dryRun: true })
        if (live) { setPreview(r); setError('') }
      } catch (e) {
        if (live) { setPreview(null); setError(e.message) }
      }
    }, 300)
    return () => { live = false; clearTimeout(timer) }
  }, [ref, labels, slug, saved])

  const save = async () => {
    if (preview?.existed && !window.confirm(`A format called ${preview.format.id} already exists. `
      + 'Saving over it changes every future cast that names it. Replace it?')) return
    setError(''); setBusy('save')
    try {
      setSaved(await api.deriveBrandReference(ref.id, slugify(slug),
        { labels, label, description: desc, overwrite: !!preview?.existed }))
    } catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  const setRow = (index, key, value) => setLabels(prev => ({
    ...prev, beats: prev.beats.map((row, i) => (i === index ? { ...row, [key]: value } : row)),
  }))

  const reading = ref?.reading
  const roles = preview?.format?.roles || []
  const span  = preview?.summary?.seconds

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>Copy a style</h1>
          <p>Drop a reel whose <em>structure</em> is worth borrowing. Every cut is measured to the frame and the
            shots are grouped into beats; then the file is deleted. Its footage, audio and words stay behind —
            only the shape reaches the library.</p>
        </div>
        <span className="st-grow" />
        {ref && (
          <button className="btn btn-outline btn-sm" onClick={() => { setRef(null); setLabels(null); setSaved(null) }}>
            <Icon name="upload" size={13} />Another reel
          </button>
        )}
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}

      {!ref ? (
        <div className="st-copy-start">
          <div
            className={`st-drop st-copy-drop ${dragging ? 'over' : ''}`}
            onClick={() => input.current?.click()}
            onDragOver={e => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={e => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files?.[0]) }}
          >
            <span className="st-dropic">{busy === 'upload' ? <div className="spinner" /> : <Icon name="upload" size={20} />}</span>
            <div>
              <b>{busy === 'upload' ? 'Measuring every cut…' : 'Drop a reel here, or click to choose one'}</b>
              <p>MP4 or MOV, up to three minutes. Measured in a few seconds, then deleted.</p>
            </div>
            <input ref={input} type="file" accept="video/*" hidden onChange={e => upload(e.target.files?.[0])} />
          </div>

          <div className="st-group">
            <h3>Measured before <span>{recent ? recent.length : ''}</span></h3>
            {recent === null ? <div className="spinner" />
              : !recent.length ? <p className="st-muted st-small">Nothing yet. The measurements of every reel you drop are kept here; the reels are not.</p>
              : (
                <div className="st-refs">
                  {recent.map(r => (
                    <button key={r.id} className="st-ref" onClick={() => open(r.id)} disabled={!!busy}>
                      <img src={r.sheet_url} alt="" loading="lazy" />
                      <b>{r.name}</b>
                      <small>{r.duration}s · {r.shots} shots → {r.beats} beats</small>
                    </button>
                  ))}
                </div>
              )}
          </div>
        </div>
      ) : (
        <>
          <div className="st-row">
            <span className="st-chip plain"><b>{ref.name || 'reel'}</b></span>
            <span className="st-chip plain">{reading.duration.toFixed(1)}s · {Math.round(reading.fps)}fps · {reading.width}×{reading.height}</span>
            <span className="st-chip plain">{reading.shots.length} shots → {reading.beats.length} beats</span>
            {span && <span className="st-chip plain">casts at {span[0]}–{span[1]}s</span>}
          </div>

          <Measurement reading={reading} frames={ref.frames} />

          {ref.reading_notes.length > 0 && (
            <div className="st-card">
              {ref.reading_notes.map((note, i) => <div key={i} className="st-hl"><span className="st-dot" />{note}</div>)}
            </div>
          )}

          {saved ? (
            <div className="st-card">
              <div className="st-hl"><span className="st-dot ok" />
                <span>Saved as <b>{saved.format.id}</b>. It is in the Formats library and the format picker from now on.</span>
              </div>
              <div className="st-row">
                <button className="btn btn-primary btn-sm" onClick={() => onSaved(saved.format.id)}>Use this structure now</button>
                <button className="btn btn-ghost btn-sm" onClick={onFormats}>See it in Formats</button>
              </div>
            </div>
          ) : (
            <div className="st-copy-grid">
              <section className="st-card">
                <div className="st-sec-head">
                  <span className="st-label">The beats · labels {ref.label_source === 'model' ? 'from the model'
                    : ref.label_source === 'operator' ? 'as last saved' : 'guessed from position'}</span>
                  <label className="st-chip">Running captions
                    <select value={labels.captions} onChange={e => setLabels(p => ({ ...p, captions: e.target.value }))}>
                      {ref.choices.captions.map(c => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </label>
                </div>
                {ref.ai && (
                  <div className="st-row">
                    <input className="input" style={{ flex: 1 }} value={guidance} disabled={!!busy}
                           placeholder="Optional hint for the model: it's a countdown; the last beat is the product"
                           onChange={e => setGuidance(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') read() }} />
                    <button className="btn btn-outline btn-sm" onClick={read} disabled={!!busy}>
                      {busy === 'read' ? <><div className="spinner" />Reading…</> : <><Icon name="sparkles" size={13} />Label with AI</>}
                    </button>
                  </div>
                )}
                {ref.label_notes.map((note, i) => (
                  <div key={i} className="report-line note"><Icon name="info" size={13} /><span>{note}</span></div>
                ))}
                <div className="st-ref-rows">
                  {reading.beats.map((beat, i) => {
                    const row = labels.beats[i]
                    return (
                      <div key={beat.n} className="st-ref-row">
                        <img src={ref.frames[i]} alt="" />
                        <div className="st-ref-row-head">
                          <b>B{beat.n}</b>
                          <span className="st-muted">{beat.start.toFixed(1)}–{beat.end.toFixed(1)}s · {beat.cuts + 1} shot{beat.cuts ? 's' : ''}</span>
                          <span className="st-muted">{beat.transition_out ? `then ${beat.transition_out.replaceAll('_', ' ')}` : 'end'}</span>
                        </div>
                        <input className="input" value={row.role} spellCheck={false}
                               title="The job this beat does. Consecutive beats with one role become a repeat."
                               onChange={e => setRow(i, 'role', e.target.value)} />
                        <select className="input" value={row.shape} onChange={e => setRow(i, 'shape', e.target.value)}>
                          {templates.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
                        </select>
                        <select className="input" value={row.bg} title="Behind" onChange={e => setRow(i, 'bg', e.target.value)}>
                          {ref.choices.bg.map(v => <option key={v} value={v}>behind: {v}</option>)}
                        </select>
                        <select className="input" value={row.fg} title="On top" onChange={e => setRow(i, 'fg', e.target.value)}>
                          {ref.choices.fg.map(v => <option key={v} value={v}>on top: {v}</option>)}
                        </select>
                      </div>
                    )
                  })}
                </div>
              </section>

              <section className="st-card">
                <label className="st-field">
                  <span className="st-label">Name <em> · the filename and the id in the picker</em></span>
                  <input className="input" value={slug} spellCheck={false}
                         onChange={e => setSlug(e.target.value)} onBlur={e => setSlug(slugify(e.target.value))} />
                </label>
                <label className="st-field">
                  <span className="st-label">Label <em> · blank uses the name</em></span>
                  <input className="input" value={label} placeholder={preview?.format?.label || ''}
                         onChange={e => setLabel(e.target.value)} />
                </label>
                <label className="st-field">
                  <span className="st-label">When to reach for it <em> · the brief writer reads this</em></span>
                  <textarea className="input" rows={2} value={desc} placeholder={preview?.format?.description || ''}
                            onChange={e => setDesc(e.target.value)} />
                </label>

                {roles.length > 0 && (
                  <>
                    <span className="st-label">What gets saved</span>
                    <div className="format-roles">
                      {roles.map(role => (
                        <div key={role.id} className="format-role">
                          <span className="format-role-id">{role.id}</span>
                          <span className="format-role-meta">
                            {role.templates.join(' / ')}
                            {(role.max || 1) > 1 && ` · up to ${role.max}`}
                            {` · weight ${role.weight}`}
                            {role.bg && role.bg !== 'none' && ` · ${role.bg} behind`}
                            {role.fg && ` · ${role.fg} on top`}
                            {role.transition_out && ` · then ${role.transition_out.replaceAll('_', ' ')}`}
                          </span>
                        </div>
                      ))}
                    </div>
                  </>
                )}
                {preview?.label_notes?.map((note, i) => (
                  <div key={`l${i}`} className="report-line warning"><Icon name="alert" size={13} /><span>{note}</span></div>
                ))}
                {preview?.notes?.map((note, i) => (
                  <div key={`n${i}`} className="report-line note"><Icon name="info" size={13} /><span>{note}</span></div>
                ))}
                {preview?.existed && (
                  <div className="warn-banner"><Icon name="alert" size={15} />
                    <span>A format called <b>{preview.format.id}</b> already exists. Saving replaces it.</span></div>
                )}
                <button className="btn btn-primary" disabled={!!busy || !preview} onClick={save}>
                  {busy === 'save' ? <><div className="spinner" />Saving…</>
                    : <><Icon name="save" size={14} />{preview?.existed ? 'Replace the format' : 'Save as format'}</>}
                </button>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  )
}

/**
 * The measurement as a strip: every shot at its real length, painted with its
 * beat's keyframe, the kind of cut written where it happened, and the beats the
 * shots were grouped into underneath. The part every other clone tool hides.
 */
function Measurement({ reading, frames }) {
  const total = reading.duration || 1
  const beatOf = (shot) => reading.beats.findIndex(b => shot.start >= b.start - 0.01 && shot.start < b.end - 0.01)
  const pct = (s) => `${(s / total) * 100}%`
  return (
    <section className="st-measure">
      <div className="st-shots">
        {reading.shots.map(shot => {
          const b = beatOf(shot)
          return (
            <div key={shot.n} className={`st-shot ${b % 2 ? 'odd' : ''}`}
                 style={{ left: pct(shot.start), width: pct(shot.end - shot.start),
                          backgroundImage: frames[b] ? `url(${frames[b]})` : undefined }}
                 title={`shot ${shot.n}: ${shot.start.toFixed(2)}–${shot.end.toFixed(2)}s${shot.into ? `, then ${shot.into}` : ''}`}>
              <span>{shot.n}</span>
              {shot.into && <em>{shot.into.replaceAll('_', ' ')}</em>}
            </div>
          )
        })}
      </div>
      <div className="st-beatbar">
        {reading.beats.map((beat, i) => (
          <div key={beat.n} className={`st-beatspan ${i % 2 ? 'odd' : ''}`}
               style={{ left: pct(beat.start), width: pct(beat.end - beat.start) }}>
            B{beat.n} · {(beat.end - beat.start).toFixed(1)}s
          </div>
        ))}
      </div>
      <div className="st-muted st-small">
        {reading.shots.length} shots found to the frame, grouped into {reading.beats.length} beats a template can
        hold. Hover a shot for its times.
      </div>
    </section>
  )
}
