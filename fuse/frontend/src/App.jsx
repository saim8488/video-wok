import { useState, useEffect } from 'react'
import Icon           from './components/Icon'
import QuickGenerate  from './components/QuickGenerate'
import TopicInput     from './components/TopicInput'
import ScriptReview   from './components/ScriptReview'
import VoiceSelector  from './components/VoiceSelector'
import VideoSelector  from './components/VideoSelector'
import StylePanel, { CAPTION_STYLES, DEFAULT_CAPTION_OPTS, DEFAULT_MUSIC } from './components/StylePanel'
import ExportPanel    from './components/ExportPanel'
import CaptionLane, { CAPTION_STEPS } from './components/captions/CaptionLane'

const STORAGE_KEY = 'videowok_session'

const STEPS = [
  { id: 1, label: 'Topic'    },
  { id: 2, label: 'Script'   },
  { id: 3, label: 'Voice'    },
  { id: 4, label: 'Visuals'  },
  { id: 5, label: 'Captions & music' },
  { id: 6, label: 'Export'   },
]

// Two lanes, two separate jobs: Studio makes a video from a topic, the caption
// lane captions a video the person already has. Each keeps its own state so
// switching never loses work. (Fuse's Brand lane was not ported to video-wok:
// its backend package is vendored, but there is no UI for it here.)
const LANES = [
  { id: 'studio',   label: 'Create a video',  icon: 'zap',      title: 'Topic in, narrated 9:16 video out' },
  { id: 'captions', label: 'Caption a video', icon: 'captions', title: 'Add captions to a video you already have' },
]

const CAP_INITIAL = {
  step: 'upload', maxStep: 0, job: null, language: 'auto',
  captionStyle: 'hormozi', captionOpts: DEFAULT_CAPTION_OPTS, musicOpts: DEFAULT_MUSIC, final: null,
}

const INITIAL = {
  step:          1,
  maxStep:       1,      // furthest step reached — steps up to here are navigable
  jobId:         null,
  topic:         '',
  length:        '60 seconds',
  tone:          'documentary',
  script:        '',
  videoPrompt:   '',
  wordCount:     0,
  targetMin:     null,
  targetMax:     null,
  voiceId:       null,
  audioUrl:      null,
  audioDuration: null,
  backgroundUrl: null,
  captionStyle:  'hormozi',
  captionOpts:   DEFAULT_CAPTION_OPTS,
  musicOpts:     DEFAULT_MUSIC,
  final:         null,   // { final_url, size_mb, duration } — survives navigation
  quick:         null,   // { topic, length, tone } while Quick Generate runs (not persisted)
  lane:          'studio',
  cap:           CAP_INITIAL,   // the caption lane's job
}

// sessionStorage, not localStorage: a refresh or a back-navigation should resume
// the job in progress, but closing the tab should end the session. localStorage
// survives the tab and made every new visit reopen a stale half-finished job.
// The theme stays in localStorage — that IS a lasting preference.
function loadSaved() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return INITIAL
    const saved = JSON.parse(raw)
    // Only resume real in-progress jobs — in either lane.
    if (saved.lane === 'captions') return { ...INITIAL, ...saved, cap: { ...CAP_INITIAL, ...saved.cap } }
    if (!saved.jobId || saved.step <= 1) return INITIAL
    return { ...INITIAL, ...saved }
  } catch {
    return INITIAL
  }
}

