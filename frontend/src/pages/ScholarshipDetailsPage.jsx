import { Children, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ScholarshipActions from '../components/ScholarshipActions'
import SupervisorPanel from '../components/SupervisorPanel'
import { fetchScholarshipById, ScholarshipApiError, fetchScholarships } from '../services/scholarshipService'
import { getDeadlineLabel, getLastVerifiedLabel, getScholarshipStatus } from '../utils/scholarshipPresentation'
import {
  buildOfficialLinks,
  buildQuickFacts,
  buildVerificationRecord,
  detailImage,
  primaryApplyLink,
  readDate,
  readList,
  readText,
  readFundingDetails,
  verificationLabel,
} from '../utils/scholarshipDetail'
import './ScholarshipDetailsPage.css'
import { CANONICAL_ORIGIN } from '../services/canonicalOrigin'

/* Reveal on scroll, once. Each section plays a different role so the page
   does not read as one animation repeated down the column: headings
   rise, list items stagger, the image unmasks.

   `immediate` skips the observer entirely. The hero is above the fold
   and carries the LCP image, so gating it on an intersection would mean
   the largest paint waits on a callback. */
function useReveal({ threshold, immediate = false } = {}) {
  const ref = useRef(null)
  const [isVisible, setIsVisible] = useState(immediate)

  useEffect(() => {
    if (immediate) return undefined

    const element = ref.current
    if (!element) return undefined

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setIsVisible(true)
          observer.unobserve(element)
        }
      },
      { threshold: threshold ?? 0.12, rootMargin: '0px 0px -56px 0px' }
    )

    observer.observe(element)
    return () => observer.disconnect()
  }, [immediate, threshold])

  return [ref, isVisible]
}

function Reveal({ as: Tag = 'div', className = '', delay = 0, threshold, immediate = false, children }) {
  const [ref, isVisible] = useReveal({ threshold, immediate })
  return (
    <Tag
      ref={ref}
      className={`sz-reveal ${isVisible ? 'is-visible' : ''} ${className}`.trim()}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </Tag>
  )
}

/* ── Page states ─────────────────────────────────────────────────── */

function BackToDirectory({ label = 'All scholarships' }) {
  return (
    <Link to="/scholarships" className="sz-detail__back">
      <span aria-hidden="true">&larr;</span> {label}
    </Link>
  )
}

function PageMessage({ eyebrow, title, body, action, mark = '?' }) {
  return (
    <section className="sz-detail sz-detail--message">
      <BackToDirectory />
      <div className="sz-detail__empty">
        <span className="sz-detail__empty-mark" aria-hidden="true">{mark}</span>
        <p className="sz-detail__eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        <p>{body}</p>
        {action}
      </div>
    </section>
  )
}

function LoadingState() {
  return (
    <section className="sz-detail" aria-busy="true" aria-label="Loading scholarship details">
      <BackToDirectory />
      <div className="sz-detail__skeleton" aria-hidden="true">
        <span className="sz-detail__skeleton-media" />
        <span className="sz-detail__skeleton-line sz-detail__skeleton-line--title" />
        <span className="sz-detail__skeleton-line" />
        <span className="sz-detail__skeleton-line sz-detail__skeleton-line--short" />
      </div>
    </section>
  )
}

/* ── Building blocks ─────────────────────────────────────────────── */

/**
 * A labelled content block. Renders nothing at all when the data behind
 * it is absent, so the page never shows an empty shell for a section the
 * provider has not supplied. `children` is filtered for falsy values
 * first, because a block whose only children are `null` is as empty as
 * one with no children at all.
 */
function DetailBlock({ id, index, eyebrow, title, children, className = '' }) {
  const hasContent = Children.toArray(children).filter(Boolean).length > 0
  if (!hasContent) return null

  return (
    <Reveal as="section" className={`sz-detail__block ${className}`.trim()} aria-labelledby={id}>
      <header className="sz-detail__block-head">
        <div>
          {eyebrow ? <p className="sz-detail__eyebrow">{eyebrow}</p> : null}
          <h2 id={id}>{title}</h2>
        </div>
        {index ? <span className="sz-detail__index" aria-hidden="true">{index}</span> : null}
      </header>
      {children}
    </Reveal>
  )
}

/** Every item in the array is rendered. No truncation, ever. */
function DetailList({ items, ordered = false, variant = 'check' }) {
  if (!items.length) return null
  const List = ordered ? 'ol' : 'ul'
  return (
    <List className={`sz-detail__list sz-detail__list--${variant}`}>
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="sz-detail__list-item">
          <span className="sz-detail__list-index" aria-hidden="true">
            {ordered ? String(index + 1).padStart(2, '0') : null}
          </span>
          <span>{item}</span>
        </li>
      ))}
    </List>
  )
}

