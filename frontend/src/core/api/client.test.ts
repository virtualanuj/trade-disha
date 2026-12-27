import { stubFetch } from '../test/fetch'
import {
  ConfigRejected,
  fetchChart,
  fetchFeedEvents,
  fetchLogs,
  fetchMetrics,
  fetchUsage,
  getConfigVersion,
  postClientLatency,
  postJson,
  pruneTicks,
  Refused,
  revertConfigVersion,
  saveParameters,
  setFactor,
} from './client'

/** what a rejected promise was rejected with */
const reason = (p: Promise<unknown>): Promise<unknown> =>
  p.then(
    () => {
      throw new Error('it was not refused')
    },
    (e: unknown) => e,
  )

describe('a read', () => {
  it('gives the answer, and an error naming the path and status when there is none', async () => {
    const asked = stubFetch({ hops: {} })
    expect(await fetchMetrics()).toEqual({ hops: {} })
    expect(asked).toEqual([{ method: 'GET', path: '/api/metrics' }])
    stubFetch({}, 503)
    await expect(fetchMetrics()).rejects.toThrow('/api/metrics 503')
  })

  it("fails with the server's own reason when it gives one", async () => {
    stubFetch({ detail: 'no chart for XYZ' }, 404)
    await expect(fetchChart('XYZ', '1m')).rejects.toThrow(/^no chart for XYZ$/)
  })

  it('stops when its caller no longer wants it', async () => {
    stubFetch()
    await expect(fetchChart('NIFTY', '1m', AbortSignal.abort())).rejects.toThrow('aborted')
  })

  it('asks for a chart by name and interval', async () => {
    const asked = stubFetch()
    await fetchChart('M&M', '30s')
    expect(asked[0]?.path).toBe('/api/chart/M%26M?interval=30s')
  })
})

describe('a change', () => {
  it("is refused with the server's own reason", async () => {
    stubFetch({ detail: 'the feed is not live' }, 409)
    const e = await reason(postJson('/api/x'))
    expect(e).toBeInstanceOf(Refused)
    expect(e).toHaveProperty('message', 'the feed is not live')
  })

  it.each([
    ['a list of field errors', { detail: [{ loc: ['body'], msg: 'bad' }] }],
    ['a page, not JSON', '<html>Internal Server Error</html>'],
  ])('is refused with the status when the answer is %s', async (_, answer) => {
    stubFetch(answer, 500)
    const e = await reason(postJson('/api/x'))
    expect(e).toBeInstanceOf(Refused)
    expect(e).toHaveProperty('message', 'request failed (500)')
  })
})

