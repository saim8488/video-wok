import { useState, useEffect, useRef } from 'react'
import {
  generateScript, getVoices, generateAudio, runAlignment,
  getCategories, usePresetVideo, renderFinal,
} from '../lib/api'
import ProgressBar from './ProgressBar'
import Icon from './Icon'

const STAGES = [
  { id: 'script', label: 'Writing the script' },
  { id: 'audio',  label: 'Generating the voice' },
  { id: 'align',  label: 'Syncing captions' },
  { id: 'video',  label: 'Picking a background' },
  { id: 'render', label: 'Rendering the final video' },
]

// Rough per-stage estimates (seconds) for the progress bars; real backend
// percent takes over whenever it's available
const ESTIMATES = { script: 8, audio: 12, align: 15, video: 18, render: 45 }

/**
 * One-shot mode: chains the whole pipeline with defaults, reporting progress
 * per stage. On success calls onDone with the full accumulated state; on
 * cancel/error calls onExit with whatever completed so Studio picks up there.
 */
export default function QuickGenerate({ topic, length, tone, onDone, onExit }) {
  const [stageIdx, setStageIdx] = useState(0)
  const [jobId, setJobId] = useState(null)
  const [error, setError] = useState(null)
  const cancelled = useRef(false)
  const acc = useRef({})   // accumulates job state across stages
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return   // survive React 18 StrictMode double-mount
    started.current = true
    run()
  }, [])

  const bail = () => {
    onExit(acc.current, error)
  }

  async function run() {
    const a = acc.current
    try {
      // 1. Script
      const s = await generateScript(topic, length, tone)
      a.jobId = s.job_id
      a.script = s.script
      a.videoPrompt = s.video_prompt
      a.wordCount = s.word_count
      a.targetMin = s.target_min
      a.targetMax = s.target_max
      setJobId(s.job_id)
      if (cancelled.current) return bail()
      setStageIdx(1)

      // 2. Voice: prefer an Orpheus preset (instant + natural); else first clone
      const { voices } = await getVoices()
      if (!voices?.length) throw new Error('No voices available — add a reference wav or a Groq key.')
      const voice = voices.find(v => v.engine === 'orpheus') || voices[0]
      a.voiceId = voice.id
      const audio = await generateAudio(s.job_id, s.script, voice.id)
      a.audioUrl = `${audio.audio_url}?t=${Date.now()}`
      a.audioDuration = audio.duration_seconds
      if (cancelled.current) return bail()
      setStageIdx(2)

      // 3. Alignment
      await runAlignment(s.job_id, s.script)
      if (cancelled.current) return bail()
      setStageIdx(3)

      // 4. Background: random available category, surprise-me stitch
      const { categories } = await getCategories()
      const avail = (categories || []).filter(c => c.available)
      if (!avail.length) throw new Error('No background clips found — add some to backend/assets/presets/.')
      const cat = avail[Math.floor(Math.random() * avail.length)]
      const bg = await usePresetVideo(s.job_id, cat.id, audio.duration_seconds)
      a.backgroundUrl = bg.background_url
      if (cancelled.current) return bail()
      setStageIdx(4)

      // 5. Render with default captions
      const result = await renderFinal(s.job_id, 'hormozi', audio.duration_seconds)
      a.final = { ...result, final_url: `${result.final_url}?t=${Date.now()}` }
      onDone(a)
    } catch (e) {
      setError(e.message)
    }
  }

  if (error) {
    return (
      <div className="card fade-up">
        <div className="card-title">Quick Generate hit a snag</div>
        <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>
        <button className="btn btn-primary btn-full" onClick={bail}>
          Continue in Studio <Icon name="chevronR" size={14} />
        </button>
      </div>
    )
  }

  return (
    <div className="card fade-up">
      <div className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <Icon name="zap" size={17} style={{ color: 'var(--purple)' }} /> Quick Generate
      </div>
      <div className="card-subtitle">
        Making the whole video with smart defaults — sit back. You can fine-tune everything in Studio afterwards.
      </div>

      <div className="col" style={{ gap: '14px', marginBottom: '20px' }}>
        {STAGES.map((st, i) => (
          <div key={st.id} style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <div style={{
              width: 26, height: 26, borderRadius: '50%', flexShrink: 0,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: '0.75rem', fontWeight: 700,
              background: i <= stageIdx ? 'var(--purple)' : 'var(--bg2)',
              color: i <= stageIdx ? 'var(--accent-contrast)' : 'var(--text-muted)',
              border: i > stageIdx ? '1px solid var(--border)' : 'none',
            }}>
              {i < stageIdx ? <Icon name="check" size={12} strokeWidth={3} /> : i + 1}
            </div>
            <div style={{ flex: 1 }}>
              <div style={{
                fontSize: '0.85rem', fontWeight: i === stageIdx ? 600 : 400,
                color: i <= stageIdx ? 'var(--text)' : 'var(--text-muted)',
              }}>
                {st.label}
              </div>
              {i === stageIdx && (
                <div style={{ marginTop: '6px' }}>
                  <ProgressBar jobId={jobId} estimate={ESTIMATES[st.id]} label="" />
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      <button
        className="btn btn-outline btn-full"
        onClick={() => { cancelled.current = true }}
      >
        <Icon name="square" size={13} /> Stop after this step — take me to Studio
      </button>
    </div>
  )
}
