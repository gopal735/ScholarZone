#!/usr/bin/env node
/**
 * Lightweight, free, repeatable lab performance measurement for ScholarZone.
 *
 * Serves the production build from ./dist, mocks the public API deterministically
 * (no backend, no network, no paid service) and drives Chromium through the
 * already-installed Playwright package.
 *
 * Usage:
 *   npm run build
 *   node scripts/perf-lab.mjs [--out perf.json] [--budget] [--runs 1]
 *
 * Metrics: LCP, CLS, TBT (long-task proxy), DOM node count, initial JS bytes,
 * API request counts, and catalogue expand interaction latency, on desktop and
 * mobile viewports for home, catalogue and scholarship detail.
 */

import http from 'node:http'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const frontendDir = path.resolve(here, '..')
const distDir = path.join(frontendDir, 'dist')

function parseArgs(argv) {
  const args = { out: null, budget: false, runs: 1 }
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i]
    if (arg === '--out') args.out = argv[++i]
    else if (arg === '--budget') args.budget = true
    else if (arg === '--runs') args.runs = Math.max(1, Number(argv[++i]) || 1)
  }
  return args
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
  '.xml': 'application/xml; charset=utf-8',
}

function startStaticServer() {
  const indexPath = path.join(distDir, 'index.html')
  if (!fs.existsSync(indexPath)) {
    throw new Error(`Production build not found at ${distDir}. Run "npm run build" first.`)
  }
  const server = http.createServer((req, res) => {
    try {
      const url = new URL(req.url, 'http://127.0.0.1')
      let pathname = decodeURIComponent(url.pathname)
      // Serve the Vite base-path build under both / and /ScholarZone/.
      if (pathname.startsWith('/ScholarZone/')) pathname = pathname.slice('/ScholarZone'.length)
      if (pathname === '/') pathname = '/index.html'

      const candidates = pathname.endsWith('/') ? [pathname + 'index.html'] : [pathname]
      for (const candidate of candidates) {
        const resolved = path.resolve(distDir, `.${candidate}`)
        if (!resolved.startsWith(distDir)) continue
        if (fs.existsSync(resolved) && fs.statSync(resolved).isFile()) {
          const ext = path.extname(resolved).toLowerCase()
          res.writeHead(200, {
            'Content-Type': MIME[ext] || 'application/octet-stream',
            'Cache-Control': 'no-store',
          })
          fs.createReadStream(resolved).pipe(res)
          return
        }
      }
      // SPA fallback for client-side routes.
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' })
      res.end(fs.readFileSync(indexPath))
    } catch (error) {
      res.writeHead(500)
      res.end(String(error))
    }
  })
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address()
      resolve({ server, url: `http://127.0.0.1:${port}` })
    })
  })
}

const COUNTRIES = ['Germany', 'Japan', 'UK', 'Canada', 'Australia', 'Sweden']
const DEGREES = ["Master's", 'PhD', "Bachelor's"]
const FUNDING = ['Fully Funded', 'Stipend', 'Tuition Fee Waiver', 'Partially Funded']

function makeScholarship(id) {
  const country = COUNTRIES[(id - 1) % COUNTRIES.length]
  const degree = DEGREES[(id - 1) % DEGREES.length]
  const funding = FUNDING[(id - 1) % FUNDING.length]
  return {
    id,
    title: `Global Merit Scholarship ${id}`,
    country,
    region: country === 'Germany' ? 'Europe' : 'Global',
    degree,
    funding,
    deadline: '2027-09-30',
    deadline_date: '2027-09-30',
    deadline_precision: 'exact',
    status: 'open',
    verification_status: id % 6 === 0 ? 'needs_review' : 'active',
    fully_funded: funding === 'Fully Funded' ? true : funding === 'Partially Funded' ? false : null,
    funding_amount: 12500,
    funding_currency: 'EUR',
    funding_period: 'year',
    tuition_coverage: true,
    living_cost_coverage: true,
    travel_coverage: false,
    duration: '2 years',
    application_period: 'September to January',
    program_type: 'Scholarship',
    description: 'A competitive scholarship for international students covering tuition and a living stipend, with a structured application and an official verification record.',
    eligibility_summary: 'Open to international applicants with a strong academic record and an offer from a recognised programme.',
    benefits: ['Full tuition waiver', 'Monthly living stipend', 'Health insurance', 'Research allowance'],
    coverage: ['Tuition', 'Living costs', 'Insurance'],
    eligibility: ['Bachelor degree with strong grades', 'English language requirement', 'Admission to a partner programme'],
    requirements: ['Academic transcripts', 'Two recommendation letters', 'Statement of purpose'],
    documents: ['Passport', 'Transcripts', 'Language certificate'],
    application_method: ['Create an applicant account', 'Upload required documents', 'Submit before the deadline'],
    departments: ['Computer Science', 'Engineering', 'Economics'],
    eligible_fields: ['Artificial Intelligence', 'Data Science', 'Renewable Energy'],
    eligible_programmes: ['MSc Data Science', 'MPhil Economics'],
    program_type_detail: 'Full-time',
    english_requirement: 'IELTS 6.5 overall, no band below 6.0.',
    selection_notes: 'Selection is based on academic merit, motivation and fit with the programme.',
    notes: 'Confirm all details on the awarding body page before applying.',
    official_source: 'Example University',
    official_source_url: 'https://example.edu/scholarship',
    application_link: 'https://example.edu/apply',
    last_verified_at: '2026-12-01',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    image_kind: 'official_logo',
    image_url: null,
    image_alt_text: null,
  }
}

