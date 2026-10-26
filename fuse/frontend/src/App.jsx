import { useState, useEffect } from 'react'
import Icon           from './components/Icon'
import QuickGenerate  from './components/QuickGenerate'
import TopicInput     from './components/TopicInput'
import ScriptReview   from './components/ScriptReview'
import VoiceSelector  from './components/VoiceSelector'
import VideoSelector  from './components/VideoSelector'
import CaptionPicker  from './components/CaptionPicker'
import RenderProgress from './components/RenderProgress'
import BrandLane      from './components/brand/BrandLane'
import BrandNav       from './components/brand/BrandNav'

const STORAGE_KEY = 'fuse_session'

const STEPS = [
  { id: 1, label: 'Topic'    },
  { id: 2, label: 'Script'   },
  { id: 3, label: 'Voice'    },
  { id: 4, label: 'Video'    },
  { id: 5, label: 'Captions' },
  { id: 6, label: 'Render'   },
]

// The two lanes are separate pipelines, not two entry points to one wizard:
// Studio is topic -> narrated 9:16, brand is a client's assets -> branded
// short-form at any ratio. Sharing the shell is the whole of what they share,
// which mirrors `backend/brand/` sharing only `config` with `services/`.
// Studio keeps its six steps; the Brand lane has pages (Phase 13, `BrandNav`).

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
  captionOpts:   { position: 'bottom', size: 'normal', highlight: null },
  final:         null,   // { final_url, size_mb, duration } — survives navigation
  quick:         null,   // { topic, length, tone } while Quick Generate runs (not persisted)
  lane:          'studio',
  // The brand lane's own state, kept beside Studio's rather than merged into it.
  // `state` is the whole job document as the backend last answered with it; it is
  // never patched locally, because one beat edit moves the lint report, the total
  // duration and every later beat's start time.
  brandPage:     'home', // home | videos | brands | brief | directions | editor | export
  brandSlug:     '',     // the brand every Brand Studio page works on
  brandSheet:    null,   // the brief as typed, so returning to it is not retyping
  brandState:    null,
}

// Sessions saved before Phase 13 carry a wizard step rather than a page.
const PAGE_FOR_STEP = { 1: 'brief', 2: 'editor', 3: 'export' }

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
    if (saved.lane === 'brand') {
      const page = saved.brandPage || PAGE_FOR_STEP[saved.brandStep] || 'home'
      return { ...INITIAL, ...saved, brandPage: page }
    }
    if (!saved.jobId || saved.step <= 1) return INITIAL
    return { ...INITIAL, ...saved }
  } catch {
    return INITIAL
  }
}

