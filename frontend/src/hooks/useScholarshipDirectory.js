import { useCallback, useEffect, useState } from 'react'
import { fetchScholarships } from '../services/scholarshipService'

const DIRECTORY_LIMIT = 100
const REFRESH_MS = 45000
const CHANNEL_NAME = 'scholarzone:data-refresh'
const USER_DATA_CHANNEL_NAME = 'scholarzone:user-data-refresh'
const USER_DATA_BROADCAST_CHANNEL = 'user:refresh'

let cache = { scholarships: [], error: null, loaded: false, loading: false }
const listeners = new Set()
let inFlight = null
let intervalId = null
let visibilityBound = false
let channel = null
let userDataChannel = null
let lastRefreshAt = 0
let pendingRefresh = false

function emit() {
  const snapshot = { ...cache }
  listeners.forEach((listener) => listener(snapshot))
}

function getChannel() {
  if (typeof window === 'undefined' || typeof BroadcastChannel === 'undefined') return null
  if (!channel) {
    channel = new BroadcastChannel(CHANNEL_NAME)
    channel.addEventListener('message', (event) => {
      if (event?.data?.type === 'scholarships:refresh' && event?.data?.source !== tabId()) {
        scheduleRefresh(0, { broadcast: false })
      }
    })
  }
  return channel
}

function getUserDataChannel() {
  if (typeof window === 'undefined' || typeof BroadcastChannel === 'undefined') return null
  if (!userDataChannel) {
    userDataChannel = new BroadcastChannel(USER_DATA_BROADCAST_CHANNEL)
    userDataChannel.addEventListener('message', (event) => {
      if (event?.data?.type === 'user:refresh' && event?.data?.source !== tabId()) {
        scheduleUserDataRefresh(0, { broadcast: false })
      }
    })
  }
  return userDataChannel
}

function tabId() {
  if (typeof window === 'undefined') return 'server'
  if (!window.__szTabId) {
    window.__szTabId = `tab-${Math.random().toString(36).slice(2)}`
  }
  return window.__szTabId
}

async function loadDirectory({ force = false } = {}) {
  if (inFlight) return inFlight
  if (cache.loading && !force) return inFlight
  cache = { ...cache, loading: true }
  emit()
  const controller = new AbortController()
  const request = (async () => {
    try {
      const directory = await fetchScholarships(
        { page: 1, limit: DIRECTORY_LIMIT },
        { signal: controller.signal },
      )
      if (controller.signal.aborted) return
      cache = {
        scholarships: Array.isArray(directory?.items) ? directory.items : [],
        error: null,
        loaded: true,
        loading: false,
      }
      lastRefreshAt = Date.now()
    } catch (error) {
      if (controller.signal.aborted) return
      cache = {
        ...cache,
        scholarships: cache.loaded ? cache.scholarships : [],
        error,
        loaded: true,
        loading: false,
      }
    } finally {
      if (inFlight === request) inFlight = null
      if (!controller.signal.aborted) emit()
      else if (cache.loading) {
        cache = { ...cache, loading: false }
        emit()
      }
      // D-014: if a refresh was requested while in-flight, run one follow-up.
      if (pendingRefresh) {
        pendingRefresh = false
        void loadDirectory({ force: true })
      }
    }
  })()
  inFlight = request
  return request
}

function scheduleRefresh(minGapMs = 500, { broadcast = false } = {}) {
  const now = Date.now()
  if (inFlight) {
    pendingRefresh = true
  } else if (!(now - lastRefreshAt < minGapMs && cache.loaded)) {
    void loadDirectory({ force: true })
  }
  if (broadcast) {
    try {
      getChannel()?.postMessage({ type: 'scholarships:refresh', source: tabId(), at: now })
    } catch {
      // Cross-tab refresh is best-effort.
    }
  }
}

/**
 * Schedule a user-data refresh. This is a no-op in the hook itself - it exists
 * so that notifyUserDataChanged can import and call it for the broadcast side
 * effect. Pages that want to react to user-data changes should add their own
 * listeners for the storage event and BroadcastChannel.
 */
function scheduleUserDataRefresh(_minGapMs = 0, { broadcast = false } = {}) {
  if (broadcast) {
    try {
      getUserDataChannel()?.postMessage({ type: 'user:refresh', source: tabId(), at: Date.now() })
    } catch {
      // Cross-tab refresh is best-effort.
    }
  }
}

function bindLifecycle() {
  if (typeof window === 'undefined' || visibilityBound) return
  visibilityBound = true
  const onFocus = () => {
    if (document.visibilityState === 'visible') scheduleRefresh(1000)
  }
  const onVisible = () => {
    if (document.visibilityState === 'visible') scheduleRefresh(1000)
  }
  window.addEventListener('focus', onFocus)
  document.addEventListener('visibilitychange', onVisible)
  window.addEventListener('online', onFocus)
  window.addEventListener('storage', (event) => {
    if (event.key === 'scholarzone:data-refresh') scheduleRefresh(1000, { broadcast: false })
  })
  intervalId = window.setInterval(() => {
    if (document.visibilityState === 'visible') scheduleRefresh(REFRESH_MS - 1000)
  }, REFRESH_MS)
}

function ensureStarted() {
  bindLifecycle()
  getChannel()
  getUserDataChannel()
  if (!cache.loaded && !inFlight) void loadDirectory()
}

export function notifyScholarshipDataChanged() {
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem('scholarzone:data-refresh', String(Date.now()))
    } catch {
      // Ignore storage failures.
    }
  }
  scheduleRefresh(0, { broadcast: true })
}

/**
 * Notify that user-specific data (saved scholarships, applications, dashboard) has changed.
 * Broadcasts via localStorage (for cross-tab) and BroadcastChannel (for same-tab).
 * Pages that own user data should listen for these events and refresh silently.
 */
export function notifyUserDataChanged() {
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem('scholarzone:user-data-refresh', String(Date.now()))
    } catch {
      // Ignore storage failures.
    }
  }
  scheduleUserDataRefresh(0, { broadcast: true })
}

export function useScholarshipDirectory() {
  const [state, setState] = useState(() => ({ ...cache }))

  useEffect(() => {
    const listener = (next) => setState({ ...next })
    listeners.add(listener)
    ensureStarted()
    // Sync immediately in case cache was populated before mount.
    listener(cache)
    return () => {
      listeners.delete(listener)
    }
  }, [])

  const retry = useCallback(() => {
    scheduleRefresh(0, { broadcast: true })
  }, [])

  return {
    scholarships: state.scholarships,
    isLoading: !state.loaded && state.loading,
    error: state.error,
    retry,
    refetch: retry,
    isUsingSnapshot: false,
    isUsingLocalFallback: false,
    fromSnapshot: false,
    staticMode: false,
  }
}
