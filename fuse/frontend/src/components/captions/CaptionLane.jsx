import { useEffect, useMemo, useRef, useState } from 'react'
import {
  uploadCaptionVideo, transcribeCaptionJob, getCaptionJob, saveTranscript,
} from '../../lib/api'
import ProgressBar from '../ProgressBar'
import Icon from '../Icon'
import StylePanel from '../StylePanel'
import ExportPanel from '../ExportPanel'
import { DropZone, fmtTime, fmtSecs } from '../ui'

export const CAPTION_STEPS = [
  { id: 'upload',     label: 'Upload' },
  { id: 'transcript', label: 'Transcript' },
  { id: 'style',      label: 'Style' },
  { id: 'export',     label: 'Export' },
]

const LANGUAGES = [
  ['auto', 'Detect automatically'], ['en', 'English'], ['es', 'Spanish'], ['fr', 'French'],
  ['de', 'German'], ['it', 'Italian'], ['pt', 'Portuguese'], ['nl', 'Dutch'], ['hi', 'Hindi'],
  ['ur', 'Urdu'], ['ar', 'Arabic'], ['ja', 'Japanese'], ['zh', 'Chinese'], ['ko', 'Korean'],
  ['ru', 'Russian'], ['tr', 'Turkish'],
]
const langName = (code) => LANGUAGES.find(([c]) => c === code)?.[1] || code

// Transcribing runs a bigger Whisper than alignment; roughly realtime/4 on a
// 3060 Ti plus model load. Only a fill rate for the bar — real percent wins.
const transcribeEstimate = (d) => 20 + (d || 30) * 0.25

/** Group words into editable lines: at pauses, sentence ends, or ~12 words. */
function toLines(words) {
  const lines = []
  let cur = []
  for (const w of words || []) {
    if (cur.length) {
      const prev = cur[cur.length - 1]
      if (w.start - prev.end > 0.7 || /[.?!…]$/.test(prev.word) || cur.length >= 12) {
        lines.push(cur)
        cur = []
      }
    }
    cur.push(w)
  }
  if (cur.length) lines.push(cur)
  return lines.map(ws => ({ start: ws[0].start, end: ws[ws.length - 1].end, text: ws.map(w => w.word).join(' ') }))
}

/**
 * Caption a video you already have. Four steps, and the first two run
 * themselves: dropping a file uploads it and starts the transcript, so the
 * first thing a person decides is whether the words are right.
 */
export default function CaptionLane({ cap, setCap, onReset }) {
  const go = (step) => setCap(c => ({
    ...c, step,
    maxStep: Math.max(c.maxStep || 0, CAPTION_STEPS.findIndex(s => s.id === step)),
  }))

  if (cap.step === 'upload' || !cap.job) return <UploadStep cap={cap} setCap={setCap} go={go} />
  if (cap.step === 'transcript') return <TranscriptStep cap={cap} setCap={setCap} go={go} />

  const job = cap.job
  const canvas = { width: job.width, height: job.height }
  const baseName = (job.filename || 'video').replace(/\.[^.]+$/, '').replace(/[^\w-]+/g, '_').slice(0, 40) || 'video'

  if (cap.step === 'style') {
    return (
      <StylePanel
        eyebrow="Step 3 · Style"
        jobId={job.job_id} duration={job.duration} total={job.duration} canvas={canvas}
        captionStyle={cap.captionStyle}
        setCaptionStyle={(v) => setCap(c => ({ ...c, captionStyle: v, final: null }))}
        captionOpts={cap.captionOpts}
        setCaptionOpts={(patch) => setCap(c => ({ ...c, captionOpts: { ...c.captionOpts, ...patch }, final: null }))}
        musicOpts={cap.musicOpts}
        setMusicOpts={(m) => setCap(c => ({ ...c, musicOpts: m, final: null }))}
        onBack={() => go('transcript')}
        onContinue={() => go('export')}
      />
    )
  }
  return (
    <ExportPanel
      eyebrow="Step 4 · Export"
      jobId={job.job_id} duration={job.duration} total={job.duration} canvas={canvas} baseName={baseName}
      captionStyle={cap.captionStyle} captionOpts={cap.captionOpts} musicOpts={cap.musicOpts}
      initialResult={cap.final}
      onRendered={(r) => setCap(c => ({ ...c, final: r }))}
      onBack={() => go('style')}
      onReset={onReset} resetLabel="Caption another video"
    />
  )
}

// ── 1. Upload (then transcribe, unasked) ─────────────────────────────────────

