import { useEffect, useMemo, useRef, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

const RATIOS = [['9:16', 10, 17], ['4:5', 12, 15], ['1:1', 14, 14], ['16:9', 19, 11]]

/**
 * Home: the composer is the front door (Phase 13).
 *
 * One prompt, and every parameter the lane has as a chip beside it — brand,
 * structure, trend, ratio, length, voice, spoken lines — so the things this lane
 * can do are visible at the moment they are decided rather than behind a button
 * labelled "9:16". It is the "parameters" pattern every serious generator uses,
 * and the answer to a first screen that was a long form.
 *
 * **It still casts through the one path.** "Make directions" asks the brief
 * writer for copy and casts the sheet it returns, exactly as the brief form's
 * AI button then its Cast button would; nothing here is a second casting
 * surface. Without an AI key the same chips open the brief form pre-filled,
 * because copy has to come from somewhere and a button that only errors is
 * worse than no button.
 *
 * **The same box takes a second kind of request.** "Put our logo on the cake in
 * my video" is not an ad, and the brief call is allowed to say so: it answers
 * with names — which clip, which image, the object in words, where on it — and
 * this opens the overlay page, where the person draws the box. A video attached
 * here goes into the brand's footage first, so the request can name it.
 */
export default function BrandHome({ brand, vocab, onCast, onWrite, onOpenJob, onGo, onCopyStyle, onOverlay, preset }) {
  const [formats, setFormats] = useState([])
  const [packs,   setPacks]   = useState([])
  const [kit,     setKit]     = useState(null)
  const [jobs,    setJobs]    = useState(null)
  const [error,   setError]   = useState('')
  const [busy,    setBusy]    = useState('')
  const [notes,   setNotes]   = useState([])

  const [topic,   setTopic]   = useState('')
  const [format,  setFormat]  = useState('')
  const [pack,    setPack]    = useState('')
  const [ratio,   setRatio]   = useState('9:16')
  const [seconds, setSeconds] = useState(20)
  const [voice,   setVoice]   = useState('')
  const [narrate, setNarrate] = useState(true)
  const [attached, setAttached] = useState('')      // a clip id in this brand's kit
  const picker = useRef(null)

  useEffect(() => {
    let live = true
    api.getBrandFormats().then(f => live && setFormats(f.formats || [])).catch(() => {})
    api.getBrandPacks().then(p => live && setPacks(p.packs || [])).catch(() => {})
    api.listBrandJobs(12).then(j => live && setJobs(j.jobs || [])).catch(() => live && setJobs([]))
    return () => { live = false }
  }, [])

  useEffect(() => {
    if (!brand) { setKit(null); return }
    let live = true
    api.getBrandKit(brand).then(k => live && setKit(k)).catch(() => live && setKit(null))
    return () => { live = false }
  }, [brand])

  // A format or trend picked in the library, or a structure saved from "Copy a
  // style", lands here as the chip's value, visibly. A reference also names
  // itself on the attachment chip, since that is where it came in.
  useEffect(() => {
    if (preset?.format) setFormat(preset.format)
    if (preset?.pack !== undefined) setPack(preset.pack)
  }, [preset])
  const reference = preset?.via === 'reference' ? preset.format : ''

  const ai = !!vocab?.ai
  const chosen = useMemo(() => formats.find(f => f.id === format), [formats, format])
  const skin = useMemo(() => packs.find(p => p.id === pack), [packs, pack])

  const brief = () => ({ brand, format, ratio, seconds: Number(seconds) || 20, pack, narrate, topic, voice })

  const make = async () => {
    if (!ai) { onWrite(brief()); return }
    setError(''); setNotes([]); setBusy('make')
    try {
      const reply = await api.authorBrandBrief(
        topic, format, brand, ratio, Number(seconds) || 20, pack, narrate,
        { overlay: !!brand, attached })
      if (reply.overlay) {
        const state = await api.createOverlay({ brand: reply.brand || brand, ...reply.overlay, prompt: topic })
        onOverlay(state, reply.notes || [])
        return
      }
      const { sheet, notes: n } = reply
      if (voice) sheet.voice = voice
      const state = await api.castBrandSheet(sheet)
      onCast(state, { ...brief(), format: sheet.format, fromSheet: sheet })
      setNotes(n || [])
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  // A video attached here is a kit asset like any other: uploaded into the
  // brand's footage, then named in the request. There is no second store.
  const attach = async (file) => {
    if (!file) return
    if (!brand) { setError('Pick or create a brand first: an attached video is kept with its footage.'); return }
    setError(''); setBusy('attach')
    try {
      const r = await api.uploadBrandAssets(brand, [file], 'broll')
      const added = (r.added || []).find(a => a.kind === 'video')
      if (!added) throw new Error(r.refused?.[0]?.reason || `${file.name} is not a video this lane can read`)
      setAttached(added.id)
      setKit(r.kit)
    } catch (e) { setError(e.message) } finally { setBusy(''); if (picker.current) picker.current.value = '' }
  }

  const stick = async () => {
    if (!brand) { setError('Pick or create a brand first.'); return }
    setError(''); setBusy('stick')
    try {
      onOverlay(await api.createOverlay({ brand, clip: attached }), [])
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  const health = kit?.health
  const recent = (jobs || []).slice(0, 6)

  return (
    <div className="st-page">
      <div className="st-head">
        <div>
          <h1>What are we making{kit ? ` for ${kit.name}` : ''}?</h1>
          <p>Say it in a sentence. Structure, cuts, pacing and which asset sits behind each beat are worked out from it, and every one stays editable.</p>
        </div>
      </div>

      <div className="st-home">
        <div className="st-page" style={{ gap: 18 }}>
          <div className="st-composer">
            <textarea
              value={topic} onChange={e => setTopic(e.target.value)} id="st-topic"
              placeholder="A 20-second ad for the Northbound tin: coffee goes stale in a week, ours keeps it fresh for two months"
              onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && topic.trim()) make() }}
            />
            <div className="st-attach">
              <button className={`st-att ${reference ? 'set' : ''}`} onClick={onCopyStyle}>
                <Icon name="copy" size={13} />
                {reference ? <>Structure copied from a reference: <b>{reference}</b></> : 'Attach a reference video to copy its style'}
              </button>
              <button className={`st-att ${attached ? 'set' : ''}`} disabled={busy === 'attach'}
                      onClick={() => picker.current?.click()} title="A video of yours to put an image on">
                <Icon name="video" size={13} />
                {busy === 'attach' ? 'Uploading…'
                  : attached ? <>Your video: <b>{attached}</b></> : 'Attach a video to edit'}
              </button>
              {attached && (
                <button className="st-att" onClick={() => setAttached('')} aria-label="Detach the video">
                  <Icon name="x" size={12} />
                </button>
              )}
              <input ref={picker} type="file" accept="video/*" hidden onChange={e => attach(e.target.files?.[0])} />
              <button className="st-att" onClick={() => onGo('brands')}>
                <Icon name="plus" size={13} /> Add brand assets
              </button>
            </div>
            <div className="st-compose-foot">
              <label className="st-chip">Format
                <select value={format} onChange={e => setFormat(e.target.value)} aria-label="Format">
                  <option value="">{ai ? 'Auto' : 'First one'}</option>
                  {formats.map(f => <option key={f.id} value={f.id}>{f.label || f.id}</option>)}
                </select>
              </label>
              <label className="st-chip">Trend
                <select value={pack} onChange={e => setPack(e.target.value)} aria-label="Trend pack">
                  <option value="">None</option>
                  {packs.map(p => <option key={p.id} value={p.id}>{p.label || p.id}</option>)}
                </select>
              </label>
              <span className="st-ratios" role="group" aria-label="Aspect ratio">
                {RATIOS.map(([r, w, h]) => (
                  <button key={r} className={`st-ratio ${ratio === r ? 'on' : ''}`} onClick={() => setRatio(r)} title={r} aria-label={r}>
                    <span style={{ width: w, height: h }} />
                  </button>
                ))}
              </span>
              <label className="st-chip plain">Length
                <input type="number" min="5" max="90" value={seconds} onChange={e => setSeconds(e.target.value)} aria-label="Length in seconds" />s
              </label>
              <label className="st-chip">Voice
                <select value={voice} onChange={e => setVoice(e.target.value)} aria-label="Voice">
                  <option value="">{kit?.voice ? `${kit.voice} (brand)` : 'Default'}</option>
                  {(vocab?.voices || []).map(v => <option key={v} value={v}>{v}</option>)}
                </select>
              </label>
              <button className={`st-chip plain ${narrate ? 'on' : ''}`} onClick={() => setNarrate(v => !v)}
                      title="Write a spoken line for every beat">
                <Icon name="mic" size={12} /> <b>Spoken lines {narrate ? 'on' : 'off'}</b>
              </button>
              <span className="st-grow" />
              {ai && (
                <button className="btn btn-ghost btn-sm" onClick={() => onWrite(brief())}>
                  Write it myself
                </button>
              )}
              <button className="btn btn-primary" onClick={make} disabled={!!busy || (ai && !topic.trim())}>
                {busy === 'make'
                  ? <><div className="spinner" />Reading your request…</>
                  : ai ? <><Icon name="sparkles" size={15} />Make directions</> : <><Icon name="pencil" size={15} />Write the copy</>}
              </button>
            </div>
            {skin && <p className="st-muted" style={{ margin: 0, fontSize: '0.8rem' }}><b style={{ color: 'var(--text)' }}>{skin.label}</b> · {skin.description}</p>}
            {chosen && !skin && <p className="st-muted" style={{ margin: 0, fontSize: '0.8rem' }}><b style={{ color: 'var(--text)' }}>{chosen.label}</b> · {chosen.description}</p>}
            {!ai && <p className="st-muted" style={{ margin: 0, fontSize: '0.78rem' }}>No AI key in <code>.env</code>, so you write the copy; everything else still works.</p>}
          </div>

          {error && <div className="error-banner"><Icon name="alert" size={16} /><span>{error}</span></div>}
          {notes.length > 0 && (
            <div className="st-card">{notes.map((n, i) => <div key={i} className="st-hl"><span className="st-dot" />{n}</div>)}</div>
          )}

          <div className="st-starts">
            <button className="st-start" onClick={onCopyStyle}>
              <span className="st-ic"><Icon name="copy" size={15} /></span>
              <b>Copy a video's style</b>
              <span>Drop a reel you like. Every cut is measured; only the structure is kept, never the footage or words.</span>
            </button>
            <button className="st-start" onClick={() => onGo('formats')}>
              <span className="st-ic"><Icon name="layers" size={15} /></span>
              <b>Start from a format</b>
              <span>{formats.length || 11} proven structures: problem-proof-offer, countdown, before and after…</span>
            </button>
            <button className="st-start" onClick={() => onGo('trends')}>
              <span className="st-ic"><Icon name="zap" size={15} /></span>
              <b>Ride a trend</b>
              <span>{packs.map(p => p.label).join(', ') || 'Trend packs'}: cuts, camera moves and copy cadence.</span>
            </button>
            <button className="st-start" onClick={stick} disabled={busy === 'stick'}>
              <span className="st-ic"><Icon name="tag" size={15} /></span>
              <b>Put an image on your video</b>
              <span>Your footage as it is, full length, with a logo stuck to something in it as it moves. Or just ask for it above.</span>
            </button>
          </div>


          <div className="st-sec-head">
            <span className="st-label">Recent videos</span>
            <button className="st-link" onClick={() => onGo('videos')}>All videos →</button>
          </div>
          {jobs === null ? <div className="st-muted">Loading…</div>
            : recent.length ? <VideoGrid jobs={recent} onOpen={onOpenJob} />
            : <div className="st-empty">No videos yet. Describe one above and press <b>{ai ? 'Make directions' : 'Write the copy'}</b>.</div>}
        </div>

        <aside className="st-side">
          {kit ? (
            <div className="st-card">
              <span className="st-label">{kit.name} · kit health</span>
              <div className="st-score"><span>{healthWord(health?.score)}</span><b>{health?.score ?? 0}%</b></div>
              <div className="st-meter"><i style={{ width: `${health?.score ?? 0}%` }} /></div>
              {(health?.lines || []).slice(0, 7).map((l, i) => (
                <div key={i} className="st-hl"><span className={`st-dot ${l.severity}`} />{l.text}</div>
              ))}
              <button className="btn btn-outline btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => onGo('brands')}>
                Open {kit.sample ? 'the sample brand' : 'Brands'}
              </button>
            </div>
          ) : (
            <div className="st-card">
              <span className="st-label">No brand yet</span>
              <p className="st-muted" style={{ margin: 0, fontSize: '0.84rem' }}>
                A brand is a client's logos, product shots, footage and voice. Videos made without one render on flat colour.
              </p>
              <button className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => onGo('brands')}>Create a brand</button>
            </div>
          )}
          {jobs && jobs.length > 0 && packs.length > 0 && (
            <div className="st-card">
              <span className="st-label">Try this</span>
              <div className="st-hl"><span className="st-dot" />Open “{jobs[0].title}” and switch its trend to {packs.find(p => p.id !== jobs[0].trend_pack)?.label}. Same copy, new cuts, one click.</div>
              <div className="st-hl"><span className="st-dot" />Copy a style from a reel you like and cast this brand into it.</div>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}

function healthWord(score) {
  if (score == null) return '…'
  if (score >= 85) return 'Ready'
  if (score >= 60) return 'Nearly there'
  return 'Needs assets'
}

/** Video tiles. Shared by Home and the Videos page, so both show the same thing. */
export function VideoGrid({ jobs, onOpen }) {
  return (
    <div className="st-videos">
      {jobs.map(j => (
        <button key={j.job_id} className="st-vid" onClick={() => onOpen(j.job_id)}>
          <div className="st-thumb" style={{ aspectRatio: ratioCss(j.ratio) }}>
            {j.thumb_url ? <img src={j.thumb_url} alt="" loading="lazy" /> : <span className="st-none">no preview yet</span>}
            <span className="st-badges">
              {j.kind === 'overlay' ? <span>image on video</span> : <span>{j.ratio}</span>}
              {j.rendered && <span>rendered</span>}
              {j.lines > 0 && <span>voice</span>}
            </span>
          </div>
          <b>{j.title}</b>
          <small>{j.kind === 'overlay'
            ? `${j.clip || 'no video yet'}${j.brand ? ` · ${j.brand}` : ''}`
            : `${j.seconds}s · ${j.beats} beats${j.trend_pack ? ` · ${j.trend_pack}` : ''}${j.brand ? ` · ${j.brand}` : ''}`}</small>
        </button>
      ))}
    </div>
  )
}

function ratioCss(r) {
  const [w, h] = String(r || '9:16').split(':')
  return `${w} / ${h}`
}
