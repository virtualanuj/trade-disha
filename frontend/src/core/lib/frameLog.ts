import type { Frame, WireFrame } from '../api/types'
import type { FrameLine } from './modules'

/**
 * A string's UTF-8 length: what a text frame weighs on the wire. Counted, not encoded, so
 * nothing is allocated per frame; the frames carry ₹, − and ·, which are 2 to 3 bytes.
 */
export function utf8Bytes(text: string): number {
  let n = 0
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i)
    if (c < 0x80) n += 1
    else if (c < 0x800) n += 2
    else if (c >= 0xd800 && c <= 0xdbff && i + 1 < text.length) {
      n += 4 // a surrogate pair: one character outside the BMP
      i++
    } else n += 3
  }
  return n
}

/** How many of the main socket's frames are kept for the Live Feeds drawer. */
export const FRAME_LOG_MAX = 500

export interface LoggedFrame {
  /** increasing from page load: a stable row key */
  seq: number
  /** when the page received it (wall clock) */
  recvAt: number
  type: string
  /** the frame's size as sent, in UTF-8 bytes (`utf8Bytes`) */
  bytes: number
  frame: WireFrame
  /** who reads it: 'core', or the module that owns its type */
  owner: string
  /** the owner's line on what it carries; absent: core's */
  line?: FrameLine | undefined
}

/**
 * The newest frames the page's main socket received, for the Live Feeds drawer's Sent to browser
 * tab. Kept outside the store so recording one re-renders nothing; the tab subscribes.
 */
export class FrameLog {
  private items: LoggedFrame[] = []
  private seq = 0
  private readonly subs = new Set<() => void>()

  constructor(readonly max = FRAME_LOG_MAX) {}

  /** keeps the frame, dropping the oldest past `max`, and tells every subscriber */
  record(frame: WireFrame, bytes: number, recvAt = Date.now(), owner = 'core', line?: FrameLine) {
    this.seq += 1
    this.items.push({ seq: this.seq, recvAt, type: frame.type, bytes, frame, owner, line })
    if (this.items.length > this.max) this.items.shift()
    for (const fn of this.subs) fn()
  }

  /** newest first */
  list(): LoggedFrame[] {
    return [...this.items].reverse()
  }

  subscribe(fn: () => void): () => void {
    this.subs.add(fn)
    return () => {
      this.subs.delete(fn)
    }
  }
}

export const frameLog = new FrameLog()

/** a field that may be null or missing: a dash, not "null" (the modules' lines use it too) */
export function num(v: unknown): string {
  return typeof v === 'number' ? String(v) : '—'
}

/** One line on what a logged frame carries, for its row: its owner's, else core's. */
export function summarize(f: Pick<LoggedFrame, 'frame' | 'line'>): string {
  return f.line ? f.line(f.frame) : coreLine(f.frame as Frame)
}

/** core's line for a frame; a frame of an unknown type is described by its keys */
function coreLine(frame: Frame): string {
  switch (frame.type) {
    case 'hello':
      return `${frame.payload.health.modules.join(', ') || 'no markets'} · ${String(frame.payload.signals_active.length)} live signals`
    case 'bias':
      return `${frame.payload.bias.index} ${frame.payload.bias.label} ${frame.payload.bias.bias.toFixed(2)}`
    case 'signal':
      return `${frame.payload.signal.index} ${frame.payload.signal.direction} ${frame.payload.signal.trading_symbol}`
    case 'chart_bar':
      return `${frame.payload.name} ${frame.payload.interval} ${frame.payload.role} close ${String(frame.payload.candle.c)}`
    case 'chart_forming':
      return `${String(frame.payload.bars.length)} open bars`
    case 'signal_live':
      return `${String(frame.payload.signals.length)} signals`
    case 'quotes':
      return frame.payload.map((q) => `${q.name} ${num(q.ltp)}`).join(' · ')
    case 'disclaimer':
      return `${frame.payload.day} ${frame.payload.accepted ? 'accepted' : 'not accepted'}`
    case 'pong':
      return ''
    default:
      return describe(frame.payload)
  }
}

/** a frame type with no line of its own: an array's length, or an object's first five keys */
export function describe(payload: unknown): string {
  if (Array.isArray(payload)) return `${String(payload.length)} items`
  if (payload === null || typeof payload !== 'object') return String(payload)
  const keys = Object.keys(payload)
  const shown = keys.slice(0, 5).join(', ')
  return keys.length > 5 ? `${shown}, …` : shown
}
