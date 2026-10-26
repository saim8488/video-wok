import { useEffect, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

/**
 * Save this video's structure as a format — BRANDS.md's flywheel, as a panel.
 *
 * Tier 1 of the escalation ladder: one-off creative for one client becomes
 * reusable stock for every client, with no engineer in the loop. What lands on
 * disk is a file in `assets/formats/`, which the picker and the brief writer
 * both discover by glob, so the next brief can be cast into it immediately.
 *
 * Two things this panel is built around, and they are the same thing seen twice.
 *
 * **It shows the derivation before it writes it.** The preview is the same
 * endpoint with `dry_run`, so what is on screen is what saving produces — a
 * second derivation path would eventually describe a format other than the one
 * that lands, and the divergence would only show up in somebody else's video.
 *
 * **What did NOT travel is the interesting half.** A format holding this
 * client's copy, assets, ratio or accent would dress every other client's video
 * in them, and nothing downstream reports that. So the notes are not an
 * afterthought at the bottom: they say what stayed behind, what the derivation
 * had to choose between, and the two edits — widening a repeat, marking a role
 * optional — that turn a record of one video into a format. Nothing is invented
 * on the operator's behalf, which is precisely why the panel has to say what was
 * left rigid.
 */
export default function SaveFormat({ state, onClose, onSaved }) {
  const suggested = slugify(state.format ? `${state.format}-v2` : 'my-format')
  const [slug,  setSlug]  = useState(suggested)
  const [label, setLabel] = useState('')
  const [desc,  setDesc]  = useState('')
  const [preview, setPreview] = useState(null)
  const [busy,  setBusy]  = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(null)

  // The preview follows the **name** and nothing else. The name is part of what
  // is derived — it is the format's id, and it decides whether one already
  // exists under it — while the label and the description are display text that
  // changes no role, so re-deriving on those keystrokes would reload every asset
  // in the kit to redraw a list that cannot have moved. Leaving them out of the
  // request is also what makes the derived defaults usable as placeholders.
  // Debounced, because a name is typed a character at a time.
  useEffect(() => {
    if (saved) return
    const clean = slugify(slug)
    if (!clean) { setPreview(null); return }
    let live = true
    const timer = setTimeout(async () => {
      try {
        const r = await api.saveBrandFormat(state.job_id, clean, { dryRun: true })
        if (live) { setPreview(r); setError('') }
      } catch (e) {
        if (live) { setPreview(null); setError(e.message) }
      }
    }, 250)
    return () => { live = false; clearTimeout(timer) }
  }, [slug, state.job_id, saved])

  const save = async (overwrite) => {
    setError(''); setBusy(true)
    try {
      const r = await api.saveBrandFormat(state.job_id, slugify(slug),
                                          { label, description: desc, overwrite })
      setSaved(r)
      onSaved?.(r)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const roles = preview?.format?.roles || []
  const span  = preview?.summary?.seconds

  return (
    <div className="loupe-backdrop" onClick={onClose}>
      <div className="loupe critique" onClick={e => e.stopPropagation()}>
        <header className="row-between loupe-head">
          <div className="row" style={{ gap: 10 }}>
            <h3 className="loupe-title"><Icon name="save" size={15} /> Save as format</h3>
            {span && <span className="badge badge-muted">{span[0]}–{span[1]}s</span>}
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}><Icon name="x" size={14} /></button>
        </header>

        <div className="critique-body">
          {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}

          {saved ? (
            <>
              <div className="info-panel">
                <Icon name="check" size={14} /> Saved as <strong>{saved.format.id}</strong>. It is in
                {' '}the format picker for every client from the next brief on.
              </div>
              <div className="row" style={{ gap: 8 }}>
                <button className="btn btn-primary" onClick={onClose}>Done</button>
              </div>
            </>
          ) : (
            <>
              <p className="muted-note">
                The structure of this video — its roles, their templates, how many times each
                {' '}repeats, and what share of the runtime each takes — becomes a file every
                {' '}other client can be cast into. The copy, the assets, the ratio, the accent
                {' '}and any marks stay with this video.
              </p>

              <label className="field">
                <span className="field-label">
                  Name
                  <span className="field-hint"> · the filename and the id in the picker</span>
                </span>
                <input
                  className="input" type="text" value={slug} spellCheck={false}
                  onChange={e => setSlug(e.target.value)}
                  onBlur={e => setSlug(slugify(e.target.value))}
                />
              </label>
              <label className="field">
                <span className="field-label">
                  Label
                  <span className="field-hint"> · what a person reads. Blank uses the name</span>
                </span>
                <input
                  className="input" type="text" value={label}
                  placeholder={preview?.format?.label || ''}
                  onChange={e => setLabel(e.target.value)}
                />
              </label>
              <label className="field">
                <span className="field-label">
                  When to reach for it
                  <span className="field-hint"> · the brief writer reads this to choose a structure</span>
                </span>
                <textarea
                  className="input" rows={2} value={desc}
                  placeholder={preview?.format?.description || ''}
                  onChange={e => setDesc(e.target.value)}
                />
              </label>

              {roles.length > 0 && (
                <>
                  <h4 className="report-heading">What gets saved</h4>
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
                        </span>
                      </div>
                    ))}
                  </div>
                </>
              )}

              {preview?.notes?.length > 0 && (
                <>
                  <h4 className="report-heading">What did not travel, and what to edit</h4>
                  {preview.notes.map((note, i) => (
                    <div key={i} className="report-line note">
                      <Icon name="info" size={13} /><span>{note}</span>
                    </div>
                  ))}
                </>
              )}

              {preview?.existed && (
                <div className="warn-banner">
                  <Icon name="alert" size={15} />
                  <span>
                    A format called <strong>{preview.format.id}</strong> already exists. Saving
                    {' '}over it changes every future cast that names it — and the structures
                    {' '}that ship with the app live in the same folder.
                  </span>
                </div>
              )}

              <div className="row" style={{ gap: 8 }}>
                <button
                  className="btn btn-primary" disabled={busy || !preview}
                  onClick={() => save(!!preview?.existed)}
                >
                  {busy
                    ? <><div className="spinner" />Saving…</>
                    : <><Icon name="save" size={14} />
                        {preview?.existed ? 'Replace it' : 'Save format'}</>}
                </button>
                <button className="btn btn-ghost" style={{ marginLeft: 'auto' }} onClick={onClose}>
                  Cancel
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/**
 * A typed name as the filename it will become.
 *
 * The server normalises case and surrounding space and refuses everything else,
 * so this does the same thing one step earlier — a field that silently accepts
 * `My Format` and then errors on save is a field that taught the wrong rule.
 */
export function slugify(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48)
    .replace(/-+$/, '')
}
