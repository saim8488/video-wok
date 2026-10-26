import { useState } from 'react'
import { renderFinal } from '../lib/api'
import ProgressBar from './ProgressBar'
import Icon from './Icon'

const CAPTION_LABELS = {
  hormozi:  'Hormozi',
  karaoke:  'Karaoke',
  pop:      'Pop Word',
  two_word: 'Two Word',
}

export default function RenderProgress({ jobId, captionStyle, captionOpts, duration, initialResult, onRendered, onReset }) {
  const [loading,  setLoading]  = useState(false)
  const [error,    setError]    = useState(null)
  const [result,   setResult]   = useState(initialResult || null)   // { final_url, size_mb, duration }

  const handleRender = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await renderFinal(jobId, captionStyle, duration, captionOpts)
      // Same-URL cache-busting as audio: a re-render writes the same final.mp4 path
      const busted = { ...data, final_url: `${data.final_url}?t=${Date.now()}` }
      setResult(busted)
      onRendered?.(busted)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  if (result) {
    return (
      <div className="card fade-up">
        <div style={{ textAlign: 'center', marginBottom: '24px' }}>
          <div style={{
            width: 46, height: 46, borderRadius: '50%', margin: '0 auto 12px',
            background: 'var(--purple-dim)', color: 'var(--purple)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <Icon name="check" size={22} strokeWidth={2.5} />
          </div>
          <div className="card-title" style={{ marginBottom: '4px' }}>Your video is ready</div>
          <div style={{ color: 'var(--text-sub)', fontSize: '0.875rem' }}>
            {result.duration?.toFixed(1)}s &nbsp;·&nbsp; {result.size_mb} MB &nbsp;·&nbsp; 1080×1920 (9:16)
          </div>
        </div>

        {/* Video preview */}
        <div className="video-container" style={{ marginBottom: '24px' }}>
          <video
            id="final-video-player"
            controls
            src={result.final_url}
            style={{ width: '100%' }}
          />
        </div>

        {/* Download */}
        <a
          id="download-btn"
          href={result.final_url}
          download="fuse_output.mp4"
          className="btn btn-primary btn-full btn-lg"
          style={{ textDecoration: 'none', marginBottom: '12px' }}
        >
          <Icon name="download" size={15} /> Download Video
        </a>

        <div style={{ display: 'flex', gap: '10px' }}>
          <button className="btn btn-outline" onClick={() => setResult(null)}>
            <Icon name="refresh" size={14} /> Render Again
          </button>
          <button className="btn btn-outline" style={{ flex: 1 }} onClick={onReset}>
            <Icon name="sparkles" size={14} /> Make Another Video
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="card fade-up">
      <div className="card-title">Ready to render</div>
      <div className="card-subtitle">
        FFmpeg will combine your audio, background video, and captions into a final 9:16 MP4.
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>}

      {/* Summary */}
      <div style={{
        background: 'var(--bg2)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius)',
        padding: '20px',
        marginBottom: '24px',
      }}>
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '14px', textTransform: 'uppercase', letterSpacing: '0.08em', fontWeight: 600 }}>
          Render Summary
        </div>
        {[
          { label: 'Job ID',         value: jobId?.slice(0, 8) + '…' },
          { label: 'Caption Style',  value: CAPTION_LABELS[captionStyle] || captionStyle },
          { label: 'Audio Duration', value: `${duration?.toFixed(1)}s` },
          { label: 'Output Format',  value: '1080 × 1920  (9:16)' },
          { label: 'Codec',          value: 'H.264 + AAC' },
        ].map(row => (
          <div key={row.label} className="row-between" style={{ padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
            <span style={{ color: 'var(--text-sub)', fontSize: '0.85rem' }}>{row.label}</span>
            <span style={{ fontWeight: 600, fontSize: '0.85rem' }}>{row.value}</span>
          </div>
        ))}
      </div>

      {loading ? (
        <div style={{ padding: '12px 0' }}>
          <ProgressBar
            jobId={jobId}
            estimate={12 + (duration || 30) * 1.2}
            label="FFmpeg is compositing audio + captions + background…"
          />
        </div>
      ) : (
        <button
          id="render-btn"
          className="btn btn-primary btn-full btn-lg"
          onClick={handleRender}
        >
          <Icon name="video" size={15} /> Render Final Video
        </button>
      )}
    </div>
  )
}