describe('the parameters', () => {
  it('are saved with their tag', async () => {
    const asked = stubFetch({ version: 8 })
    const params = { nse: { bias: { entry_threshold: 0.4 } } }
    expect(await saveParameters('tighter', params)).toEqual({ version: 8 })
    expect(asked).toEqual([
      { method: 'PUT', path: '/api/parameters', body: { tag: 'tighter', params } },
    ])
  })

  it.each([
    [
      "the app's own, by field",
      [{ field: 'nse.bias.entry_threshold', message: 'must be below 1' }],
      [{ field: 'nse.bias.entry_threshold', message: 'must be below 1' }],
    ],
    [
      "FastAPI's, about the request",
      [{ loc: ['body', 'tag'], msg: 'Field required', type: 'missing' }],
      [{ field: '<request>', message: 'Field required' }],
    ],
    ['plain text', 'no such version', [{ field: '<request>', message: 'no such version' }]],
  ])('are refused with each reason: %s', async (_, detail, errors) => {
    stubFetch({ detail }, 422)
    const e = await reason(saveParameters('x', {}))
    expect(e).toBeInstanceOf(ConfigRejected)
    expect(e).toHaveProperty('errors', errors)
  })

  it('fail as an error, not as a refusal, when the server does', async () => {
    stubFetch({}, 500)
    const e = await reason(saveParameters('x', {}))
    expect(e).not.toBeInstanceOf(ConfigRejected)
    expect(e).toHaveProperty('message', '/api/parameters 500')
  })

  it("fail with the server's reason when it is not about a field", async () => {
    stubFetch({ detail: "accept today's disclaimer first" }, 403)
    const e = await reason(saveParameters('x', {}))
    expect(e).not.toBeInstanceOf(ConfigRejected)
    expect(e).toHaveProperty('message', "accept today's disclaimer first")
  })

  it('go back to a version, the shared settings only when asked', async () => {
    const asked = stubFetch()
    await revertConfigVersion(5)
    await revertConfigVersion(5, 'as on Monday', true)
    const path = '/api/parameters/versions/5/revert'
    expect(asked).toEqual([
      { method: 'POST', path, body: { shared: false } },
      { method: 'POST', path, body: { tag: 'as on Monday', shared: true } },
    ])
  })

  it('have one switch per factor of an index or a metal', async () => {
    const asked = stubFetch()
    await setFactor('NIFTY', 'pcr', false)
    expect(asked).toEqual([
      { method: 'PUT', path: '/api/parameters/factors/NIFTY/pcr', body: { enabled: false } },
    ])
  })

  it('of one version are fetched once, and again only after a failure', async () => {
    stubFetch({}, 500)
    await expect(getConfigVersion(901)).rejects.toThrow('/api/parameters/versions/901 500')
    const asked = stubFetch({ version: 901 })
    expect(await getConfigVersion(901)).toEqual({ version: 901 })
    expect(await getConfigVersion(901)).toEqual({ version: 901 })
    expect(asked).toHaveLength(1)
  })
})

describe('the raw ticks', () => {
  it('are counted for a day and for the stores chosen', async () => {
    const asked = stubFetch()
    await fetchUsage()
    await fetchUsage('2026-11-12', undefined, ['nse', 'bullion'])
    expect(asked.map((a) => a.path)).toEqual([
      '/api/data/usage',
      '/api/data/usage?until_date=2026-11-12&stores=nse&stores=bullion',
    ])
  })

  it('are deleted up to a day, from the stores chosen', async () => {
    const asked = stubFetch()
    await pruneTicks('2026-11-12', ['nse'])
    expect(asked).toEqual([
      {
        method: 'POST',
        path: '/api/data/prune-ticks',
        body: { until_date: '2026-11-12', stores: ['nse'] },
      },
    ])
  })
})

it("posts the page's latency samples, whatever the answer", async () => {
  const samples = { out_to_recv_ms: [3], recv_to_paint_ms: [9] }
  const none = { out_to_recv_ms: [], recv_to_paint_ms: [] }
  const body = {
    ...samples,
    shares: { out_to_recv_ms: [], recv_to_paint_ms: [] },
    mcx: none,
    spot: none,
  }
  const asked = stubFetch('', 500)
  await postClientLatency(body)
  expect(asked).toEqual([{ method: 'POST', path: '/api/metrics/client', body }])
})

describe('the logs queries', () => {
  it("asks for this app's log unless All apps, and a package only when one is chosen", async () => {
    const asked = stubFetch({ path: '', entries: [], more: false })
    await fetchLogs({ level: 'WARNING', q: ' gap ', pkg: '', allApps: false })
    await fetchLogs({ level: 'INFO', q: '', pkg: 'upstox', allApps: true })
    expect(asked.map((a) => a.path)).toEqual([
      '/api/logs?level=WARNING&limit=200&q=gap',
      '/api/logs?level=INFO&limit=200&pkg=upstox&all_apps=true',
    ])
  })

  it("asks for this app's feed events unless All apps", async () => {
    const asked = stubFetch([])
    await fetchFeedEvents(true, false)
    await fetchFeedEvents(false, true)
    expect(asked.map((a) => a.path)).toEqual([
      '/api/logs/feed-events?problems=true',
      '/api/logs/feed-events?problems=false&all_apps=true',
    ])
  })
})