const DIRECTORY = Array.from({ length: 48 }, (_, index) => makeScholarship(index + 1))
const STATS = {
  total: 773,
  countries: 24,
  fully_funded: 410,
  verified_active: 690,
}

function apiPayload(url) {
  const pathname = url.pathname.replace(/^\/api/, '')
  let match

  if ((match = pathname.match(/^\/scholarships\/(\d+)\/supervisor-summary$/))) {
    const id = Number(match[1])
    return {
      scholarship_id: id,
      verified_supervisor_count: id % 4 === 0 ? 2 : 0,
      coverage_status: 'verified_supervisors',
      last_checked_at: '2026-12-01',
    }
  }
  if (pathname === '/scholarships/stats') return STATS
  if ((match = pathname.match(/^\/scholarships\/(\d+)$/))) {
    return makeScholarship(Number(match[1]))
  }
  if (pathname === '/scholarships') {
    const search = url.searchParams.get('search') || ''
    const page = Math.max(1, Number(url.searchParams.get('page')) || 1)
    const limit = Math.max(1, Number(url.searchParams.get('limit')) || 12)
    const filtered = search
      ? DIRECTORY.filter((item) => item.title.toLowerCase().includes(search.toLowerCase()))
      : DIRECTORY
    const start = (page - 1) * limit
    const items = filtered.slice(start, start + limit)
    return {
      items,
      pagination: {
        total: filtered.length,
        page,
        limit,
        total_pages: Math.max(1, Math.ceil(filtered.length / limit)),
      },
    }
  }
  if (pathname.startsWith('/mentor')) {
    return {
      supported_intents: [],
      intents: [],
      redirects: [],
      max_message_length: 2000,
      assistance_available: false,
    }
  }
  if (pathname === '/auth/me' || pathname === '/users/me') {
    return { detail: 'Not authenticated' }
  }
  return {}
}