/* Long facts span two columns.

   The catalogue's long values are one-line answers to a different
   question than the short ones: "Fully Funded" is a label, "Government
   scholarship (500 seats for Bangladesh under Suborno Jayanti)" is a
   sentence. Packed into a 286px column the sentence wraps to six lines
   and the grid reads as an accident rather than as a set. Letting it
   take a second column, and only when the grid actually has a second
   column to give, keeps every value between two and three lines.

   The threshold is a character count, not a word count, because the
   break it is guarding against is a wrap: a 60-character value in a
   286px column is where the wrap begins. ``--wide`` is consumed only at
   600px and up so a one-column phone is unaffected. */
const WIDE_FACT_THRESHOLD = 60

function KeyValueGrid({ entries }) {
  if (!entries.length) return null
  return (
    <dl className="sz-detail__facts">
      {entries.map((entry) => (
        <div
          className={`sz-detail__fact${entry.value.length > WIDE_FACT_THRESHOLD ? ' sz-detail__fact--wide' : ''}`}
          key={entry.id}
        >
          <dt>{entry.label}</dt>
          <dd>{entry.value}</dd>
        </div>
      ))}
    </dl>
  )
}

/* ── Page ────────────────────────────────────────────────────────── */

export default function ScholarshipDetailsPage() {
  const { id } = useParams()
  const [scholarship, setScholarship] = useState(null)
  const [loadState, setLoadState] = useState('loading')
  const [retryVersion, setRetryVersion] = useState(0)
  const [imageFailed, setImageFailed] = useState(false)
  const requestIdRef = useRef(0)
  const backgroundRefreshInFlightRef = useRef(false)
  const lastBackgroundRefreshRef = useRef(0)
  const detailSignatureRef = useRef('')
  const BACKGROUND_REFRESH_THROTTLE_MS = 5000
  const [allScholarships, setAllScholarships] = useState([])
  const scholarshipId = Number(id)
  const hasValidScholarshipId = Number.isInteger(scholarshipId) && scholarshipId > 0
  const latestScholarshipIdRef = useRef(scholarshipId)
  useEffect(() => {
    latestScholarshipIdRef.current = scholarshipId
  }, [scholarshipId])

  // Load a small directory page once for related cards only; never poll it with
  // the detail refresh and never tie the detail fetch to its array identity.
  useEffect(() => {
    let cancelled = false
    fetchScholarships({ page: 1, limit: 24 })
      .then((directory) => {
        if (cancelled) return
        setAllScholarships(Array.isArray(directory?.items) ? directory.items : [])
      })
      .catch(() => {
        if (!cancelled) setAllScholarships([])
      })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!hasValidScholarshipId) return undefined

    const controller = new AbortController()
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId
    const startRequest = window.setTimeout(() => {
      setScholarship(null)
      setLoadState('loading')
      setImageFailed(false)

      fetchScholarshipById(scholarshipId, { signal: controller.signal })
        .then((response) => {
          if (controller.signal.aborted || requestId !== requestIdRef.current) return
          detailSignatureRef.current = JSON.stringify(response)
          setScholarship(response)
          setLoadState('success')
        })
        .catch((error) => {
          if (controller.signal.aborted || requestId !== requestIdRef.current) return

          if (error instanceof ScholarshipApiError && error.status === 404) {
            setLoadState('missing')
            return
          }

          setLoadState('error')
        })
    }, 0)

    return () => {
      window.clearTimeout(startRequest)
      controller.abort()
    }
  }, [hasValidScholarshipId, retryVersion, scholarshipId])

  useEffect(() => {
    if (!hasValidScholarshipId) return undefined
    if (typeof window === 'undefined') return undefined

    const refreshDetail = async () => {
      const now = Date.now()
      if (now - lastBackgroundRefreshRef.current < BACKGROUND_REFRESH_THROTTLE_MS) return
      if (backgroundRefreshInFlightRef.current) return
      if (document.visibilityState !== 'visible') return
      lastBackgroundRefreshRef.current = now
      backgroundRefreshInFlightRef.current = true
      const targetId = latestScholarshipIdRef.current

      try {
        const [detailResult] = await Promise.allSettled([fetchScholarshipById(targetId)])
        if (targetId !== latestScholarshipIdRef.current) return

        if (detailResult.status === 'fulfilled') {
          const next = detailResult.value
          const signature = JSON.stringify(next)
          // Only replace the rendered record when it actually changed. Replacing
          // the object unconditionally re-rendered the whole detail tree (and
          // reset the related-card array identity) on every 45s poll or focus.
          if (signature !== detailSignatureRef.current) {
            detailSignatureRef.current = signature
            setScholarship(next)
            setLoadState('success')
          }
        }
      } finally {
        backgroundRefreshInFlightRef.current = false
      }
    }

    const onFocus = () => {
      if (document.visibilityState === 'visible') void refreshDetail()
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') void refreshDetail()
    }
    const onOnline = () => {
      void refreshDetail()
    }
    const onStorage = (event) => {
      if (event.key === 'scholarzone:data-refresh') void refreshDetail()
    }

    let channel = null
    const onBroadcast = (event) => {
      if (event?.data?.type === 'scholarships:refresh' && event?.data?.source !== (window.__szTabId || '')) {
        void refreshDetail()
      }
    }
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel('scholarzone:data-refresh')
      channel.addEventListener('message', onBroadcast)
    }

    window.addEventListener('focus', onFocus)
    window.addEventListener('online', onOnline)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('storage', onStorage)

    return () => {
      window.removeEventListener('focus', onFocus)
      window.removeEventListener('online', onOnline)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('storage', onStorage)
      if (channel) {
        channel.removeEventListener('message', onBroadcast)
        channel.close?.()
      }
    }
  }, [hasValidScholarshipId])

  // SEO: inject meta tags and JSON-LD structured data
  useEffect(() => {
    /* A scholarship that does not exist must not look indexable. The server
       already answers 404 for an unknown path, but a client-side navigation to
       a bad id renders inside a live page with status 200, and Google can index
       that as a thin duplicate. Saying noindex here is the honest signal in
       both cases; it is removed as soon as a real record renders.

       States:
       - loading: initial fetch in progress, no data yet. Do not emit noindex
         (the initial index.html carries index,follow and removing it without
         a replacement would leave no signal; default is index,follow).
       - success: valid scholarship loaded from the API. Indexable.
       - missing: genuinely not found (404). Emit noindex.
       - error: failed to load and no data available. Emit noindex.

       Note: Closed scholarships ARE indexable for historical reference and
       programme identity preservation. Only archived/quarantined/missing records
       get noindex. */
    document.querySelectorAll('[data-sz-seo]').forEach(el => el.remove())
    const isGenuinelyMissing = loadState === 'missing' || (loadState === 'error' && !scholarship)
    if (isGenuinelyMissing) {
      document.title = 'Scholarship · ScholarZone'
      const noindex = document.createElement('meta')
      noindex.name = 'robots'
      noindex.content = 'noindex, follow'
      noindex.setAttribute('data-sz-seo', 'true')
      document.head.appendChild(noindex)
      return () => {
        document.querySelectorAll('[data-sz-seo]').forEach(el => el.remove())
      }
    }
    if (!scholarship) return
    const baseUrl = CANONICAL_ORIGIN
    const canonicalUrl = `${baseUrl}/scholarships/${scholarship.id}`
    const imageUrl = detailImage(scholarship)?.url
    const providerName = readText(scholarship.official_source)
    const description = readText(scholarship.description)
    const eligibility = readList(scholarship.eligibility)
    const descriptionText = description || `${scholarship.title} – ${providerName || 'Scholarship'} opportunity.`

    // One title per scholarship, from the record's own fields. No count, no
    // deadline and no funding claim is added here, because those change and a
    // stale one in a search snippet is a claim we cannot stand behind.
    const pageTitle = `${scholarship.title} | ScholarZone`
    const previousTitle = document.title
    document.title = pageTitle
    
    // Remove existing SEO tags we may have added
    document.querySelectorAll('[data-sz-seo]').forEach(el => el.remove())
    
    const metaTags = [
      { name: 'description', content: descriptionText.slice(0, 160) },
      { property: 'og:title', content: pageTitle },
      { property: 'og:description', content: descriptionText.slice(0, 300) },
      { property: 'og:url', content: canonicalUrl },
      { property: 'og:type', content: 'website' },
      { property: 'og:image', content: imageUrl || '' },
      // An image card with no image is a broken preview, so the card type
      // follows whether the record actually has an official image.
      { name: 'twitter:card', content: imageUrl ? 'summary_large_image' : 'summary' },
      { name: 'twitter:title', content: pageTitle },
      { name: 'twitter:description', content: descriptionText.slice(0, 300) },
      { name: 'twitter:image', content: imageUrl || '' },
      { name: 'robots', content: 'index, follow' },
    ]
    
    metaTags.forEach(meta => {
      const el = document.createElement('meta')
      Object.entries(meta).forEach(([k, v]) => { if (v) el.setAttribute(k, v) })
      el.setAttribute('data-sz-seo', 'true')
      document.head.appendChild(el)
    })
    
    // Canonical link
    const canonical = document.createElement('link')
    canonical.rel = 'canonical'
    canonical.href = canonicalUrl
    canonical.setAttribute('data-sz-seo', 'true')
    document.head.appendChild(canonical)
    
    /* Structured data.
       The previous implementation declared '@type': 'Scholarship'. That type
       is not a Google rich-result type, so it earned nothing, and it asserted
       a thing schema.org does not define for a listing page. The page is
       genuinely an editorial article about one specific award, so it is
       described as a ScholarArticle, with the issuer and the breadcrumbs
       attached as a graph. Every value below is copied from data rendered
       elsewhere on this same page; nothing is invented, and no rating,
       review, award or popularity figure is asserted. */
    const publisher = providerName || undefined
    const structuredData = {
      '@context': 'https://schema.org',
      '@graph': [
        {
          '@type': 'ScholarArticle',
          headline: scholarship.title,
          name: scholarship.title,
          description: descriptionText,
          url: canonicalUrl,
          ...(imageUrl ? { image: imageUrl } : {}),
          ...(publisher ? { publisher: { '@type': 'Organization', name: publisher } } : {}),
          ...(scholarship.degree ? { educationalLevel: scholarship.degree } : {}),
          ...(eligibility.length > 0 ? { about: eligibility.join('; ') } : {}),
          ...(scholarship.official_source_url
            ? { sameAs: [scholarship.official_source_url] }
            : {}),
          ...(scholarship.last_verified_at
            ? { dateModified: String(scholarship.last_verified_at).slice(0, 10) }
            : {}),
          isAccessibleForFree: true,
        },
        {
          '@type': 'BreadcrumbList',
          itemListElement: [
            { '@type': 'ListItem', position: 1, name: 'Home', item: `${baseUrl}/` },
            { '@type': 'ListItem', position: 2, name: 'Scholarships', item: `${baseUrl}/scholarships` },
            { '@type': 'ListItem', position: 3, name: scholarship.title, item: canonicalUrl },
          ],
        },
      ],
    }

    const script = document.createElement('script')
    script.type = 'application/ld+json'
    script.setAttribute('data-sz-seo', 'true')
    script.textContent = JSON.stringify(structuredData, null, 2)
    document.head.appendChild(script)
    
    // Cleanup
    return () => {
      document.querySelectorAll('[data-sz-seo]').forEach(el => el.remove())
      document.title = previousTitle
    }
  }, [scholarship, loadState])

  const providerName = readText(scholarship?.official_source)

  const related = useMemo(() => allScholarships
    .filter((item) => item.id !== scholarshipId && (
      item.country === scholarship?.country || item.degree === scholarship?.degree
    ))
    .slice(0, 3), [allScholarships, scholarshipId, scholarship?.country, scholarship?.degree])

  if (!hasValidScholarshipId) {
    return (
      <PageMessage
        mark="?"
        eyebrow="Scholarship directory"
        title="Scholarship not found"
        body="The scholarship you requested is unavailable or the link is incorrect."
        action={<Link to="/scholarships" className="sz-detail__action">Browse scholarships <span aria-hidden="true">&rarr;</span></Link>}
      />
    )
  }

  if (loadState === 'loading') return <LoadingState />

  if (loadState === 'missing') {
    return (
      <PageMessage
        mark="?"
        eyebrow="Scholarship directory"
        title="Scholarship not found"
        body="The scholarship you requested is unavailable or the link is incorrect."
        action={<Link to="/scholarships" className="sz-detail__action">Browse scholarships <span aria-hidden="true">&rarr;</span></Link>}
      />
    )
  }

  if (loadState === 'error' || !scholarship) {
    return (
      <PageMessage
        mark="!"
        eyebrow="Connection issue"
        title="Scholarship details couldn’t be loaded"
        body="Please try again. You can also return to the directory and keep exploring."
        action={<button type="button" className="sz-detail__action" onClick={() => setRetryVersion((v) => v + 1)}>Try again</button>}
      />
    )
  }

  // The pill says whether this record is currently verified against its awarding
  // body's own page. It used to read `scholarship.verified`, the legacy boolean
  // that records a source was inspected at some point and is true on every public
  // record - and it defaulted to true when absent, so a record that had never been
  // checked still claimed "Verified listing". The authoritative state is
  // verification_status; anything else is unresolved and says so.
  const isVerified = scholarship.verification_status === 'active'
  const deadlineStatus = getScholarshipStatus(scholarship)
  const image = detailImage(scholarship)
  const applyUrl = primaryApplyLink(scholarship)
  const applyHost = (() => {
    if (!applyUrl) return null
    try { return new URL(applyUrl).hostname.replace(/^www\./, '') } catch { return null }
  })()

