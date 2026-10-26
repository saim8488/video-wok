import { useState } from 'react'
import Icon from './Icon'

const STYLES = [
  { id: 'hormozi',  label: 'Hormozi',  desc: 'Three-word groups, spoken word pops in color — the viral standard.' },
  { id: 'karaoke',  label: 'Karaoke',  desc: 'Full phrase on screen, words fill with color as they are spoken.' },
  { id: 'pop',      label: 'Pop Word', desc: 'One word at a time with a bounce-in — maximum energy.' },
  { id: 'two_word', label: 'Two Word', desc: 'Two words on a soft box — clean, calm, easy to read.' },
]

const POSITIONS = [
  { id: 'bottom', label: 'Bottom' },
  { id: 'middle', label: 'Middle' },
  { id: 'top',    label: 'Top' },
]

const SIZES = [
  { id: 'small',  label: 'S' },
  { id: 'normal', label: 'M' },
  { id: 'large',  label: 'L' },
]

// null = the style's own default highlight (green for hormozi, yellow for karaoke)
const HIGHLIGHTS = [null, '#39FF14', '#FFFF00', '#FF3B30', '#3B82F6', '#FF2D8F', '#FF9500']

export default function CaptionPicker({ captionStyle, setCaptionStyle, captionOpts, setCaptionOpts, onContinue }) {
  const [customizing, setCustomizing] = useState(false)

  const opts = captionOpts || { position: 'bottom', size: 'normal', highlight: null }
  const setOpt = (k, v) => setCaptionOpts({ [k]: v })
  const hasHighlight = captionStyle === 'hormozi' || captionStyle === 'karaoke'

  return (
    <div className="card fade-up">
      <div className="card-title">Pick a caption style</div>
      <div className="card-subtitle">
        Previews are real renders from the caption engine — what you see is what burns into your video.
      </div>

      <div className="grid-3" style={{ marginBottom: '20px', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))' }}>
        {STYLES.map(s => (
          <div
            key={s.id}
            id={`caption-${s.id}`}
            className={`selectable-card ${captionStyle === s.id ? 'selected' : ''}`}
            onClick={() => setCaptionStyle(s.id)}
            style={{ position: 'relative' }}
          >
            <div style={{ borderRadius: '10px', overflow: 'hidden', background: '#14141e', marginBottom: '10px', aspectRatio: '9/16', maxHeight: '180px', margin: '0 auto 10px' }}>
              <video
                src={`/assets/caption_previews/${s.id}.mp4`}
                muted loop autoPlay playsInline
                style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
              />
            </div>

            <div style={{ fontWeight: 700, fontSize: '0.88rem', marginBottom: '4px' }}>
              {s.label}
            </div>
            <div style={{ color: 'var(--text-muted)', fontSize: '0.74rem', lineHeight: 1.5 }}>
              {s.desc}
            </div>

            {captionStyle === s.id && (
              <div className="check-icon" style={{ position: 'absolute', top: 10, right: 10 }}><Icon name="check" size={10} strokeWidth={3} /></div>
            )}
          </div>
        ))}
      </div>

      {/* Customize (collapsed by default — defaults are always valid) */}
      <div style={{ marginBottom: '20px' }}>
        <button
          id="customize-toggle"
          className="btn btn-ghost btn-sm"
          onClick={() => setCustomizing(!customizing)}
          style={{ padding: '6px 10px' }}
        >
          <Icon name={customizing ? 'chevronD' : 'chevronR'} size={13} /> Customize captions
          {(opts.position !== 'bottom' || opts.size !== 'normal' || opts.highlight) && (
            <span className="badge badge-purple" style={{ marginLeft: '8px', fontSize: '0.62rem' }}>modified</span>
          )}
        </button>

        {customizing && (
          <div className="fade-up" style={{ background: 'var(--bg2)', border: '1px solid var(--border)', borderRadius: 'var(--radius)', padding: '16px', marginTop: '10px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '0.8rem', color: 'var(--text-sub)', width: '70px' }}>Position</span>
              {POSITIONS.map(p => (
                <button
                  key={p.id}
                  id={`pos-${p.id}`}
                  className={`btn btn-sm ${opts.position === p.id ? 'btn-primary' : 'btn-outline'}`}
                  onClick={() => setOpt('position', p.id)}
                  style={{ padding: '5px 14px', fontSize: '0.78rem' }}
                >
                  {p.label}
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '0.8rem', color: 'var(--text-sub)', width: '70px' }}>Size</span>
              {SIZES.map(sz => (
                <button
                  key={sz.id}
                  id={`size-${sz.id}`}
                  className={`btn btn-sm ${opts.size === sz.id ? 'btn-primary' : 'btn-outline'}`}
                  onClick={() => setOpt('size', sz.id)}
                  style={{ padding: '5px 14px', fontSize: '0.78rem' }}
                >
                  {sz.label}
                </button>
              ))}
            </div>

            {hasHighlight && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{ fontSize: '0.8rem', color: 'var(--text-sub)', width: '70px' }}>Highlight</span>
                {HIGHLIGHTS.map(c => (
                  <button
                    key={c || 'default'}
                    id={`hl-${c ? c.slice(1) : 'default'}`}
                    onClick={() => setOpt('highlight', c)}
                    title={c || 'Style default'}
                    style={{
                      width: 26, height: 26, borderRadius: '50%', cursor: 'pointer',
                      background: c || 'linear-gradient(135deg, #39FF14 50%, #FFFF00 50%)',
                      border: `2px solid ${opts.highlight === c ? 'var(--purple)' : 'var(--border)'}`,
                      outline: opts.highlight === c ? '2px solid var(--purple-dim)' : 'none',
                    }}
                  />
                ))}
              </div>
            )}

            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
              Options apply to the final render — previews above show each style's default look.
            </div>
          </div>
        )}
      </div>

      <button
        id="caption-continue-btn"
        className="btn btn-primary btn-full btn-lg"
        onClick={onContinue}
      >
        Continue with "{STYLES.find(s => s.id === captionStyle)?.label}" <Icon name="chevronR" size={14} />
      </button>
    </div>
  )
}
