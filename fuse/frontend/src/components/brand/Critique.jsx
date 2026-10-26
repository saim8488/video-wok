import { useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

/**
 * The agentic stage, made reviewable: the model proposes, the operator disposes.
 *
 * This is the panel BRANDS.md's critique pass was always for. The model is shown
 * the document in words plus the linter's findings and answers with a patch; the
 * patch is applied to a *copy*, both are linted, and the verdict is a rule in
 * Python after the fact. That is what an agent loop cannot do — there the model's
 * action *is* the state change, and by the time you can see beat 7 got worse,
 * beat 7 is already worse.
 *
 * There are three gates and each catches what the others cannot:
 *
 * 1. `critique.apply` refuses anything outside the six-key vocabulary, by name.
 * 2. The verdict says whether the patch measures better, the same, or worse.
 * 3. **This panel** — the operator sees every edit, before and after, and takes
 *    the ones they want. Which is most of the value, because the things a
 *    critique improves are exactly the ones no mechanical check can score.
 *
 * Accepting runs the ordinary edit endpoint, so an accepted critique takes the
 * same path as a hand edit and gets the same locked-beat refusal. There is no
 * separate apply, and so no second place for the rules to drift.
 */
export default function Critique({ state, onChanged, onClose }) {
  const [result, setResult] = useState(null)
  const [chosen, setChosen] = useState({})     // index -> keep it
  const [busy,   setBusy]   = useState(false)
  const [error,  setError]  = useState('')

  const beats = Object.fromEntries((state.beats || []).map(b => [b.id, b]))

  const ask = async () => {
    setError(''); setBusy(true); setResult(null)
    try {
      const r = await api.critiqueBrandJob(state.job_id)
      setResult(r)
      // Everything ticked by default. The model was asked for a review; making
      // the operator opt in to each edit one at a time turns a review into a
      // chore, and unticking what you disagree with is the faster direction.
      setChosen(Object.fromEntries((r.edits || []).map((_, i) => [i, true])))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const accept = async () => {
    const edits = (result.edits || []).filter((_, i) => chosen[i])
    if (!edits.length) return
    setError(''); setBusy(true)
    try {
      const next = await api.editBrandBeats(state.job_id, edits)
      onChanged(next)
      setResult(r => ({ ...r, applied: next.applied, refused: next.refused, done: true }))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const picked = Object.values(chosen).filter(Boolean).length

  return (
    <div className="loupe-backdrop" onClick={onClose}>
      <div className="loupe critique" onClick={e => e.stopPropagation()}>
        <header className="row-between loupe-head">
          <div className="row" style={{ gap: 10 }}>
            <h3 className="loupe-title"><Icon name="sparkles" size={15} /> AI review</h3>
            {result && (
              <span className={`badge ${result.would_improve ? 'badge-green' : 'badge-amber'}`}>
                {result.would_improve ? 'measures better or equal' : 'would measure worse'}
              </span>
            )}
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}><Icon name="x" size={14} /></button>
        </header>

        <div className="critique-body">
          {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}

          <p className="muted-note">
            The model sees these six frames described in words, plus every finding
            {' '}the linter made. It proposes; nothing changes until you accept.
          </p>
          <img
            className="contact-sheet"
            src={api.brandContactSheetUrl(state.job_id, state.duration)}
            alt="The six keyframes the critique is based on"
          />

          {!result && (
            <button className="btn btn-primary btn-full" onClick={ask} disabled={busy}>
              {busy
                ? <><div className="spinner" />Reading the document…</>
                : <><Icon name="sparkles" size={15} />Ask for a review</>}
            </button>
          )}

          {result && (
            <>
              {result.summary && (
                <div className="info-panel"><Icon name="info" size={14} /> {result.summary}</div>
              )}

              {/* The length is the operator's decision. A critique that retimes
                  the whole video is a defensible opinion and not its call, and no
                  lint check can see it — every beat is still legal. So it is
                  stated next to the Accept button rather than caught. */}
              {result.seconds_after != null &&
               Math.abs(result.seconds_after - result.seconds_before) > 0.15 && (
                <div className="warn-banner">
                  <Icon name="alert" size={15} />
                  <span>
                    These edits change the video from <strong>{result.seconds_before}s</strong> to
                    {' '}<strong>{result.seconds_after}s</strong>. The length is your call — untick the
                    {' '}length edits if you did not want that.
                  </span>
                </div>
              )}

              {!result.edits?.length && (
                <div className="info-panel">
                  <Icon name="check" size={14} /> The model proposed no changes.
                </div>
              )}

              {result.edits?.map((edit, i) => {
                const beat = beats[edit.beat] || {}
                return (
                  <label key={i} className={`edit-row ${chosen[i] ? 'on' : ''} ${beat.locked ? 'locked' : ''}`}>
                    <input
                      type="checkbox" checked={!!chosen[i]} disabled={beat.locked}
                      onChange={e => setChosen(c => ({ ...c, [i]: e.target.checked }))}
                    />
                    <div className="edit-detail">
                      <div className="row" style={{ gap: 8 }}>
                        <strong>{edit.beat}</strong>
                        {beat.locked && <span className="badge badge-muted"><Icon name="lock" size={10} /> locked — will be refused</span>}
                      </div>
                      <EditBody edit={edit} beat={beat} />
                    </div>
                  </label>
                )
              })}

              {result.notes?.length > 0 && (
                <>
                  <h4 className="report-heading">Dropped from the reply</h4>
                  {result.notes.map((n, i) => (
                    <div key={i} className="report-line note">
                      <Icon name="info" size={13} /><span>{n}</span>
                    </div>
                  ))}
                </>
              )}

              {result.issues_after?.length > 0 && (
                <>
                  <h4 className="report-heading">What the linter would say afterwards</h4>
                  {result.issues_after.map((issue, i) => (
                    <div key={i} className={`report-line ${issue.severity}`}>
                      <Icon name={issue.severity === 'error' ? 'alert' : 'info'} size={13} />
                      <span><code>{issue.element}</code> {issue.message}</span>
                    </div>
                  ))}
                </>
              )}

              {result.done ? (
                <div className="info-panel">
                  <Icon name="check" size={14} /> Applied {result.applied?.length || 0} edit(s).
                  {result.refused?.length > 0 && ` Refused: ${result.refused.join('; ')}`}
                </div>
              ) : (
                <div className="row" style={{ gap: 8 }}>
                  <button className="btn btn-primary" onClick={accept} disabled={busy || !picked}>
                    <Icon name="check" size={14} /> Apply {picked} of {result.edits?.length || 0}
                  </button>
                  <button className="btn btn-outline" onClick={ask} disabled={busy}>
                    <Icon name="refresh" size={14} /> Ask again
                  </button>
                  <button className="btn btn-ghost" style={{ marginLeft: 'auto' }} onClick={onClose}>
                    Discard
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/** One edit, as a before/after a person can judge without reading JSON. */
function EditBody({ edit, beat }) {
  const rows = []
  if (edit.drop) rows.push(['drop this beat', '', 'removed from the video'])
  for (const [slot, text] of Object.entries(edit.copy || {})) {
    const was = beat.slots?.[slot]
    rows.push([slot, Array.isArray(was) ? was.join(' · ') : (was || '—'),
               text === '' ? '(removed)' : (Array.isArray(text) ? text.join(' · ') : text)])
  }
  if (edit.template)       rows.push(['template', beat.template, edit.template])
  if (edit.transition_out) rows.push(['transition', beat.transition_out, edit.transition_out])
  if (edit.bg)             rows.push(['backdrop', beat.bg?.asset || 'none', edit.bg])
  if (edit.seconds != null) rows.push(['length', `${beat.duration?.toFixed(2)}s`, `${Number(edit.seconds).toFixed(2)}s`])

  return (
    <div className="edit-diff">
      {rows.map(([what, was, now], i) => (
        <div key={i} className="edit-line">
          <span className="edit-what">{what.replace(/_/g, ' ')}</span>
          <span className="edit-was">{was}</span>
          <Icon name="chevronR" size={11} />
          <span className="edit-now">{now}</span>
        </div>
      ))}
    </div>
  )
}
