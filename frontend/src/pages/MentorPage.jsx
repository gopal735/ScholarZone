/**
 * GROUNDed AI Mentor.
 *
 * Access is resolved from the server, not from the browser. The route is
 * registered plainly rather than wrapped in `ProtectedRoute`, for the reason the
 * dashboard and the workspace state in `App.jsx`: a client-side guard can only
 * trust a value the browser supplied. So the page asks, and a 401 is what puts it
 * into its signed-out state.
 *
 * `useAuth` is still read, but only to *offer* a sign-in link sooner. It never
 * decides what is shown, and the server's answer still overrules it - which is
 * why a revoked session on an already-open tab ends in the signed-out state here
 * too.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import MentorAnswer from '../components/mentor/MentorAnswer'
import MentorComposer from '../components/mentor/MentorComposer'
import { useAuth } from '../hooks/useAuth'
import { useReducedMotion } from '../hooks/useReducedMotion'
import {
  MentorRateLimitedError,
  MentorUnauthenticatedError,
  askMentor,
  fetchMentorOverview,
} from '../services/mentorService'
import { sourceLabel } from '../services/mentorPresentation'

import './MentorPage.css'

const PAGE_STATUS = Object.freeze({
  LOADING: 'loading',
  READY: 'ready',
  ERROR: 'error',
  UNAUTHENTICATED: 'unauthenticated',
})

const DEFAULT_MAX_LENGTH = 2000

function Skeleton() {
  return (
    <div className="mentor-page__skeleton" data-testid="mentor-loading">
      <span />
      <span />
      <span />
    </div>
  )
}

export default function MentorPage() {
  const { status: authStatus } = useAuth()
  const reducedMotion = useReducedMotion()

  const [status, setStatus] = useState(PAGE_STATUS.LOADING)
  const [overview, setOverview] = useState(null)
  const [answer, setAnswer] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [asking, setAsking] = useState(false)
  const answerRef = useRef(null)
  const lastQuestionRef = useRef('')

  // Load only. The mount path sets state inside promise callbacks so a component
  // that unmounts mid-flight never writes to a dead tree.
  useEffect(() => {
    let cancelled = false
    fetchMentorOverview().then(
      (data) => {
        if (cancelled) return
        setOverview(data)
        setStatus(PAGE_STATUS.READY)
      },
      () => {
        if (cancelled) return
        // The overview is only a list of suggestions, so failing to load it must
        // not block the page: the composer and its own limits still work.
        setStatus(PAGE_STATUS.READY)
      },
    )
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const previous = document.title
    document.title = 'Mentor · ScholarZone'
    const robots = document.createElement('meta')
    robots.name = 'robots'
    robots.content = 'noindex, nofollow'
    robots.setAttribute('data-sz-seo', 'true')
    document.head.appendChild(robots)
    return () => {
      document.title = previous
      document.head.removeChild(robots)
    }
  }, [])

  // A new answer moves focus to itself so a keyboard or screen-reader user is
  // not left at the composer, still pointing at the question they just asked.
  useEffect(() => {
    if (answer && answerRef.current) answerRef.current.focus()
  }, [answer])

  const submit = useCallback(async (questionText) => {
    const message = (questionText ?? lastQuestionRef.current ?? '').trim()
    if (!message || asking) return false
    lastQuestionRef.current = message
    setAsking(true)
    setNotice(null)
    setError(null)
    try {
      const result = await askMentor(message)
      setAnswer(result)
      return true
    } catch (caught) {
      // A failure clears the previous answer. Leaving it on screen would answer a
      // question the student did not ask, about a state they have moved on from.
      setAnswer(null)
      if (caught instanceof MentorUnauthenticatedError) {
        setStatus(PAGE_STATUS.UNAUTHENTICATED)
      } else if (caught instanceof MentorRateLimitedError) {
        setNotice({
          type: 'error',
          message: `${caught.message}${
            caught.retryAfterSeconds ? ` Try again in about ${caught.retryAfterSeconds} seconds.` : ''
          }`,
        })
      } else {
        setError(caught)
      }
      return false
    } finally {
      setAsking(false)
    }
  }, [asking])

  const askSuggested = useCallback(
    (suggestion) => {
      // Ask straight away: a suggestion the reader has to re-submit by hand is a
      // suggestion that mostly will not be used.
      const message = suggestion.trim()
      if (!message) return
      lastQuestionRef.current = message
      setAsking(true)
      setNotice(null)
      setError(null)
      askMentor(message).then(
        (result) => {
          setAnswer(result)
          setAsking(false)
        },
        (caught) => {
          setAnswer(null)
          setAsking(false)
          if (caught instanceof MentorUnauthenticatedError) {
            setStatus(PAGE_STATUS.UNAUTHENTICATED)
            return
          }
          setError(caught)
        },
      )
    },
    [],
  )

  if (status === PAGE_STATUS.LOADING) {
    return (
      <div className="mentor-page" aria-busy="true">
        <p className="sz-sr-only" role="status">
          Loading your mentor
        </p>
        <div className="mentor-page__inner">
          <Skeleton />
        </div>
      </div>
    )
  }

if (status === PAGE_STATUS.UNAUTHENTICATED || authStatus === 'unauthenticated') {
    return (
      <div className="mentor-page">
        <div className="mentor-page__inner">
          <div className="empty-state" data-testid="mentor-signed-out">
            <span className="page-eyebrow">Grounded Scholarship Mentor</span>
            <h1>Scholarship advice grounded in your ScholarZone records.</h1>
            <p>
              Sign in to ask questions answered from your profile, target degree, target scholarships, and application workspace.
              Answers are composed from verified data — not generated by an LLM.
            </p>
            <div style={{ display: 'flex', gap: '12px', justifyContent: 'center', marginTop: '18px', flexWrap: 'wrap' }}>
              <Link to="/login" className="sz-btn sz-btn--primary">
                Sign in to use Mentor
              </Link>
              <Link to="/scholarships" className="sz-btn sz-btn--secondary">
                Browse scholarships
              </Link>
            </div>

            <div className="mentor-preview-topics" style={{ marginTop: '36px', textAlign: 'left', maxWidth: '640px', marginLeft: 'auto', marginRight: 'auto' }}>
              <p style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--accent, #947628)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '10px' }}>What you can ask your Grounded Mentor:</p>
              <ul style={{ listStyle: 'none', padding: 0, display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <li style={{ padding: '10px 14px', borderRadius: '8px', background: 'var(--well, rgba(27,42,74,0.04))', border: '1px solid var(--line, rgba(27,42,74,0.1))', fontSize: '0.86rem', color: 'var(--text-primary, #1b2a4a)' }}>
                  📝 &ldquo;How do I structure my Statement of Purpose for the DAAD scholarship?&rdquo;
                </li>
                <li style={{ padding: '10px 14px', borderRadius: '8px', background: 'var(--well, rgba(27,42,74,0.04))', border: '1px solid var(--line, rgba(27,42,74,0.1))', fontSize: '0.86rem', color: 'var(--text-primary, #1b2a4a)' }}>
                  📧 &ldquo;Draft a polite cold email to a Japanese professor for MEXT supervision.&rdquo;
                </li>
                <li style={{ padding: '10px 14px', borderRadius: '8px', background: 'var(--well, rgba(27,42,74,0.04))', border: '1px solid var(--line, rgba(27,42,74,0.1))', fontSize: '0.86rem', color: 'var(--text-primary, #1b2a4a)' }}>
                  🎯 &ldquo;How should I address the Leadership & Networking essays for Chevening?&rdquo;
                </li>
                <li style={{ padding: '10px 14px', borderRadius: '8px', background: 'var(--well, rgba(27,42,74,0.04))', border: '1px solid var(--line, rgba(27,42,74,0.1))', fontSize: '0.86rem', color: 'var(--text-primary, #1b2a4a)' }}>
                  💡 &ldquo;Can I apply for European master&rsquo;s degrees with an IELTS score of 6.5?&rdquo;
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    )
  }

  const suggestions = overview?.redirects ?? []

  return (
    <div className={`mentor-page${reducedMotion ? ' is-reduced-motion' : ''}`}>
      <div className="mentor-page__inner">
        <p className="sz-sr-only" role="status" aria-live="polite">
          {asking ? 'ScholarZone is preparing a grounded answer' : notice ? notice.message : ''}
        </p>

        <header className="mentor-page__masthead">
          <p className="page-eyebrow">Your grounded advisor</p>
          <h1 className="mentor-page__title">Mentor</h1>
          <p className="mentor-page__lede">
            Every answer is assembled from ScholarZone&rsquo;s own records: your
            profile, your matches, your deadlines and your applications. Anything
            it has not measured is named as unknown rather than guessed.
          </p>
        </header>

        {notice ? (
          <p className={`mentor-page__notice mentor-page__notice--${notice.type}`} role="alert">
            {notice.message}
          </p>
        ) : null}

        {error ? (
          <div className="mentor-page__error" role="alert" data-testid="mentor-error">
            <h2 className="mentor-page__error-title">That question could not be answered</h2>
            <p>{error.message}</p>
            <button
              type="button"
              className="sz-btn sz-btn--primary"
              onClick={() => {
                setError(null)
                submit()
              }}
            >
              Try again
            </button>
          </div>
        ) : null}

        {answer ? (
          <div ref={answerRef} tabIndex={-1} className="mentor-page__answer">
            <MentorAnswer answer={answer} />
          </div>
        ) : null}

        {asking ? (
          <p className="mentor-page__thinking" data-testid="mentor-thinking">
            Reading your records&hellip;
          </p>
        ) : null}

        {suggestions.length > 0 && !answer ? (
          <section
            className="mentor-page__suggestions"
            aria-labelledby="mentor-suggestions-heading"
          >
            <h2 className="mentor-page__suggestions-heading" id="mentor-suggestions-heading">
              Ask about
            </h2>
            <ul className="mentor-page__suggestion-list">
              {suggestions.map((suggestion) => (
                <li key={suggestion}>
                  <button
                    type="button"
                    className="sz-btn sz-btn--secondary mentor-page__suggestion"
                    disabled={asking}
                    onClick={() => askSuggested(suggestion)}
                  >
                    {suggestion}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {answer && !answer.known.length && !answer.general_guidance_only ? (
          <p className="mentor-page__empty" data-testid="mentor-no-grounded-data">
            ScholarZone has nothing measured for this question yet, so the answer
            above says so rather than filling the gap.
          </p>
        ) : null}

        <MentorComposer
          onSubmit={submit}
          busy={asking}
          maxLength={overview?.max_message_length ?? DEFAULT_MAX_LENGTH}
        />

        <footer className="mentor-page__footer">
          <p className="mentor-page__source">
            {answer
              ? `Source: ${sourceLabel(answer)}.`
              : 'Answers are grounded in ScholarZone data and clearly labelled general guidance.'}
          </p>
          <p className="mentor-page__privacy">
            Your questions are answered and discarded. Nothing here is stored as a
            conversation, and your private application notes are never read.
          </p>
        </footer>
      </div>
    </div>
  )
}