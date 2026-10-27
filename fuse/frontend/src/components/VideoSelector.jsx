import { useState, useEffect } from 'react'
import { getCategories, getClips, usePresetVideo, generateKlingVideo, generateAIImages, generateManimVideo, getManimAvailability } from '../lib/api'
import ProgressBar from './ProgressBar'
import MediaUploader from './MediaUploader'
import Icon from './Icon'

export default function VideoSelector({ jobId, videoPrompt, script, duration, tone, onComplete }) {
  const [mode,       setMode]       = useState('free')   // 'free' | 'media' | 'ai' | 'manim' | 'paid'
  const [manimAvail, setManimAvail] = useState(null)     // null until probed
  const [categories, setCategories] = useState([])
  const [selected,   setSelected]   = useState(null)
  const [browsing,   setBrowsing]   = useState(false)
  const [clips,      setClips]      = useState([])
  const [clipsLoading, setClipsLoading] = useState(false)
  const [selectedClip, setSelectedClip] = useState(null)   // clip object
  const [prompt,     setPrompt]     = useState(videoPrompt)
  const [aiLayout,   setAiLayout]   = useState('images')  // 'images' | 'split'
  const [kenBurns,   setKenBurns]   = useState(true)
  const [splitCat,   setSplitCat]   = useState(null)      // gameplay half of the split
  const [loading,    setLoading]    = useState(false)
  const [fetching,   setFetching]   = useState(true)
  const [error,      setError]      = useState(null)

  useEffect(() => {
    getCategories()
      .then(d => setCategories(d.categories || []))
      .catch(e => setError(e.message))
      .finally(() => setFetching(false))
    // Manim is an optional toolchain, so the tab only appears when it is
    // actually installed — a failure here just means no tab, never an error.
    getManimAvailability().then(avail => {
      setManimAvail(avail)
      // The explainer tone writes a script meant to be animated, so land on
      // that tab rather than making the user re-choose what they already chose
      // at step 1. Still switchable — this is a default, not a lock.
      if (avail?.available && tone === 'explainer') setMode('manim')
    }).catch(() => setManimAvail(null))
  }, [tone])

  const pickCategory = (cat) => {
    setSelected(cat.id)
    setBrowsing(false)
    setClips([])
    setSelectedClip(null)
  }

  const handleBrowse = async () => {
    setBrowsing(true)
    setClipsLoading(true)
    setError(null)
    try {
      const data = await getClips(selected)
      setClips(data.clips || [])
    } catch (e) {
      setError(e.message)
      setBrowsing(false)
    } finally {
      setClipsLoading(false)
    }
  }

  const handleUsePreset = async (clip = null) => {
    if (!selected) return
    setError(null)
    setLoading(true)
    try {
      const data = await usePresetVideo(jobId, selected, duration, clip)
      onComplete({ backgroundUrl: data.background_url, mode: 'free' })
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleGenerateKling = async () => {
    setError(null)
    setLoading(true)
    try {
      const data = await generateKlingVideo(jobId, prompt, duration)
      onComplete({ backgroundUrl: data.background_url, mode: 'paid' })
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleGenerateAI = async () => {
    setError(null)
    setLoading(true)
    try {
      const data = await generateAIImages(jobId, script, duration, {
        layout:   aiLayout,
        kenBurns,
        category: aiLayout === 'split' ? splitCat : null,
      })
      onComplete({ backgroundUrl: data.background_url, mode: 'ai' })
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleGenerateManim = async () => {
    setError(null)
    setLoading(true)
    try {
      const data = await generateManimVideo(jobId, script, duration)
      if (data.warnings?.length) console.warn('Manim background:', data.warnings)
      onComplete({ backgroundUrl: data.background_url, mode: 'manim' })
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  // Stitch time grows with the audio duration; Kling is a slow remote render
  const stitchEstimate = 8 + (duration || 30) * 0.25
  const klingEstimate  = 160
  // Measured on a 3060 Ti: ~25s cold model load, ~6.5s per 768x1344 image,
  // plus the Ken Burns encode which scales with output duration.
  const aiImageCount   = Math.max(1, Math.min(20, Math.round((duration || 30) / 5)))
  const aiEstimate     = 25 + aiImageCount * 6.5 + (duration || 30) * 0.4
  // Manim renders on the CPU at roughly realtime for text scenes and slower for
  // LaTeX ones (each formula is a latex + dvisvgm round trip), plus the conform
  // and concat passes. Measured on this machine, not guessed.
  const manimEstimate  = 20 + (duration || 30) * 1.8

  return (
    <div className="card fade-up">
      <div className="step-eyebrow">Step 4 · Visuals</div>
      <div className="card-title">What plays behind your narration?</div>
      <div className="card-subtitle">
        Pick gameplay from the library, use your own photos and clips, or generate visuals.
        Everything is fitted to your {duration ? `${Math.round(duration)}s ` : ''}narration automatically.
      </div>

      {error && <div className="error-banner"><Icon name="alert" size={15} /> {error}</div>}

      {/* Mode tabs */}
      <div className="tabs">
        <button
          id="tab-free"
          className={`tab ${mode === 'free' ? 'active' : ''}`}
          onClick={() => setMode('free')}
        >
          <Icon name="film" size={14} /> Clip library
        </button>
        <button
          id="tab-media"
          className={`tab ${mode === 'media' ? 'active' : ''}`}
          onClick={() => setMode('media')}
        >
          <Icon name="upload" size={14} /> Your photos &amp; clips
        </button>
        <button
          id="tab-ai"
          className={`tab ${mode === 'ai' ? 'active' : ''}`}
          onClick={() => setMode('ai')}
        >
          <Icon name="image" size={14} /> AI images
        </button>
        {manimAvail?.available && (
          <button
            id="tab-manim"
            className={`tab ${mode === 'manim' ? 'active' : ''}`}
            onClick={() => setMode('manim')}
          >
            <Icon name="zap" size={14} /> Explainer
          </button>
        )}
        <button
          id="tab-paid"
          className={`tab ${mode === 'paid' ? 'active' : ''}`}
          onClick={() => setMode('paid')}
        >
          <Icon name="sparkles" size={14} /> Kling <span className="badge badge-amber" style={{ fontSize: '0.58rem', padding: '1px 5px' }}>paid</span>
        </button>
      </div>

      {/* FREE: category picker */}
      {mode === 'free' && (
        <>
          {fetching ? (
            <div className="loading-state">
              <div className="spinner-lg" />
              <span>Loading categories…</span>
            </div>
          ) : (
            <>
              <div className="grid-3" style={{ marginBottom: '20px' }}>
                {categories.map(cat => (
                  <div
                    key={cat.id}
                    id={`cat-${cat.id}`}
                    className={`selectable-card ${selected === cat.id ? 'selected' : ''}`}
                    onClick={() => cat.available && pickCategory(cat)}
                    style={{ opacity: cat.available ? 1 : 0.4, cursor: cat.available ? 'pointer' : 'not-allowed', padding: '12px' }}
                  >
                    <div style={{
                      borderRadius: '7px', overflow: 'hidden', marginBottom: '10px',
                      aspectRatio: '16/10', background: 'var(--bg2)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      color: 'var(--text-muted)',
                    }}>
                      {cat.thumb_url ? (
                        <img src={cat.thumb_url} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                      ) : (
                        <Icon name="film" size={22} />
                      )}
                    </div>
                    <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{cat.name}</div>
                    <div style={{ color: 'var(--text-muted)', fontSize: '0.72rem', marginTop: '2px' }}>
                      {cat.available ? `${cat.clip_count} clip${cat.clip_count !== 1 ? 's' : ''}` : 'No clips yet'}
                    </div>
                    {selected === cat.id && (
                      <div className="check-icon" style={{ position: 'absolute', top: 10, right: 10 }}><Icon name="check" size={10} strokeWidth={3} /></div>
                    )}
                  </div>
                ))}
              </div>

              {/* Clip browser */}
              {selected && browsing && (
                <div style={{ marginBottom: '20px' }} className="fade-up">
                  {clipsLoading ? (
                    <div className="loading-state">
                      <div className="spinner-lg" />
                      <span>Loading clips… (first time generates thumbnails)</span>
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(110px, 1fr))', gap: '10px' }}>
                      {clips.map(c => (
                        <div
                          key={c.id}
                          id={`clip-${c.id}`}
                          onClick={() => setSelectedClip(selectedClip?.id === c.id ? null : c)}
                          style={{
                            position: 'relative', cursor: 'pointer', borderRadius: '10px', overflow: 'hidden',
                            border: `2px solid ${selectedClip?.id === c.id ? 'var(--purple)' : 'var(--border)'}`,
                            aspectRatio: '9/16', background: '#000',
                          }}
                        >
                          {selectedClip?.id === c.id ? (
                            <video src={c.url} muted loop autoPlay playsInline
                              style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                          ) : c.thumb_url ? (
                            <img src={c.thumb_url} alt={c.name}
                              style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                          ) : (
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--text-muted)' }}><Icon name="film" size={20} /></div>
                          )}
                          <div style={{
                            position: 'absolute', bottom: 0, left: 0, right: 0,
                            background: 'rgba(0,0,0,0.65)', padding: '4px 6px',
                            fontSize: '0.65rem', color: '#fff', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                          }}>
                            {c.name}{c.duration ? ` · ${Math.round(c.duration)}s` : ''}
                          </div>
                          {selectedClip?.id === c.id && (
                            <div className="check-icon" style={{ position: 'absolute', top: 6, right: 6 }}><Icon name="check" size={10} strokeWidth={3} /></div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                  {selectedClip && (
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '8px' }}>
                      "{selectedClip.name}" will be looped/trimmed to your {duration ? `${duration.toFixed(0)}s ` : ''}narration.
                    </div>
                  )}
                </div>
              )}

              {loading ? (
                <ProgressBar jobId={jobId} estimate={stitchEstimate} label="FFmpeg is stitching and scaling your background…" />
              ) : (
                <div style={{ display: 'flex', gap: '10px' }}>
                  {selected && !browsing && (
                    <button
                      id="browse-clips-btn"
                      className="btn btn-outline"
                      onClick={handleBrowse}
                    >
                      <Icon name="image" size={14} /> Browse Clips
                    </button>
                  )}
                  {browsing && selectedClip ? (
                    <button
                      id="use-clip-btn"
                      className="btn btn-primary btn-lg"
                      style={{ flex: 1 }}
                      onClick={() => handleUsePreset(selectedClip.id)}
                    >
                      Use "{selectedClip.name}" <Icon name="chevronR" size={14} />
                    </button>
                  ) : (
                    <button
                      id="use-preset-btn"
                      className="btn btn-primary btn-lg"
                      style={{ flex: 1 }}
                      onClick={() => handleUsePreset(null)}
                      disabled={!selected}
                    >
                      <Icon name="shuffle" size={15} /> Surprise Me
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </>
      )}

      {/* YOUR MEDIA: the user's own photos and clips, in their order */}
      {mode === 'media' && (
        <MediaUploader jobId={jobId} duration={duration} onComplete={onComplete} />
      )}

      {/* AI IMAGES: local SDXL stills, full-frame or split over gameplay */}
      {mode === 'ai' && (
        <div className="col">
          <div style={{ fontSize: '0.8rem', color: 'var(--text-sub)', lineHeight: 1.6 }}>
            Renders <strong>{aiImageCount} still{aiImageCount !== 1 ? 's' : ''}</strong> on your
            own GPU — one per ~5 seconds of narration, prompted from your script's visual beats.
            No API credits.
          </div>

          {/* Layout */}
          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-sub)', fontWeight: 500, display: 'block', marginBottom: '8px' }}>
              Layout
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              {[
                { id: 'images', name: 'Images only',  hint: 'Stills fill the whole frame' },
                { id: 'split',  name: 'Split screen', hint: 'Stills on top, gameplay below' },
              ].map(opt => (
                <div
                  key={opt.id}
                  id={`ai-layout-${opt.id}`}
                  className={`selectable-card ${aiLayout === opt.id ? 'selected' : ''}`}
                  onClick={() => setAiLayout(opt.id)}
                  style={{ padding: '12px', cursor: 'pointer' }}
                >
                  {/* Miniature of the resulting 9:16 frame */}
                  <div style={{
                    width: '34px', aspectRatio: '9/16', margin: '0 auto 8px',
                    borderRadius: '3px', overflow: 'hidden', display: 'flex',
                    flexDirection: 'column', border: '1px solid var(--border)',
                  }}>
                    <div style={{ flex: opt.id === 'split' ? 1 : 2, background: 'var(--text-muted)' }} />
                    {opt.id === 'split' && <div style={{ flex: 1, background: 'var(--bg2)' }} />}
                  </div>
                  <div style={{ fontWeight: 600, fontSize: '0.82rem', textAlign: 'center' }}>{opt.name}</div>
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.7rem', marginTop: '2px', textAlign: 'center' }}>
                    {opt.hint}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Gameplay category for the bottom half */}
          {aiLayout === 'split' && (
            <div className="fade-up">
              <label style={{ fontSize: '0.8rem', color: 'var(--text-sub)', fontWeight: 500, display: 'block', marginBottom: '8px' }}>
                Gameplay for the bottom half
              </label>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(96px, 1fr))', gap: '10px' }}>
                {categories.filter(c => c.available).map(cat => (
                  <div
                    key={cat.id}
                    id={`split-cat-${cat.id}`}
                    className={`selectable-card ${splitCat === cat.id ? 'selected' : ''}`}
                    onClick={() => setSplitCat(cat.id)}
                    style={{ padding: '8px', cursor: 'pointer' }}
                  >
                    <div style={{
                      borderRadius: '5px', overflow: 'hidden', marginBottom: '6px',
                      aspectRatio: '16/10', background: 'var(--bg2)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      color: 'var(--text-muted)',
                    }}>
                      {cat.thumb_url
                        ? <img src={cat.thumb_url} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        : <Icon name="film" size={16} />}
                    </div>
                    <div style={{ fontWeight: 600, fontSize: '0.72rem', textAlign: 'center' }}>{cat.name}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Ken Burns */}
          <label
            htmlFor="ken-burns-toggle"
            style={{ display: 'flex', alignItems: 'center', gap: '10px', cursor: 'pointer', fontSize: '0.82rem' }}
          >
            <input
              id="ken-burns-toggle"
              type="checkbox"
              checked={kenBurns}
              onChange={e => setKenBurns(e.target.checked)}
              style={{ width: '16px', height: '16px', accentColor: 'var(--purple)', cursor: 'pointer' }}
            />
            <span>
              Ken Burns motion
              <span style={{ color: 'var(--text-muted)', marginLeft: '6px' }}>
                — slow pan and zoom across each still{kenBurns ? '' : ' (off: static holds)'}
              </span>
            </span>
          </label>

          <div className="warn-banner" style={{ marginBottom: 0 }}>
            <Icon name="zap" size={15} /> First run loads SDXL into VRAM and takes ~30s longer.
            Needs the models from <code>download_image_models.py</code>.
          </div>

          {loading ? (
            <ProgressBar jobId={jobId} estimate={aiEstimate} label="Painting your background…" />
          ) : (
            <button
              id="generate-ai-btn"
              className="btn btn-primary btn-full btn-lg"
              onClick={handleGenerateAI}
              disabled={!script || (aiLayout === 'split' && !splitCat)}
            >
              <Icon name="image" size={15} />
              {aiLayout === 'split' && !splitCat
                ? 'Pick a gameplay category'
                : `Generate ${aiImageCount} AI Background${aiImageCount !== 1 ? 's' : ''}`}
            </button>
          )}
        </div>
      )}

      {/* MANIM: animated explainer, timed to the narration */}
      {mode === 'manim' && (
        <div className="col">
          <div style={{ fontSize: '0.85rem', color: 'var(--text-sub)', lineHeight: 1.6 }}>
            Splits your script into beats and animates each one — formulas, plots,
            diagrams, code — timed to the words that describe them. Best for maths
            and computer-science topics.
          </div>

          {!manimAvail?.latex && (
            <div className="warn-banner" style={{ marginBottom: 0 }}>
              <Icon name="alert" size={15} /> No LaTeX toolchain found. Text, plots,
              diagrams and code still work; equation beats fall back to text cards.
              Install MiKTeX for full maths typesetting.
            </div>
          )}

          <div className="warn-banner" style={{ marginBottom: 0 }}>
            <Icon name="zap" size={15} /> Renders on the CPU, so it never competes
            with the GPU steps — but it is slower than the preset library.
          </div>

          {loading ? (
            <ProgressBar jobId={jobId} estimate={manimEstimate} label="Animating your explainer…" />
          ) : (
            <button
              id="generate-manim-btn"
              className="btn btn-primary btn-full btn-lg"
              onClick={handleGenerateManim}
              disabled={!script}
            >
              <Icon name="zap" size={15} /> Animate the Explainer
            </button>
          )}
        </div>
      )}

      {/* PAID: Kling prompt editor */}
      {mode === 'paid' && (
        <div className="col">
          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-sub)', fontWeight: 500, display: 'block', marginBottom: '8px' }}>
              Video Generation Prompt
              <span style={{ color: 'var(--text-muted)', fontWeight: 400, marginLeft: '6px' }}>— AI-generated, edit freely</span>
            </label>
            <textarea
              className="prompt-box"
              value={prompt}
              onChange={e => setPrompt(e.target.value)}
              rows={4}
            />
          </div>

          <div className="warn-banner" style={{ marginBottom: 0 }}>
            <Icon name="zap" size={15} /> This will use your Kling AI API credits. Generation takes 2–3 minutes.
          </div>

          {loading ? (
            <ProgressBar jobId={jobId} estimate={klingEstimate} label="Kling AI is generating your background…" />
          ) : (
            <button
              id="generate-kling-btn"
              className="btn btn-primary btn-full btn-lg"
              onClick={handleGenerateKling}
              disabled={!prompt.trim()}
            >
              <Icon name="sparkles" size={15} /> Generate Video with Kling AI
            </button>
          )}
        </div>
      )}
    </div>
  )
}
