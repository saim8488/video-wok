import { useEffect, useRef, useState } from 'react'
import { renderPreview, getMusic, uploadMusic, removeMusic } from '../lib/api'
import Icon from './Icon'
import { DropZone, Segmented, Switch, fmtTime } from './ui'

export const CAPTION_STYLES = [
  { id: 'hormozi',  label: 'Hormozi',  desc: 'Three words, the spoken one pops in colour.' },
  { id: 'karaoke',  label: 'Karaoke',  desc: 'A phrase that fills with colour as it is said.' },
  { id: 'pop',      label: 'Pop',      desc: 'One word at a time with a bounce.' },
  { id: 'two_word', label: 'Two word', desc: 'Two words on a soft box. Calm, readable.' },
]

// null = the style's own highlight (green for Hormozi, yellow for Karaoke)
const HIGHLIGHTS = [null, '#39FF14', '#FFFF00', '#FF3B30', '#3B82F6', '#FF2D8F', '#FF9500', '#FFFFFF']

export const DEFAULT_CAPTION_OPTS = { position: 'bottom', size: 'normal', highlight: null, uppercase: true }
export const DEFAULT_MUSIC = { enabled: true, volume: 0.25, duck: true }

/**
 * Captions and music, with a preview of the real render beside them.
 *
 * The preview is a few seconds of the actual ffmpeg + libass output on the
 * user's own footage, re-rendered (debounced) whenever anything here changes —
 * the style cards show what a style is, this shows what YOUR video will look
 * like. Shared by Studio and the caption lane; both are jobs the compositor
 * already knows how to read.
 */