function UploadStep({ cap, setCap, go }) {
  const [upload, setUpload] = useState(null)       // null | 0..1
  const [transcribing, setTranscribing] = useState(false)
  const [error, setError] = useState(null)
  const language = cap.language || 'auto'

  const transcribe = async (job) => {
    setTranscribing(true)
    setError(null)
    try {
      const r = await transcribeCaptionJob(job.job_id, language)
      setCap(c => ({ ...c, job: { ...c.job, language: r.language } }))
      go('transcript')
    } catch (e) {
      setError(e.message)
    } finally {
      setTranscribing(false)
    }
  }

  const onFiles = async ([file]) => {
    setError(null)
    setUpload(0)
    try {
      const job = await uploadCaptionVideo(file, p => setUpload(p))
      const { words, ...rest } = job       // words live on the server, not in session storage
      setCap(c => ({ ...c, job: rest, final: null }))
      setUpload(null)
      await transcribe(rest)
    } catch (e) {
      setError(e.message)
      setUpload(null)
    }
  }

  const job = cap.job
  return (
    <div className="card fade-up">
      <div className="step-eyebrow">Step 1 · Upload</div>
      <div className="card-title">Caption a video you already have</div>
      <div className="card-subtitle">
        Drop in any video with speech. video-wok writes the transcript and times every word.
        You fix any mistakes, pick a style, and export.
      </div>

      {error && (
        <div className="error-banner">
          <Icon name="alert" size={15} />
          <span style={{ flex: 1 }}>{error}</span>
          {job && !transcribing && (
            <button className="btn btn-outline btn-sm" onClick={() => transcribe(job)}>
              <Icon name="refresh" size={12} /> Try again
            </button>
          )}
        </div>
      )}

      {transcribing ? (
        <div className="col" style={{ gap: 16 }}>
          {job && (
            <div className="track">
              <img src={job.poster_url} alt="" style={{ width: 48, height: 48, objectFit: 'cover', borderRadius: 6 }} />
              <span className="track-name">{job.filename}</span>
              <span className="badge badge-muted">{fmtSecs(job.duration)} · {job.width}×{job.height}</span>
            </div>
          )}
          <ProgressBar jobId={job?.job_id} estimate={transcribeEstimate(job?.duration)} label="Listening to your video…" />
          <div className="opt-help">The first run downloads the speech model (~500 MB) once.</div>
        </div>
      ) : (
        <>
          <DropZone
            id="caption-video-drop"
            accept="video/*,.mp4,.mov,.m4v,.mkv,.webm,.avi"
            onFiles={onFiles}
            busy={upload !== null}
            icon="video"
            title={upload !== null ? `Uploading… ${Math.round(upload * 100)}%` : 'Drop a video here'}
            hint="or click to browse · MP4, MOV, MKV, WebM · any size or shape"
          />

          <div className="opt-row" style={{ marginTop: 16 }}>
            <span className="opt-label">Spoken language</span>
            <select className="input" style={{ width: 'auto', padding: '7px 12px' }} value={language}
                    onChange={e => setCap(c => ({ ...c, language: e.target.value }))} aria-label="Spoken language">
              {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
            <span className="opt-help">Auto-detect is right most of the time; pick one if it guesses wrong.</span>
          </div>

          {job && !error && (
            <div className="action-bar">
              <span className="action-hint">Still have <b>{job.filename}</b> from earlier.</span>
              <span className="spacer" />
              <button className="btn btn-outline" onClick={() => go('transcript')}>
                Back to its transcript <Icon name="chevronR" size={14} />
              </button>
            </div>
          )}

          <div className="big-steps">
            {[
              ['Transcript', 'Every word, timed to the frame. Click any line to fix it.'],
              ['Style', 'Four caption styles, music if you want it, previewed on your video.'],
              ['Export', 'Captioned MP4, or captions and video separately (SRT, overlay).'],
            ].map(([t, d], i) => (
              <div key={t} className="big-step">
                <span className="big-step-num">{i + 2}</span>
                <span><b>{t}</b>{d}</span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

// ── 2. Transcript ────────────────────────────────────────────────────────────

function TranscriptStep({ cap, setCap, go }) {
  const job = cap.job
  const [words, setWords] = useState(null)
  const [edits, setEdits] = useState({})          // line index -> text
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState(null)
  const [error, setError] = useState(null)
  const [now, setNow] = useState(0)
  const [retranscribing, setRetranscribing] = useState(false)
  const video = useRef(null)
  const listRef = useRef(null)
  const focused = useRef(false)

  useEffect(() => {
    getCaptionJob(job.job_id).then(d => setWords(d.words || [])).catch(e => setError(e.message))
  }, [job.job_id])

  const lines = useMemo(() => toLines(words), [words])
  const dirty = Object.keys(edits).length > 0
  const active = lines.findIndex(l => now >= l.start - 0.05 && now <= l.end + 0.3)

  // Follow playback, unless the person is typing in a line
  useEffect(() => {
    if (active < 0 || focused.current) return
    listRef.current?.querySelector(`[data-line="${active}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active])

  const seek = (t) => {
    if (!video.current) return
    video.current.currentTime = Math.max(0, t - 0.1)
    video.current.play().catch(() => {})
  }

  const save = async () => {
    if (!dirty) return true
    const text = lines.map((l, i) => (edits[i] ?? l.text).trim()).filter(Boolean).join(' ')
    setSaving(true)
    setError(null)
    try {
      const r = await saveTranscript(job.job_id, text)
      setWords(r.words)
      setEdits({})
      setCap(c => ({ ...c, final: null }))
      setNotice(r.mode === 'in_place'
        ? 'Saved — every word kept its timing.'
        : 'Saved — words were added or removed, so the timing was re-measured.')
      return true
    } catch (e) {
      setError(e.message)
      return false
    } finally {
      setSaving(false)
    }
  }

  // Ctrl/Cmd+S saves, like every editor
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const retranscribe = async (lang) => {
    setRetranscribing(true)
    setError(null)
    try {
      const r = await transcribeCaptionJob(job.job_id, lang)
      setWords(r.words)
      setEdits({})
      setCap(c => ({ ...c, language: lang, job: { ...c.job, language: r.language }, final: null }))
      setNotice(`Transcribed again (${langName(r.language)}).`)
    } catch (e) {
      setError(e.message)
    } finally {
      setRetranscribing(false)
    }
  }

  const proceed = async () => { if (await save()) go('style') }

  return (
    <div className="card fade-up">
      <div className="step-eyebrow">Step 2 · Transcript</div>
      <div className="card-title">Check the words</div>
      <div className="card-subtitle">
        Click a time to hear that line. Fixing spelling or punctuation keeps every word's timing;
        adding or removing words re-times them automatically.
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>}
      {notice && !error && <div className="info-panel" style={{ marginBottom: 14 }}><Icon name="check" size={13} /> {notice}</div>}

      <div className="transcript-layout">
        <div className="transcript-video">
          <video ref={video} src={job.video_url} poster={job.poster_url} controls playsInline
                 onTimeUpdate={e => setNow(e.currentTarget.currentTime)} />
          <div className="stat-row">
            <span className="badge badge-muted">{job.width}×{job.height}</span>
            <span className="badge badge-muted">{fmtSecs(job.duration)}</span>
            {job.language && <span className="badge badge-muted">{langName(job.language)}</span>}
            {words && <span className="badge badge-muted">{words.length} words</span>}
          </div>
          <div className="opt-row" style={{ gap: 8 }}>
            <span className="opt-help">Wrong language?</span>
            <select className="input" style={{ width: 'auto', padding: '4px 8px', fontSize: '0.76rem' }}
                    value="" disabled={retranscribing}
                    onChange={e => e.target.value && retranscribe(e.target.value)} aria-label="Transcribe again in">
              <option value="">Transcribe again in…</option>
              {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          </div>
        </div>

        <div>
          {retranscribing ? (
            <ProgressBar jobId={job.job_id} estimate={transcribeEstimate(job.duration)} label="Listening again…" />
          ) : words === null ? (
            <div className="loading-state"><div className="spinner-lg" /><span>Loading transcript…</span></div>
          ) : !lines.length ? (
            <div className="warn-banner"><Icon name="alert" size={15} /> No speech was found in this video. If it is in another language, choose it on the left and transcribe again.</div>
          ) : (
            <div className="line-list" ref={listRef}>
              {lines.map((l, i) => (
                <div key={`${i}-${l.start}`} data-line={i}
                     className={`line ${i === active ? 'active' : ''} ${edits[i] !== undefined ? 'edited' : ''}`}>
                  <button className="line-time" onClick={() => seek(l.start)} title="Play from here">{fmtTime(l.start)}</button>
                  <textarea
                    className="line-text"
                    rows={1}
                    style={{ fieldSizing: 'content' }}
                    value={edits[i] ?? l.text}
                    onFocus={() => { focused.current = true }}
                    onBlur={() => { focused.current = false }}
                    onChange={e => {
                      const v = e.target.value.replace(/\n/g, ' ')
                      setNotice(null)
                      setEdits(prev => {
                        const next = { ...prev }
                        if (v === l.text) delete next[i]
                        else next[i] = v
                        return next
                      })
                    }}
                    aria-label={`Line at ${fmtTime(l.start)}`}
                  />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="action-bar">
        <button className="btn btn-ghost" onClick={() => go('upload')}><Icon name="arrowL" size={14} /> Different video</button>
        <span className="spacer" />
        {dirty && <span className="action-hint">{Object.keys(edits).length} line{Object.keys(edits).length !== 1 ? 's' : ''} changed · <span className="kbd">Ctrl</span> <span className="kbd">S</span></span>}
        {dirty && (
          <button className="btn btn-outline" onClick={save} disabled={saving}>
            {saving ? <><span className="spinner" /> Saving…</> : <><Icon name="save" size={14} /> Save</>}
          </button>
        )}
        <button id="transcript-continue-btn" className="btn btn-primary btn-lg" onClick={proceed}
                disabled={saving || retranscribing || !lines.length}>
          {dirty ? 'Save and choose a style' : 'Choose a style'} <Icon name="chevronR" size={14} />
        </button>
      </div>
    </div>
  )
}
