import type { Frame } from '../api/types'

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

/** How many of the main socket's frames are kept for the Data drawer (enhancement 56). */
export const FRAME_LOG_MAX = 500

export interface LoggedFrame {
  /** increasing from page load: a stable row key */
  seq: number
  /** when the page received it (wall clock) */
  recvAt: number
  type: string
  /** the frame's size as sent, in UTF-8 bytes (`utf8Bytes`) */
  bytes: number
  frame: Frame
}

/**
 * The newest frames the page's main socket received, for the Data drawer's Sent to browser
 * tab. Kept outside the store so recording one re-renders nothing; the tab subscribes.
 */
export class FrameLog {
  private items: LoggedFrame[] = []
  private seq = 0
  private readonly subs = new Set<() => void>()

  constructor(readonly max = FRAME_LOG_MAX) {}

  /** keeps the frame, dropping the oldest past `max`, and tells every subscriber */
  record(frame: Frame, bytes: number, recvAt = Date.now()) {
    this.seq += 1
    this.items.push({ seq: this.seq, recvAt, type: frame.type, bytes, frame })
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

/** a field that may be null or missing: a dash, not "null" */
function num(v: unknown): string {
  return typeof v === 'number' ? String(v) : '—'
}

/** One line on what a frame carries, for its row. */
export function summarize(frame: Frame): string {
  switch (frame.type) {
    case 'hello':
      return `${String(frame.payload.instruments?.length ?? 0)} indices, ${String(frame.payload.chains?.length ?? 0)} chains, ${String(frame.payload.signals_active.length)} live signals`
    case 'tick':
      return `${frame.payload.index} spot ${num(frame.payload.spot_ltp)} · fut ${num(frame.payload.fut_ltp)}`
    case 'chain':
      return `${frame.payload.index} ${String(frame.payload.rows.length)} strikes · ATM ${String(frame.payload.atm)}`
    case 'candle':
      return `${frame.payload.index} ${frame.payload.role} close ${String(frame.payload.candle.c)}`
    case 'bias':
      return `${frame.payload.bias.index} ${frame.payload.bias.label} ${frame.payload.bias.bias.toFixed(2)}`
    case 'signal':
      return `${frame.payload.signal.index} ${frame.payload.signal.direction} ${frame.payload.signal.trading_symbol}`
    case 'flow':
      return `${frame.payload.index} score ${frame.payload.score?.toFixed(2) ?? '—'}`
    case 'chart_bar':
      return `${frame.payload.name} ${frame.payload.interval} ${frame.payload.role} close ${String(frame.payload.candle.c)}`
    case 'chart_forming':
      return `${String(frame.payload.bars.length)} open bars`
    case 'paper_trade':
      return `${String(frame.payload.trades.length)} trades`
    case 'signal_live':
      return `${String(frame.payload.signals.length)} signals`
    case 'stats':
      return frame.payload.index
    case 'quotes':
      return frame.payload.map((q) => `${q.name} ${num(q.ltp)}`).join(' · ')
    case 'pong':
      return ''
    default:
      return describe(frame.payload)
  }
}

/** a frame type with no line of its own: an array's length, or an object's first five keys */
function describe(payload: unknown): string {
  if (Array.isArray(payload)) return `${String(payload.length)} items`
  if (payload === null || typeof payload !== 'object') return String(payload)
  const keys = Object.keys(payload)
  const shown = keys.slice(0, 5).join(', ')
  return keys.length > 5 ? `${shown}, …` : shown
}
