const BASE = '/api'

async function post(path, body) {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

async function get(path) {
  const res = await fetch(`${BASE}${path}`)
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

// ── Script ───────────────────────────────────────────────────────────────────
export const generateScript = (topic, length = "60 seconds", tone = "documentary", jobId = null) =>
  post('/script/generate', { topic, length, tone, job_id: jobId })
export const validateScript = (script, length = "60 seconds") =>
  post('/script/validate', { script, length })
export const submitCustomScript = (script, length = "60 seconds") =>
  post('/script/custom', { script, length })

async function postForm(path, formData) {
  const res = await fetch(`${BASE}${path}`, { method: 'POST', body: formData })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

// ── Audio ────────────────────────────────────────────────────────────────────
export const getVoices  = ()                         => get('/audio/voices')
export const generateAudio = (jobId, script, voiceId, speed = 0.85) =>
  post('/audio/generate', { job_id: jobId, script, voice_id: voiceId, speed })
export const uploadVoice = (file, name, consent) => {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('name', name)
  fd.append('consent', consent)
  return postForm('/audio/upload-voice', fd)
}
export const saveVoiceTranscript = (voiceId, transcript) =>
  post('/audio/voice-transcript', { voice_id: voiceId, transcript })
export const deleteVoice = (voiceId) =>
  fetch(`${BASE}/audio/voices/${encodeURIComponent(voiceId)}`, { method: 'DELETE' }).then(r => {
    if (!r.ok) throw new Error(`Delete failed: ${r.status}`)
    return r.json()
  })
export const uploadNarration = (file, jobId) => {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('job_id', jobId)
  return postForm('/audio/upload-narration', fd)
}

// ── Align ────────────────────────────────────────────────────────────────────
export const runAlignment = (jobId, script) =>
  post('/align/run', { job_id: jobId, script })

// ── Video ────────────────────────────────────────────────────────────────────
export const getCategories  = ()                           => get('/video/categories')
export const getClips       = (category)                   => get(`/video/clips/${category}`)
export const usePresetVideo = (jobId, category, duration, clip = null)  =>
  post('/video/preset', { job_id: jobId, category, duration, clip })
export const generateKlingVideo = (jobId, videoPrompt, duration) =>
  post('/video/generate', { job_id: jobId, video_prompt: videoPrompt, duration })
export const getManimAvailability = ()                     => get('/video/manim/availability')
export const generateManimVideo = (jobId, script, duration) =>
  post('/video/manim', { job_id: jobId, script, duration })
export const generateAIImages = (jobId, script, duration, opts = {}) =>
  post('/video/ai-images', {
    job_id: jobId, script, duration,
    seed:      opts.seed      ?? null,
    layout:    opts.layout    ?? 'images',
    ken_burns: opts.kenBurns  ?? true,
    category:  opts.category  ?? null,
    clip:      opts.clip      ?? null,
  })

// ── Compose ──────────────────────────────────────────────────────────────────
export const renderFinal = (jobId, captionStyle, duration, captionOptions = null) =>
  post('/compose/render', { job_id: jobId, caption_style: captionStyle, duration, caption_options: captionOptions })

// ── Brand lane ───────────────────────────────────────────────────────────────
// Every mutating call answers with the WHOLE job state rather than a delta: an
// edit to one beat's copy moves its layout, which can move the lint report and
// the total duration, and a UI patching its own model from a delta drifts from
// the document within a few edits.
export const getBrandVocabulary = ()      => get('/brand/vocabulary')
export const getBrandKits       = ()      => get('/brand/kits')
export const getBrandKit        = (slug)  => get(`/brand/kits/${encodeURIComponent(slug)}`)
export const getBrandFormats    = ()      => get('/brand/formats')
// Trend packs (Phase 11): the skin a video wears. Restyle is a reroll that holds
// the variant — only the cuts, the moves over stills, the band and the bed change.
export const getBrandPacks      = ()      => get('/brand/packs')
export const restyleBrandJob    = (jobId, pack) => post(`/brand/jobs/${jobId}/restyle`, { pack })
// Narration (Phase 12): voice the lines not on disk yet, then fit the beats to them.
export const voiceBrandJob      = (jobId, fit = true) => post(`/brand/jobs/${jobId}/voice`, { fit })
export const castBrandSheet     = (sheet) => post('/brand/cast', { sheet })
export const getBrandJob        = (jobId) => get(`/brand/jobs/${jobId}`)
export const editBrandBeats     = (jobId, edits) => post(`/brand/jobs/${jobId}/edit`, { edits })
export const lockBrandBeat      = (jobId, beat, locked) =>
  post(`/brand/jobs/${jobId}/lock`, { beat, locked })
export const rerollBrandJob     = (jobId) => post(`/brand/jobs/${jobId}/reroll`, {})
export const renderBrandJob     = (jobId) => post(`/brand/jobs/${jobId}/render`, {})
// Streamed, not stored — a scrub is dozens of frames and none of them is an
// artifact. The URL carries its own parameters so an <img> can drive it directly.
export const brandStillUrl = (jobId, beatId, at = 0.9, divisor = 2) =>
  `/api/brand/jobs/${jobId}/beats/${encodeURIComponent(beatId)}/still.png?at=${at}&divisor=${divisor}`

// A frame with a DRAFT mark on it, applied to nothing. A POST because the draft
// is a body rather than an identifier, and a blob rather than a URL for the same
// reason — an <img src> cannot carry one. The caller owns the object URL and has
// to revoke it, which is what the effect in `Loupe` does on every change.
//
// It exists because a drift correction is the one edit in this lane whose value
// cannot be read off a list: "0.1 to the left" means nothing until the badge
// moves. Seeing it must not be applying it, so the server renders a deep copy.
export async function brandMarkStill(jobId, beatId, mark, bg = null, at = 0.9, divisor = 2) {
  const res = await fetch(
    `${BASE}/brand/jobs/${jobId}/beats/${encodeURIComponent(beatId)}/mark_still.png`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mark, bg, at, divisor }) })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return URL.createObjectURL(await res.blob())
}

