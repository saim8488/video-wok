import { useEffect, useRef, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

const ORIGINS = [['all', 'All'], ['stock', 'Stock'], ['video', 'Yours'], ['reference', 'From references']]

/**
 * The library you can see move (Phase 16): every format or every trend pack as
 * a card with a strip of stills that plays on hover.
 *
 * A structure is the one thing a name cannot describe — "problem-proof-offer"
 * says nothing about how long the proof runs or where the product lands — and
 * these were names in a dropdown for eleven phases. Each card is a real cast of
 * that format (or of one fixed brief wearing that pack) against the sample
 * brand, made once on the server and kept until the file changes, so what plays
 * is exactly what casting produces.
 *
 * Nothing here makes a video. "Use this" fills in Home's composer and the video
 * is cast from the person's own brief; a trend can also restyle the open video,
 * through the same restyle the editor offers.
 */
export default function BrandLibrary({ kind, state, onUse, onRestyled, onCopyStyle }) {
  const [cards,  setCards]  = useState(null)
  const [error,  setError]  = useState('')
  const [origin, setOrigin] = useState('all')
  const [busy,   setBusy]   = useState('')
  const formats = kind === 'formats'

  useEffect(() => {
    let live = true
    setCards(null); setError('')
    api.getBrandLibrary(kind)
      .then(r => live && setCards(r[kind] || []))
      .catch(e => live && setError(e.message))
    return () => { live = false }
  }, [kind])

  const shown = (cards || []).filter(c => !formats || origin === 'all' || (c.origin || 'stock') === origin)
  const count = (o) => (cards || []).filter(c => o === 'all' || (c.origin || 'stock') === o).length

  const restyle = async (card) => {
    if (!state?.job_id) return
    if (!window.confirm(`Dress "${state.title || 'the open video'}" in ${card.label}? Unlocked hand edits `
      + 'are re-derived, as with a reroll. Lock a beat to keep it.')) return
    setBusy(card.id); setError('')
    try { onRestyled(await api.restyleBrandJob(state.job_id, card.id)) }
    catch (e) { setError(e.message) }
    finally { setBusy('') }
  }

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>{formats ? 'Formats' : 'Trends'}</h1>
          <p>
            {formats
              ? 'Every structure a video can be cast into. Each card is a real cast against the sample brand — hover to watch it.'
              : 'Skins a video can wear: cuts, camera moves over stills, and the sound bed. The same brief wearing each one — hover to watch it.'}
          </p>
        </div>
        <span className="st-grow" />
        {formats && (
          <button className="btn btn-outline btn-sm" onClick={onCopyStyle}>
            <Icon name="copy" size={13} />Copy a style
          </button>
        )}
      </div>

      {formats && cards && (
        <div className="st-tabs">
          {ORIGINS.map(([id, label]) => (
            <button key={id} className={`st-tab ${origin === id ? 'on' : ''}`} onClick={() => setOrigin(id)}>
              {label} {count(id)}
            </button>
          ))}
        </div>
      )}

      {error && <div className="error-banner"><Icon name="alert" size={15} /><span>{error}</span></div>}
      {!cards && !error && (
        <div className="st-empty"><div className="spinner" /> Casting the previews — about half a second each the first time, then kept.</div>
      )}
      {cards && !shown.length && (
        <div className="st-empty">
          {origin === 'video' ? 'No formats saved from a video yet. In the editor, Save as format turns one into a structure.'
            : origin === 'reference' ? 'No formats copied from a reel yet.' : 'Nothing here.'}
          {origin === 'reference' && <> <button className="st-link" onClick={onCopyStyle}>Copy a style</button></>}
        </div>
      )}

      <div className="st-lib">
        {shown.map(card => (
          <LibraryCard
            key={card.id} card={card} kind={kind} busy={busy === card.id}
            onUse={() => onUse(formats ? { format: card.id } : { pack: card.id })}
            onRestyle={!formats && state?.job_id ? () => restyle(card) : null}
            current={!formats && state?.trend_pack === card.id}
          />
        ))}
      </div>
    </div>
  )
}

