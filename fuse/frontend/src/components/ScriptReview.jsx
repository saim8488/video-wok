import { useState } from 'react'
import { generateScript, validateScript } from '../lib/api'
import Icon from './Icon'
import { useAutoGrow } from './ui'

// F5-TTS at speed 0.85 speaks ~120 words/min → ~2 words/sec (Orpheus runs a bit faster)
const WORDS_PER_SECOND = 2.0

export default function ScriptReview({ jobId, topic, length, tone, script, wordCount, targetMin, targetMax, videoPrompt, onAccept, onRegenerate }) {
  const [loading,    setLoading]    = useState(false)
  const [accepting,  setAccepting]  = useState(false)
  const [error,      setError]      = useState(null)
  const [current,    setCurrent]    = useState(script)
  const [cleanNote,  setCleanNote]  = useState(null)   // shown when validation altered the text
  const editor = useAutoGrow()

  const displayWords = current.trim() ? current.trim().split(/\s+/).length : 0
  const edited  = current !== script
  // Targets are calibrated in SPOKEN words (digits expand: "$5,000" = 3+ words).
  // The backend count is authoritative until the user edits; then the live
  // display count is a close-enough approximation, re-checked on accept.
  const words   = edited ? displayWords : (wordCount || displayWords)
  const estSecs = Math.round(words / WORDS_PER_SECOND)

  // Badge color: green inside the target window, amber within ±10%, muted-red beyond
  let countBadge = 'badge-purple'
  if (targetMin && targetMax) {
    if (words >= targetMin && words <= targetMax)                        countBadge = 'badge-green'
    else if (words >= targetMin * 0.9 && words <= targetMax * 1.1)       countBadge = 'badge-amber'
    else                                                                 countBadge = 'badge-muted'
  }

  const handleRegenerate = async () => {
    setLoading(true)
    setError(null)
    setCleanNote(null)
    try {
      const data = await generateScript(topic, length, tone, jobId)
      setCurrent(data.script)
      onRegenerate(data)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleAccept = async () => {
    setAccepting(true)
    setError(null)
    setCleanNote(null)
    try {
      if (edited) {
        // Edited text goes through the same TTS-safety cleaning as generated scripts
        const data = await validateScript(current, length)
        if (data.changed) {
          // Show the cleaned version and let the user confirm it before continuing
          setCurrent(data.script)
          setCleanNote('Your edits included things the voice engine can\'t speak (stage directions, brackets, markdown…). We cleaned them up — review the result and continue. Remember to write numbers as words.')
          return
        }
        onAccept(data.script, videoPrompt)
      } else {
        onAccept(current, videoPrompt)
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setAccepting(false)
    }
  }

  return (
    <div className="card fade-up">
      <div className="row-between" style={{ marginBottom: '6px' }}>
        <div className="card-title" style={{ marginBottom: 0 }}>Review your script</div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
          <span className={`badge ${countBadge}`}>
            {words} words{targetMin ? ` · target ${targetMin}–${targetMax}` : ''}
          </span>
          <span className="badge badge-muted">~{estSecs}s spoken</span>
        </div>
      </div>
      <div className="card-subtitle">
        Read it aloud — does it feel punchy? Edit freely, regenerate, or accept to continue.
      </div>

      {error && (
        <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>
      )}

      {cleanNote && (
        <div className="warn-banner">
          <Icon name="info" size={15} /> {cleanNote}
        </div>
      )}

      {loading ? (
        <div className="loading-state">
          <div className="spinner-lg" />
          <span>Rewriting script…</span>
        </div>
      ) : (
        <textarea
          id="script-editor"
          ref={editor}
          className="prompt-box auto-grow"
          style={{ minHeight: '200px', lineHeight: 1.8, fontSize: '0.95rem' }}
          value={current}
          onChange={e => { setCurrent(e.target.value); setCleanNote(null) }}
          spellCheck={false}
        />
      )}

      {!loading && (
        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '8px', display: 'flex', justifyContent: 'space-between', gap: '12px' }}>
          <span style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
            <Icon name="info" size={13} style={{ flexShrink: 0 }} />
            Numbers can be digits — captions will show "35" while the voice says "thirty-five".
          </span>
          {edited && <span style={{ whiteSpace: 'nowrap' }}>Edited — regenerating discards changes</span>}
        </div>
      )}

      <div className="divider" />

      <div style={{ display: 'flex', gap: '12px', justifyContent: 'flex-end' }}>
        {topic && (
          <button
            id="regenerate-script-btn"
            className="btn btn-outline"
            onClick={handleRegenerate}
            disabled={loading || accepting}
          >
            <Icon name="refresh" size={14} /> Regenerate
          </button>
        )}
        <button
          id="accept-script-btn"
          className="btn btn-primary"
          onClick={handleAccept}
          disabled={loading || accepting || !current.trim()}
        >
          {accepting ? 'Checking…' : <>Use This Script <Icon name="chevronR" size={14} /></>}
        </button>
      </div>
    </div>
  )
}