// The regions tagged on one of a kit's clips. Read from a sidecar beside the
// footage, so this is a file read rather than a tracking run — tagging is when
// the tracking happens.
export const getBrandTargets = (slug, assetId) =>
  get(`/brand/kits/${encodeURIComponent(slug)}/clips/${encodeURIComponent(assetId)}/targets`)

// A clip, unlike a still, IS an artifact: it is the same few seconds every time
// the loupe opens, so it is written to disk and this URL redirects to the file.
// That also gets range requests for free, which a streamed body would not — a
// <video> with no ranges cannot be scrubbed.
export const brandClipUrl = (jobId, beatId, profile = 'preview') =>
  `/api/brand/jobs/${jobId}/beats/${encodeURIComponent(beatId)}/clip.mp4?profile=${profile}`
// Every candidate for one choice on one beat, each already rendered. A GET
// because it changes nothing: the tiles come from private copies of the
// document, and picking one goes through the ordinary edit endpoint.
export const brandBeatOptions = (jobId, beatId, kind) =>
  get(`/brand/jobs/${jobId}/beats/${encodeURIComponent(beatId)}/options?kind=${kind}`)
// The whole video, small and fast. Its own files — a preview physically cannot
// land on the final render's, which is what makes it safe to press at any time.
export const previewBrandJob = (jobId, profile = 'preview') =>
  post(`/brand/jobs/${jobId}/preview`, { profile })

// The two places a model touches this lane. Both PROPOSE — the brief answers
// with a sheet the form fills itself from, and the critique answers with edits
// the operator accepts one at a time through the ordinary edit endpoint. Neither
// changes a document on its own.
// `format` may be '' — the model then picks the structure as well as writing the
// copy, and answers with `suggested` for the picker to show preselected. Still
// one call: the format is the brief with one more thing left open.
// `opts.overlay` (Home only) lets the reply be an overlay instead of a sheet: an
// image stuck to something in one of the kit's clips. It then answers
// `{ overlay: { clip, image, object, placement }, brand }` — names, never a box.
export const authorBrandBrief = (topic, format, brand, ratio, seconds, trendPack = '', narrate = false, opts = {}) =>
  post('/brand/author/brief', { topic, format, brand, ratio, seconds, trend_pack: trendPack, narrate,
                                overlay: !!opts.overlay, attached: opts.attached || '' })
