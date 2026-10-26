import { useEffect, useState } from 'react'
import Icon from '../Icon'
import ProgressBar from '../ProgressBar'
import * as api from '../../lib/api'

const USE = { '9:16': 'TikTok · Reels · Shorts', '4:5': 'Feed', '1:1': 'Square', '16:9': 'YouTube' }

/**
 * Export (Phase 16): every ratio from one document, at once.
 *
 * This pipeline is ratio-native — every template lays out in fractions of the
 * frame — so a 4:5 or 16:9 version is a real layout, not a crop of the 9:16
 * one. The export screen shows it off: each ratio as its own poster, drawn at
 * that ratio, with the linter's report *at that ratio*, because a headline that
 * fits a tall frame can run under the safe area in a wide one. Tick the ones
 * you want and they render in one go, each into its own folder. The video's
 * own ratio does not change.
 *
 * The render is deterministic and the only step here with no model near it.
 * Progress is a real percentage across all the files: the frame counts are
 * known before the first frame is drawn.
 */
export default function BrandExport({ state, onBack }) {
  const [plan,   setPlan]   = useState(null)
  const [picked, setPicked] = useState(() => new Set([state.ratio]))
  const [busy,   setBusy]   = useState(false)
  const [error,  setError]  = useState('')
  const [result, setResult] = useState(null)

  useEffect(() => {
    let live = true
    api.getBrandExportPlan(state.job_id).then(p => live && setPlan(p)).catch(e => live && setError(e.message))
    return () => { live = false }
  }, [state.job_id])

  const toggle = (ratio) => setPicked(prev => {
    const next = new Set(prev)
    next.has(ratio) ? next.delete(ratio) : next.add(ratio)
    return next
  })

  const ratios = plan?.ratios || []
  const chosen = ratios.filter(r => picked.has(r.ratio))
  const errors = chosen.reduce((n, r) => n + r.counts.errors, 0)
  // About 0.3x realtime at 1080p per file; said up front because four files of a
  // thirty-second video is a few minutes, and a button should say what it costs.
  const estimate = Math.round((state.duration || 15) * 3.6 * Math.max(1, chosen.length))

  const run = async () => {
    setError(''); setBusy(true); setResult(null)
    try {
      const next = await api.exportBrandJob(state.job_id, chosen.map(r => r.ratio))
      setResult(next); setPlan(next)
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>Export</h1>
          <p>{state.title || 'This video'} · {state.beats?.length} beats · {state.duration?.toFixed(1)}s. Every ratio is laid
            out natively from the same document — nothing is cropped. Tick the ones you want.</p>
        </div>
        <span className="st-grow" />
        <button className="btn btn-ghost btn-sm" onClick={onBack} disabled={busy}>← Editor</button>
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}
      {!plan && !error && <div className="st-empty"><div className="spinner" /> Laying the video out at every ratio…</div>}

      <div className="st-exports">
        {ratios.map(r => {
          const on = picked.has(r.ratio)
          const [w, h] = r.size
          return (
            <section key={r.ratio} className={`st-export ${on ? 'on' : ''}`}>
              <button className="st-export-frame" style={{ aspectRatio: `${w} / ${h}` }} onClick={() => toggle(r.ratio)}
                      disabled={busy} aria-pressed={on} title={on ? 'Leave this ratio out' : 'Export this ratio'}>
                {r.file
                  ? <video src={r.file.url} poster={r.poster_url} controls playsInline onClick={e => e.stopPropagation()} />
                  : <img src={r.poster_url} alt={`${r.ratio} layout`} loading="lazy" />}
              </button>
              <label className="st-export-pick">
                <input type="checkbox" checked={on} onChange={() => toggle(r.ratio)} disabled={busy} />
                <b>{r.ratio}</b><span className="st-muted">{USE[r.ratio] || ''}</span>
              </label>
              <span className="st-muted st-small">{w}×{h}{r.current ? ' · the video\'s own ratio' : ''}</span>
              <span className={`st-small ${r.counts.errors ? 'st-bad' : r.counts.warnings ? 'st-warn' : 'st-ok'}`}>
                {r.counts.errors ? `${r.counts.errors} error(s)` : r.counts.warnings ? `${r.counts.warnings} warning(s)` : 'clean at this ratio'}
              </span>
              {(r.counts.errors + r.counts.warnings) > 0 && (
                <details className="st-export-issues">
                  <summary>what the linter says</summary>
                  {r.issues.map((i, n) => (
                    <div key={n} className={`report-line ${i.severity}`}>
                      <Icon name={i.severity === 'error' ? 'alert' : 'info'} size={12} />
                      <span><code>{i.element}</code> {i.message}</span>
                    </div>
                  ))}
                </details>
              )}
              {r.file && (
                <a className="btn btn-outline btn-sm" href={r.file.url} download={`${(state.title || 'video').slice(0, 40)}-${r.ratio.replace(':', 'x')}.mp4`}>
                  <Icon name="download" size={13} />Download · {r.file.size_mb} MB
                </a>
              )}
            </section>
          )
        })}
      </div>

      {plan && (
        <div className="st-card st-export-foot">
          {errors > 0 && (
            <div className="warn-banner"><Icon name="alert" size={15} />
              <span>{errors} error(s) across the ratios you picked. They will render — nothing here blocks a render —
                but an error means a beat is blank, unreadable or undeliverable at that ratio.</span></div>
          )}
          {busy && <ProgressBar jobId={state.job_id} estimate={estimate} label="Rendering" />}
          {result && (
            <div className="st-hl"><span className={`st-dot ${Object.keys(result.failed || {}).length ? 'warning' : 'ok'}`} />
              <span>Rendered {result.rendered.map(r => r.ratio).join(', ') || 'nothing'}
                {Object.entries(result.failed || {}).map(([r, why]) => ` · ${r} failed: ${why}`)}.
                {' '}Each is its own file; download them from their cards.</span>
            </div>
          )}
          <div className="st-row">
            <span className="st-muted st-small">
              {chosen.length ? `${chosen.length} file${chosen.length > 1 ? 's' : ''} · about ${Math.round(estimate / 60) || 1} min` : 'Tick at least one ratio'}
            </span>
            <span className="st-grow" />
            <button className="btn btn-primary" onClick={run} disabled={busy || !chosen.length}>
              {busy ? <><div className="spinner" />Rendering…</>
                : <><Icon name="film" size={15} />Render {chosen.length || ''} file{chosen.length === 1 ? '' : 's'}</>}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