export default function App() {
  const [s, setS] = useState(loadSaved)
  const [theme, setTheme] = useState(() => localStorage.getItem('videowok_theme') || 'dark')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('videowok_theme', theme) } catch { /* ignore */ }
  }, [theme])

  // Persist after every change so a refresh (or coming back later) resumes the job.
  // `quick` stays out — reloading mid-run must not silently restart the pipeline.
  useEffect(() => {
    try {
      if (s.jobId || s.cap?.job)
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...s, quick: null }))
    } catch { /* storage full/blocked — resume is best-effort */ }
  }, [s])

  const upd = (patch) => setS(prev => {
    const next = { ...prev, ...patch }
    next.maxStep = Math.max(prev.maxStep, next.step)
    return next
  })

  // Start Over clears the lane you are in and leaves you in it. Dropping the user
  // back into Studio because they finished a caption job would be the app
  // deciding which pipeline they meant.
  const reset = () => {
    try { sessionStorage.removeItem(STORAGE_KEY) } catch { /* ignore */ }
    setS(prev => ({ ...INITIAL, lane: prev.lane, ...(prev.lane === 'captions' ? {} : { cap: prev.cap }) }))
  }
  // Asked only when there is something to lose; the files stay in outputs/.
  const confirmReset = () => {
    const busy = s.lane === 'captions' ? !!s.cap.job : s.step > 1
    if (!busy || window.confirm('Start over? This leaves the current video (its files stay on disk).')) reset()
  }

  // Navigate back to any previously reached step (looking around changes nothing;
  // only regenerating an artifact invalidates downstream state)
  const goTo = (step) => {
    if (step <= s.maxStep && step !== s.step) setS(prev => ({ ...prev, step }))
  }

  const isCaptions = s.lane === 'captions'
  const setCap = (fn) => setS(prev => ({ ...prev, cap: typeof fn === 'function' ? fn(prev.cap) : fn }))
  const styleLabel = (id) => CAPTION_STYLES.find(x => x.id === id)?.label || id

  // ── Step handlers ────────────────────────────────────────────────────────

  // Step 1 → 2: Groq returns script + video prompt
  const onScriptGenerated = (data) => {
    upd({
      step:        2,
      jobId:       data.job_id,
      topic:       data.topic,
      length:      data.length,
      tone:        data.tone,
      script:      data.script,
      videoPrompt: data.video_prompt,
      wordCount:   data.word_count,
      targetMin:   data.target_min,
      targetMax:   data.target_max,
    })
  }

  // Step 2 → keep on 2 (regenerate updates script in place; old audio is now stale)
  const onScriptRegenerate = (data) => {
    upd({
      script:      data.script,
      videoPrompt: data.video_prompt,
      wordCount:   data.word_count,
      targetMin:   data.target_min,
      targetMax:   data.target_max,
      voiceId:     null,
      audioUrl:    null,
      audioDuration: null,
    })
    setS(prev => ({ ...prev, maxStep: Math.min(prev.maxStep, 3) }))
  }

  // Step 2 → 3: user accepts script. A changed script invalidates existing audio.
  const onScriptAccepted = (script, videoPrompt) => {
    setS(prev => {
      const scriptChanged = script !== prev.script && prev.audioUrl
      return {
        ...prev,
        step:    3,
        script,
        videoPrompt,
        ...(scriptChanged ? { voiceId: null, audioUrl: null, audioDuration: null, maxStep: 3 } : { maxStep: Math.max(prev.maxStep, 3) }),
      }
    })
  }

  // Step 3 → 4: audio + alignment done (new audio makes any previous render stale)
  const onAudioDone = ({ voiceId, audioUrl, duration }) => {
    upd({ step: 4, voiceId, audioUrl, audioDuration: duration, final: null })
  }

  // Step 4 → 5: background video ready (ditto)
  const onVideoDone = ({ backgroundUrl }) => {
    upd({ step: 5, backgroundUrl, final: null })
  }

  // Step 5 → 6: caption style confirmed
  const onCaptionContinue = () => upd({ step: 6 })

  // ── Quick Generate ───────────────────────────────────────────────────────

  const startQuick = ({ topic, length, tone }) => upd({ quick: { topic, length, tone } })

  // Whole pipeline finished — land on the result screen as a normal job
  const onQuickDone = (a) => {
    setS(prev => ({
      ...prev,
      quick: null,
      step: 6, maxStep: 6,
      jobId: a.jobId, topic: prev.quick?.topic || '', length: prev.quick?.length || prev.length, tone: prev.quick?.tone || prev.tone,
      script: a.script, videoPrompt: a.videoPrompt, wordCount: a.wordCount,
      targetMin: a.targetMin, targetMax: a.targetMax,
      voiceId: a.voiceId, audioUrl: a.audioUrl, audioDuration: a.audioDuration,
      backgroundUrl: a.backgroundUrl, captionStyle: 'hormozi', final: a.final,
    }))
  }

  // Cancelled or errored — drop into Studio at the furthest completed step
  const onQuickExit = (a) => {
    const step = a.backgroundUrl ? 5 : a.audioUrl ? 4 : a.script ? 2 : 1
    setS(prev => ({
      ...prev,
      quick: null,
      step, maxStep: Math.max(prev.maxStep, step),
      ...(a.jobId ? { jobId: a.jobId } : {}),
      ...(a.script ? {
        topic: prev.quick?.topic || '', length: prev.quick?.length || prev.length, tone: prev.quick?.tone || prev.tone,
        script: a.script, videoPrompt: a.videoPrompt, wordCount: a.wordCount,
        targetMin: a.targetMin, targetMax: a.targetMax,
      } : {}),
      ...(a.audioUrl ? { voiceId: a.voiceId, audioUrl: a.audioUrl, audioDuration: a.audioDuration } : {}),
      ...(a.backgroundUrl ? { backgroundUrl: a.backgroundUrl } : {}),
    }))
  }

  // Changing the caption style or options invalidates a finished render
  const onCaptionStyle = (v) => upd({ captionStyle: v, ...(v !== s.captionStyle ? { final: null } : {}) })
  // Patch-style + functional update so rapid option clicks never clobber each other
  const onCaptionOpts  = (patch) => setS(prev => ({
    ...prev,
    captionOpts: { ...prev.captionOpts, ...patch },
    final: null,
  }))

  const onMusicOpts = (m) => setS(prev => ({ ...prev, musicOpts: m, final: null }))

  // One line under each step saying what was chosen there, so the sidebar
  // doubles as a summary of the job instead of a list of numbers.
  const studioSub = {
    1: s.topic,
    2: s.wordCount ? `${s.wordCount} words` : '',
    3: s.audioDuration ? `${Math.round(s.audioDuration)}s narration` : '',
    4: s.backgroundUrl ? 'Background ready' : '',
    5: s.maxStep >= 5 ? styleLabel(s.captionStyle) : '',
    6: s.final ? 'Rendered' : '',
  }
  const cap = s.cap
  const capAt = CAPTION_STEPS.findIndex(x => x.id === cap.step)
  const capSub = {
    upload:     cap.job?.filename,
    transcript: cap.job?.language ? `Language: ${cap.job.language}` : '',
    style:      cap.maxStep >= 2 ? styleLabel(cap.captionStyle) : '',
    export:     cap.final ? 'Rendered' : '',
  }
  const wide = isCaptions ? cap.step !== 'upload' : s.step >= 5

  const stepButton = ({ key, num, label, sub, isDone, isActive, clickable, onClick }) => (
    <button
      key={key}
      className={`side-step ${isDone ? 'done' : ''} ${isActive ? 'active' : ''} ${clickable ? 'clickable' : ''}`}
      onClick={() => clickable && onClick()}
      title={clickable ? `Go to ${label}` : undefined}
      aria-current={isActive ? 'step' : undefined}
    >
      <span className="side-step-num">
        {isDone ? <Icon name="check" size={11} strokeWidth={3} /> : num}
      </span>
      <span className="side-step-text side-label">
        <span>{label}</span>
        {sub && <span className="side-step-sub" title={sub}>{sub}</span>}
      </span>
    </button>
  )

  return (
    <div className="shell">
      {/* ── Sidebar ── */}
      <aside className="sidebar">
        <div>
          <div className="logo">
            <Icon name="zap" size={18} strokeWidth={2.2} />
            video-wok
          </div>
          <div className="logo-sub">Short-form studio</div>
        </div>

        {!s.quick && (
          <nav className="mode-nav" aria-label="What do you want to do?">
            {LANES.map(l => (
              <button
                key={l.id}
                className={`mode-btn ${s.lane === l.id ? 'active' : ''}`}
                onClick={() => setS(prev => ({ ...prev, lane: l.id }))}
                title={l.title}
                aria-current={s.lane === l.id ? 'page' : undefined}
              >
                <Icon name={l.icon} size={15} /> <span className="mode-label">{l.label}</span>
              </button>
            ))}
          </nav>
        )}

        {isCaptions ? (
          <nav className="side-steps" aria-label="Steps">
            <div className="nav-heading">Steps</div>
            {CAPTION_STEPS.map((step, i) => stepButton({
              key: step.id, num: i + 1, label: step.label, sub: capSub[step.id],
              isDone: capAt > i, isActive: capAt === i,
              clickable: capAt !== i && !!cap.job && i <= cap.maxStep,
              onClick: () => setCap(c => ({ ...c, step: step.id })),
            }))}
          </nav>
        ) : (
          <nav className="side-steps" aria-label="Steps">
            <div className="nav-heading">Steps</div>
            {STEPS.map(step => stepButton({
              key: step.id, num: step.id, label: step.label, sub: studioSub[step.id],
              isDone: s.step > step.id, isActive: s.step === step.id,
              // Studio's steps stay gated by `maxStep`: its artifacts are made in sequence
              clickable: !s.quick && s.step !== step.id && step.id <= s.maxStep,
              onClick: () => goTo(step.id),
            }))}
          </nav>
        )}

        <div className="sidebar-footer">
          {!s.quick && (isCaptions ? !!cap.job : s.step > 1) && (
            <button className="btn btn-ghost btn-sm" onClick={confirmReset} style={{ justifyContent: 'flex-start' }}>
              <Icon name="x" size={13} /> Start over
            </button>
          )}
          <button
            className="theme-toggle"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          >
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={14} />
            {theme === 'dark' ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </aside>

      {/* ── Main ── */}
      <main className="main-area">
        <div className={`content ${wide ? 'content-split' : ''}`}>
        {isCaptions ? (
          <CaptionLane cap={cap} setCap={setCap} onReset={confirmReset} />
        ) : s.quick ? (
          <QuickGenerate
            topic={s.quick.topic}
            length={s.quick.length}
            tone={s.quick.tone}
            onDone={onQuickDone}
            onExit={onQuickExit}
          />
        ) : (
        <>

        {s.step === 1 && (
          <TopicInput
            onComplete={onScriptGenerated}
            onQuick={startQuick}
          />
        )}

        {s.step === 2 && (
          <ScriptReview
            jobId={s.jobId}
            topic={s.topic}
            length={s.length}
            tone={s.tone}
            script={s.script}
            wordCount={s.wordCount}
            targetMin={s.targetMin}
            targetMax={s.targetMax}
            videoPrompt={s.videoPrompt}
            onRegenerate={onScriptRegenerate}
            onAccept={onScriptAccepted}
          />
        )}

        {s.step === 3 && (
          <VoiceSelector
            jobId={s.jobId}
            script={s.script}
            initialVoiceId={s.voiceId}
            initialAudioUrl={s.audioUrl}
            initialDuration={s.audioDuration}
            onComplete={onAudioDone}
          />
        )}

        {s.step === 4 && (
          <VideoSelector
            jobId={s.jobId}
            videoPrompt={s.videoPrompt}
            script={s.script}
            duration={s.audioDuration}
            tone={s.tone}
            onComplete={onVideoDone}
          />
        )}

        {s.step === 5 && (
          <StylePanel
            eyebrow="Step 5 · Captions & music"
            jobId={s.jobId}
            duration={s.audioDuration}
            captionStyle={s.captionStyle}
            setCaptionStyle={onCaptionStyle}
            captionOpts={s.captionOpts}
            setCaptionOpts={onCaptionOpts}
            musicOpts={s.musicOpts}
            setMusicOpts={onMusicOpts}
            onBack={() => goTo(4)}
            onContinue={onCaptionContinue}
          />
        )}

        {s.step === 6 && (
          <ExportPanel
            eyebrow="Step 6 · Export"
            jobId={s.jobId}
            duration={s.audioDuration}
            total={s.audioDuration ? s.audioDuration + 1.5 : null}
            baseName={(s.topic || 'video-wok').replace(/[^\w-]+/g, '_').slice(0, 40) || 'video-wok'}
            captionStyle={s.captionStyle}
            captionOpts={s.captionOpts}
            musicOpts={s.musicOpts}
            initialResult={s.final}
            onRendered={(data) => upd({ final: data })}
            onBack={() => goTo(5)}
            onReset={confirmReset}
          />
        )}
        </>
        )}
        </div>
      </main>
    </div>
  )
}
