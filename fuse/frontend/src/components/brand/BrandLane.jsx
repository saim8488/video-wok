import { useState, useEffect } from 'react'
import BrandHome   from './BrandHome'
import BrandKits   from './BrandKits'
import BrandVideos from './BrandVideos'
import BrandBrief  from './BrandBrief'
import Workspace   from './Workspace'
import Editor      from './Editor'
import BrandExport from './BrandExport'
import BrandLibrary from './BrandLibrary'
import CopyStyle   from './CopyStyle'
import Overlay     from './Overlay'
import * as api    from '../../lib/api'
import './studio.css'

/**
 * The Brand Studio: pages you go to, and one open video (Phase 13).
 *
 * It was a three-step wizard, and a wizard hides everything that is not the
 * next step. Now Home, Videos and Brands are places, and the open video's three
 * views — Directions, Editor, Export — are a group of their own in the sidebar
 * (`BrandNav`). Everything the wizard had is still here and still reached the
 * same way from inside a video: the options are Directions (Phase 14) and the
 * editor is the storyboard editor (Phase 15), which carries every control the
 * Phase 5 light table and loupe had.
 *
 * Still deliberately its own container rather than branches in `App.jsx`: the
 * two lanes share a shell and nothing else. The job state is never patched
 * locally — every mutating call answers with the whole document's state.
 */
export default function BrandLane({ page, setPage, brand, setBrand, sheet, setSheet, state, setState,
                                    onKitsChanged }) {
  const [vocab,  setVocab]  = useState(null)
  const [assets, setAssets] = useState([])
  // What the library or Copy a style handed to Home's composer: a format, a
  // trend, or a structure copied from a reel. A new object each time, so the
  // same pick twice still lands.
  const [preset, setPreset] = useState(null)
  const [error,  setError]  = useState('')
  // An open overlay (an image on the client's own video). Not a timeline job,
  // so it is not `state`: the sidebar's Directions/Editor/Export do not apply.
  const [overlay, setOverlay] = useState(null)       // { state, notes }

  useEffect(() => {
    let live = true
    api.getBrandVocabulary().then(v => live && setVocab(v)).catch(() => {})
    return () => { live = false }
  }, [])

  // A resumed session carries a snapshot; the document lives on the server and
  // may have moved since, so the job is refetched. A job whose folder is gone
  // drops back to Home rather than showing beats that exist nowhere.
  useEffect(() => {
    if (!state?.job_id) return
    let live = true
    api.getBrandJob(state.job_id)
      .then(fresh => live && setState(fresh))
      .catch(() => { if (live) { setState(null); setPage('home') } })
    return () => { live = false }
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  // The open video's kit drives the rail and the inspector's backdrop tiles.
  useEffect(() => {
    const slug = state?.brand
    if (!slug) { setAssets([]); return }
    let live = true
    api.getBrandKit(slug)
      .then(k => live && setAssets(k.assets_detail || []))
      .catch(() => live && setAssets([]))
    return () => { live = false }
  }, [state?.brand])

  const onCast = (next, brief) => {
    setSheet(brief)
    setState(next)
    onKitsChanged()          // the sidebar's video count just went up by one
    // A fresh cast lands on the directions: the first question after a brief is
    // "is this the right shape", which is a question about several castings.
    setPage('directions')
  }

  const openOverlay = (next, notes = []) => {
    setOverlay({ state: next, notes })
    onKitsChanged()          // a new video in the list, and maybe a new clip in the kit
    setPage('overlay')
  }

  const openJob = async (jobId) => {
    setError('')
    if (String(jobId).startsWith('ov-')) {
      try { openOverlay(await api.getOverlay(jobId)) } catch (e) { setError(e.message) }
      return
    }
    try {
      const next = await api.getBrandJob(jobId)
      setState(next); setPage('editor')
    } catch (e) { setError(e.message) }
  }

  const onState = (next) => setState(next)
  // Home, with a format or a trend already chosen on its chips. Picks add up —
  // a format from Formats, then a trend from Trends — because Home is remounted
  // on every visit and would otherwise keep only the last one. A new format
  // replaces where the old one came from.
  const useInHome = (pick) => {
    setPreset(prev => ({ ...(prev || {}), ...(pick.format ? { via: undefined } : {}), ...pick }))
    setPage('home')
  }

  const needsVideo = (['directions', 'editor', 'export'].includes(page) && !state)
    || (page === 'overlay' && !overlay)
  const view = needsVideo ? 'home' : page

  return (
    <>
      {error && <div className="error-banner" style={{ marginBottom: 16 }}><span>{error}</span></div>}

      {view === 'home' && (
        <BrandHome
          brand={brand} vocab={vocab} preset={preset}
          onCast={onCast} onOpenJob={openJob} onGo={setPage}
          onWrite={(brief) => { setSheet({ ...brief }); setPage('brief') }}
          onCopyStyle={() => setPage('copy')}
          onOverlay={openOverlay}
        />
      )}
      {view === 'overlay' && (
        <Overlay key={overlay.state.id} initial={overlay.state} notes={overlay.notes}
                 onHome={() => setPage('home')} onVideos={() => setPage('videos')} />
      )}
      {view === 'videos' && <BrandVideos brand={brand} onOpen={openJob} />}
      {view === 'brands' && (
        <BrandKits brand={brand} setBrand={setBrand} vocab={vocab}
                   onKitsChanged={onKitsChanged} onMakeVideo={() => setPage('home')} />
      )}
      {view === 'brief' && (
        <BrandBrief key={JSON.stringify([sheet?.brand, sheet?.format, sheet?.pack, !!sheet?.fromSheet])}
                    initial={{ brand, ...(sheet || {}) }} onCast={onCast} onCopyStyle={() => setPage('copy')} />
      )}
      {view === 'directions' && (
        <Workspace
          state={state} setState={onState} assets={assets} vocab={vocab}
          onOpenEditor={() => setPage('editor')} onBack={() => setPage('brief')}
        />
      )}
      {view === 'editor' && (
        <Editor
          state={state} setState={onState} vocab={vocab} assets={assets}
          onRender={() => setPage('export')} onBack={() => setPage('directions')}
          backLabel="Directions"
        />
      )}
      {view === 'export' && <BrandExport state={state} onBack={() => setPage('editor')} />}
      {(view === 'formats' || view === 'trends') && (
        <BrandLibrary
          key={view} kind={view === 'formats' ? 'formats' : 'packs'} state={state}
          onUse={useInHome} onCopyStyle={() => setPage('copy')}
          onRestyled={(next) => { setState(next); setPage('editor') }}
        />
      )}
      {view === 'copy' && (
        // A copied structure goes straight into the composer as its format: the
        // next thing somebody who copied a style wants is to use it.
        <CopyStyle vocab={vocab} onSaved={(id) => useInHome({ format: id, via: 'reference' })}
                   onFormats={() => setPage('formats')} />
      )}
    </>
  )
}
