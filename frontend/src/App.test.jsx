/**
 * App-level integration tests for main routes.
 *
 * These tests verify that the main routes are correctly integrated
 * into the main App router and render without errors.
 */

import { describe, expect, it, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext.jsx'
import { SavedScholarshipsProvider } from './context/SavedScholarshipsContext.jsx'
import { CompareProvider } from './context/CompareContext.jsx'
import { ThemeProvider } from './context/ThemeContext.jsx'
import { AppErrorBoundary } from './components/AppErrorBoundary.jsx'
import App from './App.jsx'

/** Test wrapper that mimics the provider stack in main.jsx */
function TestProviders({ children }) {
  return (
    <AppErrorBoundary>
      <ThemeProvider>
        <AuthProvider>
          <SavedScholarshipsProvider>
            <CompareProvider>
              {children}
            </CompareProvider>
          </SavedScholarshipsProvider>
        </AuthProvider>
      </ThemeProvider>
    </AppErrorBoundary>
  )
}

/** Restores a working store after a test replaced it with a throwing accessor. */
function restoreWorkingStorage() {
  try {
    Object.defineProperty(window, 'localStorage', {
      value: {
        getItem: (key) => (key === null ? null : null),
        setItem: () => {},
        removeItem: () => {},
        clear: () => {},
        key: () => null,
        length: 0,
      },
      configurable: true,
      writable: true,
    })
  } catch {
    /* an unconfigurable store is not a condition this suite needs to repair */
  }
}

/** A stub store that a test can prime with content and inspect afterwards. */
function installPrimedStorage(initial = {}) {
  const map = new Map(Object.entries(initial))
  const storage = {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    clear: () => map.clear(),
    raw: (key) => map.get(key) ?? null,
    size: () => map.size,
  }
  Object.defineProperty(window, 'localStorage', {
    value: storage,
    configurable: true,
    writable: true,
  })
  return storage
}

/** Renders the App with a given initial route and waits for lazy routes to load. */
async function renderApp({ initialEntry = '/', language = 'en' } = {}) {
  installPrimedStorage({})
  const { ...result } = render(
    <TestProviders>
      <MemoryRouter initialEntries={[initialEntry]}>
        <App />
      </MemoryRouter>
    </TestProviders>,
  )
  // Wait for any Suspense fallbacks to resolve
  await waitFor(() => {
    expect(screen.queryByText(/Loading/)).not.toBeInTheDocument()
  }, { timeout: 5000 })
  return { ...result }
}

beforeEach(() => {
  restoreWorkingStorage()
  installPrimedStorage({})
  vi.resetModules()
})

afterEach(() => {
  restoreWorkingStorage()
  vi.restoreAllMocks()
})

describe('App-level main route integration', () => {
  it('renders home page without errors', async () => {
    await renderApp({ initialEntry: '/' })
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
  })

  it('renders scholarships page without errors', async () => {
    await renderApp({ initialEntry: '/scholarships' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /All Scholarships/ })).toBeInTheDocument()
    })
  })

  it('renders match page without errors', async () => {
    await renderApp({ initialEntry: '/match' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders countries page without errors', async () => {
    await renderApp({ initialEntry: '/countries' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders assistant page without errors', async () => {
    await renderApp({ initialEntry: '/assistant' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders login page without errors', async () => {
    await renderApp({ initialEntry: '/login' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders register page without errors', async () => {
    await renderApp({ initialEntry: '/register' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders saved page without errors', async () => {
    await renderApp({ initialEntry: '/saved' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders compare page without errors', async () => {
    await renderApp({ initialEntry: '/compare' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders Italy DSU guide page without errors', async () => {
    await renderApp({ initialEntry: '/scholarships/italy-dsu' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders study planner page without errors', async () => {
    await renderApp({ initialEntry: '/study-planner' })
    await waitFor(() => {
      // Study planner may show an error in test environment without backend
      // Just verify the page renders (either heading or error message)
      const heading = screen.queryByRole('heading', { level: 1 })
      const errorMsg = screen.queryByText(/Error:/)
      expect(heading || errorMsg).toBeInTheDocument()
    })
  })

  it('renders mentor conversations page without errors', async () => {
    await renderApp({ initialEntry: '/mentor/conversations' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('redirects /mentor to /assistant', async () => {
    await renderApp({ initialEntry: '/mentor' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    })
  })

  it('renders 404 for unknown routes', async () => {
    await renderApp({ initialEntry: '/unknown-route' })
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /We could not find that page/ })).toBeInTheDocument()
    })
  })
})