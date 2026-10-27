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

// Your own photos and clips as the background. Upload answers with the whole
// list plus per-file `errors`, so one bad file never sinks the batch.
export const listMedia   = (jobId) => get(`/video/media/${encodeURIComponent(jobId)}`)
export const uploadMedia = (jobId, files, onProgress) => {
  const fd = new FormData()
  fd.append('job_id', jobId)
  for (const f of files) fd.append('files', f)
  return postFormWithProgress('/video/media/upload', fd, onProgress)
}
export const removeMedia = (jobId, id) =>
  send('DELETE', `/video/media/${encodeURIComponent(jobId)}/${encodeURIComponent(id)}`)
export const buildMediaBackground = (jobId, duration, items, fit = 'cover', kenBurns = true) =>
  post('/video/media/build', { job_id: jobId, duration, items, fit, ken_burns: kenBurns })

// ── Music bed (one per job; level + ducking are render options) ─────────────
export const getMusic    = (jobId) => get(`/audio/music/${encodeURIComponent(jobId)}`)
export const uploadMusic = (jobId, file) => {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('job_id', jobId)
  return postForm('/audio/music', fd)
}
export const removeMusic = (jobId) => send('DELETE', `/audio/music/${encodeURIComponent(jobId)}`)

// ── Compose ──────────────────────────────────────────────────────────────────
// `music` is { enabled, volume, duck } or null. Studio and caption jobs share
// every call below; for a caption job `duration` is ignored (the video has one).
export const renderFinal = (jobId, captionStyle, duration, captionOptions = null, music = null) =>
  post('/compose/render', { job_id: jobId, caption_style: captionStyle, duration, caption_options: captionOptions, music })
export const renderClean = (jobId, duration, music = null) =>
  post('/compose/clean', { job_id: jobId, duration, music })
export const renderCaptionOverlay = (jobId, captionStyle, duration, captionOptions = null) =>
  post('/compose/overlay', { job_id: jobId, caption_style: captionStyle, duration, caption_options: captionOptions })
export const renderPreview = (jobId, captionStyle, duration, captionOptions = null, music = null, at = null) =>
  post('/compose/preview', { job_id: jobId, caption_style: captionStyle, duration, caption_options: captionOptions, music, at })
// A plain URL so an <a download> fetches it — no blob juggling.
export const captionFileUrl = (jobId, fmt, style, opts = {}, duration = null) => {
  const q = new URLSearchParams({ style, position: opts.position || 'bottom', size: opts.size || 'normal',
                                  uppercase: String(fmt === 'ass' ? opts.uppercase !== false : false) })
  if (opts.highlight) q.set('highlight', opts.highlight)
  if (duration != null) q.set('duration', String(duration))
  return `${BASE}/compose/${encodeURIComponent(jobId)}/captions.${fmt}?${q}`
}

// ── Caption a video you already have ─────────────────────────────────────────
export const uploadCaptionVideo = (file, onProgress) => {
  const fd = new FormData()
  fd.append('file', file)
  return postFormWithProgress('/captions/upload', fd, onProgress)
}
export const getCaptionJob     = (jobId) => get(`/captions/${encodeURIComponent(jobId)}`)
export const transcribeCaptionJob = (jobId, language = 'auto') =>
  post(`/captions/${encodeURIComponent(jobId)}/transcribe`, { language })
export const saveTranscript    = (jobId, text) =>
  post(`/captions/${encodeURIComponent(jobId)}/transcript`, { text })

// Upload with real byte progress — fetch() cannot report upload progress, and
// a 300 MB video with a frozen spinner reads as a hang.
export function postFormWithProgress(path, formData, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${BASE}${path}`)
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total) }
    xhr.onload = () => {
      let body = {}
      try { body = JSON.parse(xhr.responseText) } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body)
      else reject(new Error(body.detail || `Request failed: ${xhr.status}`))
    }
    xhr.onerror = () => reject(new Error('Upload failed — is the backend running?'))
    xhr.send(formData)
  })
}

// DELETE and PATCH with the same error handling as post()/get().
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