const description = readText(scholarship.description)
  const quickFacts = buildQuickFacts(scholarship)
  const benefits = readList(scholarship.benefits)
  const coverage = readList(scholarship.coverage)
  const eligibilitySummary = readText(scholarship.eligibility_summary)
  const eligibility = readList(scholarship.eligibility)
  const requirements = readList(scholarship.requirements)
  const documents = readList(scholarship.documents) || readList(scholarship.required_documents)
  const applicationMethod = readList(scholarship.application_method)
  const englishRequirement = readText(scholarship.english_requirement)
  const bestFit = readText(scholarship.best_fit)
  const selectionNotes = readText(scholarship.selection_notes)
  const notes = readText(scholarship.notes)
  const officialLinks = buildOfficialLinks(scholarship)
  const verification = buildVerificationRecord(scholarship)
  const verificationState = verificationLabel(scholarship.verification_status)

  // Academic eligibility fields
  const departments = readList(scholarship.departments)
  const eligibleFields = readList(scholarship.eligible_fields)
  const eligibleProgrammes = readList(scholarship.eligible_programmes)
  const academicProvenance = scholarship.academic_provenance || {}

  // Funding & coverage fields
  const fundingAmount = scholarship.funding_amount
  const fundingCurrency = scholarship.funding_currency
  const fundingPeriod = scholarship.funding_period
  const fullyFunded = scholarship.fully_funded
  const tuitionCoverage = scholarship.tuition_coverage
  const livingCostCoverage = scholarship.living_cost_coverage
  const travelCoverage = scholarship.travel_coverage
  const duration = readText(scholarship.duration)
  const applicationPeriod = readText(scholarship.application_period)
  const programType = readText(scholarship.program_type)

  // Structured funding details (track-specific)
  const fundingDetails = readFundingDetails(scholarship.funding_details)

  // Compute whether to show funding section
  const showFunding = (
    (fundingAmount !== null && fundingAmount !== undefined) ||
    fundingCurrency || fundingPeriod ||
    fullyFunded !== null && fullyFunded !== undefined ||
    tuitionCoverage !== null && tuitionCoverage !== undefined ||
    livingCostCoverage !== null && livingCostCoverage !== undefined ||
    travelCoverage !== null && travelCoverage !== undefined ||
    duration || applicationPeriod || programType ||
    fundingDetails.length > 0
  )

  return (
    <article className="sz-detail">
      <BackToDirectory />

      {/* 01 — HERO: image-led, editorial. The image is the anchor and the
          title is set against it rather than beneath a generic banner. */}
      <header className="sz-detail-hero">
        <Reveal className="sz-detail-hero__media" immediate>
          {image && !imageFailed ? (
            <img
              className="sz-detail-hero__image"
              data-fit={image.fit ?? 'cover'}
              src={image.url}
              alt={image.alt}
              loading="eager"
              decoding="async"
              onError={() => setImageFailed(true)}
            />
          ) : (
            /* The designed placeholder doubles as the failure state, so a
               dead image URL degrades to a composed surface rather than a
               broken frame leaking the alt text. */
            <div className="sz-detail-hero__placeholder" role="img" aria-label={image?.alt ?? scholarship.title}>
              <span>{scholarship.country}</span>
            </div>
          )}
          {image?.sourceType ? (
            <span className="sz-detail-hero__image-credit">{image.sourceType}</span>
          ) : null}
        </Reveal>

        <Reveal className="sz-detail-hero__content" delay={80} immediate>
          <div className="sz-detail-hero__badges">
            <span className={`sz-detail-pill sz-detail-pill--status sz-detail-pill--${deadlineStatus.className}`}>
              {deadlineStatus.label}
            </span>
            <span className={`sz-detail-pill ${isVerified ? 'sz-detail-pill--verified' : 'sz-detail-pill--unverified'}`}>
              {isVerified ? 'Verified listing' : 'Confirm with provider'}
            </span>
            {verificationState ? (
              <span className="sz-detail-pill sz-detail-pill--quiet">{verificationState}</span>
            ) : null}
          </div>

          <h1 className="sz-detail-hero__title">{scholarship.title}</h1>

          <p className="sz-detail-hero__meta">
            {[readText(scholarship.country), readText(scholarship.region), readText(scholarship.degree)]
              .filter(Boolean)
              .join(' · ')}
          </p>

          {providerName ? (
            <p className="sz-detail-hero__provider">
              Provided by <strong>{providerName}</strong>
            </p>
          ) : null}

          {/* Italy DSU guide link for Italian scholarships */}
          {scholarship.country === 'Italy' && (
            <div className="sz-detail-hero__dsu-link">
              <Link to="/scholarships/italy-dsu" className="sz-detail__text-link sz-detail-hero__dsu-link">
                <span aria-hidden="true">🇮🇹</span>
                <strong>Italy DSU Guide</strong> — Regional right-to-study funding explained
                <span aria-hidden="true">→</span>
              </Link>
            </div>
          )}

          <div className="sz-detail-hero__actions">
            {applyUrl ? (
              <a
                href={applyUrl}
                target="_blank"
                rel="noreferrer"
                className="p-btn sz-detail-hero__apply"
              >
                Apply on the official site
                <span aria-hidden="true">↗</span>
              </a>
            ) : (
              <span className="sz-detail-hero__apply sz-detail-hero__apply--disabled" aria-disabled="true">
                No application link published yet
              </span>
            )}
            <ScholarshipActions scholarshipId={scholarship.id} variant="details" />
          </div>

          {applyHost ? (
            <p className="sz-detail-hero__host">
              You will be sent to <span>{applyHost}</span> — apply only on the official site.
            </p>
          ) : null}
        </Reveal>

        {/* Supervisor discovery is a first-class section of every scholarship,
            including the ones that have nothing verified yet. Hiding it when the
            count is zero would make an unsearched record indistinguishable from a
            feature that does not exist, which is the opposite of what this panel
            is for. Placed after the hero rather than inside it: the hero
            summarises the award, and a list of academics is not part of that. */}
        <SupervisorPanel scholarshipId={scholarship.id} />
      </header>

      {/* Sticky summary — the deadline and the two decisions stay reachable
          while the reader works through a long record. */}
      <Reveal className="sz-detail-summary" threshold={0.05}>
        <div className="sz-detail-summary__deadline">
          <span>Application deadline</span>
          <strong className={`sz-detail-summary__value--${deadlineStatus.className}`}>
            {getDeadlineLabel(scholarship)}
          </strong>
          {scholarship.deadline_precision === 'month' ? (
            <em>Month only — confirm the exact date with the provider</em>
          ) : null}
        </div>
        <div className="sz-detail-summary__facts">
          {quickFacts.slice(0, 4).map((fact) => (
            <div key={fact.id}>
              <span>{fact.label}</span>
              <strong>{fact.value}</strong>
            </div>
          ))}
        </div>
        {applyUrl ? (
          <a href={applyUrl} target="_blank" rel="noreferrer" className="p-btn sz-detail-summary__apply">
            Apply <span aria-hidden="true">↗</span>
          </a>
        ) : null}
      </Reveal>

      {/* 02 — QUICK FACTS */}
      <DetailBlock
        id="facts"
        index="01"
        eyebrow="At a glance"
        title="Key information"
        className="sz-detail__block--facts"
      >
        <KeyValueGrid entries={quickFacts} />
      </DetailBlock>

      {/* 02b — FUNDING & COVERAGE */}
      {showFunding && (
        <DetailBlock
          id="funding"
          index="02"
          eyebrow="Award economics"
          title="Funding & coverage"
          className="sz-detail__block--prose"
        >
          <dl className="sz-detail__funding-facts">
            {fullyFunded !== null && fullyFunded !== undefined && (
              <>
                <dt>Fully funded</dt>
                <dd>{fullyFunded === true ? 'Yes' : fullyFunded === false ? 'No' : 'Not confirmed'}</dd>
              </>
            )}
            {(fundingAmount !== null && fundingAmount !== undefined) && (
              <>
                <dt>Amount</dt>
                <dd>
                  {Number(fundingAmount).toLocaleString()} {fundingCurrency || ''}
                  {fundingPeriod ? ` / ${fundingPeriod}` : ''}
                </dd>
              </>
            )}
            {tuitionCoverage !== null && tuitionCoverage !== undefined && (
              <>
                <dt>Tuition</dt>
                <dd>{tuitionCoverage ? 'Covered' : 'Not covered'}</dd>
              </>
            )}
            {livingCostCoverage !== null && livingCostCoverage !== undefined && (
              <>
                <dt>Living costs</dt>
                <dd>{livingCostCoverage ? 'Covered' : 'Not covered'}</dd>
              </>
            )}
            {travelCoverage !== null && travelCoverage !== undefined && (
              <>
                <dt>Travel</dt>
                <dd>{travelCoverage ? 'Covered' : 'Not covered'}</dd>
              </>
            )}
{duration && (
                <>
                  <dt>Duration</dt>
                  <dd>{duration}</dd>
                </>
              )}
              {applicationPeriod && (
                <>
                  <dt>Application period</dt>
                  <dd>{applicationPeriod}</dd>
                </>
              )}
              {programType && (
                <>
                  <dt>Programme type</dt>
                  <dd>{programType}</dd>
                </>
              )}
            </dl>
</DetailBlock>
        )}

        {/* 02c — FUNDING DETAILS BY TRACK (structured funding_details) */}
        {fundingDetails.length > 0 && (
          <DetailBlock
            id="funding-details"
            index="02b"
            eyebrow="Award economics"
            title="Funding details by track"
            className="sz-detail__block--prose"
          >
            {fundingDetails.map((track, trackIdx) => (
              <div key={trackIdx} className="sz-detail__funding-track">
                {(track.programme || track.track_name) && (
                  <h4 className="sz-detail__funding-track-title">
                    {track.programme || ''}{track.programme && track.track_name ? ' — ' : ''}{track.track_name || ''}
                  </h4>
                )}
                <dl className="sz-detail__funding-facts">
                  {track.amount != null && track.currency && (
                    <>
                      <dt>Amount</dt>
                      <dd>
                        {Number(track.amount).toLocaleString()} {track.currency}
                        {track.payment_period ? ` / ${track.payment_period}` : ''}
                      </dd>
                    </>
                  )}
                  {track.amount != null && !track.currency && (
                    <>
                      <dt>Amount</dt>
                      <dd>
                        {Number(track.amount).toLocaleString()}
                        {track.payment_period ? ` / ${track.payment_period}` : ''}
                      </dd>
                    </>
                  )}
                  {track.tuition_coverage != null && (
                    <>
                      <dt>Tuition</dt>
                      <dd>{track.tuition_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.living_cost_coverage != null && (
                    <>
                      <dt>Living costs</dt>
                      <dd>{track.living_cost_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.accommodation_coverage != null && (
                    <>
                      <dt>Accommodation</dt>
                      <dd>{track.accommodation_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.travel_coverage != null && (
                    <>
                      <dt>Travel</dt>
                      <dd>{track.travel_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.insurance_coverage != null && (
                    <>
                      <dt>Insurance</dt>
                      <dd>{track.insurance_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.other_coverage != null && (
                    <>
                      <dt>Other benefits</dt>
                      <dd>{track.other_coverage ? 'Covered' : 'Not covered'}</dd>
                    </>
                  )}
                  {track.duration && (
                    <>
                      <dt>Duration</dt>
                      <dd>{track.duration}</dd>
                    </>
                  )}
                  {track.conditions && (
                    <>
                      <dt>Conditions</dt>
                      <dd>{track.conditions}</dd>
                    </>
                  )}
                  {track.official_source_url && (
                    <>
                      <dt>Official source</dt>
                      <dd>
                        <a href={track.official_source_url} target="_blank" rel="noreferrer" className="sz-detail__text-link">
                          View source <span aria-hidden="true">↗</span>
                        </a>
                      </dd>
                    </>
                  )}
                  {track.verification_date && (
                    <>
                      <dt>Verified</dt>
                      <dd>{track.verification_date}</dd>
                    </>
                  )}
                </dl>
              </div>
            ))}
          </DetailBlock>
        )}

        {/* 03 — ABOUT */}
      <DetailBlock
        id="about"
        index="02"
        eyebrow="About"
        title="Overview"
        className="sz-detail__block--prose"
      >
        {description ? <p className="sz-detail__prose">{description}</p> : null}
        {bestFit ? (
          <aside className="sz-detail__callout">
            <span className="sz-detail__callout-label">Best fit</span>
            <p>{bestFit}</p>
          </aside>
        ) : null}
      </DetailBlock>

      {/* 04 — BENEFITS + COVERAGE. The wrapper always renders; each
          block drops itself when its list is empty, and the auto-fit
          grid collapses to one column. */}
      {(benefits.length > 0 || coverage.length > 0) && (
        <Reveal className="sz-detail__block sz-detail__block--pair" threshold={0.08}>
          <DetailBlock id="benefits" eyebrow="Funding support" title="Benefits">
            <DetailList items={benefits} />
          </DetailBlock>
          <DetailBlock id="coverage" eyebrow="What it pays for" title="Coverage">
            <DetailList items={coverage} />
          </DetailBlock>
        </Reveal>
      )}

      {/* 05 — ELIGIBILITY */}
      {(eligibilitySummary || eligibility.length > 0) && (
        <DetailBlock
          id="eligibility"
          index="03"
          eyebrow="Who can apply"
          title="Eligibility"
          className="sz-detail__block--prose"
        >
          {eligibilitySummary ? (
            <p className="sz-detail__lead">{eligibilitySummary}</p>
          ) : null}
          <DetailList items={eligibility} />
        </DetailBlock>
      )}

      {/* 05b — ACADEMIC ELIGIBILITY (Departments, Fields, Programmes) */}
      {(departments.length > 0 || eligibleFields.length > 0 || eligibleProgrammes.length > 0) && (
        <DetailBlock
          id="academic-eligibility"
          index="03b"
          eyebrow="Academic scope"
          title="Departments & fields"
          className="sz-detail__block--prose"
        >
          {departments.length > 0 && (
            <div className="sz-detail__academic-section">
              <h4 className="sz-detail__academic-subtitle">Departments</h4>
              <DetailList items={departments} />
              {academicProvenance.departments === 'inferred' && (
                <p className="sz-detail__prose sz-detail__prose--muted">
                  Departments inferred from programme structure; confirm with the awarding body.
                </p>
              )}
            </div>
          )}
          {eligibleFields.length > 0 && (
            <div className="sz-detail__academic-section">
              <h4 className="sz-detail__academic-subtitle">Eligible fields of study</h4>
              <DetailList items={eligibleFields} />
              {academicProvenance.eligible_fields === 'inferred' && (
                <p className="sz-detail__prose sz-detail__prose--muted">
                  Fields inferred from programme description; confirm with the awarding body.
                </p>
              )}
            </div>
          )}
          {eligibleProgrammes.length > 0 && (
            <div className="sz-detail__academic-section">
              <h4 className="sz-detail__academic-subtitle">Specific programmes</h4>
              <DetailList items={eligibleProgrammes} />
              {academicProvenance.eligible_programmes === 'inferred' && (
                <p className="sz-detail__prose sz-detail__prose--muted">
                  Programme names inferred from official sources; confirm exact eligibility.
                </p>
              )}
            </div>
          )}
          {(departments.length === 0 && eligibleFields.length === 0 && eligibleProgrammes.length === 0) && (
            <p className="sz-detail__prose sz-detail__prose--muted">
              No specific department or field restrictions confirmed from official sources.
            </p>
          )}
        </DetailBlock>
      )}

      {/* 06 — REQUIREMENTS + DOCUMENTS */}
      {(requirements.length > 0 || documents.length > 0) && (
        <Reveal className="sz-detail__block sz-detail__block--pair" threshold={0.08}>
          <DetailBlock id="requirements" eyebrow="Prepare your application" title="Requirements">
            <DetailList items={requirements} />
          </DetailBlock>
          <DetailBlock id="documents" eyebrow="Paperwork" title="Documents">
            <DetailList items={documents} />
          </DetailBlock>
        </Reveal>
      )}

      {/* 07 — ENGLISH REQUIREMENT */}
      <DetailBlock
        id="english"
        index="04"
        eyebrow="Language"
        title="English requirement"
        className="sz-detail__block--prose"
      >
        {englishRequirement ? <p className="sz-detail__prose">{englishRequirement}</p> : null}
      </DetailBlock>

      {/* 08 — APPLICATION METHOD */}
      <DetailBlock
        id="how-to-apply"
        index="05"
        eyebrow="How to apply"
        title="Application method"
        className="sz-detail__block--prose"
      >
        {applicationMethod.length > 0 ? (
          <DetailList items={applicationMethod} ordered />
        ) : null}
      </DetailBlock>

      {/* 09 — SELECTION NOTES + GENERAL NOTES */}
      {(selectionNotes || notes) && (
        <Reveal className="sz-detail__block sz-detail__block--pair" threshold={0.08}>
          <DetailBlock id="selection" eyebrow="Selection" title="Selection notes">
            {selectionNotes ? <p className="sz-detail__prose">{selectionNotes}</p> : null}
          </DetailBlock>
          <DetailBlock id="notes" eyebrow="Additional" title="Listing notes">
            {notes ? <p className="sz-detail__prose">{notes}</p> : null}
          </DetailBlock>
        </Reveal>
      )}

      {/* 10 — OFFICIAL SOURCE */}
      {officialLinks.length > 0 && (
        <DetailBlock
          id="official"
          index="06"
          eyebrow="Apply safely"
          title="Official sources"
          className="sz-detail__block--sources"
        >
          <ul className="sz-detail__links">
            {officialLinks.map((link) => (
              <li key={link.id}>
                <a href={link.url} target="_blank" rel="noreferrer" className="p-ap sz-detail__link">
                  <span className="sz-detail__link-body">
                    <strong>{link.label}</strong>
                    <em>{link.note}</em>
                  </span>
                  <span className="sz-detail__link-host">
                    {link.host} <span aria-hidden="true">↗</span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </DetailBlock>
      )}

      {/* 11 — VERIFICATION RECORD */}
      {verification ? (
        <DetailBlock
          id="verification"
          index="07"
          eyebrow="Provenance"
          title="Verification record"
          className="sz-detail__block--verification"
        >
          <div className="sz-detail__verify">
            <KeyValueGrid entries={verification.entries} />
            {verification.notes ? (
              <p className="sz-detail__prose sz-detail__prose--muted">{verification.notes}</p>
            ) : null}
            {verification.image ? (
              <div className="sz-detail__verify-image">
                <span className="sz-detail__eyebrow">Image provenance</span>
                <KeyValueGrid
                  entries={[
                    { id: 'src', label: 'Image source', value: verification.image.source },
                    { id: 'kind', label: 'Asset type', value: verification.image.kind },
                    { id: 'at', label: 'Image verified', value: verification.image.verified },
                  ].filter((entry) => entry.value)}
                />
                {verification.image.sourceUrl ? (
                  <a
                    href={verification.image.sourceUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="sz-detail__text-link"
                  >
                    View the source page <span aria-hidden="true">↗</span>
                  </a>
                ) : null}
              </div>
            ) : null}
          </div>
        </DetailBlock>
      ) : null}

      {/* 12 — FINAL CTA */}
      <Reveal as="section" className="sz-detail__closing" threshold={0.1}>
        <div className="sz-detail__closing-inner">
          <p className="sz-detail__eyebrow">Next step</p>
          <h2>{applyUrl ? 'Apply through the official source' : 'Confirm the details with the provider'}</h2>
          <p>
            {applyUrl
              ? 'ScholarZone does not accept applications. Continue on the awarding body’s own site so your details reach them directly.'
              : 'No application link has been confirmed for this listing. Check the official sources above before applying.'}
          </p>
          <div className="sz-detail__closing-actions">
            {applyUrl ? (
              <a href={applyUrl} target="_blank" rel="noreferrer" className="p-btn sz-detail-hero__apply">
                Apply on the official site <span aria-hidden="true">↗</span>
              </a>
            ) : null}
            <Link to="/scholarships" className="sz-detail__text-link">
              Keep browsing <span aria-hidden="true">&rarr;</span>
            </Link>
          </div>
          <p className="sz-detail__closing-meta">
            {getLastVerifiedLabel(scholarship.last_verified_at)}
            {readDate(scholarship.updated_at) ? ` · updated ${readDate(scholarship.updated_at)}` : ''}
          </p>
        </div>
      </Reveal>

      {/* 13 — RELATED */}
      {related.length > 0 && (
        <Reveal as="section" className="sz-detail__related" threshold={0.08}>
          <header className="sz-detail__related-head">
            <div>
              <p className="sz-detail__eyebrow">Keep exploring</p>
              <h2>Related scholarships</h2>
            </div>
            <Link to="/scholarships" className="sz-detail__text-link">
              Browse all <span aria-hidden="true">&rarr;</span>
            </Link>
          </header>
          <ul className="sz-detail__related-grid">
            {related.map((item) => (
              <li key={item.id}>
                <Link to={`/scholarships/${item.id}`} className="sz-detail__related-card">
                  <span className="sz-detail__related-funding">{item.funding}</span>
                  <strong>{item.title}</strong>
                  <small>{[item.country, item.degree].filter(Boolean).join(' · ')}</small>
                </Link>
              </li>
            ))}
          </ul>
        </Reveal>
      )}
    </article>
  )
}
