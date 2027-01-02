import { forwardRef, memo, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'

/** Validate a URL is a safe HTTP/HTTPS URL. Returns null for invalid. */
function safeUrl(url) {
  if (typeof url !== 'string' || !url) return null
  try {
    const parsed = new URL(url)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return url
  } catch {
    // not a valid URL
  }
  return null
}
import { Link } from 'react-router-dom'
import { 
  askUnifiedAI, 
  getAIStatus, 
  formatUnifiedResponse, 
  setLocalAIEnabled,
  isLocalAIEnabled,
  classifyRoute
} from '../services/unifiedAI'
import { MentorRateLimitedError, MentorValidationError, MentorUnavailableError, MentorUnauthenticatedError } from '../services/mentorService'
import { setMentorSessionScope } from '../services/mentorService'
import './UnifiedAIPage.css'
import { useAuth } from '../hooks/useAuth'

let scopeCounter = 0
function createScopeId() {
  scopeCounter += 1
  return `scope-${scopeCounter}-${Date.now()}`
}

const SUGGESTED_PROMPTS = [
  { category: 'Discovery', prompt: 'Find fully funded Master\'s scholarships in Germany', icon: '🔍' },
  { category: 'Discovery', prompt: 'Find PhD scholarships with stipend in Europe', icon: '🔍' },
  { category: 'Comparison', prompt: 'Compare DAAD and Erasmus Mundus funding', icon: '⚖️' },
  { category: 'Comparison', prompt: 'Compare Chevening and Commonwealth scholarships', icon: '⚖️' },
  { category: 'Eligibility', prompt: 'What are the eligibility requirements for Chevening?', icon: '✓' },
  { category: 'Eligibility', prompt: 'Can I apply for European master\'s with IELTS 6.5?', icon: '✓' },
  { category: 'Application', prompt: 'How do I write a strong Statement of Purpose for MEXT?', icon: '📝' },
  { category: 'Application', prompt: 'What documents are needed for Australia Awards?', icon: '📝' },
  { category: 'Deadlines', prompt: 'Which scholarships have deadlines in the next 30 days?', icon: '📅' },
  { category: 'Deadlines', prompt: 'Show me upcoming scholarship opportunities', icon: '📅' },
]

const CATEGORY_COLORS = {
  Discovery: { bg: '#dbeafe', text: '#1e40af', border: '#93c5fd' },
  Comparison: { bg: '#f5e6b0', text: '#7a6420', border: '#d4b84a' },
  Eligibility: { bg: '#dcfce7', text: '#166534', border: '#86efac' },
  Application: { bg: '#fef3c7', text: '#92400e', border: '#fcd34d' },
  Deadlines: { bg: '#fee2e2', text: '#b91c1c', border: '#fca5a5' },
}

function WelcomeScreen({ onSuggestionClick }) {
  return (
    <div className="unified-ai-welcome">
      <div className="welcome-content">
        <div className="welcome-icon">🎓</div>
        <h2>How can I help with your scholarship search?</h2>
        <p>Ask me about scholarships, eligibility, deadlines, funding, applications, or anything else.</p>
        
        <div className="suggested-categories">
          {Object.entries(
            SUGGESTED_PROMPTS.reduce((acc, item) => {
              if (!acc[item.category]) acc[item.category] = []
              acc[item.category].push(item)
              return acc
            }, {})
          ).map(([category, prompts]) => (
            <div key={category} className="prompt-category">
              <div className="category-header" style={{ 
                background: CATEGORY_COLORS[category]?.bg, 
                color: CATEGORY_COLORS[category]?.text,
                borderColor: CATEGORY_COLORS[category]?.border 
              }}>
                {category}
              </div>
              <div className="category-prompts">
                {prompts.map((item, i) => (
                  <button
                    key={i}
                    type="button"
                    className="suggested-prompt"
                    onClick={() => onSuggestionClick(item.prompt)}
                    style={{ borderColor: CATEGORY_COLORS[category]?.border }}
                  >
                    <span className="prompt-icon">{item.icon}</span>
                    <span className="prompt-text">{item.prompt}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function MentorResponseCard({ mentorResponse }) {
  if (!mentorResponse || typeof mentorResponse !== 'object') return null

  const {
    headline,
    why,
    known = [],
    unknown = [],
    next_steps = [],
    caveats = [],
    notes = [],
    as_of,
    general_guidance_only = false,
    provider_mode,
    provider_used,
  } = mentorResponse

  const safeHref = (href) => {
    if (typeof href !== 'string' || !href) return null
    // Reject protocol-relative paths
    if (href.startsWith('//')) return null
    // Reject backslash ambiguity
    if (href.includes('\\')) return null
    // Fragment links
    if (href.startsWith('#')) return href
    // Internal paths (single leading slash)
    if (href.startsWith('/') && !href.startsWith('//')) return href
    // Absolute URLs - strictly HTTP/HTTPS
    return safeUrl(href)
  }

  const isInternalPath = (href) => {
    return typeof href === 'string' && href.startsWith('/') && !href.startsWith('//') && !href.includes('\\')
  }

  return (
    <div className="mentor-response-card" role="article" aria-label="Mentor response">
      {headline && (
        <h3 className="mentor-headline">{headline}</h3>
      )}

      {why && (
        <section className="mentor-section">
          <h4>Why this matters</h4>
          <p>{why}</p>
        </section>
      )}

      {Array.isArray(known) && known.length > 0 && (
        <section className="mentor-section">
          <h4>What ScholarZone knows</h4>
          <ul className="mentor-evidence-list">
            {known.map((item, i) => (
              <li key={i} className="mentor-evidence-item">
                <strong>{item.label}</strong>: {item.value}
                {item.field && <span className="mentor-evidence-field"> ({item.field})</span>}
                {item.basis && <span className="mentor-evidence-basis"> — {item.basis}</span>}
                {item.verification && <span className="mentor-evidence-verification"> [{item.verification}]</span>}
                {item.source_url && safeUrl(item.source_url) && (
                  <a href={safeUrl(item.source_url)} target="_blank" rel="noopener noreferrer" className="mentor-source-link">
                    Source
                  </a>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {Array.isArray(unknown) && unknown.length > 0 && (
        <section className="mentor-section">
          <h4>What remains unknown</h4>
          <ul className="mentor-unknown-list">
            {unknown.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </section>
      )}

      {Array.isArray(next_steps) && next_steps.length > 0 && (
        <section className="mentor-section">
          <h4>Recommended next steps</h4>
          <ul className="mentor-next-steps">
            {next_steps.map((step, i) => {
              const href = safeHref(step.href)
              return (
                <li key={i} className="mentor-next-step">
                  <div className="mentor-step-title">{step.title}</div>
                  <div className="mentor-step-detail">{step.detail}</div>
                  {step.priority != null && (
                    <span className="mentor-step-priority">Priority: {step.priority}</span>
                  )}
                  {href && (
                    isInternalPath(href) ? (
                      <Link to={href} className="mentor-step-link">{step.action_label || 'Go'}</Link>
                    ) : (
                      <a href={href} className="mentor-step-link" target="_blank" rel="noopener noreferrer">{step.action_label || 'Go'}</a>
                    )
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}

      {Array.isArray(caveats) && caveats.length > 0 && (
        <section className="mentor-section mentor-caveats">
          <h4>Caveats</h4>
          <ul>
            {caveats.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </section>
      )}

      {Array.isArray(notes) && notes.length > 0 && (
        <section className="mentor-section mentor-notes">
          <h4>Notes</h4>
          <ul>
            {notes.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </section>
      )}

      {as_of && (
        <div className="mentor-as-of">
          <small>Measured as of: {String(as_of)}</small>
        </div>
      )}

      {general_guidance_only && (
        <div className="mentor-general-guidance" role="note">
          <small>This answer provides general guidance only and is not based on your personal profile or catalogue data.</small>
        </div>
      )}

      {provider_used && provider_mode && provider_mode !== 'disabled' && (
        <div className="mentor-provider-info">
          <small>Provider: {provider_mode}</small>
        </div>
      )}
    </div>
  )
}

const MessageRow = memo(function MessageRow({ message }) {
  return (
    <div className={`message message--${message.role}`}>
      <div className="message-content">
        {message.role === 'assistant' && message.label && (
          <span className={`grounded-badge ${message.grounded ? 'grounded' : 'ai-generated'}`}>
            {message.label}
          </span>
        )}

        {message.role === 'assistant' && message.mentorResponse ? (
          <MentorResponseCard mentorResponse={message.mentorResponse} />
        ) : (
          <div className="message-text">
            {typeof message.content === 'string' && message.content.trim() !== ''
              ? message.content
              : 'No response available.'}
          </div>
        )}

        {message.sources && Array.isArray(message.sources) && message.sources.filter((s) => s && typeof s === 'object' && !Array.isArray(s) && typeof s.title === 'string' && (s.type === undefined || typeof s.type === 'string')).length > 0 && (
          <div className="message-sources">
            <strong>Sources:</strong>
            <ul>
              {message.sources.filter((s) => s && typeof s === 'object' && !Array.isArray(s) && typeof s.title === 'string' && (s.type === undefined || typeof s.type === 'string')).map((source, i) => (
                <li key={i}>
                  {source.type === 'scholarship' && safeUrl(source.url) ? (
                    <a href={safeUrl(source.url)} target="_blank" rel="noopener noreferrer">
                      {source.title}
                    </a>
                  ) : (
                    source.title
                  )}
                  {source.type !== 'scholarship' && ` (${source.type})`}
                </li>
              ))}
            </ul>
          </div>
        )}

        {message.error && (
          <div className="message-error">
            <p>{message.error.message}</p>
            {message.error.retryable && (
              <button type="button" className="retry-btn" onClick={() => window.location.reload()}>
                Try Again
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
})

const MessageList = memo(function MessageList({ messages, messagesEndRef }) {
  return (
    <>
      {messages.map((message) => (
        <MessageRow key={message.id ?? message.timestamp} message={message} />
      ))}
      <div ref={messagesEndRef} />
    </>
  )
})

function LoadingIndicator({ activeMode }) {
  return (
    <div className="message message--assistant message--loading">
      <div className="message-content">
        <div className="loading-indicator">
          <span></span><span></span><span></span>
        </div>
        <p className="loading-text">
          {activeMode !== 'grounded' ? 'AI is thinking...' : 'Searching ScholarZone records...'}
        </p>
      </div>
    </div>
  )
}

function SettingsPanel({ 
  showSettings, 
  setShowSettings, 
  localAIEnabled, 
  handleLocalAIToggle,
  aiStatus,
  mentorOverview
}) {
  if (!showSettings) return null
  
  return (
    <div className="ai-settings-panel" role="dialog" aria-label="AI Settings">
      <div className="settings-content">
        <h3>AI Configuration</h3>
        
        <div className="setting-item">
          <label className="setting-label">
            <input
              type="checkbox"
              checked={localAIEnabled}
              onChange={(e) => handleLocalAIToggle(e.target.checked)}
            />
            <span className="setting-text">
              <strong>Enable Local AI (On-Device)</strong>
              <small>Downloads a quantized model (~60MB) to run inference in your browser. Works offline, no data leaves your device.</small>
            </span>
          </label>
          {localAIEnabled && aiStatus.localAIModelReady ? (
            <div className="setting-status">✓ Model ready</div>
          ) : localAIEnabled ? (
            <div className="setting-status">⚠ Not implemented (placeholder only)</div>
          ) : null}
        </div>

        <div className="setting-item">
          <label className="setting-label">
            <strong>Remote AI (Free Tier)</strong>
            <small>Uses free Hugging Face Inference API (quota-limited). Requires backend proxy.</small>
          </label>
          <div className="setting-status">
            {aiStatus.remoteAI ? '✓ Available' : '✗ Unavailable (backend proxy not configured)'}
          </div>
        </div>

        <div className="setting-item">
          <label className="setting-label">
            <strong>Grounded Catalogue Mode</strong>
            <small>Always available. Deterministic retrieval from 770+ verified scholarship records.</small>
          </label>
          <div className="setting-status">✓ Always active</div>
        </div>

        <div className="setting-item">
          <label className="setting-label">
            <strong>Personalized Mentor</strong>
            <small>Requires sign-in. Uses your profile, target degrees, saved scholarships, and application workspace.</small>
          </label>
          <div className="setting-status">
            {mentorOverview ? '✓ Active' : '✗ Sign in to enable'}
          </div>
        </div>

        <button type="button" className="close-settings" onClick={() => setShowSettings(false)}>
          Done
        </button>
      </div>
    </div>
  )
}

function Header({ mentorOverview, getModeBadge, showSettings, setShowSettings }) {
  return (
    <header className="unified-ai-header">
      <div className="unified-ai-title">
        <h1>ScholarZone AI Assistant</h1>
        <p className="unified-ai-subtitle">
          {mentorOverview 
            ? 'Personalized scholarship guidance from your profile and records'
            : 'Scholarship discovery, comparison, eligibility & application guidance'}
        </p>
      </div>
      <div className="unified-ai-status">
        <span className={`mode-badge ${getModeBadge().class}`}>
          {getModeBadge().text}
        </span>
        {!mentorOverview && (
          <button 
            type="button" 
            className="sign-in-prompt"
            onClick={() => window.location.href = '/login?redirect=/assistant'}
          >
            Sign in for personalized Mentor
          </button>
        )}
        <button 
          type="button" 
          className="settings-btn"
          onClick={() => setShowSettings(!showSettings)}
          aria-expanded={showSettings}
          aria-label="AI Settings"
        >
          ⚙️
        </button>
      </div>
    </header>
  )
}

function Disclaimer({ providerUsed }) {
  let message
  if (providerUsed === true) {
    message = 'This response was generated with AI assistance. Answers may contain inaccuracies. Always verify scholarship details on official provider websites. Source citations are provided where available.'
  } else if (providerUsed === false) {
    message = 'Running in grounded mode. Answers are composed from verified ScholarZone scholarship records \\u2014 not generated by an LLM. No AI inference is taking place.'
  } else {
    message = 'Provider information is unavailable for this response. Answers are composed from ScholarZone records and may include AI assistance when explicitly indicated.'
  }
  return (
    <div className="unified-ai-disclaimer" role="note">
      <strong>Important:</strong> {message}
    </div>
  )
}
function ChatArea({ messages, isLoading, activeMode, messagesEndRef, onSuggestionClick }) {
  return (
    <div className="unified-ai-chat" role="log" aria-live="polite" aria-label="Conversation">
      {messages.length === 0 ? (
        <WelcomeScreen onSuggestionClick={onSuggestionClick} />
      ) : (
        <>
          <MessageList messages={messages} messagesEndRef={messagesEndRef} />
          {isLoading && <LoadingIndicator activeMode={activeMode} />}
        </>
      )}
    </div>
  )
}

const InputForm = forwardRef(function InputForm({ isLoading, mentorOverview, onSubmit, inputRef }, ref) {
  const [draft, setDraft] = useState('')

  useImperativeHandle(ref, () => ({
    setDraft,
    focus: () => inputRef.current?.focus(),
  }), [inputRef])

  const submit = (event) => {
    event?.preventDefault?.()
    const message = draft.trim()
    if (!message || isLoading) return
    setDraft('')
    onSubmit(message)
  }

  return (
    <form className="unified-ai-input" onSubmit={submit}>
      <label htmlFor="ai-input" className="visually-hidden">Ask a question</label>
      <textarea
        ref={inputRef}
        id="ai-input"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        placeholder={mentorOverview 
          ? 'Ask about your scholarships, applications, or get personalized guidance...'
          : 'Ask about scholarships... (e.g., "Find fully funded Master\'s in Germany with October deadlines")'}
        rows={1}
        disabled={isLoading}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            submit(e)
          }
        }}
      />
      <button 
        type="submit" 
        disabled={!draft.trim() || isLoading}
        className="send-btn"
        aria-label="Send question"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true" width="20" height="20">
          <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
        </svg>
      </button>
    </form>
  )
})

function Footer() {
  return (
    <footer className="unified-ai-footer">
      <p>
        <Link to="/scholarships">Browse Directory</Link> · 
        <Link to="/match">Check Eligibility</Link> · 
        <Link to="/compare">Compare Scholarships</Link> · 
        <Link to="/applications">Application Workspace</Link>
      </p>
      <p className="privacy-note">
        Your questions are processed and discarded. No conversation history is stored.
      </p>
    </footer>
  )
}

export default function UnifiedAIPage() {
  const auth = useAuth()
  const [messages, setMessages] = useState([])
  const [isLoading, setIsLoading] = useState(false)
  const [aiStatus, setAiStatus] = useState({ mentor: false, remoteAI: false, localAI: false, grounded: true, activeMode: 'grounded' })
  const [showSettings, setShowSettings] = useState(false)
  const [localAIEnabled, setLocalAIEnabledState] = useState(false)
  const [mentorOverview, setMentorOverview] = useState(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const composerRef = useRef(null)
  const initGenerationRef = useRef(0)
  const statusGenerationRef = useRef(0)
  const isMountedRef = useRef(true)
  const messageIdRef = useRef(0)
  const sessionKeyRef = useRef(null)
  const prevSessionKeyRef = useRef(null)
  const sessionGenerationRef = useRef(0)
  const requestScopeRef = useRef(createScopeId())
  const activeRequestIdRef = useRef(null)
  const requestIdRef = useRef(0)

  // Derive session key from auth state
  const sessionKey = auth.status === 'authenticated' ? `auth:${auth.user?.id ?? 'unknown'}` : 'anon'

  // Track session changes and clear private Mentor messages
  useLayoutEffect(() => {
    const prev = prevSessionKeyRef.current
    prevSessionKeyRef.current = sessionKey
    sessionKeyRef.current = sessionKey

    const sessionChanged = prev !== null && prev !== sessionKey
    if (sessionChanged) {
      // Increment generation on every effective session change.
      sessionGenerationRef.current = sessionGenerationRef.current + 1
      // Create a unique ephemeral scope for this session.
      requestScopeRef.current = createScopeId()
      try { setMentorSessionScope?.(requestScopeRef.current) } catch { /* noop */ }
      // Invalidate any in-flight request owner and release loading state.
      activeRequestIdRef.current = null
      setIsLoading(false)
      // Session changed - remove private Mentor messages from previous session
      setMessages(prevMsgs => prevMsgs.filter(m => {
        if (m.private && m.sessionId !== sessionKey) return false
        return true
      }))
      // Clear private composer draft on effective session change
      composerRef.current?.setDraft('')
    }
  }, [sessionKey])

  const initializeAI = useCallback(async () => {
    const initGen = ++initGenerationRef.current
    const statusGen = ++statusGenerationRef.current
    setMentorOverview(null)

    const status = await getAIStatus({ isAuthenticated: auth.status === 'authenticated' })
    if (statusGen !== statusGenerationRef.current || !isMountedRef.current) return
    setAiStatus(status)
    setLocalAIEnabledState(isLocalAIEnabled())

    if (auth.status === 'authenticated') {
      try {
        const { fetchMentorOverview } = await import('../services/mentorService')
        const overview = await fetchMentorOverview()
        if (initGen !== initGenerationRef.current || !isMountedRef.current) return
        setMentorOverview(overview)
      } catch (err) {
        void err
        if (initGen !== initGenerationRef.current || !isMountedRef.current) return
        setMentorOverview(null)
      }
    } else {
      if (initGen !== initGenerationRef.current) return
      setMentorOverview(null)
    }
  }, [auth.status])

  useEffect(() => {
    const mounted = { current: true }
    const init = async () => {
      await initializeAI()
      if (!mounted.current) return
    }
    init()
    return () => { mounted.current = false }
  }, [auth.status, initializeAI])

  useEffect(() => {
    isMountedRef.current = true
    return () => {
      isMountedRef.current = false
      // Invalidate any in-flight request on unmount so abandoned requests
      // cannot start public fallback or trigger refreshSession.
      activeRequestIdRef.current = null
    }
  }, [])

  useEffect(() => {
    if (messages.length === 0) return
    messagesEndRef.current?.scrollIntoView?.({ block: 'end' })
  }, [messages.length])

  const handleSubmit = async (submittedText) => {
    const userMessage = (submittedText ?? '').trim()
    if (!userMessage || isLoading) return


    const requestSessionKey = sessionKeyRef.current
    const requestSessionGeneration = sessionGenerationRef.current
    const requestScope = requestScopeRef.current
    const requestId = ++requestIdRef.current
    activeRequestIdRef.current = requestId

    const route = classifyRoute(userMessage)
    const isDiscovery = route === 'discovery'
    const isMentorMode = auth.status === 'authenticated' && !isDiscovery
    const isAnonymousPrivate = auth.status !== 'authenticated' && route === 'mentor'

    setIsLoading(true)

    const userMsgId = ++messageIdRef.current
    const isPrivateMessage = isMentorMode || isAnonymousPrivate
    setMessages(prev => [...prev, {
      id: userMsgId,
      role: 'user',
      content: userMessage,
      timestamp: Date.now(),
      private: isPrivateMessage,
      sessionId: isPrivateMessage ? requestSessionKey : null,
      sessionScope: isPrivateMessage ? requestScope : null,
    }])

    const isRequestCurrent = () => (
      activeRequestIdRef.current === requestId &&
      sessionKeyRef.current === requestSessionKey &&
      sessionGenerationRef.current === requestSessionGeneration &&
      requestScopeRef.current === requestScope
    )

    if (isAnonymousPrivate) {
      // Anonymous user asking a personal question: never forward to public search
      const anonMsgId = ++messageIdRef.current
      setMessages(prev => [...prev, {
        id: anonMsgId,
        role: 'assistant',
        content: 'This is a personalized question. Please sign in to get Mentor guidance tailored to your profile and applications.',
        private: true,
        sessionId: requestSessionKey,
        sessionScope: requestScope,
        timestamp: Date.now()
      }])
      setIsLoading(false)
      return
    }

    try {
      const response = await askUnifiedAI(userMessage, {
        isAuthenticated: auth.status === 'authenticated',
        sessionScope: requestScope,
        isRequestCurrent,
        private: isMentorMode,
        mode: isDiscovery ? 'grounded' : 'auto',
        context: {
          conversationHistory: isDiscovery
            ? []
            : messages.slice(-6).map(m => ({
                role: m.role,
                content: m.content,
                private: m.private,
                sourceType: m.sourceType,
                sessionScope: m.sessionScope,
              })),
          mentorOverview: isDiscovery ? null : mentorOverview,
        }
      })

      // Guard: discard if request/session no longer current
      if (!isRequestCurrent()) {
        return
      }

      let responseMode = aiStatus.activeMode
      if (response.grounded) responseMode = 'grounded'

      if (response.authExpired) {
        if (isRequestCurrent()) {
          auth.refreshSession?.()
        }
      }

      const formatted = formatUnifiedResponse(response, responseMode)

      // Determine if this is a private Mentor response
      const isPrivate = isMentorMode

      const assistantMsgId = ++messageIdRef.current
      const assistantMsg = {
        id: assistantMsgId,
        role: 'assistant',
        content: formatted.answer,
        mentorResponse: formatted.mentorResponse || null,
        sources: formatted.sources,
        grounded: formatted.grounded,
        model: formatted.model,
        tokensUsed: formatted.tokensUsed,
        sourceType: formatted.sourceType,
        label: formatted.label,
        private: isPrivate,
        sessionId: isPrivate ? requestSessionKey : null,
        sessionScope: isPrivate ? requestScope : null,
        timestamp: Date.now()
      }

      if (!isRequestCurrent()) return
      setMessages(prev => {
        const updated = isPrivate
          ? prev.map(m => m.id === userMsgId ? { ...m, private: true, sessionId: requestSessionKey, sessionScope: requestScope } : m)
          : prev
        return [...updated, assistantMsg]
      })
    } catch (error) {
      // Stale request guard at start of catch
      if (!isRequestCurrent()) {
        return
      }

      let errorMessage = 'An unexpected error occurred.'
      let retryable = false

      if (error instanceof MentorUnauthenticatedError) {
        if (isRequestCurrent()) {
          auth.refreshSession?.()
        }
        if (isMentorMode) {
          // Private Mentor request: never fall back to public search
          errorMessage = 'Your session has expired. Please sign in again for personalized Mentor guidance.'
        } else {
          // Public discovery request: safe to use public fallback
          errorMessage = 'Your session has expired. Public scholarship search is still available.'
          try {
            const { askAIAssistant } = await import('../services/aiAssistant')
            if (!isRequestCurrent()) return
            const fallback = await askAIAssistant({ question: userMessage })
            if (!isRequestCurrent()) return
            const formatted = formatUnifiedResponse(fallback, 'grounded')
            if (!isRequestCurrent()) return
            setMessages(prev => [...prev, {
              role: 'assistant',
              content: formatted.answer,
              mentorResponse: formatted.mentorResponse || null,
              sources: formatted.sources,
              grounded: formatted.grounded,
              sourceType: 'grounded',
              label: 'Grounded Search (sign in for personalized Mentor)',
              private: false,
              sessionId: null,
              sessionScope: null,
              timestamp: Date.now()
            }])
            return
          } catch (fallbackErr) {
            void fallbackErr
          }
        }
      } else if (error instanceof MentorRateLimitedError) {
        errorMessage = `Rate limited. Please wait ${error.retryAfterSeconds} seconds before asking again.`
        retryable = true
      } else if (error instanceof MentorValidationError) {
        errorMessage = 'Validation failed. Please check your request and try again.'
      } else if (error instanceof MentorUnavailableError) {
        if (isMentorMode) {
          // Private Mentor request: never fall back to public search
          errorMessage = 'Mentor service is temporarily unavailable. Please try again later.'
        } else {
          // Public discovery request: safe to use public fallback
          errorMessage = 'Mentor service is temporarily unavailable. Using grounded search instead.'
          try {
            const { askAIAssistant } = await import('../services/aiAssistant')
            if (!isRequestCurrent()) return
            const fallback = await askAIAssistant({ question: userMessage })
            if (!isRequestCurrent()) return
            const formatted = formatUnifiedResponse(fallback, 'grounded')
            if (!isRequestCurrent()) return
            setMessages(prev => [...prev, {
              role: 'assistant',
              content: formatted.answer,
              mentorResponse: formatted.mentorResponse || null,
              sources: formatted.sources,
              grounded: formatted.grounded,
              sourceType: 'grounded',
              label: 'Grounded Search (fallback)',
              private: false,
              sessionId: null,
              sessionScope: null,
              timestamp: Date.now()
            }])
            return
          } catch (fallbackErr) {
            void fallbackErr
          }
        }
      } else if (error?.error) {
        errorMessage = 'Request failed. Please try again.'
        retryable = Boolean(error.retryable)
      } else if (error?.code === 'UNAVAILABLE' || error?.code === 'TIMEOUT' || error?.code === 'QUOTA_EXCEEDED' || error?.code === 'SERVER_ERROR') {
        errorMessage = 'AI service is unavailable. Please try again.'
        retryable = Boolean(error.retryable)
      }

      // Final stale guard before error insertion
      if (!isRequestCurrent()) return

      setMessages(prev => [...prev, {
        role: 'assistant',
        content: errorMessage,
        error: { message: errorMessage, retryable },
        private: isMentorMode,
        sessionId: isMentorMode ? requestSessionKey : null,
        sessionScope: isMentorMode ? requestScope : null,
        timestamp: Date.now()
      }])
    } finally {
      if (activeRequestIdRef.current === requestId) {
        setIsLoading(false)
        composerRef.current?.focus()
      }
    }
  }

  const handleSuggestionClick = (prompt) => {
    composerRef.current?.setDraft(prompt)
    composerRef.current?.focus()
  }

  const handleLocalAIToggle = (enabled) => {
    setLocalAIEnabled(enabled)
    setLocalAIEnabledState(enabled)
    const statusGen = ++statusGenerationRef.current
    getAIStatus({ isAuthenticated: auth.status === 'authenticated' }).then((status) => {
      if (statusGen !== statusGenerationRef.current) return
      setAiStatus(status)
    }).catch(() => {})
  }

  const getModeBadge = () => {
    if (aiStatus.activeMode === 'mentor') return { text: '📋 Grounded Mentor', class: 'mode-mentor' }
    if (aiStatus.activeMode === 'local_ai') return { text: '🤖 Local AI', class: 'mode-local' }
    if (aiStatus.activeMode === 'remote_ai') return { text: '☁️ Remote AI', class: 'mode-remote' }
    return { text: '📋 Grounded Search', class: 'mode-grounded' }
  }

  // eslint-disable-next-line react-hooks/refs
  const visibleMessages = messages.filter((m) => {
    if (!m || !m.private) return true
    return m.sessionId === sessionKey && m.sessionScope === requestScopeRef.current
  })

  return (
    <div className="unified-ai-page">
      <Header 
        mentorOverview={auth.status === 'authenticated' ? mentorOverview : null} 
        aiStatus={aiStatus} 
        getModeBadge={getModeBadge}
        showSettings={showSettings}
        setShowSettings={setShowSettings}
      />
      {showSettings && (
        <SettingsPanel 
          showSettings={showSettings}
          setShowSettings={setShowSettings}
          localAIEnabled={localAIEnabled}
          handleLocalAIToggle={handleLocalAIToggle}
          aiStatus={aiStatus}
          mentorOverview={mentorOverview}
        />
      )}
      <Disclaimer providerUsed={(() => { const lastAssistant = [...visibleMessages].reverse().find(m => m.role === 'assistant'); const value = lastAssistant?.mentorResponse?.provider_used ?? lastAssistant?.providerUsed; return (value === true || value === false) ? value : null; })()} />
      <ChatArea 
        messages={visibleMessages} 
        isLoading={isLoading} 
        activeMode={aiStatus.activeMode}
        messagesEndRef={messagesEndRef}
        onSuggestionClick={handleSuggestionClick}
      />
      <InputForm
        ref={composerRef}
        isLoading={isLoading}
        mentorOverview={mentorOverview}
        onSubmit={handleSubmit}
        inputRef={inputRef}
      />
      <Footer />
    </div>
  )
}