export const critiqueBrandJob = (jobId) => post(`/brand/jobs/${jobId}/critique`, {})
export const setBrandDocument = (jobId, patch) => post(`/brand/jobs/${jobId}/document`, patch)
// Directions: the reroll shown N-up, on the axes switched on (Phase 14).
// Generating writes candidates under the job's `gallery/<key>/` and changes the
// document not at all — adopting is the only apply. `opts` is `{ axes }`, or
// `{ mode: 'subtle' | 'strong', base: <key> }` to vary around one card.
export const brandGallery = (jobId, count = 4, opts = {}) =>
  post(`/brand/jobs/${jobId}/gallery`, { count, ...opts })
export const adoptBrandCandidate = (jobId, key) =>
  post(`/brand/jobs/${jobId}/gallery/${key}/adopt`, {})
// Rendered on the first ask and kept, which is why this is a plain URL rather
// than a call: four contact sheets cost 1.3s and four preview renders 15.8s, so
// a candidate becomes a video when somebody hovers it. The key is the
// document's hash, so a cached clip is always this candidate's.
export const brandGalleryClipUrl = (jobId, key, profile = 'preview') =>
  `/api/brand/jobs/${jobId}/gallery/${key}/clip.mp4?profile=${profile}`

// Save this video's structure as a format every other client can be cast into.
// `dryRun` derives and writes nothing, which is what the panel shows before
// anybody commits — one endpoint rather than two, so the preview cannot describe
// a different format from the one that lands on disk. Answers with the
// derivation rather than with the job state: the document is untouched, so
// there is nothing for a caller to re-render.
export const saveBrandFormat = (jobId, slug, opts = {}) =>
  post(`/brand/jobs/${jobId}/save_format`, {
    slug,
    label:       opts.label       ?? '',
    description: opts.description ?? '',
    overwrite:   opts.overwrite   ?? false,
    dry_run:     opts.dryRun      ?? false,
  })

export const brandContactSheetUrl = (jobId, bust) =>
  `/api/brand/jobs/${jobId}/contact_sheet.png?v=${bust || 0}`

// ── Brand references (Phase 8) ──────────────────────────────────────────────
// A reel in, a draft format out. The upload is measured and then deleted on the
// server; everything after it works from the measurement.
export const uploadBrandReference = (file) => {
  const fd = new FormData()
  fd.append('file', file)
  return postForm('/brand/references', fd)
}
export const getBrandReference  = (refId) => get(`/brand/references/${refId}`)
export const readBrandReference = (refId, guidance = '') =>
  post(`/brand/references/${refId}/read`, { guidance })
// `labels` null derives from the labels stored with the reference. `dryRun`
// derives and writes nothing — the panel's live preview, down the same path
// saving takes.
export const deriveBrandReference = (refId, slug, opts = {}) =>
  post(`/brand/references/${refId}/derive`, {
    slug,
    labels:      opts.labels      ?? null,
    label:       opts.label       ?? '',
    description: opts.description ?? '',
    overwrite:   opts.overwrite   ?? false,
    dry_run:     opts.dryRun      ?? false,
  })

// ── Tagging a clip in the browser (Phase 7b) ────────────────────────────────
// A frame to draw on. The frame the decoder actually drew comes back in the
// `X-Frame` header, and that is the index a tag must start from — see
// `mark.still`. Fetched rather than put in an <img src> for exactly that header.
export async function brandClipFrame(slug, assetId, frame) {
  const res = await fetch(
    `${BASE}/brand/kits/${encodeURIComponent(slug)}/clips/${encodeURIComponent(assetId)}/frame.jpg?frame=${frame}`)
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return { url: URL.createObjectURL(await res.blob()), frame: Number(res.headers.get('X-Frame')) }
}
// The expensive call: decodes and tracks. A rejected target answers 200 with
// the reason in it — the tag was made and the reason is a thing to act on.
export const tagBrandTarget = (slug, assetId, body) =>
  post(`/brand/kits/${encodeURIComponent(slug)}/clips/${encodeURIComponent(assetId)}/targets`, body)
