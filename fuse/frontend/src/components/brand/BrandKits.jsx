import { useEffect, useRef, useState } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'
import TargetTagger from './TargetTagger'

const ROLES = [['logo', 'Logos'], ['product', 'Product'], ['broll', 'B-roll and footage']]

/**
 * Brands: set a client up once, in the page rather than in a file manager (Phase 13).
 *
 * A kit is still a folder on disk and this page is only the file-manager moves
 * a person needs: drop files, see what each one is and whether it passed,
 * move it, remove it, and set the handful of things a folder cannot say
 * (voice, tone, do-nots, rights). Every verdict on a tile is one ingest already
 * measured; the page invents no check of its own.
 *
 * Every call answers with the whole kit, which replaces this page's copy, so a
 * tile can never show a role or a verdict the folder does not have.
 */
export default function BrandKits({ brand, setBrand, vocab, onKitsChanged, onMakeVideo }) {
  const [kit,     setKit]     = useState(null)
  const [tab,     setTab]     = useState('assets')
  const [error,   setError]   = useState('')
  const [busy,    setBusy]    = useState('')
  const [results, setResults] = useState(null)
  const [over,    setOver]    = useState(false)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [voices,  setVoices]  = useState([])
  const [playing, setPlaying] = useState('')
  const [tagging, setTagging] = useState(null)
  const input = useRef(null)
  const audio = useRef(null)

  const load = (slug = brand) => {
    if (!slug) { setKit(null); return }
    api.getBrandKit(slug).then(setKit).catch(e => { setKit(null); setError(e.message) })
  }
  useEffect(() => { setResults(null); setError(''); load() }, [brand])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.getBrandVoices().then(v => setVoices(v.voices || [])).catch(() => {}) }, [])

  const run = async (tag, fn) => {
    setError(''); setBusy(tag)
    try { return await fn() } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  const upload = (files) => {
    const list = Array.from(files || [])
    if (!list.length || !kit) return
    run('upload', async () => {
      const r = await api.uploadBrandAssets(kit.slug, list)
      setKit(r.kit)
      setResults({ added: r.added, refused: r.refused })
      onKitsChanged()
    })
  }

  const patch = (fields) => run('patch', async () => { setKit(await api.patchBrandKit(kit.slug, fields)); onKitsChanged() })

  const create = () => run('create', async () => {
    const k = await api.createBrandKit(newName)
    setCreating(false); setNewName('')
    onKitsChanged(); setBrand(k.slug); setKit(k)
  })

  const play = async (voice) => {
    setPlaying(voice)
    try {
      let url = voices.find(v => v.id === voice)?.sample_url
      if (!url) {
        url = (await api.brandVoiceSample(voice)).sample_url
        setVoices(vs => vs.map(v => v.id === voice ? { ...v, sample_url: url } : v))
      }
      if (audio.current) { audio.current.src = url; await audio.current.play() }
    } catch (e) { setError(e.message) } finally { setPlaying('') }
  }

  const assets = kit?.assets_detail || []
  const logo = assets.find(a => a.role === 'logo' && a.usable && a.kind === 'image')
  const clips = assets.filter(a => a.kind === 'video')

  return (
    <div className="st-page">
      <audio ref={audio} hidden />
      <div className="st-head">
        {kit ? (
          <div className="st-bhead" style={{ flex: 1 }}>
            <div className="st-bigl">{logo ? <img src={logo.url} alt="" /> : (kit.name || '?').slice(0, 1)}</div>
            <div style={{ display: 'grid', gap: 4, flex: 1, minWidth: 220 }}>
              <input className="st-bname" defaultValue={kit.name} key={kit.slug} aria-label="Brand name"
                     onBlur={e => e.target.value.trim() && e.target.value.trim() !== kit.name && patch({ name: e.target.value })} />
              <div className="st-row">
                <span className="st-muted" style={{ fontSize: '0.78rem' }}>{kit.slug}</span>
                {kit.sample && <span className="st-tag">Sample brand</span>}
                <span className="st-muted" style={{ fontSize: '0.78rem' }}>
                  {assets.length} assets · {clips.length} clip{clips.length === 1 ? '' : 's'}
                </span>
              </div>
            </div>
            <button className={`st-switch ${kit.rights_confirmed ? 'on' : ''}`}
                    onClick={() => patch({ rights_confirmed: !kit.rights_confirmed })}
                    title="The client owns or is licensed for every asset in this kit">
              <i /> Rights confirmed
            </button>
            <button className="btn btn-outline btn-sm" onClick={() => setCreating(true)}><Icon name="plus" size={13} /> New brand</button>
            <button className="btn btn-primary btn-sm" onClick={onMakeVideo}><Icon name="sparkles" size={13} /> Make a video</button>
          </div>
        ) : (
          <div><h1>Brands</h1><p>A brand is a client's logos, product shots, footage and voice, set up once and used by every video you make for them.</p></div>
        )}
      </div>

      {(creating || !kit) && (
        <div className="st-card">
          <span className="st-label">New brand</span>
          <div className="st-newbrand">
            <input className="input" placeholder="Northbound Coffee" value={newName} autoFocus id="st-newbrand"
                   onChange={e => setNewName(e.target.value)} onKeyDown={e => e.key === 'Enter' && newName.trim() && create()} />
            <button className="btn btn-primary btn-sm" onClick={create} disabled={!newName.trim() || busy === 'create'}>Create</button>
            {kit && <button className="btn btn-ghost btn-sm" onClick={() => setCreating(false)}>Cancel</button>}
          </div>
          {!kit && <p className="st-muted" style={{ margin: 0, fontSize: '0.8rem' }}>
            Want to look around first? <code>.venv\python.exe backend\scripts\brand_sample_kit.py</code> builds a complete sample brand.
          </p>}
        </div>
      )}

      {error && <div className="error-banner"><Icon name="alert" size={16} /><span>{error}</span></div>}

      {kit && (
        <div className="st-brands">
          <div className="st-page" style={{ gap: 16 }}>
            <div className="st-tabs">
              {[['assets', `Assets ${assets.length}`], ['voice', 'Voice and tone'], ['footage', `Footage targets ${clips.length}`]].map(([id, label]) => (
                <button key={id} className={`st-tab ${tab === id ? 'on' : ''}`} onClick={() => setTab(id)}>{label}</button>
              ))}
            </div>

            {tab === 'assets' && (
              <>
                <div
                  className={`st-drop ${over ? 'over' : ''}`} role="button" tabIndex={0}
                  onClick={() => input.current?.click()}
                  onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
                  onDragOver={e => { e.preventDefault(); setOver(true) }}
                  onDragLeave={() => setOver(false)}
                  onDrop={e => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files) }}
                >
                  <span className="st-dropic"><Icon name="upload" size={20} /></span>
                  <div>
                    <b>{busy === 'upload' ? 'Uploading and checking…' : 'Drop logos, product shots, b-roll or footage'}</b>
                    <p>PNG, JPG, WEBP, MP4, MOV. Each file is sorted by what it looks like (a wide cutout is a logo, a cutout a product, a photo or clip b-roll) and you can move any of them.</p>
                  </div>
                  {busy === 'upload' && <div className="spinner" style={{ marginLeft: 'auto' }} />}
                  <input ref={input} type="file" multiple hidden accept="image/*,video/*"
                         onChange={e => { upload(e.target.files); e.target.value = '' }} />
                </div>

                {results && (
                  <div className="st-card st-results">
                    {results.added.map(a => (
                      <div key={a.id} className="st-hl">
                        <span className={`st-dot ${a.usable ? (a.problems.length ? 'warning' : 'ok') : 'error'}`} />
                        <span><b style={{ color: 'var(--text)' }}>{a.file}</b> → {roleName(a.role)} as <code>{a.id}</code>{a.problems.length ? ` · ${a.problems.join('; ')}` : ''}</span>
                      </div>
                    ))}
                    {results.refused.map((r, i) => (
                      <div key={i} className="st-hl"><span className="st-dot error" /><span><b style={{ color: 'var(--text)' }}>{r.file}</b>: {r.reason}</span></div>
                    ))}
                  </div>
                )}

                {ROLES.map(([role, label]) => {
                  const list = assets.filter(a => a.role === role)
                  return (
                    <div key={role} className="st-group">
                      <h3>{label} <span>{list.length}{groupHint(role, list)}</span></h3>
                      <div className="st-assets">
                        {list.map(a => (
                          <AssetTile key={a.id} a={a} busy={!!busy}
                                     onMove={r => run('move', async () => setKit(await api.moveBrandAsset(kit.slug, a.id, r)))}
                                     onRemove={() => window.confirm(`Move ${a.id} to the kit's trash? Videos that use it will report it missing until it is restored.`)
                                       && run('remove', async () => { setKit((await api.removeBrandAsset(kit.slug, a.id)).kit); onKitsChanged() })} />
                        ))}
                        <button className="st-add" onClick={() => input.current?.click()} title={`Add ${label.toLowerCase()}`}>+</button>
                      </div>
                    </div>
                  )
                })}
              </>
            )}

            {tab === 'voice' && (
              <div className="st-page" style={{ gap: 16 }}>
                <div className="st-card">
                  <span className="st-label">Voice · reads every spoken line</span>
                  <div className="st-voices">
                    {(vocab?.voices || voices.map(v => v.id)).map(v => (
                      <span key={v} className={`st-voice ${kit.voice === v ? 'on' : ''}`}>
                        <span onClick={() => patch({ voice: v })} style={{ cursor: 'pointer' }}>{v}</span>
                        <button className="st-play" onClick={() => play(v)} title={`Hear ${v}`} aria-label={`Hear ${v}`}
                                style={{ border: 0, cursor: 'pointer', color: 'var(--text)' }}>
                          {playing === v ? <div className="spinner" style={{ width: 10, height: 10 }} /> : <Icon name="play" size={9} />}
                        </button>
                      </span>
                    ))}
                  </div>
                  <p className="st-muted" style={{ margin: 0, fontSize: '0.76rem' }}>A sample is voiced the first time you press play, once per voice.</p>
                </div>
                <TagList label="Tone · how the copy should sound" values={kit.tone || []} placeholder="add a word"
                         onChange={tone => patch({ tone })} />
                <TagList label="Never · hard rules for the copywriter" values={kit.do_not || []} placeholder="add a rule"
                         onChange={do_not => patch({ do_not })} />
                <div className="st-card">
                  <span className="st-label">Accent colour</span>
                  <p className="st-muted" style={{ margin: 0, fontSize: '0.8rem' }}>
                    Leave empty and every beat samples its colour from the asset on screen. Lock one only when the brand guidelines demand it.
                  </p>
                  <div className="st-row">
                    <input className="input" style={{ maxWidth: 160 }} placeholder="#C43E2A" defaultValue={kit.accent || ''} key={`${kit.slug}-accent`}
                           onBlur={e => e.target.value.trim() !== (kit.accent || '') && patch({ accent: e.target.value.trim() })} />
                    {kit.accent && <span style={{ width: 26, height: 26, borderRadius: 6, background: kit.accent, border: '1px solid var(--border)' }} />}
                  </div>
                </div>
              </div>
            )}

            {tab === 'footage' && (
              clips.length ? (
                <div className="st-targets">
                  {clips.map(c => (
                    <div key={c.id} className="st-target">
                      <video src={c.url} muted loop playsInline preload="metadata"
                             onMouseEnter={e => e.currentTarget.play().catch(() => {})}
                             onMouseLeave={e => e.currentTarget.pause()} />
                      <div>
                        <b>{c.id}</b>
                        <span className="st-muted">{c.seconds}s · {c.size?.join('×')}</span>
                        <button className="btn btn-outline btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => setTagging(c)}>
                          <Icon name="tag" size={12} /> Tag a target to stick the logo on
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : <div className="st-empty">No footage yet. Drop a clip on the Assets tab and you can tag a region of it here, so a logo rides on it in the video.</div>
            )}
          </div>

          <aside className="st-side">
            <div className="st-card">
              <span className="st-label">Kit health</span>
              <div className="st-score"><span>{(kit.health?.score ?? 0) >= 85 ? 'Ready' : 'Needs work'}</span><b>{kit.health?.score ?? 0}%</b></div>
              <div className="st-meter"><i style={{ width: `${kit.health?.score ?? 0}%` }} /></div>
              {(kit.health?.lines || []).map((l, i) => (
                <div key={i} className="st-hl"><span className={`st-dot ${l.severity}`} />{l.text}</div>
              ))}
            </div>
            {(kit.notes || []).length > 0 && (
              <div className="st-card">
                <span className="st-label">Folder notes</span>
                {kit.notes.map((n, i) => <div key={i} className="st-hl"><span className="st-dot warning" />{n}</div>)}
              </div>
            )}
          </aside>
        </div>
      )}

      {tagging && (
        <TargetTagger brand={kit.slug} clip={tagging} onClose={() => setTagging(null)} onTagged={() => load()} />
      )}
    </div>
  )
}

function roleName(role) {
  return { logo: 'Logos', product: 'Product', broll: 'B-roll' }[role] || role
}

function groupHint(role, list) {
  const usable = list.filter(a => a.usable).length
  if (role === 'product' && usable < 3) return ` · add ${3 - usable} more angle${3 - usable === 1 ? '' : 's'}`
  if (role === 'broll' && usable < 6) return ` · add ${6 - usable} more so beats stop repeating`
  if (role === 'logo' && !usable) return ' · none yet'
  return ''
}

function AssetTile({ a, busy, onMove, onRemove }) {
  const verdict = !a.usable ? ['bad', '×'] : a.problems.length ? ['warn', '!'] : ['ok', '✓']
  return (
    <div className={`st-asset ${a.role}`}>
      <div className="st-im">
        {a.kind === 'video'
          ? <video src={a.url} muted loop playsInline preload="metadata"
                   onMouseEnter={e => e.currentTarget.play().catch(() => {})}
                   onMouseLeave={e => e.currentTarget.pause()} />
          : <img src={a.url} alt="" loading="lazy" />}
        <span className={`st-verdict ${verdict[0]}`} title={a.problems.join('; ') || 'usable'}>{verdict[1]}</span>
        {a.kind === 'video' && <span className="st-dur">▶ {a.seconds}s</span>}
        <div className="st-menu">
          <select value={a.role} disabled={busy} onChange={e => onMove(e.target.value)} aria-label={`Move ${a.id}`}>
            {ROLES.map(([r, label]) => <option key={r} value={r}>{label.split(' ')[0]}</option>)}
          </select>
          <button onClick={onRemove} disabled={busy} title="Move to the kit's trash" aria-label={`Remove ${a.id}`}>
            <Icon name="trash" size={11} />
          </button>
        </div>
      </div>
      <small title={a.id}>{a.id}</small>
      {a.problems.length > 0 && <small className="bad">{a.problems[0]}</small>}
    </div>
  )
}

function TagList({ label, values, placeholder, onChange }) {
  const [draft, setDraft] = useState('')
  const add = () => {
    const v = draft.trim()
    if (v && !values.includes(v)) onChange([...values, v])
    setDraft('')
  }
  return (
    <div className="st-card">
      <span className="st-label">{label}</span>
      <div className="st-tagsin">
        {values.map(v => (
          <span key={v} className="st-pill">{v}<button onClick={() => onChange(values.filter(x => x !== v))} aria-label={`Remove ${v}`}>×</button></span>
        ))}
        <input value={draft} placeholder={placeholder} onChange={e => setDraft(e.target.value)}
               onKeyDown={e => e.key === 'Enter' && add()} onBlur={add} />
      </div>
    </div>
  )
}