async function collectScenario(browser, baseUrl, scenario, device) {
  const context = await browser.newContext({
    viewport: device.viewport,
    deviceScaleFactor: device.deviceScaleFactor,
    isMobile: device.isMobile,
    hasTouch: device.hasTouch,
    reducedMotion: 'no-preference',
    locale: 'en-GB',
  })
  await context.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(apiPayload(url)),
    })
  })

  const apiRequests = []
  const page = await context.newPage()
  page.on('request', (request) => {
    const url = request.url()
    if (url.includes('/api/')) apiRequests.push(new URL(url).pathname)
  })

  await page.addInitScript(() => {
    window.__szPerf = {
      lcp: 0,
      cls: 0,
      longTasks: [],
      startedAt: performance.now(),
    }
    try {
      const lcpObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          window.__szPerf.lcp = Math.max(window.__szPerf.lcp, entry.startTime)
        }
      })
      lcpObserver.observe({ type: 'largest-contentful-paint', buffered: true })
    } catch { /* unsupported */ }
    try {
      const clsObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) window.__szPerf.cls += entry.value
        }
      })
      clsObserver.observe({ type: 'layout-shift', buffered: true })
    } catch { /* unsupported */ }
    try {
      const longTaskObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          window.__szPerf.longTasks.push({ start: entry.startTime, duration: entry.duration })
        }
      })
      longTaskObserver.observe({ type: 'longtask', buffered: true })
    } catch { /* unsupported */ }
  })

  const navigationStart = Date.now()
  await page.goto(`${baseUrl}${scenario.path}`, { waitUntil: 'load', timeout: 30000 })
  await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {})
  await page.waitForTimeout(1200)

  // Capture load metrics before any interaction/scroll so CLS and request
  // counts describe the initial page rather than lazy content below the fold.
  const initialApiRequests = apiRequests.length
  const initialSupervisorRequests = apiRequests.filter((item) => item.includes('supervisor-summary')).length
  const initialMetrics = await page.evaluate(() => {
    const perf = window.__szPerf
    const scripts = performance.getEntriesByType('resource').filter((entry) => entry.initiatorType === 'script' || /\.js(\?|$)/.test(entry.name))
    const initialJsBytes = scripts.reduce((sum, entry) => sum + (entry.transferSize || entry.encodedBodySize || 0), 0)
    const longTasks = perf.longTasks || []
    const blocking = longTasks.filter((task) => task.start < 5000)
    const tbt = blocking.reduce((sum, task) => sum + Math.max(0, task.duration - 50), 0)
    return {
      lcpMs: Number(perf.lcp.toFixed(1)),
      cls: Number(perf.cls.toFixed(4)),
      tbtMs: Number(tbt.toFixed(1)),
      longTaskCount: longTasks.length,
      maxLongTaskMs: Number(Math.max(0, ...longTasks.map((task) => task.duration)).toFixed(1)),
      domNodes: document.getElementsByTagName('*').length,
      initialJsBytes,
      scriptCount: scripts.length,
      documentHeight: document.documentElement.scrollHeight,
    }
  })

  let focusRefresh = null
  if (/^\/scholarships\/\d+$/.test(scenario.path)) {
    const before = apiRequests.length
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await page.waitForTimeout(800)
    const triggered = apiRequests.slice(before)
    focusRefresh = {
      totalRequests: triggered.length,
      detailRequests: triggered.filter((item) => /^\/api\/scholarships\/\d+$/.test(item)).length,
      directoryRequests: triggered.filter((item) => item === '/api/scholarships').length,
      paths: triggered,
    }
  }

  let interaction = null
  if (scenario.path === '/scholarships') {
    interaction = await page.evaluate(async () => {
      const button = document.querySelector('.scholarship-card__expand-btn')
      if (!button) return { available: false }
      const beforeNodes = document.getElementsByTagName('*').length
      const start = performance.now()
      button.click()
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      const card = button.closest('.scholarship-card')
      const expanded = card?.querySelector('.scholarship-card__expanded')
      return {
        available: true,
        expandMs: Number((performance.now() - start).toFixed(2)),
        expandedRendered: Boolean(expanded),
        nodesBefore: beforeNodes,
        nodesAfter: document.getElementsByTagName('*').length,
      }
    })
  }

  let scrollStats = null
  if (scenario.path === '/scholarships') {
    // Measure frame pacing on a programmatic wheel-style scroll through the grid.
    scrollStats = await page.evaluate(async () => {
      const startLongTasks = window.__szPerf.longTasks.length
      const frameDeltas = []
      let last = performance.now()
      const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight)
      await new Promise((resolve) => {
        let y = 0
        const step = () => {
          const now = performance.now()
          frameDeltas.push(now - last)
          last = now
          y += Math.max(120, maxScroll / 12)
          if (y >= maxScroll) {
            window.scrollTo(0, maxScroll)
            resolve()
            return
          }
          window.scrollTo(0, y)
          requestAnimationFrame(step)
        }
        requestAnimationFrame(step)
      })
      const sorted = [...frameDeltas].sort((a, b) => a - b)
      const p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] || 0
      return {
        frames: frameDeltas.length,
        p95FrameMs: Number(p95.toFixed(2)),
        maxFrameMs: Number(Math.max(...frameDeltas, 0).toFixed(2)),
        newLongTasks: window.__szPerf.longTasks.length - startLongTasks,
      }
    })
  }

  const afterScrollApiRequests = apiRequests.length
  const afterScrollSupervisorRequests = apiRequests.filter((item) => item.includes('supervisor-summary')).length
  await context.close()

  return {
    scenario: scenario.name,
    device: device.name,
    loadWallMs: Date.now() - navigationStart,
    ...initialMetrics,
    apiRequests: initialApiRequests,
    supervisorSummaryRequests: initialSupervisorRequests,
    apiRequestsAfterScroll: afterScrollApiRequests,
    supervisorSummaryRequestsAfterScroll: afterScrollSupervisorRequests,
    focusRefresh,
    interaction,
    scroll: scrollStats,
  }
}

/* Budgets are intentionally generous and only assert metrics that are stable in
   a mocked, deterministic lab run (node counts, request counts, CLS threshold).
   Timing metrics (LCP, TBT, frame pacing) are reported but never gated here. */
const BUDGETS = {
  cls: 0.1,
  'catalogue:desktop:domNodes': 1600,
  'catalogue:mobile:domNodes': 1600,
  'catalogue:desktop:apiRequests': 4,
  'catalogue:mobile:apiRequests': 4,
  'catalogue:desktop:supervisorSummaryRequests': 2,
  'catalogue:mobile:supervisorSummaryRequests': 2,
  'home:desktop:domNodes': 1800,
  'home:mobile:domNodes': 1800,
  'detail:desktop:domNodes': 800,
  'detail:mobile:domNodes': 800,
}

