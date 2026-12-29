/* A fake `fetch` for the tests of the REST calls: what was asked, and one canned answer. */
import { onTestFinished } from 'vitest'

export interface Asked {
  method: string
  path: string
  /** the JSON sent; a body sent without its content type stays the text FastAPI would see */
  body?: unknown
}

/** the answer of a server that never answers: only what was asked counts */
export const NEVER = Symbol('never answers')

/**
 * Answers every call of this test with `answer` (a string as it is, anything else as JSON)
 * at `status`, and returns the calls, in order. An aborted call rejects, as the browser's does.
 * `byPath` gives the paths that have an answer of their own: the first whose key the path
 * ends with.
 */
export function stubFetch(
  answer: unknown = {},
  status = 200,
  byPath: Record<string, unknown> = {},
): Asked[] {
  const asked: Asked[] = []
  vi.stubGlobal('fetch', (path: string, init: RequestInit = {}) => {
    const typed = new Headers(init.headers).get('content-type') === 'application/json'
    const sent = init.body as string | undefined
    asked.push({
      method: init.method ?? 'GET',
      path,
      ...(sent === undefined ? {} : { body: typed ? (JSON.parse(sent) as unknown) : sent }),
    })
    if (init.signal?.aborted) return Promise.reject(new DOMException('aborted', 'AbortError'))
    if (answer === NEVER) return new Promise(() => undefined)
    const own = Object.keys(byPath).find((end) => path.endsWith(end))
    const body = own === undefined ? answer : byPath[own]
    const text = typeof body === 'string' ? body : JSON.stringify(body)
    return Promise.resolve(new Response(status === 204 ? null : text, { status }))
  })
  onTestFinished(() => {
    vi.unstubAllGlobals()
  })
  return asked
}