export default function StylePanel({
  jobId, duration, total, canvas = { width: 1080, height: 1920 },
  captionStyle, setCaptionStyle, captionOpts, setCaptionOpts,
  musicOpts, setMusicOpts, onContinue, eyebrow, onBack,
}) {
  const opts = { ...DEFAULT_CAPTION_OPTS, ...(captionOpts || {}) }
  const mus = { ...DEFAULT_MUSIC, ...(musicOpts || {}) }
  const setOpt = (k, v) => setCaptionOpts({ [k]: v })
  const setMus = (k, v) => setMusicOpts({ ...mus, [k]: v })
  const hasHighlight = captionStyle === 'hormozi' || captionStyle === 'karaoke'

  const [missing, setMissing] = useState({})    // style id -> its preview loop isn't generated
  const [music, setMusic] = useState(null)      // { name, url, duration } on the server
  const [musicBusy, setMusicBusy] = useState(false)
  const [musicErr, setMusicErr] = useState(null)
  useEffect(() => { getMusic(jobId).then(d => setMusic(d.music)).catch(() => {}) }, [jobId])

  // ── Live preview ──
  const [at, setAt] = useState(null)            // null = server picks (first word)
  const [preview, setPreview] = useState(null)  // { url, at, seconds }
  const [previewing, setPreviewing] = useState(false)
  const [previewErr, setPreviewErr] = useState(null)
  const req = useRef(0)
  const musicKey = music ? `${music.name}:${mus.enabled}:${mus.volume}:${mus.duck}` : 'none'
  const key = JSON.stringify([captionStyle, opts, at, musicKey])

  useEffect(() => {
    const n = ++req.current
    setPreviewing(true)
    const t = setTimeout(async () => {
      try {
        const r = await renderPreview(jobId, captionStyle, duration, opts, music ? mus : null, at)
        if (n !== req.current) return            // a newer change superseded this one
        setPreview({ ...r, url: `${r.url}?t=${Date.now()}` })
        setPreviewErr(null)
      } catch (e) {
        if (n === req.current) setPreviewErr(e.message)
      } finally {
        if (n === req.current) setPreviewing(false)
      }
    }, 450)
    return () => clearTimeout(t)
  }, [key, jobId])   // eslint-disable-line react-hooks/exhaustive-deps

  const onMusicFile = async ([file]) => {
    setMusicErr(null)
    setMusicBusy(true)
    try {
      const d = await uploadMusic(jobId, file)
      setMusic(d.music)
      setMusicOpts({ ...mus, enabled: true })
    } catch (e) {
      setMusicErr(e.message)
    } finally {
      setMusicBusy(false)
    }
  }

  const dropMusic = async () => {
    try { await removeMusic(jobId); setMusic(null) } catch (e) { setMusicErr(e.message) }
  }

  const aspect = `${canvas.width} / ${canvas.height}`
  const portrait = canvas.height >= canvas.width
  const end = total ?? (duration ? duration + 1.5 : 0)

  return (
    <div className="card fade-up">
      {eyebrow && <div className="step-eyebrow">{eyebrow}</div>}
      <div className="card-title">Captions &amp; music</div>
      <div className="card-subtitle">
        Every change re-renders the preview from your real video, so what you see is what you get.
      </div>

      <div className="split-layout">
        <div>
          {/* ── Style ── */}
          <div className="style-grid" role="radiogroup" aria-label="Caption style">
            {CAPTION_STYLES.map(s => (
              <button
                key={s.id}
                id={`caption-${s.id}`}
                role="radio"
                aria-checked={captionStyle === s.id}
                aria-label={`${s.label}: ${s.desc}`}
                className={`style-card ${captionStyle === s.id ? 'on' : ''}`}
                onClick={() => setCaptionStyle(s.id)}
              >
                {missing[s.id]
                  ? <StyleSample id={s.id} />
                  : <video src={`/assets/caption_previews/${s.id}.mp4`} muted loop autoPlay playsInline
                           onError={() => setMissing(m => ({ ...m, [s.id]: true }))} />}
                <div className="style-card-name">{s.label}</div>
                <div className="style-card-desc">{s.desc}</div>
              </button>
            ))}
          </div>

          {/* ── Options: all visible, defaults always valid ── */}
          <div className="opt-rows" style={{ marginTop: 18 }}>
            <div className="opt-row">
              <span className="opt-label">Position</span>
              <Segmented label="Position" value={opts.position} onChange={v => setOpt('position', v)}
                options={[{ id: 'top', label: 'Top' }, { id: 'middle', label: 'Middle' }, { id: 'bottom', label: 'Bottom' }]} />
            </div>
            <div className="opt-row">
              <span className="opt-label">Size</span>
              <Segmented label="Size" value={opts.size} onChange={v => setOpt('size', v)}
                options={[{ id: 'small', label: 'Small' }, { id: 'normal', label: 'Medium' }, { id: 'large', label: 'Large' }]} />
            </div>
            <div className="opt-row">
              <span className="opt-label">Letters</span>
              <Segmented label="Letter case" value={opts.uppercase} onChange={v => setOpt('uppercase', v)}
                options={[{ id: true, label: 'ALL CAPS' }, { id: false, label: 'As spoken' }]} />
            </div>
            {hasHighlight && (
              <div className="opt-row">
                <span className="opt-label">Highlight</span>
                <div className="swatches" role="radiogroup" aria-label="Highlight colour">
                  {HIGHLIGHTS.map(c => (
                    <button
                      key={c || 'default'}
                      role="radio"
                      aria-checked={opts.highlight === c}
                      aria-label={c || 'Style default'}
                      title={c || 'Style default'}
                      className={`swatch ${opts.highlight === c ? 'on' : ''}`}
                      onClick={() => setOpt('highlight', c)}
                      style={{ background: c || 'linear-gradient(135deg, #39FF14 50%, #FFFF00 50%)' }}
                    />
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* ── Music ── */}
          <div className="section">
            <div className="section-title"><Icon name="music" size={15} /> Background music <span className="badge badge-muted">optional</span></div>
            <div className="section-sub">
              Loops to fit and fades out at the end. Ducking lowers it automatically whenever someone speaks.
            </div>
            {musicErr && <div className="warn-banner"><Icon name="alert" size={15} /> {musicErr}</div>}
            {!music ? (
              <DropZone
                id="music-drop"
                compact
                icon="music"
                accept="audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.flac,.opus"
                onFiles={onMusicFile}
                busy={musicBusy}
                title={musicBusy ? 'Adding music…' : 'Drop a music track here'}
                hint="or click to browse · MP3, WAV, M4A, or a video's soundtrack"
              />
            ) : (
              <div className="col" style={{ gap: 12 }}>
                <div className="track">
                  <Icon name="music" size={15} />
                  <span className="track-name" title={music.name}>{music.name}</span>
                  <audio controls src={music.url} preload="none" />
                  <button className="btn btn-ghost btn-sm" onClick={dropMusic}><Icon name="trash" size={13} /> Remove</button>
                </div>
                <div className="opt-rows">
                  <div className="opt-row">
                    <span className="opt-label">Use music</span>
                    <Switch id="music-on" checked={mus.enabled} onChange={v => setMus('enabled', v)}>
                      {mus.enabled ? 'Mixed under the voice' : 'Off — kept for later'}
                    </Switch>
                  </div>
                  <div className="opt-row" style={{ opacity: mus.enabled ? 1 : 0.4 }}>
                    <span className="opt-label">Volume</span>
                    <Icon name="volume" size={14} />
                    <input className="slider" type="range" min="0" max="100" step="5"
                      value={Math.round(mus.volume * 100)} disabled={!mus.enabled}
                      onChange={e => setMus('volume', Number(e.target.value) / 100)}
                      aria-label="Music volume" />
                    <span className="slider-value">{Math.round(mus.volume * 100)}%</span>
                  </div>
                  <div className="opt-row" style={{ opacity: mus.enabled ? 1 : 0.4 }}>
                    <span className="opt-label">Ducking</span>
                    <Switch id="music-duck" checked={mus.duck} onChange={v => setMus('duck', v)}>
                      Lower the music while someone speaks
                    </Switch>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ── Live preview ── */}
        <div className="split-preview">
          <div className="preview-frame" style={{ aspectRatio: aspect, maxHeight: portrait ? '62vh' : 'none' }}>
            {preview
              ? <video key={preview.url} src={preview.url} autoPlay loop muted playsInline controls />
              : !previewErr && <div className="preview-empty">Rendering a preview…</div>}
            {previewErr && !previewing && (
              <div className="preview-empty" style={{ color: 'var(--red)' }}>Preview failed: {previewErr.split('\n')[0]}</div>
            )}
            {previewing && (
              <div className="preview-status"><span className="spinner" /> Updating preview…</div>
            )}
          </div>
          <div className="opt-row" style={{ gap: 8 }}>
            <span className="opt-help" style={{ whiteSpace: 'nowrap' }}>From {fmtTime(preview?.at ?? at ?? 0)}</span>
            <input className="slider" type="range" min="0" max={Math.max(0, Math.floor(end - 1))} step="1"
              value={Math.floor(at ?? preview?.at ?? 0)}
              onChange={e => setAt(Number(e.target.value))}
              aria-label="Preview start time" style={{ minWidth: 0 }} />
          </div>
          <div className="opt-help">
            {preview ? `${Math.round(preview.seconds)}s sample, quarter size. Unmute for music.` : 'A short sample at quarter size.'}
          </div>
        </div>
      </div>

      <div className="action-bar">
        {onBack && <button className="btn btn-ghost" onClick={onBack}><Icon name="arrowL" size={14} /> Back</button>}
        <span className="spacer" />
        <button id="caption-continue-btn" className="btn btn-primary btn-lg" onClick={onContinue}>
          Continue to export <Icon name="chevronR" size={14} />
        </button>
      </div>
    </div>
  )
}

// Drawn stand-in for a style card when scripts/generate_caption_previews.py
// has not been run: close enough to tell the four apart at a glance.
function StyleSample({ id }) {
  const base = { fontFamily: 'Arial Black, Inter, sans-serif', fontWeight: 900, color: '#fff', fontSize: '0.78rem',
                 textShadow: '0 0 3px #000, 0 2px 0 #000', textAlign: 'center', lineHeight: 1.2 }
  return (
    <div style={{ width: '100%', aspectRatio: '9 / 13', borderRadius: 8, display: 'flex', alignItems: 'flex-end',
                  justifyContent: 'center', padding: '0 6px 26%', background: 'linear-gradient(160deg, #2a2a33, #0d0d10)' }}>
      {id === 'hormozi' && <span style={base}>THE <span style={{ color: '#39FF14', fontSize: '0.88rem' }}>SPOKEN</span> WORD</span>}
      {id === 'karaoke' && <span style={base}><span style={{ color: '#FFFF00' }}>WORDS FILL</span> AS SAID</span>}
      {id === 'pop' && <span style={{ ...base, fontSize: '1.05rem' }}>POP!</span>}
      {id === 'two_word' && <span style={{ ...base, textShadow: 'none', background: 'rgba(0,0,0,0.6)', padding: '3px 7px', borderRadius: 4 }}>TWO WORDS</span>}
    </div>
  )
}
