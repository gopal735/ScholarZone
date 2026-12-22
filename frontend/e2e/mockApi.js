export function buildUser(overrides = {}) {
  return {
    id: 1,
    email: 'student@example.com',
    name: 'Test Student',
    ...overrides,
  };
}

export function buildScholarship(overrides = {}) {
  const id = overrides.id ?? 101;
  return {
    id,
    scholarship_id: id,
    title: overrides.title ?? 'Global Excellence Scholarship',
    name: overrides.title ?? 'Global Excellence Scholarship',
    country: 'Netherlands',
    degree: "Master's",
    funding: 'Fully funded',
    deadline: '2027-01-15',
    deadline_date: '2027-01-15',
    application_link: 'https://example.edu/apply',
    official_source_url: 'https://example.edu/scholarship',
    official_source: 'Example University',
    description: 'A mocked scholarship for browser smoke tests.',
    eligibility: ['International students'],
    benefits: ['Tuition waiver'],
    verification_status: 'active',
    verified: true,
    last_verified_at: '2026-12-01',
    updated_at: '2026-12-01T00:00:00Z',
    created_at: '2026-11-01T00:00:00Z',
    ...overrides,
  };
}

export function buildDashboardPayload({ user, scholarships, savedIds = [], applicationState = 'saved' }) {
  const items = scholarships.map((s) => ({
    id: `saved-${s.id}`,
    scholarship: {
      scholarship_id: s.id,
      name: s.title,
      title: s.title,
      country: s.country,
      degree: s.degree,
      detail_url: `/scholarships/${s.id}`,
      verified: true,
      verification_status: 'active',
      deadline: s.deadline,
    },
    readiness_label: 'Ready to review',
    application_state: applicationState,
  }));
  const savedItems = items.filter((item) => savedIds.includes(item.scholarship.scholarship_id));
  const applications = savedItems.map((item, idx) => ({
    id: idx + 1,
    scholarship: item.scholarship,
    state: item.application_state || 'saved',
    updated_at: '2026-12-20T10:00:00Z',
    deadline: item.scholarship.deadline,
  }));

  return {
    as_of: '2026-12-22',
    has_profile: true,
    summary: {
      strong_match_count: 2,
      eligible_count: 5,
      needs_verification_count: 1,
      ready_to_apply_count: 1,
      closing_soon_count: 1,
      total_candidates: 42,
      universe: 'published_catalogue',
    },
    consistency: { counts_agree: true, integrity_status: 'ok', integrity_issues: [] },
    next_actions: [],
    profile: { email: user.email, country: 'Bangladesh', degree: "Master's" },
    profile_strength: { label: 'Good', score: 72 },
    matches: scholarships.slice(0, 2).map((s) => ({
      scholarship: { scholarship_id: s.id, name: s.title, country: s.country, degree: s.degree, detail_url: `/scholarships/${s.id}` },
      score: 88,
      label: 'Strong match',
    })),
    matches_truncated: false,
    applications,
    application_states: ['saved', 'planning', 'in_progress', 'submitted', 'withdrawn'],
    deadlines: [],
    saved: savedItems,
    gaps: [],
  };
}

export function buildApplicationsPayload(scholarships) {
  return {
    applications: scholarships.map((s, idx) => ({
      id: idx + 1,
      scholarship_id: s.id,
      title: s.title,
      name: s.title,
      country: s.country,
      degree: s.degree,
      deadline: s.deadline,
      state: 'saved',
      updated_at: '2026-12-20T10:00:00Z',
      detail_url: `/scholarships/${s.id}`,
    })),
  };
}

export async function installApiMocks(page, options = {}) {
  const user = options.user ?? buildUser();
  let authenticated = options.authenticated ?? false;
  let scholarships = options.scholarships ?? [buildScholarship()];
  let savedIds = options.savedIds ?? scholarships.map((s) => s.id);
  let dashboardCalls = 0;
  let applicationsCalls = 0;
  let scholarshipDetailCalls = 0;

  const counters = {
    get dashboardCalls() { return dashboardCalls; },
    get applicationsCalls() { return applicationsCalls; },
    get scholarshipDetailCalls() { return scholarshipDetailCalls; },
  };

  const json = (body, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });

  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api/, '');
    const method = request.method();

    if (path === '/auth/session' && method === 'GET') {
      return route.fulfill(json({ user: authenticated ? user : null }));
    }

    if (path === '/auth/login' && method === 'POST') {
      authenticated = true;
      return route.fulfill(json({ user }));
    }

    if (path === '/auth/register' && method === 'POST') {
      return route.fulfill(json({ user }));
    }

    if (path === '/auth/logout' && method === 'POST') {
      authenticated = false;
      return route.fulfill(json({ ok: true }));
    }

    if (path === '/dashboard' && method === 'GET') {
      dashboardCalls += 1;
      return route.fulfill(json(buildDashboardPayload({ user, scholarships, savedIds })));
    }

    if (path === '/dashboard/saved' && method === 'GET') {
      return route.fulfill(json({ scholarship_ids: savedIds }));
    }

    if (path.startsWith('/dashboard/saved/') && method === 'DELETE') {
      const id = Number(path.split('/').pop());
      savedIds = savedIds.filter((x) => x !== id);
      return route.fulfill(json({ ok: true }));
    }

    if (path === '/dashboard/saved' && method === 'POST') {
      const id = Number(url.searchParams.get('scholarship_id'));
      if (id && !savedIds.includes(id)) savedIds = [...savedIds, id];
      return route.fulfill(json({ ok: true }));
    }

    if (path.startsWith('/dashboard/applications/') && method === 'PUT') {
      return route.fulfill(json({ ok: true }));
    }

    if (path === '/applications' && method === 'GET') {
      applicationsCalls += 1;
      return route.fulfill(json(buildApplicationsPayload(scholarships.filter((s) => savedIds.includes(s.id)))));
    }

    if (path === '/scholarships/stats' && method === 'GET') {
      return route.fulfill(json({ total: scholarships.length }));
    }

    const scholarshipMatch = path.match(/^\/scholarships\/(\d+)$/);
    if (scholarshipMatch && method === 'GET') {
      scholarshipDetailCalls += 1;
      const id = Number(scholarshipMatch[1]);
      const found = scholarships.find((s) => s.id === id);
      if (!found) return route.fulfill(json({ detail: 'Not found' }, 404));
      return route.fulfill(json(found));
    }

    if (path === '/scholarships' && method === 'GET') {
      return route.fulfill(json({
        items: scholarships,
        pagination: { page: 1, limit: 100, total: scholarships.length, total_pages: 1 },
      }));
    }

    // Safe default for any other GET; mutations get empty ok.
    if (method === 'GET') return route.fulfill(json({}));
    return route.fulfill(json({ ok: true }));
  });

  return {
    counters,
    setAuthenticated(value) { authenticated = value; },
    setSavedIds(ids) { savedIds = [...ids]; },
    setScholarships(items) { scholarships = [...items]; },
    getSavedIds() { return [...savedIds]; },
  };
}