function LibraryCard({ card, kind, busy, onUse, onRestyle, current }) {
  const [play,  setPlay]  = useState(false)
  const [ready, setReady] = useState(false)
  const timer = useRef(null)
  const enter = () => { clearTimeout(timer.current); timer.current = setTimeout(() => setPlay(true), 280) }
  const leave = () => { clearTimeout(timer.current); setPlay(false); setReady(false) }
  useEffect(() => () => clearTimeout(timer.current), [])

  const formats = kind === 'formats'
  const [hero, ...rest] = card.strip || []
  const seconds = card.seconds
  const cuts = card.preview?.cuts || []

  return (
    <section className="st-lcard">
      <div className="st-lcard-top">
        <div className="st-lcard-hero" onMouseEnter={enter} onMouseLeave={leave}>
          {hero ? <img src={hero.url} alt="" loading="lazy" /> : <span className="st-muted st-small">no preview</span>}
          {play && (
            <video src={card.clip_url || api.brandLibraryClipUrl(kind, card.id)} autoPlay loop muted playsInline
                   onLoadedData={() => setReady(true)} className={ready ? 'ready' : ''} />
          )}
          {play && !ready && <div className="st-dir-loading"><div className="spinner" />Rendering…</div>}
          {!play && hero && (
            <button className="st-dir-play" onClick={() => setPlay(true)} aria-label={`Play ${card.label}`}>
              <Icon name="play" size={11} />
            </button>
          )}
          {card.preview && <span className="st-dir-len">{card.preview.seconds}s</span>}
        </div>
        <div className="st-lcard-body">
          <div className="st-lcard-name">
            <b>{card.label}</b>
            {formats && card.origin && card.origin !== 'stock' && (
              <span className="st-tag">{card.origin === 'video' ? 'yours' : 'from a reel'}</span>
            )}
            {!formats && current && <span className="st-tag">on the open video</span>}
          </div>
          <p className="st-lcard-desc">{card.description}</p>
          {formats ? (
            <div className="st-roles">
              {(card.roles || []).map(r => (
                <span key={r.id} title={r.templates.join(' / ')}>
                  {r.id}{r.min === 0 ? '?' : ''}{r.max > 1 ? ` ×${r.min || 1}–${r.max}` : ''}
                </span>
              ))}
            </div>
          ) : (
            <div className="st-roles">
              {(card.motions || []).map(m => <span key={m}>{m.replace(/_/g, ' ')}</span>)}
            </div>
          )}
          {cuts.length > 0 && (
            <div className="st-cuts">
              {cuts.map((c, i) => <span key={i}>{i > 0 && <em>→</em>}<i>{c.replace(/_/g, ' ')}</i></span>)}
            </div>
          )}
          <div className="st-lcard-meta">
            {formats && seconds && <span>{seconds[0]}–{seconds[1]}s</span>}
            {!formats && <span>{card.bed ? `bed: ${card.bed}` : 'no bed'}</span>}
            {!formats && (
              <span className={card.rights_confirmed ? 'st-ok' : 'st-warn'}>
                {card.rights_confirmed ? 'rights cleared' : 'rights not confirmed'}
              </span>
            )}
            {!formats && card.ip && <span className="st-warn">uses someone's IP</span>}
            {card.error && <span className="st-bad" title={card.error}>preview failed</span>}
          </div>
        </div>
      </div>
      {rest.length > 0 && (
        <div className="st-lcard-strip">
          {rest.map(s => <img key={s.url} src={s.url} alt={s.beat} title={s.beat} loading="lazy" />)}
        </div>
      )}
      <div className="st-row st-lcard-act">
        <button className="btn btn-primary btn-sm" onClick={onUse}>
          {formats ? 'Use this format' : 'Use this trend'}
        </button>
        {onRestyle && (
          <button className="btn btn-ghost btn-sm" onClick={onRestyle} disabled={busy || current}>
            {busy ? <><div className="spinner" />Restyling…</> : 'Restyle the open video'}
          </button>
        )}
      </div>
    </section>
  )
}
