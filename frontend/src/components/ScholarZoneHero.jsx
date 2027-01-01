import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import ScholarshipCard from './ScholarshipCard'
import ScholarshipCardSkeleton from './ScholarshipCardSkeleton'
import GraduationCap3D from './GraduationCap3D'
import { getDeadlineLabel } from '../utils/scholarshipPresentation'
import { useResearchTheme } from '../hooks/useResearchTheme'
import { fetchScholarshipStats, fetchScholarships } from '../services/scholarshipService'
import { useScholarshipDirectory } from '../hooks/useScholarshipDirectory'
import './ScholarZoneHero.css'

/* Pointer input is ignored on touch and coarse pointers: there is no
   hover state there, and the planes would be left offset after a tap.
   Evaluated once at module load rather than per render. */
const CAN_TILT =
  typeof window !== 'undefined' &&
  window.matchMedia('(hover: hover) and (pointer: fine)').matches

const MAX_PREVIEW = 4
const REFRESH_MS = 45000
const CHANNEL_NAME = 'scholarzone:data-refresh'

/* Shared in-flight dedupe for stats/recent fetches within this component. */
const inFlightMap = new Map()

async function dedupe(key, run, signal) {
  let requestPromise = inFlightMap.get(key)
  if (!requestPromise) {
    requestPromise = run()
    inFlightMap.set(key, requestPromise)
    const release = () => {
      if (inFlightMap.get(key) === requestPromise) inFlightMap.delete(key)
    }
    requestPromise.then(release, release)
  }
  if (!signal) return requestPromise
  return new Promise((resolve, reject) => {
    const onAbort = () => reject(new DOMException('The operation was aborted.', 'AbortError'))
    if (signal.aborted) { onAbort(); return }
    signal.addEventListener('abort', onAbort, { once: true })
    requestPromise.then(
      (value) => { signal.removeEventListener('abort', onAbort); resolve(value) },
      (error) => { signal.removeEventListener('abort', onAbort); reject(error) },
    )
  })
}

/**
 * Local refresh scheduler mirroring the shared hook's behaviour:
 * - 500ms min gap between refreshes
 * - 45s poll when tab is visible
 * - Focus/visibility/online/storage/BroadcastChannel triggers
 * - Pending refresh if a fetch is in-flight
 */
function useHeroRefresh({ onRefresh, deps = [] }) {
  const [lastRefreshAt, setLastRefreshAt] = useState(0)
  const [pendingRefresh, setPendingRefresh] = useState(false)
  const inFlightRef = useRef(null)
  const channelRef = useRef(null)
  const tabIdRef = useRef(null)

  const getTabId = useCallback(() => {
    if (typeof window === 'undefined') return 'server'
    if (!tabIdRef.current) {
      tabIdRef.current = `tab-${Math.random().toString(36).slice(2)}`
    }
    return tabIdRef.current
  }, [])

  const doRefresh = useCallback(async () => {
    const controller = new AbortController()
    inFlightRef.current = controller
    try {
      await onRefresh(controller.signal)
      setLastRefreshAt(Date.now())
    } catch (error) {
      if (error.name === 'AbortError') return
      // Error is handled by onRefresh internally; swallow to avoid double-reporting
    } finally {
      if (inFlightRef.current === controller) inFlightRef.current = null
      if (pendingRefresh) {
        setPendingRefresh(false)
        void doRefresh()
      }
    }
  }, [onRefresh, pendingRefresh])

  // Ref for scheduleRefresh to break circular dependency with getChannel
  const scheduleRefreshRef = useRef(null)
  const getChannelRef = useRef(null)

  const scheduleRefresh = useCallback((minGapMs = 500, { broadcast = false } = {}) => {
    const now = Date.now()
    if (inFlightRef.current) {
      setPendingRefresh(true)
    } else if (!(now - lastRefreshAt < minGapMs && lastRefreshAt > 0)) {
      doRefresh()
    }
    if (broadcast) {
      try { getChannelRef.current?.postMessage({ type: 'scholarships:refresh', source: getTabId(), at: now }) } catch { /* ignore postMessage errors */ }
    }
  }, [lastRefreshAt, getTabId, doRefresh])

  const getChannel = useCallback(() => {
    if (typeof window === 'undefined' || typeof BroadcastChannel === 'undefined') return null
    if (!channelRef.current) {
      channelRef.current = new BroadcastChannel(CHANNEL_NAME)
      channelRef.current.addEventListener('message', (event) => {
        if (event?.data?.type === 'scholarships:refresh' && event?.data?.source !== getTabId()) {
          scheduleRefreshRef.current?.(0, { broadcast: false })
        }
      })
    }
    return channelRef.current
  }, [getTabId])

  // Keep refs in sync via useEffect to avoid render-time mutations
  useEffect(() => {
    scheduleRefreshRef.current = scheduleRefresh
  }, [scheduleRefresh])

  useEffect(() => {
    getChannelRef.current = getChannel
  }, [getChannel])

  // Bind lifecycle events once
  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    getChannel()

    const onFocus = () => { if (document.visibilityState === 'visible') scheduleRefresh(1000) }
    const onVisible = () => { if (document.visibilityState === 'visible') scheduleRefresh(1000) }
    const onStorage = (event) => { if (event.key === 'scholarzone:data-refresh') scheduleRefresh(1000, { broadcast: false }) }

    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', onFocus)
    window.addEventListener('storage', onStorage)

    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible') scheduleRefresh(REFRESH_MS - 1000)
    }, REFRESH_MS)

    // Initial fetch if not already loaded
    if (lastRefreshAt === 0 && !inFlightRef.current) {
      void doRefresh()
    }

    return () => {
      window.clearInterval(interval)
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', onFocus)
      window.removeEventListener('storage', onStorage)
      try { channelRef.current?.close() } catch { /* ignore close errors */ }
      channelRef.current = null
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps -- deps intentionally managed by refresh hooks
  }, [scheduleRefresh, doRefresh, lastRefreshAt, ...deps])

  return { scheduleRefresh, retry: () => scheduleRefresh(0, { broadcast: true }) }
}

