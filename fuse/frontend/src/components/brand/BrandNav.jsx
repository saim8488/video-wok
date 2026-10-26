import { useEffect, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

/**
 * The Brand Studio's own navigation, in the app sidebar where Studio shows its
 * six steps (Phase 13).
 *
 * The lane used to be a three-step wizard — Brief, Light table, Render — which
 * made everything the lane can do that is not "the next step" invisible: the
 * kit, past videos, copying a reference. It is a studio now, with pages you go
 * to, and one open video whose three views sit in their own group.
 *
 * The brand switcher lives here rather than on a page because every page reads
 * it: Home writes briefs for it, Brands edits it, Videos filters by it.
 */
export default function BrandNav({ page, setPage, brand, setBrand, state, kitsVersion, onCloseVideo }) {
  const [kits, setKits] = useState([])
  const [jobs, setJobs] = useState(null)

  useEffect(() => {
    let live = true
    api.getBrandKits().then(k => {
      if (!live) return
      const list = k.kits || []
      setKits(list)
      // First visit: pick a brand for the person rather than open on "none".
      // A real client first, then the sample, never a gate's `_demo` kit.
      if (!brand && list.length) {
        const pick = list.find(x => !x.sample && !x.error && !isTest(x))
          || list.find(x => x.sample) || list.find(x => !isTest(x))
        if (pick) setBrand(pick.slug)
      }
    }).catch(() => {})
    api.listBrandJobs(200).then(j => live && setJobs(j.jobs || [])).catch(() => {})
    return () => { live = false }
  }, [kitsVersion])   // eslint-disable-line react-hooks/exhaustive-deps

  const current = kits.find(k => k.slug === brand)
  const item = (id, label, icon, extra = {}) => (
    <button
      key={id}
      className={`st-nav-item ${page === id ? 'on' : ''}`}
      onClick={() => setPage(id)}
      disabled={extra.disabled}
      title={extra.title}
    >
      <Icon name={icon} size={15} /> {label}
      {extra.count != null && <span className="st-ct">{extra.count}</span>}
    </button>
  )

  return (
    <nav className="st-nav" aria-label="Brand Studio">
      <div className="st-brand-sw" title="The brand every page works on">
        <span className="st-logo">{(current?.name || brand || '?').slice(0, 1).toUpperCase()}</span>
        <select value={brand || ''} onChange={e => setBrand(e.target.value)} aria-label="Brand">
          {!kits.filter(k => !isTest(k)).length && <option value="">No brands yet</option>}
          {kits.filter(k => !isTest(k)).map(k => (
            <option key={k.slug} value={k.slug}>{k.name || k.slug}{k.sample ? ' (sample)' : ''}</option>
          ))}
          {/* The gates build `_demo_*` kits and `--keep-kit` leaves them for
              walkthroughs. Offered, but apart and last, so a client list never
              reads like a test run. */}
          {kits.some(isTest) && (
            <optgroup label="Test kits (from the gates)">
              {kits.filter(isTest).map(k => <option key={k.slug} value={k.slug}>{k.slug}</option>)}
            </optgroup>
          )}
        </select>
      </div>

      {item('home', 'Home', 'home')}
      {item('videos', 'Videos', 'video', { count: jobs?.length })}
      {item('brands', 'Brands', 'tag', { count: kits.length || null })}

      <div className="st-nav-h">Library</div>
      {item('formats', 'Formats', 'layers')}
      {item('trends', 'Trends', 'zap')}
      {item('copy', 'Copy a style', 'copy')}
      {item('brief', 'Write a brief', 'pencil')}

      {state?.job_id && (
        <>
          <div className="st-nav-h">Open video</div>
          <div className="st-video-now">
            <b title={state.job_id}>{titleOf(state)}</b>
            {item('directions', 'Directions', 'layers')}
            {item('editor', 'Editor', 'grid')}
            {item('export', 'Export', 'download')}
            <button className="st-nav-item" onClick={onCloseVideo}>
              <Icon name="x" size={15} /> Close
            </button>
          </div>
        </>
      )}
    </nav>
  )
}

const isTest = (k) => String(k.slug || '').startsWith('_')

/** The name a video goes by: what its first beat says on screen. */
export function titleOf(state) {
  const beat = state?.beats?.[0]
  const slots = beat?.slots || {}
  for (const key of ['line', 'title', 'label', 'value', 'quote', 'name']) {
    const v = slots[key]
    if (typeof v === 'string' && v.trim()) return v.length > 42 ? `${v.slice(0, 42)}…` : v
  }
  return 'Untitled video'
}
