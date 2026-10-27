import { useState, useEffect, useRef } from 'react'
import {
  getVoices, generateAudio, runAlignment,
  uploadVoice, saveVoiceTranscript, deleteVoice, uploadNarration,
} from '../lib/api'
import ProgressBar from './ProgressBar'
import Icon from './Icon'
import { DropZone } from './ui'

export default function VoiceSelector({ jobId, script, initialVoiceId, initialAudioUrl, initialDuration, onComplete }) {
  const [tab, setTab] = useState('voices')   // 'voices' | 'clone' | 'narration'
  const [voices, setVoices] = useState([])
  const [selectedVoice, setSelectedVoice] = useState(null)
  const [audioUrl, setAudioUrl] = useState(initialAudioUrl || null)
  const [duration, setDuration] = useState(initialDuration || null)
  const [audioSource, setAudioSource] = useState('tts')   // 'tts' | 'uploaded'
  const [loadingVoices, setLoadingVoices] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [aligning, setAligning] = useState(false)
  const [alignWarning, setAlignWarning] = useState(null)
  const [error, setError] = useState(null)

  // Clone-my-voice state
  const [cloneName, setCloneName] = useState('')
  const [cloneFile, setCloneFile] = useState(null)
  const [cloneConsent, setCloneConsent] = useState(false)
  const [cloneBusy, setCloneBusy] = useState(false)
  const [cloneResult, setCloneResult] = useState(null)   // { voice_id, duration, warnings, transcript }
  const [transcript, setTranscript] = useState('')

  // Upload-narration state
  const [narrationFile, setNarrationFile] = useState(null)
  const [narrationBusy, setNarrationBusy] = useState(false)

  // Custom audio player state to bypass IDM
  const [playingId, setPlayingId] = useState(null)
  const audioRef = useRef(new Audio())

  const loadVoices = (selectId = null) =>
    getVoices()
      .then(d => {
        const list = d.voices || []
        setVoices(list)
        const wanted = selectId || initialVoiceId
        if (wanted) {
          const found = list.find(v => v.id === wanted)
          if (found) setSelectedVoice(found)
        }
        return list
      })
      .catch(e => setError(e.message))

  useEffect(() => {
    loadVoices().finally(() => setLoadingVoices(false))
  }, [])

  // Handle play/pause via Blob to bypass IDM
  const togglePlay = async (e, v) => {
    e.stopPropagation()
    if (playingId === v.id) {
      audioRef.current.pause()
      setPlayingId(null)
      return
    }
    try {
      audioRef.current.pause()
      setPlayingId(v.id)
      const res = await fetch(v.url)
      const blob = await res.blob()
      audioRef.current.src = URL.createObjectURL(blob)
      audioRef.current.play()
      audioRef.current.onended = () => setPlayingId(null)
    } catch (err) {
      console.error('Failed to play audio:', err)
      setPlayingId(null)
    }
  }

  const runAlign = async () => {
    setAligning(true)
    setAlignWarning(null)
    try {
      const res = await runAlignment(jobId, script)
      if (res.low_confidence) {
        setAlignWarning(
          `Only ${Math.round((res.matched_ratio || 0) * 100)}% of the words aligned cleanly — the audio may not match the script. Captions could drift; consider re-checking the script or audio.`
        )
      }
    } finally {
      setAligning(false)
    }
  }

  const handleGenerate = async () => {
    if (!selectedVoice) return
    setError(null)
    setGenerating(true)
    setAudioUrl(null)
    try {
      // Cache-buster: the URL is the same file every regeneration
      const audioData = await generateAudio(jobId, script, selectedVoice.id)
      setAudioUrl(`${audioData.audio_url}?t=${Date.now()}`)
      setDuration(audioData.duration_seconds)
      setAudioSource('tts')
      setGenerating(false)
      await runAlign()
    } catch (e) {
      setError(e.message)
    } finally {
      setGenerating(false)
      setAligning(false)
    }
  }

  const handleDeleteVoice = async (e, v) => {
    e.stopPropagation()
    if (!window.confirm(`Delete the voice "${v.name}"? The reference file is removed permanently.`)) return
    try {
      await deleteVoice(v.id)
      if (selectedVoice?.id === v.id) setSelectedVoice(null)
      loadVoices()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleUploadVoice = async () => {
    if (!cloneFile || !cloneName.trim() || !cloneConsent) return
    setError(null)
    setCloneBusy(true)
    try {
      const res = await uploadVoice(cloneFile, cloneName.trim(), cloneConsent)
      setCloneResult(res)
      setTranscript(res.transcript)
    } catch (e) {
      setError(e.message)
    } finally {
      setCloneBusy(false)
    }
  }

  const handleUseClonedVoice = async () => {
    if (!cloneResult) return
    setError(null)
    try {
      await saveVoiceTranscript(cloneResult.voice_id, transcript)
      await loadVoices(cloneResult.voice_id)
      setCloneResult(null)
      setCloneFile(null)
      setCloneName('')
      setCloneConsent(false)
      setTab('voices')
    } catch (e) {
      setError(e.message)
    }
  }

  // Dropping the file IS the go-ahead: upload and align right away
  const handleUploadNarration = async (file = narrationFile) => {
    if (!file) return
    setNarrationFile(file)
    setError(null)
    setNarrationBusy(true)
    setAudioUrl(null)
    try {
      const res = await uploadNarration(file, jobId)
      setAudioUrl(`${res.audio_url}?t=${Date.now()}`)
      setDuration(res.duration_seconds)
      setAudioSource('uploaded')
      setNarrationBusy(false)
      await runAlign()
      setTab('voices')
    } catch (e) {
      setError(e.message)
    } finally {
      setNarrationBusy(false)
      setAligning(false)
    }
  }

  const handleContinue = () => {
    onComplete({
      voiceId: audioSource === 'uploaded' ? 'uploaded' : (selectedVoice?.id || initialVoiceId),
      audioUrl,
      duration,
    })
  }

  const isOrpheus = selectedVoice?.engine === 'orpheus'
  const engineName = isOrpheus ? 'Orpheus' : 'F5-TTS'
  const words = script.trim() ? script.trim().split(/\s+/).length : 60
  const genEstimate   = isOrpheus ? 5 + words * 0.08 : 15 + words * 0.7
  const alignEstimate = 15

  return (
    <div className="card fade-up">
      <div className="step-eyebrow">Step 3 · Voice</div>
      <div className="card-title">Choose a voice</div>
      <div className="card-subtitle">
        Play a sample of each voice before choosing. Clone your own from a short clip, or upload finished narration and skip our TTS entirely.
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>}

      {/* Tabs */}
      <div className="tabs">
        <button id="tab-voices" className={`tab ${tab === 'voices' ? 'active' : ''}`} onClick={() => setTab('voices')}>
          <Icon name="mic" size={14} /> Voices
        </button>
        <button id="tab-clone" className={`tab ${tab === 'clone' ? 'active' : ''}`} onClick={() => setTab('clone')}>
          <Icon name="upload" size={14} /> Clone My Voice
        </button>
        <button id="tab-narration" className={`tab ${tab === 'narration' ? 'active' : ''}`} onClick={() => setTab('narration')}>
          <Icon name="headphones" size={14} /> Upload Narration
        </button>
      </div>

      {/* ── VOICES TAB ── */}
      {tab === 'voices' && (
        <>
          {loadingVoices ? (
            <div className="loading-state">
              <div className="spinner-lg" />
              <span>Loading voices…</span>
            </div>
          ) : voices.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', padding: '24px 0', textAlign: 'center', fontSize: '0.9rem' }}>
              No voice files found in <code style={{ color: 'var(--purple)' }}>backend/assets/voices/</code>
              <br />Add <code>.wav</code> files, or use the "Clone My Voice" tab.
            </div>
          ) : (
            <div className="grid-2" style={{ marginBottom: '24px' }}>
              {voices.map(v => (
                <div
                  key={v.id}
                  id={`voice-${v.id}`}
                  className={`selectable-card ${selectedVoice?.id === v.id ? 'selected' : ''}`}
                  onClick={() => { setSelectedVoice(v); setAudioUrl(null); setAlignWarning(null) }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                    <div style={{
                      width: 38, height: 38, borderRadius: '50%',
                      background: 'var(--purple-dim)', color: 'var(--purple)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      flexShrink: 0,
                    }}><Icon name={v.engine === 'orpheus' ? 'globe' : 'mic'} size={16} /></div>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>
                        {v.name}
                        <span
                          className={`badge ${v.engine === 'orpheus' ? 'badge-green' : 'badge-purple'}`}
                          style={{ marginLeft: '8px', fontSize: '0.62rem', verticalAlign: 'middle' }}
                        >
                          {v.engine === 'orpheus' ? 'API' : 'CLONE'}
                        </span>
                      </div>
                      <div style={{ color: 'var(--text-muted)', fontSize: '0.75rem' }}>{v.filename}</div>
                      {v.url && (
                        <div style={{ marginTop: '8px' }}>
                          <button
                            className="btn btn-sm btn-outline"
                            onClick={(e) => togglePlay(e, v)}
                            style={{ padding: '4px 12px', fontSize: '0.75rem' }}
                          >
                            <Icon name={playingId === v.id ? 'pause' : 'play'} size={11} />
                            {playingId === v.id ? 'Pause' : 'Play Sample'}
                          </button>
                        </div>
                      )}
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', alignSelf: 'flex-start', alignItems: 'flex-end' }}>
                      {selectedVoice?.id === v.id && <div className="check-icon"><Icon name="check" size={10} strokeWidth={3} /></div>}
                      {v.engine === 'f5' && (
                        <button
                          className="btn btn-ghost btn-sm"
                          title="Delete this voice"
                          onClick={(e) => handleDeleteVoice(e, v)}
                          style={{ padding: '2px 6px', color: 'var(--text-muted)' }}
                        >
                          <Icon name="x" size={12} />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Generate button / progress */}
          {selectedVoice && !audioUrl && (
            generating ? (
              <ProgressBar jobId={jobId} estimate={genEstimate} label={`${engineName} is generating your narration…`} />
            ) : (
              <button
                id="generate-audio-btn"
                className="btn btn-primary btn-full btn-lg"
                onClick={handleGenerate}
                disabled={aligning}
              >
                <Icon name="mic" size={15} /> Generate Audio
              </button>
            )
          )}
        </>
      )}

      {/* ── CLONE TAB ── */}
      {tab === 'clone' && (
        <div className="col">
          {!cloneResult ? (
            <>
              <div className="info-panel">
                A good reference clip:
                <br />• 8–15 seconds of a single speaker, ending on a complete sentence
                <br />• Conversational and energetic — the clone inherits the delivery
                <br />• No music, echo, or background noise
              </div>

              <input
                id="clone-name"
                className="input"
                placeholder="Voice name (e.g. My Narrator)"
                value={cloneName}
                onChange={e => setCloneName(e.target.value)}
                disabled={cloneBusy}
              />

              <DropZone
                id="clone-file"
                compact
                icon="mic"
                accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac"
                onFiles={([f]) => setCloneFile(f)}
                disabled={cloneBusy}
                title={cloneFile ? cloneFile.name : 'Drop a voice recording here'}
                hint={cloneFile ? 'Click or drop to choose a different file' : 'or click to browse · WAV, MP3, M4A · 8–15 seconds is ideal'}
              />

              <label style={{ display: 'flex', gap: '10px', alignItems: 'flex-start', fontSize: '0.78rem', color: 'var(--text-sub)', cursor: 'pointer' }}>
                <input
                  id="clone-consent"
                  type="checkbox"
                  checked={cloneConsent}
                  onChange={e => setCloneConsent(e.target.checked)}
                  disabled={cloneBusy}
                  style={{ marginTop: '2px' }}
                />
                <span>This is my own voice, or I have the speaker's permission to clone it. Cloning someone's voice without consent is an impersonation risk.</span>
              </label>

              {cloneBusy ? (
                <ProgressBar estimate={20} label="Checking the clip and transcribing it…" />
              ) : (
                <button
                  id="upload-voice-btn"
                  className="btn btn-primary btn-full"
                  onClick={handleUploadVoice}
                  disabled={!cloneFile || !cloneName.trim() || !cloneConsent}
                >
                  <Icon name="upload" size={15} /> Upload & Check
                </button>
              )}
            </>
          ) : (
            <div className="col fade-up">
              <div style={{ fontSize: '0.85rem', color: 'var(--text-sub)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Icon name="check" size={14} style={{ color: 'var(--green)' }} />
                Saved as <strong style={{ color: 'var(--text)' }}>{cloneResult.name}</strong> · {cloneResult.duration}s
              </div>

              {cloneResult.warnings?.map((w, i) => (
                <div key={i} className="warn-banner">
                  <Icon name="alert" size={15} /> {w}
                </div>
              ))}

              <div>
                <label style={{ fontSize: '0.8rem', color: 'var(--text-sub)', fontWeight: 500, display: 'block', marginBottom: '6px' }}>
                  Transcript — correct any mistakes, it directly improves clone quality
                </label>
                <textarea
                  id="clone-transcript"
                  className="prompt-box"
                  value={transcript}
                  onChange={e => setTranscript(e.target.value)}
                  rows={3}
                />
              </div>

              <button
                id="use-cloned-voice-btn"
                className="btn btn-primary btn-full"
                onClick={handleUseClonedVoice}
                disabled={!transcript.trim()}
              >
                <Icon name="check" size={15} /> Save Transcript & Use This Voice
              </button>
            </div>
          )}
        </div>
      )}

      {/* ── NARRATION TAB ── */}
      {tab === 'narration' && (
        <div className="col">
          <div className="info-panel">
            Already generated this script's narration elsewhere (ElevenLabs, a recording, any TTS)?
            Upload it and we'll skip our voice engine. The audio must speak <em>this script</em> —
            captions are aligned word-by-word against it, and we'll warn you if they don't match.
          </div>

          {narrationBusy || aligning ? (
            <ProgressBar jobId={jobId} estimate={narrationBusy ? 8 : alignEstimate}
              label={narrationBusy ? `Converting ${narrationFile?.name || 'your audio'}…` : 'Aligning words to your audio…'} />
          ) : (
            <DropZone
              id="narration-file"
              icon="headphones"
              accept="audio/*,video/*,.wav,.mp3,.m4a,.ogg,.flac"
              onFiles={([f]) => handleUploadNarration(f)}
              title="Drop your narration here"
              hint="or click to browse · WAV, MP3, M4A — it uploads and aligns straight away"
            />
          )}
        </div>
      )}

      {alignWarning && (
        <div className="warn-banner" style={{ marginTop: '12px' }}>
          <Icon name="alert" size={15} /> {alignWarning}
        </div>
      )}

      {/* Audio preview + continue (shown for TTS and uploaded narration alike) */}
      {audioUrl && !generating && tab === 'voices' && (
        <div className="col fade-up" style={{ marginTop: '4px' }}>
          <div style={{ background: 'var(--bg2)', borderRadius: 'var(--radius)', padding: '16px' }}>
            <div className="row-between" style={{ marginBottom: '8px' }}>
              <span style={{ fontSize: '0.85rem', color: 'var(--text-sub)', fontWeight: 500 }}>
                Audio preview {audioSource === 'uploaded' && <span className="badge badge-purple" style={{ marginLeft: 6, fontSize: '0.62rem' }}>UPLOADED</span>}
              </span>
              <span className={`badge ${aligning ? 'badge-amber' : 'badge-green'}`}>
                {aligning ? 'Aligning…' : <><Icon name="check" size={10} strokeWidth={3} /> Aligned</>}
              </span>
            </div>
            <audio controls src={audioUrl} />
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '8px' }}>
              Duration: {duration?.toFixed(1)}s
            </div>
            {aligning && (
              <div style={{ marginTop: '10px' }}>
                <ProgressBar jobId={jobId} estimate={alignEstimate} label="WhisperX is aligning words to the audio…" />
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: '10px' }}>
            <a
              id="download-audio-btn"
              href={audioUrl}
              download="video-wok_voiceover.wav"
              className="btn btn-outline"
              style={{ textDecoration: 'none' }}
              title="Download the generated audio"
            >
              <Icon name="download" size={14} /> Download
            </a>
            <button
              className="btn btn-outline"
              onClick={() => { setAudioUrl(null); setDuration(null); setAlignWarning(null) }}
              disabled={aligning}
            >
              <Icon name="refresh" size={14} /> Regenerate Audio
            </button>
            <button
              id="accept-audio-btn"
              className="btn btn-primary"
              style={{ flex: 1 }}
              onClick={handleContinue}
              disabled={aligning}
            >
              {aligning ? 'Aligning…' : <>Looks good <Icon name="chevronR" size={14} /></>}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