function LiveDataIndicator({ count, countries, fullyFunded, verified }) {
  return (
    <dl className="sz-hero__stats" aria-label="Live directory figures">
      <div className="sz-hero__stat">
        <dt>Opportunities</dt>
        <dd>{count}</dd>
      </div>
      <div className="sz-hero__stat">
        <dt>Countries</dt>
        <dd>{countries}</dd>
      </div>
      <div className="sz-hero__stat">
        <dt>Fully funded</dt>
        <dd>{fullyFunded}</dd>
      </div>
      <div className="sz-hero__stat">
        <dt>Verified</dt>
        <dd>{verified}</dd>
      </div>
    </dl>
  )
}

/* The hero's visual centrepiece. */
function HeroShowcase({ scholarship, ref, onPointerMove, onPointerLeave, dark }) {
  return (
    <div className="sz-hero__showcase" ref={ref} onPointerMove={onPointerMove} onPointerLeave={onPointerLeave}>
      <div className="sz-hero__stage">
        {/* Depth plane 1 — furthest back, offset up-left. */}
        <span className="sz-hero__plane sz-hero__plane--far" aria-hidden="true" />

        <div className="sz-hero__frame">
          <div className="sz-hero__showcase-card">
            {scholarship ? (
              <ScholarshipCard scholarship={scholarship} index={0} />
            ) : (
              <ScholarshipCardSkeleton />
            )}
            {scholarship ? (
              <>
                <aside className="sz-hero__chip sz-hero__chip--deadline" aria-label={`Application deadline: ${getDeadlineLabel(scholarship)}`}>
                  <span className="sz-hero__chip-label">Deadline</span>
                  <strong className="sz-hero__chip-value">{getDeadlineLabel(scholarship)}</strong>
                  <span className="sz-hero__chip-note">
                    {scholarship.deadline_precision === 'month' ? 'Month only' : 'Confirmed date'}
                  </span>
                </aside>

                <aside className="sz-hero__chip sz-hero__chip--funding">
                  <span className="sz-hero__chip-label">Funding</span>
                  <strong className="sz-hero__chip-value">{scholarship.funding}</strong>
                  <span className="sz-hero__chip-note">{scholarship.degree}</span>
                </aside>
              </>
            ) : null}
          </div>

          {/* Depth plane 2 — offset down-right, closest to the viewer. */}
          <span className="sz-hero__plane sz-hero__plane--near" aria-hidden="true" />
        </div>

        {/* The 3D graduation cap. */}
        <figure className="sz-hero__cap">
          <GraduationCap3D dark={dark} />
          <figcaption className="sz-hero__cap-note">Drag to spin, or click to toss it</figcaption>
        </figure>

        <p className="sz-hero__showcase-note">
          Every listing is checked against the awarding body&rsquo;s own page before it
          appears here.
        </p>
      </div>
    </div>
  )
}
export default function ScholarZoneHero() {
  const { theme: researchTheme } = useResearchTheme()
  const navigate = useNavigate()

  // Use shared directory hook for authoritative scholarship list
  const {
    scholarships: directoryScholarships = [],
    isLoading: isDirectoryLoading,
    error: directoryError,
    retry: retryDirectory,
  } = useScholarshipDirectory()

  // Local state for stats (from /stats endpoint)
  const [stats, setStats] = useState(null)
  const [statsError, setStatsError] = useState(null)

  // Local state for recently added scholarships
  const [recentScholarships, setRecentScholarships] = useState([])
  const [recentError, setRecentError] = useState(null)

  // Refresh scheduler for stats + recent (mirrors shared hook behaviour)
  const { retry: retryStats } = useHeroRefresh({
    onRefresh: async (signal) => {
      try {
        const data = await dedupe('hero:stats', async () => {
          return await fetchScholarshipStats({ signal })
        }, signal)
        if (!signal.aborted) {
          setStats({
            count: data.total,
            countries: data.countries,
            fullyFunded: data.fully_funded,
            verified: data.verified_active,
          })
          setStatsError(null)
        }
      } catch (error) {
        if (error?.name !== 'AbortError' && !signal.aborted) setStatsError(error)
      }
    },
    deps: [],
  })

  const { retry: retryRecent } = useHeroRefresh({
    onRefresh: async (signal) => {
      try {
        const directory = await dedupe('hero:recent', async () => {
          return await fetchScholarships({ sort: 'recently-added', limit: MAX_PREVIEW }, { signal })
        }, signal)
        if (!signal.aborted) {
          setRecentScholarships(directory.items)
          setRecentError(null)
        }
      } catch (error) {
        if (error?.name !== 'AbortError' && !signal.aborted) setRecentError(error)
      }
    },
    deps: [],
  })

  // Unified retry for all hero data
  const retryAll = useCallback(() => {
    retryDirectory()
    retryStats()
    retryRecent()
  }, [retryDirectory, retryStats, retryRecent])

  const previewScholarships = useMemo(
    () => (recentScholarships.length > 0 ? recentScholarships : directoryScholarships.slice(0, MAX_PREVIEW)),
    [recentScholarships, directoryScholarships],
  )

  // Select a scholarship with an image for the hero showcase
  const showcaseScholarship = useMemo(() => {
    let withImage = previewScholarships.find((s) => s.image_url)
    if (withImage) return withImage
    withImage = directoryScholarships.find((s) => s.image_url)
    if (withImage) return withImage
    return previewScholarships[0] ?? directoryScholarships[0]
  }, [previewScholarships, directoryScholarships])

  /* Pointer parallax handlers. */
  const showcaseRef = useRef(null)

  const handlePointerMove = useCallback((event) => {
    const node = showcaseRef.current
    if (!node) return

    const rect = node.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) return

    const x = (event.clientX - rect.left) / rect.width - 0.5
    const y = (event.clientY - rect.top) / rect.height - 0.5

    node.style.setProperty('--sx-px', `${(x * 7).toFixed(2)}px`)
    node.style.setProperty('--sx-py', `${(y * 7).toFixed(2)}px`)
  }, [])

  const handlePointerLeave = useCallback(() => {
    const node = showcaseRef.current
    if (!node) return

    node.style.setProperty('--sx-px', '0px')
    node.style.setProperty('--sx-py', '0px')
  }, [])

  /* Goal match handler. */
  const [goal, setGoal] = useState('')
  const startMatch = useCallback(() => {
    const text = goal.trim()
    if (!text) return
    navigate(`/match?goal=${encodeURIComponent(text)}`)
  }, [goal, navigate])

  // Derive loading/error states. Do not block the whole hero on optional stats/recent failures.
  const hasDirectoryData = directoryScholarships.length > 0
  const isLoading = isDirectoryLoading && !hasDirectoryData
  const error = directoryError || statsError || recentError

  return (
    <section className="sz-hero" aria-label="ScholarZone introduction">
      <div className="sz-hero__inner">
        <div className="sz-hero__text">
          <p className="sz-hero__eyebrow">
            <span className="sz-hero__eyebrow-dot" aria-hidden="true" />
            Verified scholarships, clearly organised
          </p>

          <h1 className="sz-hero__heading">
            Find the right <em>scholarship</em> with confidence.
          </h1>

          <p className="sz-hero__description">
            ScholarZone brings funding, degree level, location and deadlines into one focused
            directory &mdash; so you spend less time searching and more time preparing your
            application.
          </p>

          <div className="sz-hero__actions">
            <Link to="/scholarships" className="p-btn sz-hero__cta sz-hero__cta--primary">
              Explore Scholarships
              <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor" aria-hidden="true">
                <path d="M8 0a1 1 0 01.707.293l3.5 3.5a1 1 0 01-1.414 1.414L9 3.414V11a1 1 0 11-2 0V3.414L5.293 5.207a1 1 0 01-1.414-1.414l3.5-3.5A1 1 0 018 0z" transform="rotate(90 8 8)" />
              </svg>
            </Link>
            <Link to="/countries" className="sz-hero__cta sz-hero__cta--secondary">
              Browse by country
            </Link>
          </div>

          <div className="sz-hero__panel p-panel">
            <label className="sz-hero__panel-label" htmlFor="sz-hero-goal">
              Describe your goal in one sentence
            </label>
            <div className="sz-hero__panel-well">
              <textarea
                className="sz-hero__panel-input"
                id="sz-hero-goal"
                name="goal"
                rows={2}
                placeholder="I'm from Bangladesh and want a fully funded Master's in Computer Science in Germany. I have IELTS 7."
                value={goal}
                onChange={(event) => setGoal(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey && goal.trim()) {
                    event.preventDefault()
                    startMatch()
                  }
                }}
              />
            </div>
            <div className="sz-hero__panel-row">
              <button
                type="button"
                className="p-btn sz-hero__panel-action"
                onClick={startMatch}
                disabled={!goal.trim()}
              >
                Find my matches
              </button>
              <p className="sz-hero__panel-hint">
                Press <kbd>Enter</kbd> to match
              </p>
            </div>
          </div>

          {isLoading ? (
            <div className="sz-hero__loading" aria-label="Loading scholarship data">
              <span className="sz-hero__loading-spinner" aria-hidden="true" />
              <span>Loading scholarship data...</span>
            </div>
          ) : (
            <>
              {stats && (
                <LiveDataIndicator
                  count={stats.count}
                  countries={stats.countries}
                  fullyFunded={stats.fullyFunded}
                  verified={stats.verified}
                />
              )}
              {!stats && !statsError && (
                <p className="sz-hero__fallback-notice" role="status">
                  Live stats unavailable — showing directory data.
                </p>
              )}
            </>
          )}

          {error && (
            <div className="sz-hero__error" role="alert">
              <span>Failed to load scholarship data. </span>
              <button type="button" onClick={retryAll}>
                Retry
              </button>
            </div>
          )}
        </div>

        <HeroShowcase
          ref={showcaseRef}
          scholarship={showcaseScholarship}
          onPointerMove={CAN_TILT ? handlePointerMove : undefined}
          onPointerLeave={CAN_TILT ? handlePointerLeave : undefined}
          dark={researchTheme === 'dark'}
        />
      </div>

      <section className="sz-hero__preview" aria-label="Recently added opportunities">
        <div className="sz-hero__preview-head">
          <h2 className="sz-hero__preview-title">Recently added</h2>
          <Link to="/scholarships" className="sz-hero__preview-link">
            View the full directory <span aria-hidden="true">&rarr;</span>
          </Link>
        </div>

        {(recentScholarships.length === 0 && directoryScholarships.length === 0) ? (
          <div className="sz-hero__grid" aria-hidden="true">
            {[1, 2, 3, 4].map((item) => (
              <ScholarshipCardSkeleton key={item} />
            ))}
          </div>
        ) : (
          <div className="sz-hero__grid">
            {previewScholarships.map((scholarship) => (
              <ScholarshipCard key={scholarship.id} scholarship={scholarship} />
            ))}
          </div>
        )}
      </section>
    </section>
  )
}