function checkBudgets(results) {
  const failures = []
  for (const result of results) {
    if (result.cls > BUDGETS.cls) {
      failures.push(`${result.scenario}/${result.device}: CLS ${result.cls} > ${BUDGETS.cls}`)
    }
    const domKey = `${result.scenario}:${result.device}:domNodes`
    if (BUDGETS[domKey] !== undefined && result.domNodes > BUDGETS[domKey]) {
      failures.push(`${result.scenario}/${result.device}: DOM ${result.domNodes} > ${BUDGETS[domKey]}`)
    }
    const apiKey = `${result.scenario}:${result.device}:apiRequests`
    if (BUDGETS[apiKey] !== undefined && result.apiRequests > BUDGETS[apiKey]) {
      failures.push(`${result.scenario}/${result.device}: API requests ${result.apiRequests} > ${BUDGETS[apiKey]}`)
    }
    const supervisorKey = `${result.scenario}:${result.device}:supervisorSummaryRequests`
    if (BUDGETS[supervisorKey] !== undefined && result.supervisorSummaryRequests > BUDGETS[supervisorKey]) {
      failures.push(
        `${result.scenario}/${result.device}: supervisor summary requests ${result.supervisorSummaryRequests} > ${BUDGETS[supervisorKey]}`,
      )
    }
    if (result.focusRefresh && result.focusRefresh.directoryRequests > 0) {
      failures.push(
        `${result.scenario}/${result.device}: detail focus refresh fetched the full directory (${result.focusRefresh.directoryRequests})`,
      )
    }
  }
  return failures
}

function findInstalledChromium() {
  const base = process.env.PLAYWRIGHT_BROWSERS_PATH
    || (process.platform === 'win32'
      ? path.join(os.homedir(), 'AppData', 'Local', 'ms-playwright')
      : path.join(os.homedir(), '.cache', 'ms-playwright'))
  if (!fs.existsSync(base)) return null
  const directories = fs.readdirSync(base).sort().reverse()
  for (const directory of directories) {
    if (directory.startsWith('chromium_headless_shell-')) {
      const suffix = process.platform === 'win32'
        ? ['chrome-headless-shell-win64', 'chrome-headless-shell.exe']
        : process.platform === 'darwin'
          ? ['chrome-headless-shell-mac-arm64', 'chrome-headless-shell']
          : ['chrome-headless-shell-linux64', 'chrome-headless-shell']
      const candidate = path.join(base, directory, ...suffix)
      if (fs.existsSync(candidate)) return candidate
    }
  }
  for (const directory of directories) {
    if (directory.startsWith('chromium-')) {
      const candidate = process.platform === 'win32'
        ? path.join(base, directory, 'chrome-win64', 'chrome.exe')
        : path.join(base, directory, 'chrome-linux', 'chrome')
      if (fs.existsSync(candidate)) return candidate
    }
  }
  return null
}

async function launchBrowser(chromium) {
  try {
    return await chromium.launch({ headless: true })
  } catch (error) {
    const executablePath = findInstalledChromium()
    if (!executablePath) throw error
    return chromium.launch({ headless: true, executablePath })
  }
}

const args = parseArgs(process.argv.slice(2))
const { chromium } = await import('@playwright/test')
const { server, url } = await startStaticServer()
let browser
try {
  browser = await launchBrowser(chromium)
  const devices = [
    { name: 'desktop', viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, isMobile: false, hasTouch: false },
    { name: 'mobile', viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
  ]
  const scenarios = [
    { name: 'home', path: '/' },
    { name: 'catalogue', path: '/scholarships' },
    { name: 'detail', path: '/scholarships/1' },
  ]
  const results = []
  for (let run = 0; run < args.runs; run += 1) {
    for (const device of devices) {
      for (const scenario of scenarios) {
        results.push(await collectScenario(browser, url, scenario, device))
      }
    }
  }

  const summary = results
  console.log(JSON.stringify({ generatedAt: new Date().toISOString(), url: 'mocked-local-production-build', results: summary }, null, 2))

  if (args.out) {
    fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true })
    fs.writeFileSync(path.resolve(args.out), JSON.stringify({ results: summary }, null, 2))
  }

  if (args.budget) {
    const failures = checkBudgets(results)
    if (failures.length > 0) {
      console.error(`\nPerformance budget failures:\n- ${failures.join('\n- ')}`)
      process.exitCode = 1
    }
  }
} finally {
  await browser?.close()
  server.close()
}