export const deleteBrandTarget = (slug, assetId, targetId) =>
  fetch(`${BASE}/brand/kits/${encodeURIComponent(slug)}/clips/${encodeURIComponent(assetId)}/targets/${encodeURIComponent(targetId)}`,
        { method: 'DELETE' }).then(r => {
    if (!r.ok) throw new Error(`Delete failed: ${r.status}`)
    return r.json()
  })
// Not cached server-side, so the bust is only for the browser: a re-tag under
// the same name must not show the old strip.
export const brandTrackStripUrl = (slug, assetId, targetId, bust = 0) =>
  `${BASE}/brand/kits/${encodeURIComponent(slug)}/clips/${encodeURIComponent(assetId)}/targets/${encodeURIComponent(targetId)}/track.jpg?v=${bust}`

// ── Brand Studio (Phase 13) ──────────────────────────────────────────────────
// Kit setup from the page, the Videos list and voice samples. A kit is still a
// folder on disk; these are the file-manager moves, and every one answers with
// the whole kit so the Brands page never patches its own copy.
async function send(method, path, body) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

const kitPath = (slug) => `/brand/kits/${encodeURIComponent(slug)}`
export const createBrandKit   = (name, slug = '') => post('/brand/kits', { name, slug })
export const patchBrandKit    = (slug, patch) => send('PATCH', kitPath(slug), patch)
export const uploadBrandAssets = (slug, files, role = '') => {
  const fd = new FormData()
  for (const f of files) fd.append('files', f)
  if (role) fd.append('role', role)
  return postForm(`${kitPath(slug)}/assets`, fd)
}
export const moveBrandAsset   = (slug, id, role) =>
  post(`${kitPath(slug)}/assets/${encodeURIComponent(id)}/move`, { role })
export const removeBrandAsset = (slug, id) =>
  send('DELETE', `${kitPath(slug)}/assets/${encodeURIComponent(id)}`)
export const listBrandJobs    = (limit = 60) => get(`/brand/jobs?limit=${limit}`)
export const getBrandVoices   = () => get('/brand/voices')
export const brandVoiceSample = (voice) => post(`/brand/voices/${encodeURIComponent(voice)}/sample`, {})

// Phase 16. The library: every format or pack as a card, cast against the sample
// brand once and kept. A clip is a plain URL like the gallery's — rendered on the
// first hover, then a 302 to the file.
export const getBrandLibrary      = (kind) => get(`/brand/library/${kind}`)
export const brandLibraryClipUrl  = (kind, slug) => `/api/brand/library/${kind}/${encodeURIComponent(slug)}/clip.mp4`
export const listBrandReferences  = (limit = 24) => get(`/brand/references?limit=${limit}`)
// Export: every ratio from the same document, each into its own folder. The plan
// is the posters and the report per ratio; the POST renders the ones asked for.
export const getBrandExportPlan   = (jobId) => get(`/brand/jobs/${jobId}/exports`)
export const exportBrandJob       = (jobId, ratios) => post(`/brand/jobs/${jobId}/exports`, { ratios })

// ── Overlays: an image stuck to something in the client's own video ──────────
// Not a timeline job. Every call answers with the whole overlay state.
const ovPath = (id) => `/brand/overlays/${encodeURIComponent(id)}`
export const createOverlay = (body) => post('/brand/overlays', body)
export const getOverlay    = (id) => get(ovPath(id))
export const patchOverlay  = (id, patch) => send('PATCH', ovPath(id), patch)
export const trackOverlay  = (id, body) => post(`${ovPath(id)}/track`, body)
export const renderOverlay = (id) => post(`${ovPath(id)}/render`, {})
// A frame to draw on or preview with. Fetched for its `X-Frame` header: the box
// is tracked from the frame the server drew, not the one the slider asked for.
export async function overlayFrame(id, frame, mark = true) {
  const res = await fetch(`${BASE}${ovPath(id)}/frame.jpg?frame=${frame}&mark=${mark}`)
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return { url: URL.createObjectURL(await res.blob()), frame: Number(res.headers.get('X-Frame')) }
}
export const removeOverlayBox = (id, index) => send('DELETE', `${ovPath(id)}/boxes/${index}`)
