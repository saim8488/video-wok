import { useState, useEffect, useMemo } from 'react'
import Icon from '../Icon'
import * as api from '../../lib/api'

/**
 * Step 1 of the brand lane: a client, a structure, and the copy that fills it.
 *
 * The fields are generated from the chosen format's roles, which is the point of
 * the format layer being data — authoring a format authors a form, and nothing
 * here knows what "problem-proof-offer" is.
 *
 * ### Three rules keep it from being a wall of boxes
 *
 * The first version rendered `role.copy`, which is the **union of every
 * candidate template's slots**, and it was unusable: the `verdict` role of
 * `before-after` has three candidates and showed seven empty inputs, with no way
 * for anyone to know that filling `old` + `new` gets a price slash while `label`
 * + `sub` gets a product callout. So:
 *
 * 1. **Pick the shape, then fill it.** A role with more than one candidate
 *    offers them as chips and shows one template's slots. This is a filter on
 *    the form, *not* a field in the sheet — the caster still derives the
 *    template from which slots the copy fills, exactly as before. Switching
 *    shapes clears the slots the new one does not read, so the copy that goes
 *    out is only ever the copy that was on screen.
 * 2. **Required first, the rest behind a disclosure.** `needs` is the subset
 *    without which the beat renders blank; everything else is a refinement.
 *    Seven boxes become two and a "2 more" link.
 * 3. **Optional roles are opt-in.** A role with `min: 0` is a beat the format
 *    does not insist on, so it is a button rather than a section.
 *
 * Placeholders are the template's own `example` from `templates.CATALOG` — the
 * same strings `brand_gallery.py` renders, so every one of them has been drawn
 * at every ratio and checked. A placeholder promising copy the layout cannot
 * take would be worse than none.
 */
