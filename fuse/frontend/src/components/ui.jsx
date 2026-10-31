import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import Icon from './Icon'

/**
 * Grows a textarea to fit its text, so a script reads on the page instead of
 * through a small inner scrollbar. Put the returned ref on a textarea with the
 * `auto-grow` class. It fits on every render, not on value changes, because a
 * textarea can remount with the same text (ScriptReview's loading state); wrapping
 * depends on width, so a window resize re-fits too.
 */
export function useAutoGrow() {
  const ref = useRef(null)
  const fit = () => {
    const el = ref.current
    if (!el) return
    // height:auto briefly shortens the page, which would clamp the scroll position
    const y = window.scrollY
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`
    window.scrollTo(window.scrollX, y)
  }
  useLayoutEffect(fit)
  useEffect(() => {
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])
  return ref
}

/**
 * A drop zone that is also a button: drag files onto it, click it, or focus it
 * and press Enter/Space. Every upload in the app goes through this one control,
 * so "how do I add a file" has one answer everywhere.
 */
export function DropZone({ accept, multiple = false, onFiles, title, hint, icon = 'upload',
                           compact = false, busy = false, disabled = false, id }) {
  const input = useRef(null)
  const [dragging, setDragging] = useState(false)
  const depth = useRef(0)   // dragenter/leave fire for every child; count them

  const take = (list) => {
    const files = Array.from(list || [])
    if (!files.length || busy || disabled) return
    onFiles(multiple ? files : files.slice(0, 1))
  }

  return (
    <button
      type="button"
      id={id}
      className={`dropzone ${compact ? 'compact' : ''} ${dragging ? 'dragging' : ''} ${busy ? 'busy' : ''}`}
      onClick={() => !busy && !disabled && input.current?.click()}
      onDragEnter={e => { e.preventDefault(); depth.current++; setDragging(true) }}
      onDragOver={e => e.preventDefault()}
      onDragLeave={() => { depth.current = Math.max(0, depth.current - 1); if (!depth.current) setDragging(false) }}
      onDrop={e => { e.preventDefault(); depth.current = 0; setDragging(false); take(e.dataTransfer.files) }}
      disabled={disabled}
      aria-busy={busy}
    >
      <span className="dropzone-icon">
        {busy ? <span className="spinner" /> : <Icon name={icon} size={18} />}
      </span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span className="dropzone-title">
          {dragging ? 'Drop to add' : title}
        </span>
        {hint && <span className="dropzone-hint">{hint}</span>}
      </span>
      <input
        ref={input}
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        onChange={e => { take(e.target.files); e.target.value = '' }}
      />
    </button>
  )
}

/** 2-4 mutually exclusive options. `options` is [{ id, label, icon? }]. */
export function Segmented({ options, value, onChange, label }) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map(o => (
        <button
          key={String(o.id)}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          className={value === o.id ? 'on' : ''}
          onClick={() => onChange(o.id)}
          title={o.title}
        >
          {o.icon && <Icon name={o.icon} size={13} />}{o.label}
        </button>
      ))}
    </div>
  )
}

export function Switch({ checked, onChange, children, id }) {
  return (
    <label className="switch" htmlFor={id}>
      <input id={id} type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
      <span className="switch-track" />
      <span>{children}</span>
    </label>
  )
}

export const fmtTime = (s) => {
  if (s == null || isNaN(s)) return '–'
  const m = Math.floor(s / 60)
  const sec = Math.floor(s % 60)
  return `${m}:${String(sec).padStart(2, '0')}`
}

export const fmtSecs = (s) => (s == null ? '–' : s < 10 ? `${s.toFixed(1)}s` : `${Math.round(s)}s`)
