import { useEffect, useMemo, useRef, useState } from 'react'
import ScholarshipCard from './ScholarshipCard'
import { fetchScholarshipsByLifecycle } from '../services/scholarshipService'
import { getScholarshipStatus, matchesDegreeFilter, matchesFundingFilter } from '../utils/scholarshipPresentation'
import { classifyLifecycle, LIFECYCLE, parseDate } from '../utils/lifecycle'
import './ScholarshipList.css'

const PAGE_SIZE = 12
const SEARCH_DEBOUNCE_MS = 250
const STATUS_ORDER = { open: 0, opening: 1, upcoming: 2, 'closing-soon': 3, closed: 4, unknown: 5 }

function useDebouncedValue(value, delay) {
  const [debounced, setDebounced] = useState(value)

  useEffect(() => {
    if (value === debounced) return undefined
    const timer = window.setTimeout(() => setDebounced(value), delay)
    return () => window.clearTimeout(timer)
  }, [value, delay, debounced])

  return debounced
}

function readQueryValue(key, fallback = 'All') {
  if (typeof window === 'undefined') return fallback
  return new URLSearchParams(window.location.search).get(key) || fallback
}

function toValidTimestamp(value) {
  if (typeof value !== 'string' || value.trim() === '') {
    return null
  }

  const timestamp = Date.parse(value)
  return Number.isNaN(timestamp) ? null : timestamp
}

function compareNullableTimestamps(firstValue, secondValue, direction = 'asc') {
  if (firstValue === null && secondValue === null) {
    return 0
  }

  if (firstValue === null) {
    return 1
  }

  if (secondValue === null) {
    return -1
  }

  return direction === 'asc' ? firstValue - secondValue : secondValue - firstValue
}

function sortLocalScholarships(items, sortBy) {
  const indexedItems = items.map((scholarship, index) => ({ scholarship, index }))

  indexedItems.sort((first, second) => {
    const firstTitle = typeof first.scholarship.title === 'string' ? first.scholarship.title : ''
    const secondTitle = typeof second.scholarship.title === 'string' ? second.scholarship.title : ''
    const comparison = (() => {
      switch (sortBy) {
        case 'recommended':
          // Rank by the authoritative verification state. The legacy `verified`
          // boolean was used here and is true on every public record, so this
          // comparison was always zero and "recommended" silently meant
          // "any order at all".
          return Number(second.scholarship.verification_status === 'active') - Number(first.scholarship.verification_status === 'active')
            || STATUS_ORDER[getScholarshipStatus(first.scholarship).className] - STATUS_ORDER[getScholarshipStatus(second.scholarship).className]
        case 'recently-added':
          return compareNullableTimestamps(
            toValidTimestamp(first.scholarship.created_at),
            toValidTimestamp(second.scholarship.created_at),
            'desc',
          )
        case 'recently-updated':
          return compareNullableTimestamps(
            toValidTimestamp(first.scholarship.updated_at || first.scholarship.created_at),
            toValidTimestamp(second.scholarship.updated_at || second.scholarship.created_at),
            'desc',
          )
        case 'deadline-earliest':
        case 'deadline-soon':
          return compareNullableTimestamps(
            toValidTimestamp(first.scholarship.deadline),
            toValidTimestamp(second.scholarship.deadline),
          )
        case 'deadline-latest':
          return compareNullableTimestamps(
            toValidTimestamp(first.scholarship.deadline),
            toValidTimestamp(second.scholarship.deadline),
            'desc',
          )
        case 'name-asc':
          return firstTitle.localeCompare(secondTitle, undefined, { sensitivity: 'base' })
        case 'name-desc':
          return secondTitle.localeCompare(firstTitle, undefined, { sensitivity: 'base' })
        case 'fully-funded':
          return (first.scholarship.fully_funded === true ? 0 : first.scholarship.fully_funded === false ? 1 : 2)
            - (second.scholarship.fully_funded === true ? 0 : second.scholarship.fully_funded === false ? 1 : 2)
        case 'default':
        default:
          return compareNullableTimestamps(
            toValidTimestamp(first.scholarship.updated_at),
            toValidTimestamp(second.scholarship.updated_at),
            'desc',
          )
      }
    })()

    return comparison || first.index - second.index
  })

  return indexedItems.map(({ scholarship }) => scholarship)
}

