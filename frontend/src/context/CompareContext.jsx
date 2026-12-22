import { useEffect, useRef, useState } from 'react'
import { clientPreferenceStorage } from '../services/clientPreferenceStorage'
import { CompareContext, MAX_COMPARE_ITEMS } from './compareContext'

const COMPARE_CHANNEL = 'scholarzone:compare-refresh'

export function CompareProvider({ children }) {
  const [compareIds, setCompareIds] = useState(() => clientPreferenceStorage.readCompareIds())
  const tabRef = useRef('')
  const applyingRemoteRef = useRef(false)

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!window.__szTabId) {
      window.__szTabId = `tab-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
    }
    tabRef.current = window.__szTabId
  }, [])

  useEffect(() => {
    clientPreferenceStorage.writeCompareIds(compareIds)
    if (typeof window === 'undefined' || typeof BroadcastChannel === 'undefined') return
    if (applyingRemoteRef.current) {
      applyingRemoteRef.current = false
      return
    }
    try {
      const channel = new BroadcastChannel(COMPARE_CHANNEL)
      channel.postMessage({ type: 'compare:refresh', source: tabRef.current, at: Date.now() })
      channel.close()
    } catch {
      // Cross-tab sync is best-effort.
    }
  }, [compareIds])

  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const onStorage = (event) => {
      if (event.key === 'scholarzone.compare-scholarship-ids.v1') {
        applyingRemoteRef.current = true
        setCompareIds(clientPreferenceStorage.readCompareIds())
      }
    }
    let channel = null
    const onBroadcast = (event) => {
      if (event?.data?.type === 'compare:refresh' && event?.data?.source !== tabRef.current) {
        applyingRemoteRef.current = true
        setCompareIds(clientPreferenceStorage.readCompareIds())
      }
    }
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel(COMPARE_CHANNEL)
      channel.addEventListener('message', onBroadcast)
    }
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener('storage', onStorage)
      if (channel) channel.removeEventListener('message', onBroadcast)
    }
  }, [])

  function isCompared(id) {
    const normalizedId = clientPreferenceStorage.normalizeId(id)
    return normalizedId ? compareIds.includes(normalizedId) : false
  }

  function toggleCompare(id) {
    const normalizedId = clientPreferenceStorage.normalizeId(id)

    if (!normalizedId) {
      return { action: 'invalid' }
    }

    if (compareIds.includes(normalizedId)) {
      setCompareIds((currentIds) => currentIds.filter((currentId) => currentId !== normalizedId))
      return { action: 'removed' }
    }

    if (compareIds.length >= MAX_COMPARE_ITEMS) {
      return { action: 'limit' }
    }

    setCompareIds((currentIds) => [...currentIds, normalizedId])
    return { action: 'added' }
  }

  function clearCompare() {
    setCompareIds([])
  }

  const value = {
    compareIds,
    isCompared,
    toggleCompare,
    clearCompare,
    maxItems: MAX_COMPARE_ITEMS,
  }

  return <CompareContext.Provider value={value}>{children}</CompareContext.Provider>
}
