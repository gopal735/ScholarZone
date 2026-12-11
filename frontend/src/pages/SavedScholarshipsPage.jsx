import { Link } from 'react-router-dom'
import { useCallback, useEffect, useRef, useState } from 'react'
import ScholarshipList from '../components/ScholarshipList'
import { useSavedScholarships } from '../hooks/useSavedScholarships'
import { fetchScholarshipById } from '../services/scholarshipService'
import { notifyUserDataChanged } from '../hooks/useScholarshipDirectory'
import './SavedScholarshipsPage.css'

export default function SavedScholarshipsPage() {
  const { savedIds } = useSavedScholarships()
  const [scholarships, setScholarships] = useState([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState(null)

  const lastRefreshRef = useRef(0)
  const mutatingRef = useRef(0)

  const loadSaved = useCallback(() => {
    let cancelled = false
    const ids = Array.from(new Set((savedIds || []).map((id) => String(id)).filter(Boolean)))
    if (ids.length === 0) {
      setScholarships([])
      setIsLoading(false)
      setError(null)
      return
    }
    setIsLoading(true)
    setError(null)
    Promise.allSettled(ids.map((id) => fetchScholarshipById(id)))
      .then((results) => {
        if (cancelled) return
        const items = results
          .filter((r) => r.status === 'fulfilled' && r.value)
          .map((r) => r.value)
        setScholarships(items)
        if (items.length === 0 && results.some((r) => r.status === 'rejected')) {
          setError(new Error('Saved scholarships could not be loaded.'))
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })
    return () => { cancelled = true }
  }, [savedIds])

  useEffect(() => {
    loadSaved()
  }, [loadSaved])

  // Background refresh on focus/visibility/cross-tab (FRESH-001)
  useEffect(() => {
    if (typeof window === 'undefined') return
    let last = 0
    const bump = () => {
      const now = Date.now()
      if (now - last < 5000) return
      if (document.visibilityState !== 'visible') return
      if (mutatingRef.current > 0) return
      last = now
      loadSaved()
    }
    const onFocus = () => {
      if (document.visibilityState === 'visible') bump()
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') bump()
    }
    const onStorage = (event) => {
      if (event.key === 'scholarzone:user-data-refresh') bump()
    }
    let channel = null
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel('user:refresh')
      channel.addEventListener('message', (event) => {
        if (event?.data?.type === 'user:refresh') bump()
      })
    }
    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', onFocus)
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', onFocus)
      window.removeEventListener('storage', onStorage)
      try { channel?.close() } catch {}
    }
  }, [loadSaved])

  // Listen for user-data changes from mutations (FRESH-001)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const onStorage = (event) => {
      if (event.key === 'scholarzone:user-data-refresh') {
        const now = Date.now()
        if (now - lastRefreshRef.current < 5000) return
        if (document.visibilityState !== 'visible') return
        if (mutatingRef.current > 0) return
        lastRefreshRef.current = now
        loadSaved()
      }
    }
    let channel = null
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel('user:refresh')
      channel.addEventListener('message', (event) => {
        if (event?.data?.type === 'user:refresh') {
          const now = Date.now()
          if (now - lastRefreshRef.current < 5000) return
          if (document.visibilityState !== 'visible') return
          if (mutatingRef.current > 0) return
          lastRefreshRef.current = now
          loadSaved()
        }
      })
    }
    window.addEventListener('storage', (event) => {
      if (event.key === 'scholarzone:user-data-refresh') {
        const now = Date.now()
        if (now - lastRefreshRef.current < 5000) return
        if (document.visibilityState !== 'visible') return
        if (mutatingRef.current > 0) return
        lastRefreshRef.current = now
        loadSaved()
      }
    })
    return () => {
      try { channel?.close() } catch {}
    }
  }, [loadSaved])

  return (
    <section className="saved-scholarships-page" data-testid="saved-scholarships">
      <div className="saved-scholarships-page__heading">
        <div>
          <p className="saved-scholarships-page__eyebrow">Your shortlist</p>
          <h1>Saved scholarships</h1>
          <p>Keep opportunities you want to revisit in one place on this device.</p>
        </div>
        <span className="saved-scholarships-page__count">{savedScholarships.length} saved</span>
      </div>

      {isLoading ? (
        <div className="saved-scholarships-page__empty" aria-busy="true">
          <h2>Loading saved scholarships…</h2>
        </div>
      ) : error && scholarships.length === 0 ? (
        <div className="saved-scholarships-page__empty" role="alert">
          <h2>Saved scholarships unavailable</h2>
          <p>Live scholarship details could not be loaded. Please try again.</p>
          <button type="button" onClick={loadSaved} className="p-btn">
            Try again
          </button>
        </div>
      ) : savedScholarships.length === 0 ? (
        <div className="saved-scholarships-page__empty">
          <span className="saved-scholarships-page__empty-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5v16l-6-3.5L6 20.5v-16Z" />
            </svg>
          </span>
          <h2>Build a shortlist you can return to.</h2>
          <p>Use Save on any scholarship to keep it available here.</p>
          <Link to="/scholarships" className="p-btn saved-scholarships-page__action">
            Browse scholarships <span aria-hidden="true">&rarr;</span>
          </Link>
        </div>
      ) : (
        <ScholarshipList items={savedScholarships} />
      )}
    </section>
  )
}
