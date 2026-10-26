import { useState, useEffect } from 'react'

/**
 * Progress bar with two modes:
 * - Estimate mode (default): fills linearly toward ~85% over `estimate`
 *   seconds, then crawls to 95% and holds. Honest about being a guess.
 * - Real mode: when `jobId` is given, polls /api/progress/{jobId} once a
 *   second; if the backend reports a percentage (ffmpeg time, TTS chunks),
 *   the bar shows it — plus a remaining-time figure derived from the real
 *   rate. Falls back to estimate mode while no report exists.
 * The parent unmounts the bar when the request resolves — that's the 100%.
 */
export default function ProgressBar({ estimate, label, jobId }) {
  const [elapsed, setElapsed] = useState(0)
  const [report, setReport] = useState(null)

  useEffect(() => {
    const t = setInterval(() => setElapsed(e => e + 0.25), 250)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    if (!jobId) return
    const poll = async () => {
      try {
        const r = await fetch(`/api/progress/${jobId}`)
        if (r.ok) {
          const d = await r.json()
          setReport(d.stage ? d : null)
        }
      } catch { /* backend busy — keep the last report */ }
    }
    poll()
    const t = setInterval(poll, 1000)
    return () => clearInterval(t)
  }, [jobId])

  const realPct = report?.pct
  let pct
  if (realPct != null) {
    pct = Math.min(realPct, 99)
  } else {
    const ratio = elapsed / Math.max(estimate, 1)
    pct = ratio <= 1 ? ratio * 85 : Math.min(95, 85 + (ratio - 1) * 10)
  }

  // Remaining time from the real rate when we have one; estimate otherwise
  let timeText
  if (realPct != null && realPct > 3 && report.elapsed > 1) {
    const remaining = Math.max(1, Math.round(report.elapsed * (100 - realPct) / realPct))
    timeText = `${Math.round(realPct)}% · ~${remaining}s left`
  } else {
    timeText = `${Math.floor(elapsed)}s${elapsed > estimate ? ' — almost there…' : ` / ~${Math.round(estimate)}s`}`
  }

  return (
    <div style={{ width: '100%' }}>
      <div className="progress-track">
        <div className="progress-fill" style={{ width: `${pct}%` }} />
      </div>
      <div className="row-between" style={{ marginTop: '6px', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
        <span>{report?.message || label}</span>
        <span>{timeText}</span>
      </div>
    </div>
  )
}
