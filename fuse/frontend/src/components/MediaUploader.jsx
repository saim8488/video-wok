import { useEffect, useMemo, useState } from 'react'
import { listMedia, uploadMedia, removeMedia, buildMediaBackground } from '../lib/api'
import ProgressBar from './ProgressBar'
import Icon from './Icon'
import { DropZone, Segmented, Switch, fmtSecs } from './ui'

const ACCEPT = 'image/*,video/*,.jpg,.jpeg,.png,.webp,.gif,.bmp,.mp4,.mov,.m4v,.mkv,.webm,.avi'

// Mirrors media_service.plan() so the coverage bar is live while arranging;
// the server computes the same numbers when it builds.
const IMAGE_MIN = 2, IMAGE_DEFAULT = 4
function plan(items, total) {
  let fixed = 0, auto = 0
  for (const it of items) {
    if (it.kind === 'video') fixed += Math.min(it.seconds || it.duration || 0, it.duration || 0)
    else if (it.seconds) fixed += it.seconds
    else auto++
  }
  let share = IMAGE_DEFAULT
  if (auto) {
    const left = total - fixed
    share = left > 0 ? Math.max(IMAGE_MIN, left / auto) : IMAGE_DEFAULT
  }
  return items.map(it => Math.max(0.5,
    it.kind === 'video' ? Math.min(it.seconds || it.duration || 0, it.duration || 0) : (it.seconds || share)))
}

/**
 * The user's own photos and clips as the background: drop them in, drag to
 * order, optionally fix how long a photo stays up, build. The coverage bar
 * answers the question everyone has before pressing build — "is this enough
 * footage for my narration?" — and shows the loop when it is not.
 */