function getLocalDeadlineMonth(scholarship) {
  const parsedDeadline = parseDate(scholarship, 'deadline').date
  return parsedDeadline ? parsedDeadline.getUTCMonth() + 1 : null
}

function filterLocalScholarships(items, { search, country, degree, funding, deadlineMonth, status, lifecycleFilter, sortBy, fullyFunded, department, eligibleField, eligibleProgramme, programmeType }) {
  const normalizedSearch = search.trim().toLowerCase()
  const filteredItems = items.filter((scholarship) => {
    const title = typeof scholarship.title === 'string' ? scholarship.title : ''
    const searchableText = [title, scholarship.country, scholarship.degree, scholarship.funding, scholarship.description,
      ...(scholarship.departments || []), ...(scholarship.eligible_fields || []), ...(scholarship.eligible_programmes || []), scholarship.program_type || '']
      .filter((value) => typeof value === 'string')
      .join(' ')
      .toLowerCase()
    const matchSearch = searchableText.includes(normalizedSearch)
    const matchCountry = country === 'All' || scholarship.country === country
    const matchDegree = matchesDegreeFilter(scholarship.degree, degree)
    const matchFunding = matchesFundingFilter(scholarship.funding, funding)
    const matchDeadlineMonth = deadlineMonth === 'All' || getLocalDeadlineMonth(scholarship) === Number(deadlineMonth)
    const lifecycle = classifyLifecycle(scholarship)
    const matchStatus = status === 'All' || (
      status === 'closed'
        ? lifecycle.status === LIFECYCLE.CLOSED
        : getScholarshipStatus(scholarship).className === status
    )
    const matchLifecycle = lifecycleFilter === 'All' || lifecycle.status === lifecycleFilter
    const matchFullyFunded = fullyFunded === 'All' || (
      fullyFunded === 'unknown' ? scholarship.fully_funded == null : String(scholarship.fully_funded) === fullyFunded
    )
    const includes = (values, selected) => selected === 'All' || (
      Array.isArray(values) && values.some((value) => String(value).toLowerCase() === selected.toLowerCase())
    )
    const matchDepartment = includes(scholarship.departments, department)
    const matchField = includes(scholarship.eligible_fields, eligibleField)
    const matchProgramme = includes(scholarship.eligible_programmes, eligibleProgramme)
    const matchProgrammeType = programmeType === 'All' || String(scholarship.program_type || '').toLowerCase() === programmeType.toLowerCase()

    return matchSearch && matchCountry && matchDegree && matchFunding && matchDeadlineMonth && matchStatus && matchLifecycle && matchFullyFunded && matchDepartment && matchField && matchProgramme && matchProgrammeType
  })

  return sortLocalScholarships(filteredItems, sortBy)
}

function LoadingCards() {
  return (
    <div className="scholarship-grid scholarship-grid--loading" aria-label="Loading scholarships" aria-busy="true">
      {[1, 2, 3].map((item) => (
        <div key={item} className="scholarship-card-skeleton" aria-hidden="true">
          <span className="scholarship-card-skeleton__line scholarship-card-skeleton__line--badge" />
          <span className="scholarship-card-skeleton__line scholarship-card-skeleton__line--title" />
          <span className="scholarship-card-skeleton__line" />
          <span className="scholarship-card-skeleton__line" />
          <span className="scholarship-card-skeleton__line scholarship-card-skeleton__line--deadline" />
          <span className="scholarship-card-skeleton__line scholarship-card-skeleton__line--button" />
        </div>
      ))}
    </div>
  )
}

