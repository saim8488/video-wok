import { useEffect, useMemo, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'
import { VideoGrid } from './BrandHome'

/**
 * Videos: every brand video on disk, newest edit first (Phase 13).
 *
 * Before this page a video lived only in the browser tab that made it — close
 * the tab and the job was still on disk with no way back to it. The list reads
 * JSON only; a tile shows a thumbnail when one was already drawn and says so
 * when none was, rather than rendering to decorate a list.
 */
export default function BrandVideos({ brand, onOpen }) {
  const [jobs,  setJobs]  = useState(null)
  const [scope, setScope] = useState('brand')
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api.listBrandJobs(200).then(j => setJobs(j.jobs || [])).catch(e => { setJobs([]); setError(e.message) })
  }, [])

  const shown = useMemo(() => (jobs || [])
    .filter(j => scope === 'all' || !brand || j.brand === brand)
    .filter(j => !query.trim() || j.title.toLowerCase().includes(query.trim().toLowerCase())),
  [jobs, scope, brand, query])

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>Videos</h1>
          <p>Every video made in this lane. Open one to pick up where you left off: directions, editor and export all come back.</p>
        </div>
        <span className="st-grow" />
        <div className="st-row">
          <span className="st-ratios" role="group" aria-label="Which videos">
            {[['brand', brand ? 'This brand' : 'No brand'], ['all', 'All brands']].map(([id, label]) => (
              <button key={id} className={`st-chip plain ${scope === id ? 'on' : ''}`} style={{ border: 0 }}
                      onClick={() => setScope(id)}><b>{label}</b></button>
            ))}
          </span>
          <input className="input" style={{ width: 200 }} placeholder="Search titles" value={query}
                 onChange={e => setQuery(e.target.value)} aria-label="Search videos" />
        </div>
      </div>
      {error && <div className="error-banner"><Icon name="alert" size={16} /><span>{error}</span></div>}
      {jobs === null ? <div className="st-muted">Loading…</div>
        : shown.length ? <VideoGrid jobs={shown} onOpen={onOpen} />
        : <div className="st-empty">{jobs.length ? 'No videos match.' : 'No videos yet. Start one from Home.'}</div>}
    </div>
  )
}