export default function MediaUploader({ jobId, duration, onComplete }) {
  const [items, setItems] = useState([])          // server list, in the user's order
  const [secs, setSecs] = useState({})            // id -> seconds override (photos)
  const [fit, setFit] = useState('cover')
  const [kenBurns, setKenBurns] = useState(true)
  const [upload, setUpload] = useState(null)      // null | 0..1
  const [building, setBuilding] = useState(false)
  const [errors, setErrors] = useState([])
  const [dragId, setDragId] = useState(null)
  const [overId, setOverId] = useState(null)

  useEffect(() => {
    listMedia(jobId).then(d => setItems(d.items || [])).catch(() => {})
  }, [jobId])

  const total = (duration || 0) + 1.5
  const withSecs = items.map(it => ({ ...it, seconds: secs[it.id] || null }))
  const shown = useMemo(() => plan(withSecs, total), [items, secs, total])   // eslint-disable-line react-hooks/exhaustive-deps
  const covered = shown.reduce((a, b) => a + b, 0)
  const loops = items.length > 0 && covered < total

  const onFiles = async (files) => {
    setErrors([])
    setUpload(0)
    try {
      const d = await uploadMedia(jobId, files, p => setUpload(p))
      // Keep the user's current order; new files go on the end
      setItems(prev => {
        const known = new Set(prev.map(i => i.id))
        return [...prev.filter(i => d.items.some(x => x.id === i.id)), ...d.items.filter(i => !known.has(i.id))]
      })
      setErrors(d.errors || [])
    } catch (e) {
      setErrors([e.message])
    } finally {
      setUpload(null)
    }
  }

  const remove = async (id) => {
    setItems(prev => prev.filter(i => i.id !== id))   // optimistic; the file goes too
    try { await removeMedia(jobId, id) } catch (e) { setErrors([e.message]) }
  }

  const move = (from, to) => setItems(prev => {
    if (to < 0 || to >= prev.length || from === to) return prev
    const next = [...prev]
    const [it] = next.splice(from, 1)
    next.splice(to, 0, it)
    return next
  })

  const build = async () => {
    setErrors([])
    setBuilding(true)
    try {
      const d = await buildMediaBackground(jobId, duration,
        items.map(i => ({ id: i.id, seconds: secs[i.id] || null })), fit, kenBurns)
      onComplete({ backgroundUrl: d.background_url, mode: 'media' })
    } catch (e) {
      setErrors([e.message])
    } finally {
      setBuilding(false)
    }
  }

  const hasImages = items.some(i => i.kind === 'image')
  const estimate = 6 + items.length * 3 + total * 0.3

  return (
    <div className="col" style={{ gap: 16 }}>
      <DropZone
        id="media-drop"
        accept={ACCEPT}
        multiple
        onFiles={onFiles}
        busy={upload !== null}
        compact={items.length > 0}
        icon="image"
        title={upload !== null ? `Uploading… ${Math.round(upload * 100)}%`
          : items.length ? 'Add more photos or clips' : 'Drop photos and video clips here'}
        hint={items.length ? 'or click to browse — drag cards below to reorder'
          : 'or click to browse · JPG, PNG, WebP, MP4, MOV, WebM · several at once is fine'}
      />

      {errors.map((e, i) => (
        <div key={i} className="warn-banner" style={{ marginBottom: 0 }}><Icon name="alert" size={15} /> {e}</div>
      ))}

      {items.length > 0 && (
        <>
          <div className="media-list" role="list">
            {items.map((it, i) => (
              <div
                key={it.id}
                role="listitem"
                className={`media-card ${dragId === it.id ? 'dragging' : ''} ${overId === it.id && dragId !== it.id ? 'drag-over' : ''}`}
                draggable
                onDragStart={e => { setDragId(it.id); e.dataTransfer.effectAllowed = 'move' }}
                onDragOver={e => { e.preventDefault(); if (dragId) setOverId(it.id) }}
                onDragLeave={() => setOverId(o => (o === it.id ? null : o))}
                onDrop={e => {
                  e.preventDefault()
                  if (dragId) move(items.findIndex(x => x.id === dragId), i)
                  setDragId(null); setOverId(null)
                }}
                onDragEnd={() => { setDragId(null); setOverId(null) }}
              >
                <div className="media-thumb">
                  <img src={it.thumb_url} alt={it.name} loading="lazy" />
                  <span className="media-order">{i + 1}</span>
                  <span className="media-kind">
                    <Icon name={it.kind === 'video' ? 'video' : 'image'} size={10} />
                    {fmtSecs(shown[i])}
                  </span>
                  <button className="media-remove" onClick={() => remove(it.id)} title={`Remove ${it.name}`} aria-label={`Remove ${it.name}`}>
                    <Icon name="x" size={12} />
                  </button>
                </div>
                <div className="media-foot">
                  <button className="icon-btn" onClick={() => move(i, i - 1)} disabled={i === 0} title="Move earlier" aria-label="Move earlier">
                    <Icon name="arrowL" size={12} />
                  </button>
                  {it.kind === 'image' ? (
                    <input
                      className="secs-input"
                      type="number" min="0.5" max="60" step="0.5"
                      placeholder="auto"
                      value={secs[it.id] || ''}
                      onChange={e => setSecs(s => ({ ...s, [it.id]: parseFloat(e.target.value) || null }))}
                      title="Seconds on screen (empty = share the remaining time)"
                      aria-label={`Seconds on screen for ${it.name}`}
                      style={{ flex: 1 }}
                    />
                  ) : (
                    <span className="media-name" title={it.name}>{it.name}</span>
                  )}
                  <button className="icon-btn" onClick={() => move(i, i + 1)} disabled={i === items.length - 1} title="Move later" aria-label="Move later">
                    <Icon name="arrowR" size={12} />
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Coverage: the sequence against the narration it has to fill */}
          <div className="coverage">
            <div className="coverage-bar" aria-label="How much of the narration your media covers">
              {items.map((it, i) => (
                <div key={it.id} className={`coverage-seg ${it.kind}`}
                     style={{ width: `${Math.min(100, shown[i] / Math.max(total, covered) * 100)}%` }}
                     title={`${i + 1}. ${it.name} — ${fmtSecs(shown[i])}`}>
                  {i + 1}
                </div>
              ))}
              {loops && <div className="coverage-seg loop">loops</div>}
            </div>
            <div className="coverage-legend">
              <span>Your media: <strong style={{ color: 'var(--text)' }}>{fmtSecs(covered)}</strong></span>
              <span>
                {loops
                  ? <>Narration needs {fmtSecs(total)} — the sequence will <strong style={{ color: 'var(--amber)' }}>loop</strong>. Add more, or give photos longer.</>
                  : covered > total + 0.5
                    ? <>Narration is {fmtSecs(total)} — the end gets trimmed.</>
                    : <>Fits your {fmtSecs(total)} narration.</>}
              </span>
            </div>
          </div>

          <div className="opt-rows">
            <div className="opt-row">
              <span className="opt-label">Framing</span>
              <Segmented
                label="Framing"
                value={fit}
                onChange={setFit}
                options={[
                  { id: 'cover', label: 'Fill (crop)', icon: 'square' },
                  { id: 'blur',  label: 'Fit + blurred edges', icon: 'layers' },
                ]}
              />
              <span className="opt-help">
                {fit === 'cover' ? 'Fills the 9:16 frame; wide shots lose their sides.' : 'Shows the whole shot; empty space becomes a blurred copy.'}
              </span>
            </div>
            {hasImages && (
              <div className="opt-row">
                <span className="opt-label">Photo motion</span>
                <Switch id="media-kenburns" checked={kenBurns} onChange={setKenBurns}>
                  Slow zoom and pan <span className="opt-help">(off: photos hold still)</span>
                </Switch>
              </div>
            )}
          </div>
        </>
      )}

      {building ? (
        <ProgressBar jobId={jobId} estimate={estimate} label="Building your background…" />
      ) : (
        <div className="action-bar" style={{ marginTop: 4 }}>
          <span className="action-hint">
            {items.length ? `${items.length} item${items.length !== 1 ? 's' : ''} · narration ${fmtSecs(duration)}` : 'Nothing added yet'}
          </span>
          <span className="spacer" />
          <button id="build-media-btn" className="btn btn-primary btn-lg" onClick={build} disabled={!items.length || upload !== null}>
            Use these as the background <Icon name="chevronR" size={14} />
          </button>
        </div>
      )}
    </div>
  )
}