export default function ScholarshipList({ items, initialCountry }) {
  const isDirectory = !Array.isArray(items)
  const [search, setSearch] = useState(() => readQueryValue('search', ''))
  const [country, setCountry] = useState(() => readQueryValue('country', initialCountry ?? 'All'))
  const [degree, setDegree] = useState(() => readQueryValue('degree'))
  const [funding, setFunding] = useState(() => readQueryValue('funding'))
  const [fullyFunded, setFullyFunded] = useState(() => readQueryValue('fully_funded'))
  const [department, setDepartment] = useState(() => readQueryValue('department'))
  const [eligibleField, setEligibleField] = useState(() => readQueryValue('eligible_field'))
  const [eligibleProgramme, setEligibleProgramme] = useState(() => readQueryValue('eligible_programme'))
  const [programmeType, setProgrammeType] = useState(() => readQueryValue('programme_type'))
  const [deadlineMonth, setDeadlineMonth] = useState(() => readQueryValue('deadline_month'))
  const [status, setStatus] = useState(() => readQueryValue('status'))
  const [lifecycleFilter, setLifecycleFilter] = useState(() => readQueryValue('lifecycle'))
  const [sortBy, setSortBy] = useState(() => readQueryValue('sort', 'recommended'))
  const [page, setPage] = useState(() => Math.max(1, Number(readQueryValue('page', '1')) || 1))
  const [requestVersion, setRequestVersion] = useState(0)
  const [apiDirectory, setApiDirectory] = useState({ items: [], pagination: null })
  const [loadState, setLoadState] = useState(isDirectory ? 'loading' : 'local')
  const [apiError, setApiError] = useState('')
  const searchInputRef = useRef(null)
  const requestIdRef = useRef(0)
  const debouncedSearch = useDebouncedValue(search, SEARCH_DEBOUNCE_MS)
  const debouncedDepartment = useDebouncedValue(department, SEARCH_DEBOUNCE_MS)
  const debouncedEligibleField = useDebouncedValue(eligibleField, SEARCH_DEBOUNCE_MS)
  const debouncedEligibleProgramme = useDebouncedValue(eligibleProgramme, SEARCH_DEBOUNCE_MS)
  const debouncedProgrammeType = useDebouncedValue(programmeType, SEARCH_DEBOUNCE_MS)

  const localResults = useMemo(
    () => filterLocalScholarships(Array.isArray(items) ? items : [], { search, country, degree, funding, deadlineMonth, status, lifecycleFilter, sortBy, fullyFunded, department, eligibleField, eligibleProgramme, programmeType }),
    [items, search, country, degree, funding, deadlineMonth, status, lifecycleFilter, sortBy, fullyFunded, department, eligibleField, eligibleProgramme, programmeType],
  )

  useEffect(() => {
    if (!isDirectory) {
      return undefined
    }

    const controller = new AbortController()
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId

    const timer = window.setTimeout(async () => {
      setLoadState((currentState) => (currentState === 'success' || currentState === 'refreshing' ? 'refreshing' : 'loading'))
      setApiError((current) => (current === '' ? current : ''))

      try {
        const directory = await fetchScholarshipsByLifecycle(
          {
            search: debouncedSearch,
            country,
            degree,
            funding,
            fully_funded: fullyFunded === 'All' ? undefined : fullyFunded,
            department: debouncedDepartment === 'All' ? undefined : debouncedDepartment,
            eligible_field: debouncedEligibleField === 'All' ? undefined : debouncedEligibleField,
            eligible_programme: debouncedEligibleProgramme === 'All' ? undefined : debouncedEligibleProgramme,
            programme_type: debouncedProgrammeType === 'All' ? undefined : debouncedProgrammeType,
            deadline_month: deadlineMonth === 'All' ? undefined : deadlineMonth,
            status,
            sort: sortBy,
            page,
            limit: PAGE_SIZE,
          },
          lifecycleFilter,
          { signal: controller.signal },
        )

        if (controller.signal.aborted || requestId !== requestIdRef.current) {
          return
        }

        const totalPages = directory.pagination?.total_pages ?? 0
        if (totalPages > 0 && page > totalPages) {
          setPage(totalPages)
          return
        }

        setApiDirectory(directory)
        setLoadState(directory.fromSnapshot ? 'fallback' : 'success')
      } catch (error) {
        if (controller.signal.aborted || requestId !== requestIdRef.current) {
          return
        }

        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }

        setApiError(error instanceof Error ? error.message : 'The live scholarship directory is unavailable.')
        setLoadState('fallback')
      }
    }, 0)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [country, deadlineMonth, degree, funding, fullyFunded, debouncedDepartment, debouncedEligibleField, debouncedEligibleProgramme, debouncedProgrammeType, debouncedSearch, isDirectory, lifecycleFilter, page, requestVersion, sortBy, status])

  // Live refresh: poll and refetch on tab focus/visibility/cross-tab signal.
  // D-001/D-002/D-013/D-014: single owner on /scholarships page, no leaked listeners.
  useEffect(() => {
    if (!isDirectory || typeof window === 'undefined') return undefined
    let last = 0
    const bump = (minGapMs = 1000) => {
      const now = Date.now()
      if (now - last < minGapMs) return
      last = now
      setRequestVersion((value) => value + 1)
    }
    const onFocus = () => {
      if (document.visibilityState === 'visible') bump(1000)
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') bump(1000)
    }
    const onStorage = (event) => {
      if (event.key === 'scholarzone:data-refresh') bump(500)
    }
    let channel = null
    const onChannelMessage = (event) => {
      if (event?.data?.type === 'scholarships:refresh') bump(500)
    }
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel('scholarzone:data-refresh')
      channel.addEventListener('message', onChannelMessage)
    }
    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible') bump(45000)
    }, 45000)
    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', onFocus)
    window.addEventListener('storage', onStorage)
    return () => {
      window.clearInterval(interval)
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', onFocus)
      window.removeEventListener('storage', onStorage)
      if (channel) {
        channel.removeEventListener('message', onChannelMessage)
        try { channel.close() } catch { /* ignore close errors */ }
      }
    }
  }, [isDirectory])

  useEffect(() => {
    if (!isDirectory || typeof window === 'undefined') return undefined
    const syncFromLocation = () => {
      setSearch(readQueryValue('search', ''))
      setCountry(readQueryValue('country', initialCountry ?? 'All'))
      setDegree(readQueryValue('degree'))
      setFunding(readQueryValue('funding'))
      setFullyFunded(readQueryValue('fully_funded'))
      setDepartment(readQueryValue('department'))
      setEligibleField(readQueryValue('eligible_field'))
      setEligibleProgramme(readQueryValue('eligible_programme'))
      setProgrammeType(readQueryValue('programme_type'))
      setDeadlineMonth(readQueryValue('deadline_month'))
      setStatus(readQueryValue('status'))
      setLifecycleFilter(readQueryValue('lifecycle'))
      setSortBy(readQueryValue('sort', 'recommended'))
      setPage(Math.max(1, Number(readQueryValue('page', '1')) || 1))
    }
    window.addEventListener('popstate', syncFromLocation)
    return () => window.removeEventListener('popstate', syncFromLocation)
  }, [initialCountry, isDirectory])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams()
    const values = {
      search, country, degree, funding, fully_funded: fullyFunded, department,
      eligible_field: eligibleField, eligible_programme: eligibleProgramme,
      programme_type: programmeType, deadline_month: deadlineMonth, status,
      lifecycle: lifecycleFilter, sort: sortBy, page: String(page),
    }
    for (const [key, value] of Object.entries(values)) {
      const defaultValue = key === 'sort' ? 'recommended' : key === 'page' ? '1' : key === 'search' ? '' : 'All'
      if (value && value !== defaultValue) params.set(key, value)
    }
    const query = params.toString()
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`)
  }, [search, country, degree, funding, fullyFunded, department, eligibleField, eligibleProgramme, programmeType, deadlineMonth, status, lifecycleFilter, sortBy, page])

  const hasActiveControls = Boolean(search) || country !== 'All' || degree !== 'All' || funding !== 'All' || fullyFunded !== 'All' || department !== 'All' || eligibleField !== 'All' || eligibleProgramme !== 'All' || programmeType !== 'All' || deadlineMonth !== 'All' || status !== 'All' || lifecycleFilter !== 'All' || sortBy !== 'recommended'
  const isInitialLoading = isDirectory && loadState === 'loading' && apiDirectory.items.length === 0
  const isRefreshing = isDirectory && loadState === 'refreshing'
  const isUsingFallback = isDirectory && loadState === 'fallback'
  const isSnapshot = Boolean(apiDirectory?.fromSnapshot)
  const currentItems = isDirectory && !isUsingFallback
    ? apiDirectory.items
    : isSnapshot
      ? apiDirectory.items
      : localResults
  const pagination = isDirectory && !isUsingFallback
    ? apiDirectory.pagination
    : isSnapshot
      ? apiDirectory.pagination
      : null
  const totalResults = pagination?.total ?? currentItems.length
  const resultLabel = totalResults === 1 ? 'scholarship' : 'scholarships'
  const pageCount = pagination?.total_pages ?? 0

  function resetControls() {
    setSearch('')
    setCountry('All')
    setDegree('All')
    setFunding('All')
    setFullyFunded('All')
    setDepartment('All')
    setEligibleField('All')
    setEligibleProgramme('All')
    setProgrammeType('All')
    setDeadlineMonth('All')
    setStatus('All')
    setLifecycleFilter('All')
    setSortBy('recommended')
    setPage(1)
  }

  function clearSearch() {
    setSearch('')
    setPage(1)
    searchInputRef.current?.focus()
  }

  function retryRequest() {
    setRequestVersion((version) => version + 1)
  }

  return (
    <section className="scholarship-list" aria-label="Scholarship directory">
      <div className="filter-section" role="search">
        <div className="filter-section__intro">
          <p>Find your fit</p>
          <span>Search names, countries, degrees or funding, then refine by deadline and listing status.</span>
        </div>

        <div className="filter-section__controls">
          {/* The reference's sunken well: a search field is a hole in the
              surface you reach into, so it takes the well treatment rather
              than a raised panel. The ruling lines the reference paints
              inside its textarea are what make it read as a place to write,
              not as a readout. */}
          <div className={`filter-search p-well ${search ? 'has-value' : ''}`}>
            <label className="visually-hidden" htmlFor="scholarship-search">Search scholarships by name</label>
            <svg className="filter-search__icon" viewBox="0 0 24 24" aria-hidden="true">
              <path d="m21 21-4.35-4.35m2.35-5.65a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z" />
            </svg>
            <input
              ref={searchInputRef}
              id="scholarship-search"
              type="search"
              aria-describedby="scholarship-search-hint"
              placeholder="Search scholarships..."
              value={search}
              onChange={(event) => {
                setSearch(event.target.value)
                setPage(1)
              }}
              onKeyDown={(event) => {
                if (event.key === 'Escape' && search) {
                  clearSearch()
                }
              }}
            />
            {search && (
              <button type="button" className="filter-search__clear" onClick={clearSearch} aria-label="Clear scholarship search">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m6 6 12 12M18 6 6 18" />
                </svg>
              </button>
            )}
          </div>

          <div className={`filter-control ${country !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-country">Country</label>
            <select className="p-sel"
              id="scholarship-country"
              value={country}
              onChange={(event) => {
                setCountry(event.target.value)
                setPage(1)
              }}
            >
              <option value="All">All countries</option>
              <option value="Australia">Australia</option>
              <option value="Austria">Austria</option>
              <option value="Canada">Canada</option>
              <option value="China">China</option>
              <option value="Europe">Europe</option>
              <option value="France">France</option>
              <option value="Germany">Germany</option>
              <option value="India">India</option>
              <option value="Italy">Italy</option>
              <option value="Japan">Japan</option>
              <option value="Netherlands">Netherlands</option>
              <option value="Singapore">Singapore</option>
              <option value="South Korea">South Korea</option>
              <option value="Spain">Spain</option>
              <option value="Sweden">Sweden</option>
              <option value="Switzerland">Switzerland</option>
              <option value="Taiwan">Taiwan</option>
              <option value="UK">United Kingdom</option>
              <option value="USA">United States</option>
            </select>
          </div>

          <div className={`filter-control ${degree !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-degree">Degree</label>
            <select className="p-sel"
              id="scholarship-degree"
              value={degree}
              onChange={(event) => {
                setDegree(event.target.value)
                setPage(1)
              }}
            >
              <option value="All">All degrees</option>
              {/* Values are the level words the API's filter buckets match on.
                  The catalogue stores "Master's, PhD" style labels, so a
                  verbatim label matched nothing: "UG (Bachelor's/Associate)"
                  used to be sent as-is and returned zero rows. */}
              <option value="Bachelor">Bachelor / Undergraduate</option>
              <option value="Master">Master</option>
              <option value="PhD">PhD / Doctoral</option>
              <option value="Postgraduate">Postgraduate</option>
            </select>
          </div>

          <div className={`filter-control ${funding !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-funding">Funding</label>
            <select className="p-sel"
              id="scholarship-funding"
              value={funding}
              onChange={(event) => {
                setFunding(event.target.value)
                setPage(1)
              }}
            >
              <option value="All">All funding</option>
              {/* Same contract as the degree select: the API matches the
                  aspect, not the verbatim label, so these values are the
                  dominant catalogue terms. */}
              <option value="Fully Funded">Fully funded</option>
              <option value="Tuition Fee Waiver">Tuition waiver</option>
              <option value="Stipend">Stipend</option>
              <option value="Partially Funded">Partial funding</option>
            </select>
          </div>

          <div className={`filter-control ${fullyFunded !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-fully-funded">Fully funded evidence</label>
            <select className="p-sel" id="scholarship-fully-funded" value={fullyFunded} onChange={(event) => { setFullyFunded(event.target.value); setPage(1) }}>
              <option value="All">Any evidence state</option>
              <option value="true">Confirmed fully funded</option>
              <option value="false">Confirmed partial funding</option>
              <option value="unknown">Unknown</option>
            </select>
          </div>

          {[
            ['department', 'Department', department, setDepartment],
            ['eligible-field', 'Eligible subject', eligibleField, setEligibleField],
            ['eligible-programme', 'Eligible programme', eligibleProgramme, setEligibleProgramme],
            ['programme-type', 'Programme type', programmeType, setProgrammeType],
          ].map(([key, label, value, setter]) => (
            <div className={`filter-control ${value !== 'All' ? 'is-active' : ''}`} key={key}>
              <label htmlFor={`scholarship-${key}`}>{label}</label>
              <input
                className="p-sel"
                id={`scholarship-${key}`}
                type="search"
                value={value === 'All' ? '' : value}
                placeholder={`Any ${label.toLowerCase()}`}
                onChange={(event) => { setter(event.target.value || 'All'); setPage(1) }}
              />
            </div>
          ))}

          <div className={`filter-control ${deadlineMonth !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-deadline-month">Deadline month</label>
            <select
              className="p-sel"
              id="scholarship-deadline-month"
              value={deadlineMonth}
              onChange={(event) => {
                setDeadlineMonth(event.target.value)
                setPage(1)
              }}
            >
              <option value="All">Any month</option>
              {[
                'January', 'February', 'March', 'April', 'May', 'June',
                'July', 'August', 'September', 'October', 'November', 'December',
              ].map((month, index) => (
                <option key={month} value={index + 1}>{month}</option>
              ))}
            </select>
          </div>

          <div className={`filter-control ${status !== 'All' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-status">Status</label>
            <select className="p-sel"
              id="scholarship-status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value)
                setPage(1)
              }}
            >
              <option value="All">All statuses</option>
              <option value="open">Open</option>
              <option value="closing-soon">Closing soon</option>
              <option value="closed">Closed</option>
            </select>
          </div>

          <div className={`filter-control filter-sort ${sortBy !== 'recommended' ? 'is-active' : ''}`}>
            <label htmlFor="scholarship-sort">Sort by</label>
            <select
              className="p-sel"
              id="scholarship-sort"
              value={sortBy}
              onChange={(event) => {
                setSortBy(event.target.value)
                setPage(1)
              }}
            >
              <option value="recommended">Recommended</option>
              <option value="recently-added">Recently added</option>
              <option value="recently-updated">Recently updated</option>
              <option value="deadline-soon">Deadline soon</option>
              <option value="fully-funded">Fully funded</option>
              <option value="deadline-earliest">Deadline: Earliest first</option>
              <option value="deadline-latest">Deadline: Latest first</option>
              <option value="name-asc">Name: A &rarr; Z</option>
              <option value="name-desc">Name: Z &rarr; A</option>
            </select>
          </div>

          {hasActiveControls && (
            <button type="button" className="filter-reset" onClick={resetControls}>
              Reset all
            </button>
          )}
        </div>

        {/* Lifecycle Filter Tabs */}
        <div className="lifecycle-filter-tabs" role="group" aria-label="Filter by application lifecycle">
          {[
            { value: 'All', label: 'All Lifecycles' },
            { value: LIFECYCLE.OPENING, label: 'Opening Soon' },
            { value: LIFECYCLE.UPCOMING, label: 'Upcoming' },
            { value: LIFECYCLE.OPEN, label: 'Open' },
            { value: LIFECYCLE.CLOSING_SOON, label: 'Closing Soon' },
            { value: LIFECYCLE.UNKNOWN, label: 'Check deadline' },
            { value: LIFECYCLE.CLOSED, label: 'Closed' },
          ].map((tab) => (
            <button
              key={tab.value}
              type="button"
              aria-pressed={lifecycleFilter === tab.value}
              className={`lifecycle-tab ${lifecycleFilter === tab.value ? 'is-active' : ''} lifecycle-tab--${tab.value}`}
              onClick={() => {
                setLifecycleFilter((l) => (l === tab.value ? 'All' : tab.value))
                setPage(1)
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Student Quick-Filter Pills */}
        <div className="sz-quick-pills" role="toolbar" aria-label="Student quick filters">
          <button
            type="button"
            className={`sz-quick-pill ${funding === 'Fully Funded' ? 'is-active' : ''}`}
            onClick={() => {
              setFunding((f) => (f === 'Fully Funded' ? 'All' : 'Fully Funded'))
              setPage(1)
            }}
          >
            🌟 Fully Funded
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${degree === 'Master' ? 'is-active' : ''}`}
            onClick={() => {
              setDegree((d) => (d === 'Master' ? 'All' : 'Master'))
              setPage(1)
            }}
          >
            🎓 Master's
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${degree === 'PhD' ? 'is-active' : ''}`}
            onClick={() => {
              setDegree((d) => (d === 'PhD' ? 'All' : 'PhD'))
              setPage(1)
            }}
          >
            🔬 PhD
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${degree === 'Bachelor' ? 'is-active' : ''}`}
            onClick={() => {
              setDegree((d) => (d === 'Bachelor' ? 'All' : 'Bachelor'))
              setPage(1)
            }}
          >
            🏛️ Bachelor's
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${country === 'Germany' ? 'is-active' : ''}`}
            onClick={() => {
              setCountry((c) => (c === 'Germany' ? 'All' : 'Germany'))
              setPage(1)
            }}
          >
            🇩🇪 Germany
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${country === 'Japan' ? 'is-active' : ''}`}
            onClick={() => {
              setCountry((c) => (c === 'Japan' ? 'All' : 'Japan'))
              setPage(1)
            }}
          >
            🇯🇵 Japan
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${country === 'UK' ? 'is-active' : ''}`}
            onClick={() => {
              setCountry((c) => (c === 'UK' ? 'All' : 'UK'))
              setPage(1)
            }}
          >
            🇬🇧 UK
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${country === 'USA' ? 'is-active' : ''}`}
            onClick={() => {
              setCountry((c) => (c === 'USA' ? 'All' : 'USA'))
              setPage(1)
            }}
          >
            🇺🇸 USA
          </button>
          <button
            type="button"
            className={`sz-quick-pill ${status === 'closing-soon' ? 'is-active' : ''}`}
            onClick={() => {
              setStatus((s) => (s === 'closing-soon' ? 'All' : 'closing-soon'))
              setPage(1)
            }}
          >
            ⏰ Closing Soon
          </button>
          {hasActiveControls && (
            <button
              type="button"
              className="sz-quick-pill sz-quick-pill--reset"
              onClick={resetControls}
            >
              🔄 Reset All
            </button>
          )}
        </div>
      </div>

      {isUsingFallback && (
        <div className="scholarship-list__source-notice" role="alert">
          <div>
            <strong>The live scholarship directory is unavailable.</strong>
            <span> {apiError || 'Please check your connection and try again.'}</span>
          </div>
          <button type="button" onClick={retryRequest}>Retry</button>
        </div>
      )}

      <div className="scholarship-list__summary" aria-live="polite">
        <p><strong>{totalResults}</strong> {resultLabel} found</p>
          <span>{isRefreshing ? 'Updating results...' : isUsingFallback ? 'The live directory is unavailable. Retry to load current data.' : hasActiveControls ? 'Matching your current search and filters.' : 'Compare funding, location and key dates.'}</span>
      </div>

      {isInitialLoading ? (
        <LoadingCards />
      ) : currentItems.length === 0 ? (
        <div className="empty-state">
          <span className="empty-state__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="m21 21-4.35-4.35m2.35-5.65a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z" />
            </svg>
          </span>
          <span>No matching scholarships</span>
          <p>Try broadening your search or reset the filters to explore every available opportunity.</p>
          <button type="button" className="empty-state__reset" onClick={resetControls}>Reset search and filters</button>
        </div>
      ) : (
        <div className="scholarship-grid" aria-busy={isRefreshing}>
          {currentItems.map((scholarship) => (
            <ScholarshipCard key={scholarship.id} scholarship={scholarship} />
          ))}
        </div>
      )}

      {pagination && pageCount > 1 && (
        <nav className="scholarship-pagination" aria-label="Scholarship pages">
          <button type="button" onClick={() => setPage((currentPage) => currentPage - 1)} disabled={page === 1 || isRefreshing}>
            Previous
          </button>
          <span>Page <strong>{page}</strong> of {pageCount}</span>
          <button type="button" onClick={() => setPage((currentPage) => currentPage + 1)} disabled={page === pageCount || isRefreshing}>
            Next
          </button>
        </nav>
      )}

      <span id="scholarship-search-hint" className="visually-hidden">Search scholarship names. Press Escape to clear your search.</span>
      {isUsingFallback && apiError && <span className="visually-hidden">{apiError}</span>}
    </section>
  )
}
