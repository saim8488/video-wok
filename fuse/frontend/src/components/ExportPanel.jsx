import { useEffect, useState } from 'react'
import { renderFinal, renderClean, renderCaptionOverlay, captionFileUrl, getMusic } from '../lib/api'
import ProgressBar from './ProgressBar'
import Icon from './Icon'
import { CAPTION_STYLES } from './StylePanel'
import { fmtSecs } from './ui'

const bust = (r, key = 'url') => ({ ...r, [key]: `${r[key]}?t=${Date.now()}` })

/**
 * Everything the job can be exported as, on one page.
 *
 * The captioned video is the main event, but the captions and the picture are
 * also available apart: a clean video plus an SRT is what YouTube and most
 * editors want, and the transparent overlay keeps the styled captions editable
 * on a track of their own. Only one render runs at a time — they share the
 * job's progress channel, and two at once would make both bars lie.
 */
export default function ExportPanel({
  jobId, duration, total, canvas = { width: 1080, height: 1920 }, baseName = 'video-wok',
  captionStyle, captionOpts, musicOpts,
  initialResult, onRendered, onReset, resetLabel = 'Make another video', eyebrow, onBack,
}) {
  const [final, setFinal] = useState(initialResult || null)
  const [clean, setClean] = useState(null)
  const [overlay, setOverlay] = useState(null)
  const [busy, setBusy] = useState(null)        // 'final' | 'clean' | 'overlay'
  const [error, setError] = useState(null)

  const [hasMusic, setHasMusic] = useState(false)
  useEffect(() => { getMusic(jobId).then(d => setHasMusic(!!d.music)).catch(() => {}) }, [jobId])
  const music = hasMusic ? musicOpts : null
  const renderEstimate = 12 + (total || 30) * 1.2

  const run = async (which, fn, set) => {
    setBusy(which)
    setError(null)
    try {
      const r = await fn()
      set(r)
      return r
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  const doFinal = () => run('final', async () => {
    const d = await renderFinal(jobId, captionStyle, duration, captionOpts, music)
    const r = bust({ ...d, url: d.final_url })
    onRendered?.({ ...r, final_url: r.url })
    return r
  }, setFinal)
  const doClean = () => run('clean', async () => bust(await renderClean(jobId, duration, music)), setClean)
  const doOverlay = () => run('overlay', async () => bust(await renderCaptionOverlay(jobId, captionStyle, duration, captionOpts)), setOverlay)

  const finalUrl = final?.url || final?.final_url
  const styleLabel = CAPTION_STYLES.find(s => s.id === captionStyle)?.label || captionStyle
  const portrait = canvas.height >= canvas.width
  const dims = `${canvas.width}×${canvas.height}`

  return (
    <div className="card fade-up">
      {eyebrow && <div className="step-eyebrow">{eyebrow}</div>}
      <div className="card-title">{finalUrl ? 'Your video is ready' : 'Export'}</div>
      <div className="card-subtitle">
        Download the finished video, or take the captions and the picture separately to edit elsewhere.
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /> <span style={{ whiteSpace: 'pre-wrap' }}>{error.slice(0, 600)}</span></div>}

      {/* ── The captioned video ── */}
      <div className="export-hero">
        <div className="preview-frame" style={{ aspectRatio: `${canvas.width} / ${canvas.height}`, maxHeight: portrait ? '60vh' : 'none' }}>
          {finalUrl
            ? <video id="final-video-player" key={finalUrl} src={finalUrl} controls playsInline />
            : <div className="preview-empty"><Icon name="video" size={22} /><br />Render to watch the full video here.</div>}
        </div>
        <div className="col" style={{ gap: 14 }}>
          <div>
            <div className="section-title" style={{ marginBottom: 8 }}><Icon name="captions" size={16} /> Video with captions</div>
            <div className="stat-row">
              <span className="badge badge-muted">{styleLabel}</span>
              <span className="badge badge-muted">{dims}</span>
              {total ? <span className="badge badge-muted">{fmtSecs(total)}</span> : null}
              <span className="badge badge-muted">{hasMusic && musicOpts?.enabled !== false ? 'with music' : 'no music'}</span>
              {final?.size_mb != null && <span className="badge badge-green">{final.size_mb} MB</span>}
            </div>
          </div>

          {busy === 'final' ? (
            <ProgressBar jobId={jobId} estimate={renderEstimate} label="Burning captions into your video…" />
          ) : finalUrl ? (
            <div className="col" style={{ gap: 10 }}>
              <a id="download-btn" href={finalUrl} download={`${baseName}_captioned.mp4`}
                 className="btn btn-primary btn-lg" style={{ textDecoration: 'none', justifyContent: 'center' }}>
                <Icon name="download" size={15} /> Download video (MP4)
              </a>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button className="btn btn-outline btn-sm" onClick={doFinal} disabled={!!busy}>
                  <Icon name="refresh" size={13} /> Render again
                </button>
                {onBack && <button className="btn btn-ghost btn-sm" onClick={onBack}><Icon name="pencil" size={13} /> Change captions or music</button>}
              </div>
            </div>
          ) : (
            <button id="render-btn" className="btn btn-primary btn-lg" onClick={doFinal} disabled={!!busy}
                    style={{ justifyContent: 'center' }}>
              <Icon name="video" size={15} /> Render video with captions
            </button>
          )}
        </div>
      </div>

      {/* ── Separately ── */}
      <div className="section">
        <div className="section-title"><Icon name="layers" size={15} /> Captions and video separately</div>
        <div className="section-sub">For YouTube's subtitle upload, CapCut, Premiere, Resolve or Final Cut.</div>

        <div className="export-grid">
          <div className="export-card">
            <div className="export-card-head">
              <span className="export-card-icon"><Icon name="fileText" size={16} /></span>
              <span className="export-card-title">Caption file</span>
            </div>
            <div className="export-card-desc">
              Ready instantly. <b>SRT</b> works almost everywhere; <b>VTT</b> for the web; <b>ASS</b> keeps
              your {styleLabel} styling; <b>JSON</b> has every word's timing.
            </div>
            <div className="file-links">
              {['srt', 'vtt', 'ass', 'json'].map(fmt => (
                <a key={fmt} className="file-link" id={`dl-${fmt}`}
                   href={captionFileUrl(jobId, fmt, captionStyle, captionOpts || {}, duration)}
                   download={`${baseName}_captions.${fmt}`}>
                  <Icon name="download" size={12} /> {fmt.toUpperCase()}
                </a>
              ))}
            </div>
          </div>

          <div className="export-card">
            <div className="export-card-head">
              <span className="export-card-icon"><Icon name="film" size={16} /></span>
              <span className="export-card-title">Video without captions</span>
            </div>
            <div className="export-card-desc">
              The same video, sound{hasMusic && musicOpts?.enabled !== false ? ' and music' : ''} included, with no text burned in.
            </div>
            {busy === 'clean' ? (
              <ProgressBar jobId={jobId} estimate={renderEstimate * 0.8} label="Rendering…" />
            ) : clean ? (
              <a className="btn btn-outline" id="dl-clean" href={clean.url} download={`${baseName}_clean.mp4`} style={{ textDecoration: 'none' }}>
                <Icon name="download" size={14} /> Download MP4 · {clean.size_mb} MB
              </a>
            ) : (
              <button className="btn btn-outline" id="render-clean-btn" onClick={doClean} disabled={!!busy}>
                <Icon name="video" size={14} /> Prepare MP4
              </button>
            )}
          </div>

          <div className="export-card">
            <div className="export-card-head">
              <span className="export-card-icon"><Icon name="captions" size={16} /></span>
              <span className="export-card-title">Transparent captions</span>
            </div>
            <div className="export-card-desc">
              Just the animated {styleLabel} captions on a see-through background (ProRes 4444 .mov).
              Put it on a track above your video.
            </div>
            {busy === 'overlay' ? (
              <ProgressBar jobId={jobId} estimate={renderEstimate * 1.4} label="Rendering…" />
            ) : overlay ? (
              <a className="btn btn-outline" id="dl-overlay" href={overlay.url} download={`${baseName}_captions_overlay.mov`} style={{ textDecoration: 'none' }}>
                <Icon name="download" size={14} /> Download MOV · {overlay.size_mb} MB
              </a>
            ) : (
              <button className="btn btn-outline" id="render-overlay-btn" onClick={doOverlay} disabled={!!busy}>
                <Icon name="captions" size={14} /> Prepare MOV
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="action-bar">
        {onBack && <button className="btn btn-ghost" onClick={onBack}><Icon name="arrowL" size={14} /> Back</button>}
        <span className="spacer" />
        {onReset && (
          <button className="btn btn-outline" onClick={onReset}>
            <Icon name="sparkles" size={14} /> {resetLabel}
          </button>
        )}
      </div>
    </div>
  )
}
