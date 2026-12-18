import { fetchFeedEvents, fetchLogs } from './client'

function stubFetch(body: unknown): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(() => Promise.resolve(new Response(JSON.stringify(body))))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function path(fetchMock: ReturnType<typeof vi.fn>): string {
  const [url] = fetchMock.mock.lastCall as [string]
  return url
}

describe('the logs queries (E77.9c)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it("asks for this app's log unless All apps, and a package only when one is chosen", async () => {
    const f = stubFetch({ path: '', entries: [], more: false })
    await fetchLogs({ level: 'WARNING', q: ' gap ', pkg: '', allApps: false })
    expect(path(f)).toBe('/api/logs?level=WARNING&limit=200&q=gap')
    await fetchLogs({ level: 'INFO', q: '', pkg: 'upstox', allApps: true })
    expect(path(f)).toBe('/api/logs?level=INFO&limit=200&pkg=upstox&all_apps=true')
  })

  it("asks for this app's feed events unless All apps", async () => {
    const f = stubFetch([])
    await fetchFeedEvents(true, false)
    expect(path(f)).toBe('/api/logs/feed-events?problems=true')
    await fetchFeedEvents(false, true)
    expect(path(f)).toBe('/api/logs/feed-events?problems=false&all_apps=true')
  })
})
