import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchSupervisorSummary } from './supervisorService'

function mockFetch() {
  const fetchMock = vi.fn(async () => ({
    status: 200,
    ok: true,
    json: async () => ({ verified_supervisor_count: 2, coverage_status: 'verified_supervisors' }),
  }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchSupervisorSummary request sharing', () => {
  it('shares one request between concurrent mounts of the same card', async () => {
    const fetchMock = mockFetch()
    const [first, second] = await Promise.all([
      fetchSupervisorSummary(9001),
      fetchSupervisorSummary(9001),
    ])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(first).toEqual(second)
    expect(first.verified_supervisor_count).toBe(2)
  })

  it('serves a repeat request from the short-lived cache', async () => {
    const fetchMock = mockFetch()
    await fetchSupervisorSummary(9002)
    await fetchSupervisorSummary(9002)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('keeps summaries for different scholarships separate', async () => {
    const fetchMock = mockFetch()
    await fetchSupervisorSummary(9003)
    await fetchSupervisorSummary(9004)
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })
})