export default function BrandBrief({ initial, onCast, onCopyStyle }) {
  const [kits,    setKits]    = useState(null)
  const [formats, setFormats] = useState(null)
  const [packs,   setPacks]   = useState([])
  const [vocab,   setVocab]   = useState(null)
  const [error,   setError]   = useState('')
  const [casting, setCasting] = useState(false)
  const [topic,   setTopic]   = useState(initial?.topic ?? '')
  const [writing, setWriting] = useState(false)
  const [aiNotes, setAiNotes] = useState([])
  // Ask the brief writer for a spoken line per block as well (Phase 12). Off by
  // default: a video with no voice is still the common case, and a line nobody
  // asked for is copy somebody then has to read and delete.
  const [narrate, setNarrate] = useState(initial?.narrate ?? false)
  // Why the model chose the structure it chose, shown next to the picker. It is
  // a suggestion and it stays one: the format decides the shape of the whole
  // video and is the cheapest thing here for a person to overrule, so it arrives
  // preselected and labelled rather than applied.
  const [suggested, setSuggested] = useState('')

  const [brand,   setBrand]   = useState(initial?.brand   ?? '')
  const [format,  setFormat]  = useState(initial?.format  ?? '')
  const [ratio,   setRatio]   = useState(initial?.ratio   ?? '9:16')
  const [seconds, setSeconds] = useState(initial?.seconds ?? 20)
  // The trend pack: a skin over whichever format is picked. Empty is "none",
  // which is the format's own cuts and moves — a real choice, not a gap.
  const [pack,    setPack]    = useState(initial?.pack    ?? '')
  // role -> array of blocks, each block a { slot: value } map. Kept as strings
  // throughout; `items` is split on newlines only when the sheet is assembled,
  // so a half-typed list never becomes a one-item array mid-keystroke.
  const [copy,   setCopy]   = useState(initial?.copy   ?? {})
  const [shapes, setShapes] = useState(initial?.shapes ?? {})   // "role:index" -> template id
  const [open,   setOpen]   = useState({})                      // "role:index" -> extras shown
  const [added,  setAdded]  = useState(initial?.added  ?? {})   // optional roles switched on

  useEffect(() => {
    let live = true
    Promise.all([api.getBrandKits(), api.getBrandFormats(), api.getBrandVocabulary()])
      .then(([k, f, v]) => {
        if (!live) return
        setKits(k.kits || [])
        setFormats(f.formats || [])
        setVocab(v)
        if (!brand  && k.kits?.length)    setBrand(k.kits[0].slug)
        if (!format && f.formats?.length) setFormat(f.formats[0].id)
      })
      .catch(e => live && setError(e.message))
    // Separate from the three above so a lane without any packs installed, or
    // an older backend without the endpoint, still opens the brief.
    api.getBrandPacks().then(p => live && setPacks(p.packs || [])).catch(() => {})
    return () => { live = false }
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const chosen = useMemo(
    () => formats?.find(f => f.id === format) || null, [formats, format])
  const kit = useMemo(() => kits?.find(k => k.slug === brand) || null, [kits, brand])
  const skin = useMemo(() => packs.find(p => p.id === pack) || null, [packs, pack])
  const spec = (id) => vocab?.templates?.find(t => t.id === id) || null

  const key = (roleId, i) => `${roleId}:${i}`
  const shapeOf = (role, i) => shapes[key(role.id, i)] || role.templates[0]

  // How many blocks of a repeatable role to show: everything filled, plus one to
  // grow into — but only once the current last one has its required slots, so an
  // empty form shows one block per role rather than a ladder of empties.
  const blockCount = (role) => {
    const have = copy[role.id] || []
    const complete = (i) => {
      const block = have[i] || {}
      return (spec(shapeOf(role, i))?.needs || []).every(s => block[s]?.trim())
    }
    let n = Math.max(role.min, 1)
    while (n < role.max && n <= have.length && complete(n - 1)) n += 1
    return n
  }

  const setSlot = (roleId, index, slot, value) => {
    setCopy(prev => {
      const blocks = [...(prev[roleId] || [])]
      while (blocks.length <= index) blocks.push({})
      blocks[index] = { ...blocks[index], [slot]: value }
      return { ...prev, [roleId]: blocks }
    })
  }

  // Switching shape drops the copy the new template does not read. Keeping it
  // would put slots in the sheet that decide a *different* template — the copy
  // on screen and the copy that gets cast have to be the same copy.
  const setShape = (role, index, templateId) => {
    // `say` survives a shape switch: it is the spoken line, not a slot, and no
    // template reads it — so no template change can make it stale.
    const keep = [...(spec(templateId)?.slots || []), 'say']
    setShapes(prev => ({ ...prev, [key(role.id, index)]: templateId }))
    setCopy(prev => {
      const blocks = [...(prev[role.id] || [])]
      if (!blocks[index]) return prev
      blocks[index] = Object.fromEntries(
        Object.entries(blocks[index]).filter(([s]) => keep.includes(s)))
      return { ...prev, [role.id]: blocks }
    })
  }

  const fillExample = () => {
    const next = {}
    for (const role of chosen?.roles || []) {
      if (role.min === 0 && !added[role.id]) continue
      next[role.id] = Array.from({ length: blockCount(role) }, (_, i) => {
        const example = spec(shapeOf(role, i))?.example || {}
        return Object.fromEntries(Object.entries(example).map(
          ([s, v]) => [s, Array.isArray(v) ? v.join('\n') : v]))
      })
    }
    setCopy(next)
  }

  /**
   * Ask the model for a draft, then **load it into the form**.
   *
   * Deliberately not "generate and cast". The sheet comes back, every field
   * fills in, and the operator edits the half they disagree with before anything
   * is cast — a button that went from a sentence to a rendered timeline would
   * put them back outside the machine, watching it run and then accepting or
   * rejecting, which is the shape this lane exists to avoid.
   *
   * The shape chips have to be re-derived from what came back: the model wrote
   * copy, and which slots it filled is what says whether that block is a stat
   * card or a bullet build. Deriving it here with the same rule the caster uses
   * means the form shows the block the caster will actually draw.
   */
  const writeWithAi = async () => {
    setError(''); setWriting(true); setAiNotes([]); setSuggested('')
    try {
      const { sheet, notes, suggested: why } = await api.authorBrandBrief(
        topic, format, brand, ratio, Number(seconds) || 20, pack, narrate)
      // The reply's roles belong to the format the reply named, which is not
      // necessarily the one in the picker — an empty picker means "you choose".
      // Mapping against the picker's format would drop every role whose name
      // does not happen to appear in both.
      loadSheet(sheet)
      setSuggested(why || '')
      setAiNotes(notes || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setWriting(false)
    }
  }

  /**
   * A sheet the brief writer produced, loaded into the form. Shared by the AI
   * button here and by Home's composer, which casts first and lands here only
   * when somebody presses "Edit brief" — so the copy they see is the copy that
   * was cast, with each block's shape derived by the caster's own rule.
   */
  const loadSheet = (sheet) => {
      const wrote = formats?.find(f => f.id === sheet.format) || chosen
      if (sheet.format && sheet.format !== format) setFormat(sheet.format)
      const nextCopy = {}
      const nextShapes = { ...shapes }
      const nextAdded = { ...added }
      for (const role of wrote?.roles || []) {
        const raw = sheet.copy?.[role.id]
        if (!raw) continue
        const blocks = Array.isArray(raw) ? raw : [raw]
        nextAdded[role.id] = true
        nextCopy[role.id] = blocks.map((block, i) => {
          nextShapes[key(role.id, i)] = bestShape(role, block)
          return Object.fromEntries(Object.entries(block).map(
            ([s, v]) => [s, Array.isArray(v) ? v.join('\n') : String(v)]))
        })
      }
      setCopy(nextCopy)
      setShapes(nextShapes)
      setAdded(nextAdded)
  }

  // Home's composer hands over the sheet it cast. Loaded once, when the
  // formats and the template vocabulary it needs to derive shapes have arrived.
  const [loadedFrom, setLoadedFrom] = useState(false)
  useEffect(() => {
    if (!loadedFrom && initial?.fromSheet && formats && vocab) {
      loadSheet(initial.fromSheet)
      setLoadedFrom(true)
    }
  }, [formats, vocab])   // eslint-disable-line react-hooks/exhaustive-deps

  /** `cast._eligible`'s rule, client-side: the candidate reading the most copy. */
  const bestShape = (role, block) => {
    const have = Object.keys(block).filter(k => {
      const v = block[k]
      return Array.isArray(v) ? v.length : String(v ?? '').trim()
    })
    let best = role.templates[0], score = -1
    for (const tid of role.templates) {
      const entry = spec(tid)
      if (!entry || !entry.needs.every(s => have.includes(s))) continue
      const reads = entry.slots.filter(s => have.includes(s)).length
      if (reads > score) { best = tid; score = reads }
    }
    return best
  }

  const sheet = () => {
    const out = {}
    for (const role of chosen?.roles || []) {
      if (role.min === 0 && !added[role.id]) continue
      const blocks = (copy[role.id] || [])
        .slice(0, blockCount(role))
        .map((block, i) => {
          // Filtered to the chosen shape's slots. `cast._slots` would drop the
          // rest with a note, but a note about copy the form never showed is a
          // report on the form's bookkeeping rather than on the brief.
          const reads = spec(shapeOf(role, i))?.slots || []
          const clean = {}
          for (const [k, v] of Object.entries(block || {})) {
            if (k === 'say') {
              if (typeof v === 'string' && v.trim()) clean.say = v.trim()
              continue
            }
            if (!reads.includes(k) || typeof v !== 'string' || !v.trim()) continue
            clean[k] = k === 'items'
              ? v.split('\n').map(s => s.trim()).filter(Boolean)
              : v.trim()
          }
          return clean
        })
        // A block holding only a spoken line has no copy for the screen, and
        // casting it would draw a blank card under a voice — so it is not a block.
        .filter(block => Object.keys(block).some(k => k !== 'say'))
      if (blocks.length) out[role.id] = role.max > 1 ? blocks : blocks[0]
    }
    return {
      brand, format, ratio,
      seconds: Number(seconds) > 0 ? Number(seconds) : undefined,
      ...(pack ? { trend_pack: pack } : {}),
      ...(initial?.voice ? { voice: initial.voice } : {}),
      copy: out,
    }
  }

  const run = async () => {
    setError(''); setCasting(true)
    try {
      const state = await api.castBrandSheet(sheet())
      onCast(state, { brand, format, ratio, seconds, pack, narrate, copy, shapes, added, topic, voice: initial?.voice })
    } catch (e) {
      setError(e.message)
    } finally {
      setCasting(false)
    }
  }

  // What is still missing, named. "Cast" being greyed out with no reason is the
  // other way a form wastes somebody's afternoon.
  const missing = useMemo(() => {
    const out = []
    for (const role of chosen?.roles || []) {
      if (role.min === 0 && !added[role.id]) continue
      for (let i = 0; i < Math.max(role.min, 1); i++) {
        const block = (copy[role.id] || [])[i] || {}
        const need = (spec(shapeOf(role, i))?.needs || []).filter(s => !block[s]?.trim())
        if (need.length) out.push(`${role.id}${role.max > 1 ? ` #${i + 1}` : ''}`)
      }
    }
    return [...new Set(out)]
  }, [chosen, copy, shapes, added, vocab])   // eslint-disable-line react-hooks/exhaustive-deps

  if (kits === null || formats === null) {
    return (
      <div className="card">
        <div className="loading-state"><div className="spinner spinner-lg" />Loading kits and formats…</div>
      </div>
    )
  }

  return (
    <div className="card fade-up">
      <div className="row-between" style={{ alignItems: 'flex-start' }}>
        <div>
          <h2 className="card-title">Brief</h2>
          <p className="card-subtitle">
            Write the copy. Which template draws each beat, how long it runs and which
            asset sits behind it are all derived from it.
          </p>
        </div>
        <button className="btn btn-ghost btn-sm" onClick={fillExample} title="Fill every field with the example copy the template library is drawn from">
          <Icon name="type" size={13} /> Example copy
        </button>
      </div>

      {error && (
        <div className="error-banner"><Icon name="alert" size={16} /><span>{error}</span></div>
      )}

      {!kits.length && (
        <div className="warn-banner">
          <Icon name="info" size={16} />
          <span>
            No brand kits found. A kit is a folder in <code>backend/assets/brands/</code>
            {' '}with <code>logo/</code>, <code>product/</code> and <code>broll/</code> subfolders —
            drop images in and reload. You can cast without one; every beat renders
            on its palette ground instead.
          </span>
        </div>
      )}

      {vocab?.ai && (
        <div className="ai-draft">
          <label className="field">
            <span className="field-label">
              <Icon name="sparkles" size={12} /> Draft it with AI
              <span className="field-hint"> · fills the fields below, which you then edit</span>
            </span>
            <div className="row" style={{ gap: 8 }}>
              <input
                className="input" value={topic} disabled={writing}
                placeholder="A tin that keeps coffee fresh for two months"
                onChange={e => setTopic(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && topic.trim()) writeWithAi() }}
              />
              <button className="btn btn-outline" onClick={writeWithAi} disabled={writing || !topic.trim()}>
                {writing ? <><div className="spinner" />Writing…</> : <>Write copy</>}
              </button>
            </div>
          </label>
          <label className="row" style={{ gap: 6, marginTop: 6, fontSize: 13 }}>
            <input type="checkbox" checked={narrate} onChange={e => setNarrate(e.target.checked)} />
            Also write a spoken line for each beat
          </label>
          {aiNotes.length > 0 && (
            <div className="ai-notes">
              {aiNotes.map((n, i) => (
                <div key={i} className="report-line note">
                  <Icon name="info" size={12} /><span>{n}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="grid-2" style={{ marginBottom: 18 }}>
        <label className="field">
          <span className="field-label">Brand kit</span>
          <select className="input" value={brand} onChange={e => setBrand(e.target.value)}>
            <option value="">— none —</option>
            {kits.map(k => (
              <option key={k.slug} value={k.slug}>{k.name || k.slug}</option>
            ))}
          </select>
        </label>

        <label className="field">
          <span className="field-label">Format</span>
          <select className="input" value={format}
                  onChange={e => { setFormat(e.target.value); setSuggested('') }}>
            {/* Empty asks the brief writer to choose the structure as well as
                the copy. It is still one model call, and what comes back fills
                this picker in rather than casting itself. */}
            <option value="">— let the copy suggest one —</option>
            {formats.map(f => <option key={f.id} value={f.id}>{f.label || f.id}</option>)}
          </select>
          {suggested && <span className="field-hint">{suggested}</span>}
          {/* The Copy a style page (Phase 16). A structure saved there comes
              back through Home's composer with the format already chosen. */}
          <button type="button" className="btn btn-ghost btn-sm field-link"
                  onClick={onCopyStyle}>
            <Icon name="film" size={12} /> New format from a reference…
          </button>
        </label>

        <label className="field">
          <span className="field-label">Aspect ratio</span>
          <select className="input" value={ratio} onChange={e => setRatio(e.target.value)}>
            {['9:16', '4:5', '1:1', '16:9'].map(r => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>

        <label className="field">
          <span className="field-label">
            Target length
            {chosen && (
              <span className="field-hint">
                {' '}· this format spans {chosen.seconds[0]}–{chosen.seconds[1]}s
              </span>
            )}
          </span>
          <input
            className="input" type="number" min="3" max="90" step="1"
            value={seconds} onChange={e => setSeconds(e.target.value)}
          />
        </label>
      </div>

      {packs.length > 0 && (
        <label className="field" style={{ marginBottom: 18 }}>
          <span className="field-label">
            Trend pack
            <span className="field-hint"> · the cuts, the moves and the sound — never the structure or the copy</span>
          </span>
          <select className="input" value={pack} onChange={e => setPack(e.target.value)}>
            <option value="">— none: the format's own cuts —</option>
            {packs.map(p => <option key={p.id} value={p.id}>{p.label || p.id}</option>)}
          </select>
          {skin?.description && <span className="field-hint">{skin.description}</span>}
        </label>
      )}

      {skin?.bed && !skin.rights_confirmed && (
        <div className="warn-banner">
          <Icon name="alert" size={16} />
          <span>
            <strong>{skin.label || skin.id}</strong> plays a sound bed that is not cleared for
            export. Trending audio is usually licensed for in-app use only — the video will
            carry a rights error until the pack's <code>pack.json</code> says
            {' '}<code>"rights_confirmed": true</code>. The clean answer is to deliver without
            it and add the sound in-app.
          </span>
        </div>
      )}
      {skin?.ip && (
        <div className="warn-banner">
          <Icon name="alert" size={16} />
          <span>
            <strong>{skin.label || skin.id}</strong> is built on a recognisable character or
            property. Get the client's legal sign-off before this goes out under their name.
          </span>
        </div>
      )}

      {kit && !kit.rights_confirmed && (
        <div className="warn-banner">
          <Icon name="alert" size={16} />
          <span>
            <strong>{kit.name || kit.slug}</strong> has no rights affirmation. Add
            {' '}<code>"rights_confirmed": true</code> to its <code>brand.json</code> once the
            client has confirmed they own or are licensed for these assets — until then
            the video is not deliverable.
          </span>
        </div>
      )}

      {chosen?.description && <p className="muted-note">{chosen.description}</p>}

      <div className="divider" />

      {(chosen?.roles || []).map(role => {
        const optional = role.min === 0
        if (optional && !added[role.id]) {
          return (
            <button
              key={role.id} className="role-add"
              onClick={() => setAdded(a => ({ ...a, [role.id]: true }))}
            >
              <Icon name="plus" size={13} />
              Add a <strong>{role.id.replace(/_/g, ' ')}</strong> beat
              <span className="field-hint"> · optional in this format</span>
            </button>
          )
        }
        return (
          <section key={role.id} className="role-block">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <h3 className="role-title">{role.id.replace(/_/g, ' ')}</h3>
              <div className="row" style={{ gap: 8 }}>
                <span className="badge badge-muted">
                  {role.min === role.max
                    ? `${role.min} beat${role.min === 1 ? '' : 's'}`
                    : `up to ${role.max} beats`}
                </span>
                {optional && (
                  <button
                    className="btn btn-ghost btn-sm"
                    onClick={() => setAdded(a => ({ ...a, [role.id]: false }))}
                  >
                    <Icon name="x" size={12} />
                  </button>
                )}
              </div>
            </div>

            {Array.from({ length: blockCount(role) }, (_, i) => {
              const block = (copy[role.id] || [])[i] || {}
              const shape = shapeOf(role, i)
              const entry = spec(shape)
              const needs = entry?.needs || []
              const extras = (entry?.slots || []).filter(s => !needs.includes(s))
              const showExtras = open[key(role.id, i)]
              return (
                <div key={i} className={role.max > 1 ? 'role-repeat' : ''}>
                  {role.max > 1 && (
                    <div className="role-index">
                      {role.id} #{i + 1}
                      {i >= role.min && <span className="field-hint"> · leave blank to skip</span>}
                    </div>
                  )}

                  {role.templates.length > 1 && (
                    <div className="shape-row">
                      {role.templates.map(tid => (
                        <button
                          key={tid}
                          className={`shape-chip ${tid === shape ? 'active' : ''}`}
                          onClick={() => setShape(role, i, tid)}
                        >
                          {spec(tid)?.label || tid}
                        </button>
                      ))}
                    </div>
                  )}

                  <div className="col" style={{ gap: 8 }}>
                    {needs.map(slot => (
                      <Field
                        key={slot} slot={slot} value={block[slot] || ''}
                        example={entry?.example?.[slot]}
                        onChange={v => setSlot(role.id, i, slot, v)}
                      />
                    ))}

                    {showExtras && extras.map(slot => (
                      <Field
                        key={slot} slot={slot} value={block[slot] || ''}
                        example={entry?.example?.[slot]} optional
                        onChange={v => setSlot(role.id, i, slot, v)}
                      />
                    ))}

                    <Field
                      slot="say" value={block.say || ''} optional
                      label="spoken line"
                      example="What the voice says over this beat"
                      onChange={v => setSlot(role.id, i, 'say', v)}
                    />

                    {extras.length > 0 && (
                      <button
                        className="disclosure"
                        onClick={() => setOpen(o => ({ ...o, [key(role.id, i)]: !showExtras }))}
                      >
                        <Icon name={showExtras ? 'chevronD' : 'chevronR'} size={12} />
                        {showExtras ? 'Fewer' : `${extras.length} more`}
                        {!showExtras && <span className="field-hint"> · {extras.join(', ').replace(/_/g, ' ')}</span>}
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </section>
        )
      })}

      <div className="divider" />

      <button className="btn btn-primary btn-lg btn-full" onClick={run} disabled={casting || missing.length > 0}>
        {casting ? <><div className="spinner" />Casting…</> : <><Icon name="sparkles" size={16} />Cast this brief</>}
      </button>
      {missing.length > 0 && (
        <p className="muted-note" style={{ textAlign: 'center', marginTop: 10 }}>
          Still needs copy for <strong>{missing.join(', ')}</strong> — a beat with an empty
          {' '}required slot renders as a blank card.
        </p>
      )}

    </div>
  )
}

/**
 * One slot. `items` is the library's only multi-value slot, so it is a textarea
 * split on newlines rather than a list widget built for one template.
 */
function Field({ slot, value, example, optional, onChange, label: named }) {
  const placeholder = Array.isArray(example) ? example.join('\n') : (example || '')
  const label = named || slot.replace(/_/g, ' ')
  const props = {
    value,
    placeholder,
    onChange: e => onChange(e.target.value),
  }
  return (
    <label className="field">
      <span className="field-label">
        {label}
        {optional && <span className="field-hint"> · optional</span>}
        {slot === 'items' && <span className="field-hint"> · one per line</span>}
      </span>
      {slot === 'items'
        ? <textarea className="textarea" rows={4} style={{ minHeight: 88 }} {...props} />
        : <input className="input" {...props} />}
    </label>
  )
}