export default function App() {
  const [s, setS] = useState(loadSaved)
  const [theme, setTheme] = useState(() => localStorage.getItem('fuse_theme') || 'dark')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('fuse_theme', theme) } catch { /* ignore */ }
  }, [theme])

  // Persist after every change so a refresh (or coming back later) resumes the job.
  // `quick` stays out — reloading mid-run must not silently restart the pipeline.
  useEffect(() => {
    try {
      if (s.jobId || s.brandState || s.lane === 'brand')
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...s, quick: null }))
    } catch { /* storage full/blocked — resume is best-effort */ }
  }, [s])

  const upd = (patch) => setS(prev => {
    const next = { ...prev, ...patch }
    next.maxStep = Math.max(prev.maxStep, next.step)
    return next
  })

  // Start Over clears the lane you are in and leaves you in it. Dropping the user
  // back into Studio because they finished a brand job would be the app deciding
  // which pipeline they meant.
  const reset = () => {
    try { sessionStorage.removeItem(STORAGE_KEY) } catch { /* ignore */ }
    setS(prev => ({ ...INITIAL, lane: prev.lane }))
  }

  // Navigate back to any previously reached step (looking around changes nothing;
  // only regenerating an artifact invalidates downstream state)
  const goTo = (step) => {
    if (step <= s.maxStep && step !== s.step) setS(prev => ({ ...prev, step }))
  }

  const isBrand = s.lane === 'brand'
  // Bumped whenever a kit is created or changed, so the sidebar's brand list
  // and counts refetch. Not persisted: it only orders refreshes in this tab.
  const [kitsVersion, setKitsVersion] = useState(0)
  const setBrandPage = (brandPage) => setS(prev => ({ ...prev, brandPage }))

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

  return (
    <div className="shell">
      {/* ── Sidebar ── */}
      <aside className="sidebar">
        <div>
          <div className="logo">
            <Icon name="zap" size={18} strokeWidth={2.2} />
            Fuse
          </div>
          <div className="logo-sub">AI Video Pipeline</div>
        </div>

        {!s.quick && (
          <div className="lane-switch">
            {[['studio', 'Studio', 'zap'], ['brand', 'Brand', 'tag']].map(([id, label, icon]) => (
              <button
                key={id}
                className={`lane-tab ${s.lane === id ? 'active' : ''}`}
                onClick={() => setS(prev => ({ ...prev, lane: id }))}
              >
                <Icon name={icon} size={13} /> {label}
              </button>
            ))}
          </div>
        )}

        {isBrand ? (
          <BrandNav
            page={s.brandPage} setPage={setBrandPage}
            brand={s.brandSlug} setBrand={(brandSlug) => setS(prev => ({ ...prev, brandSlug }))}
            state={s.brandState} kitsVersion={kitsVersion}
            onCloseVideo={() => setS(prev => ({ ...prev, brandState: null, brandPage: 'home' }))}
          />
        ) : (
        <nav className="side-steps">
          {STEPS.map(step => {
            const at = s.step
            const isDone   = at > step.id
            const isActive = at === step.id
            // Studio's steps stay gated by `maxStep` because its artifacts are
            // produced in sequence.
            const clickable = !s.quick && !isActive && step.id <= s.maxStep
            return (
              <button
                key={step.id}
                className={`side-step ${isDone ? 'done' : ''} ${isActive ? 'active' : ''} ${clickable ? 'clickable' : ''}`}
                onClick={() => clickable && goTo(step.id)}
                title={clickable ? `Go to ${step.label}` : undefined}
              >
                <span className="side-step-num">
                  {isDone ? <Icon name="check" size={11} strokeWidth={3} /> : step.id}
                </span>
                <span className="side-label">{step.label}</span>
              </button>
            )
          })}
        </nav>
        )}

        <div className="sidebar-footer">
          {!isBrand && s.step > 1 && !s.quick && (
            <button className="btn btn-ghost btn-sm" onClick={reset} style={{ justifyContent: 'flex-start' }}>
              <Icon name="x" size={13} /> Start Over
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
        <div className={`content ${isBrand ? 'content-wide content-studio' : ''}`}>
        {isBrand ? (
          <BrandLane
            page={s.brandPage} setPage={setBrandPage}
            brand={s.brandSlug} setBrand={(brandSlug) => setS(prev => ({ ...prev, brandSlug }))}
            onKitsChanged={() => setKitsVersion(v => v + 1)}
            sheet={s.brandSheet}
            setSheet={(brandSheet) => setS(prev => ({ ...prev, brandSheet }))}
            state={s.brandState}
            setState={(brandState) => setS(prev => ({ ...prev, brandState }))}
          />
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
          <CaptionPicker
            captionStyle={s.captionStyle}
            setCaptionStyle={onCaptionStyle}
            captionOpts={s.captionOpts}
            setCaptionOpts={onCaptionOpts}
            onContinue={onCaptionContinue}
          />
        )}

        {s.step === 6 && (
          <RenderProgress
            jobId={s.jobId}
            captionStyle={s.captionStyle}
            captionOpts={s.captionOpts}
            duration={s.audioDuration}
            initialResult={s.final}
            onRendered={(data) => upd({ final: data })}
            onReset={reset}
          />
        )}
        </>
        )}
        </div>
      </main>
    </div>
  )
}
