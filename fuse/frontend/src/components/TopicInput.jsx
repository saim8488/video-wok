import { useState } from 'react'
import { generateScript, submitCustomScript } from '../lib/api'
import Icon from './Icon'
import { useAutoGrow } from './ui'

// Must stay in sync with groq_service.TONES. `explainer` is not just another
// narrator voice: it writes a self-contained maths/CS explanation (no
// cliffhangers, no teasing a longer video) and it preselects the Manim animated
// background, because that script style exists to be animated.
const TONES = [
  { id: 'documentary', label: 'Calm Documentary' },
  { id: 'explainer',   label: 'Maths / CS Explainer (animated)' },
  { id: 'intrigue',    label: 'Dark Intrigue' },
  { id: 'hype',        label: 'High Energy' },
]

const EXAMPLES = [
  'How AI actually makes decisions',
  'Why humans only use 10% of their brain is a lie',
  'The universe is 13.8 billion years old',
  'Black holes are not what you think',
  'The internet runs on cables under the ocean',
]

export default function TopicInput({ onComplete, onQuick }) {
  const [inputMode, setInputMode] = useState('topic')   // 'topic' | 'own'
  const [topic,   setTopic]   = useState('')
  const [ownScript, setOwnScript] = useState('')
  const [length,  setLength]  = useState('60 seconds')
  const [tone,    setTone]    = useState('documentary')
  const [loading, setLoading] = useState(false)
  const [error,   setError]   = useState(null)
  const ownScriptBox = useAutoGrow()

  const handleGenerate = async () => {
    setLoading(true)
    setError(null)
    try {
      if (inputMode === 'own') {
        if (!ownScript.trim()) return
        const data = await submitCustomScript(ownScript.trim(), length)
        // topic left empty marks the script as user-written (hides Regenerate)
        onComplete({ ...data, topic: '', length, tone })
      } else {
        if (!topic.trim()) return
        const data = await generateScript(topic.trim(), length, tone)
        onComplete({ ...data, topic: topic.trim(), length, tone })
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleKey = (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) handleGenerate()
  }

  const canSubmit = inputMode === 'own' ? ownScript.trim() : topic.trim()

  return (
    <div className="card fade-up">
      <div className="card-title">What's your video about?</div>
      <div className="card-subtitle">
        Be vague or specific — our AI will craft a compelling script either way. Or bring your own.
      </div>

      {error && (
        <div className="error-banner">
          <Icon name="alert" size={15} /> {error}
        </div>
      )}

      <div className="tabs">
        <button
          id="mode-topic"
          className={`tab ${inputMode === 'topic' ? 'active' : ''}`}
          onClick={() => setInputMode('topic')}
        >
          <Icon name="sparkles" size={14} /> Generate from a topic
        </button>
        <button
          id="mode-own"
          className={`tab ${inputMode === 'own' ? 'active' : ''}`}
          onClick={() => setInputMode('own')}
        >
          <Icon name="pencil" size={14} /> I'll write it myself
        </button>
      </div>

      {inputMode === 'topic' ? (
        <textarea
          id="topic-input"
          className="textarea"
          placeholder="e.g. Most people have no idea how AI actually makes decisions — and that's dangerous"
          value={topic}
          onChange={e => setTopic(e.target.value)}
          onKeyDown={handleKey}
          rows={4}
          disabled={loading}
        />
      ) : (
        <>
          <textarea
            id="own-script-input"
            ref={ownScriptBox}
            className="textarea auto-grow"
            placeholder="Paste or write your narration script here — exactly the words the voice should speak."
            value={ownScript}
            onChange={e => setOwnScript(e.target.value)}
            onKeyDown={handleKey}
            rows={7}
            disabled={loading}
          />
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '6px', display: 'flex', gap: '6px', alignItems: 'flex-start' }}>
            <Icon name="info" size={13} style={{ marginTop: 2, flexShrink: 0 }} />
            We'll clean it for the voice engine (stage directions, markdown) and check the length against your target. Numbers can stay as digits.
          </div>
        </>
      )}

      <div style={{ marginTop: '16px', display: 'flex', alignItems: 'center', gap: '12px' }}>
        <label style={{ fontSize: '0.85rem', color: 'var(--text-sub)' }}>Target Video Length:</label>
        <select 
          className="input" 
          style={{ width: 'auto', padding: '8px 12px' }}
          value={length}
          onChange={e => setLength(e.target.value)}
          disabled={loading}
        >
          <option value="15 seconds">15 Seconds (Quick hit)</option>
          <option value="30 seconds">30 Seconds</option>
          <option value="60 seconds">60 Seconds (Full minute)</option>
          <option value="90 seconds">90 Seconds</option>
        </select>
      </div>

      {inputMode === 'topic' && (
        <div style={{ marginTop: '12px', display: 'flex', alignItems: 'center', gap: '12px' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--text-sub)' }}>Tone:</label>
          <select
            id="tone-select"
            className="input"
            style={{ width: 'auto', padding: '8px 12px' }}
            value={tone}
            onChange={e => setTone(e.target.value)}
            disabled={loading}
          >
            {TONES.map(t => (
              <option key={t.id} value={t.id}>{t.label}</option>
            ))}
          </select>
        </div>
      )}

      {inputMode === 'topic' && (
        <div className="chips-row" style={{ marginTop: '16px' }}>
          {EXAMPLES.map(ex => (
            <button
              key={ex}
              className="chip"
              onClick={() => setTopic(ex)}
              disabled={loading}
            >
              {ex}
            </button>
          ))}
        </div>
      )}

      <div style={{ marginTop: '24px' }}>
        <button
          id="generate-script-btn"
          className="btn btn-primary btn-lg btn-full pulse-glow"
          onClick={handleGenerate}
          disabled={loading || !canSubmit}
        >
          {loading ? (
            <><div className="spinner" /> {inputMode === 'own' ? 'Checking your script…' : 'Generating script…'}</>
          ) : (
            <><Icon name="sparkles" size={15} /> {inputMode === 'own' ? 'Use My Script' : 'Generate Script'}</>
          )}
        </button>
        {inputMode === 'topic' && (
          <button
            id="quick-generate-btn"
            className="btn btn-outline btn-lg btn-full"
            style={{ marginTop: '10px' }}
            onClick={() => onQuick?.({ topic: topic.trim(), length, tone })}
            disabled={loading || !topic.trim()}
          >
            <Icon name="zap" size={15} /> Quick Generate — whole video, zero decisions
          </button>
        )}
        <p style={{ textAlign: 'center', fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '10px' }}>
          Ctrl+Enter to generate
        </p>
      </div>
    </div>
  )
}
