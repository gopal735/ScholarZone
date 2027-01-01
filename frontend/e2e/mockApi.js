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

export function buildDashboardPayload({ scholarships, savedIds = [], applicationState = 'saved' }) {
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
      visible_candidate_count: scholarships.length,
      strong_match_count: 2,
      eligible_count: 5,
      needs_verification_count: 1,
      ready_to_apply_count: 1,
      closing_soon_count: 1,
      ineligible_count: 0,
      scored_count: scholarships.length,
      not_scored_count: 0,
      total_candidates: 42,
      universe: 'published_catalogue',
      truncated: false,
    },
    consistency: {
      counts_agree: true,
      integrity_status: 'ok',
      integrity_issues: [],
      match_total_candidates: 42,
      count_total_candidates: 42,
    },
    next_actions: [],
    profile: {
      is_empty: false,
      updated_at: '2026-12-20T10:00:00Z',
      fields: [
        { key: 'country_of_residence', label: 'Country of residence', value: 'Bangladesh', is_supplied: true },
        { key: 'intended_degree_level', label: 'Target degree', value: "Master's", is_supplied: true },
        { key: 'field_of_study', label: 'Field of study', value: 'Computer Science', is_supplied: true },
      ],
    },
    profile_strength: {
      score: 72,
      band: 'GOOD',
      label: 'Good',
      detail: 'Most core fields are complete.',
      components: [],
      complete: [],
    },
    matches: scholarships.slice(0, 2).map((s) => ({
      scholarship_id: s.id,
      name: s.title,
      country: s.country,
      degree: s.degree,
      funding: s.funding,
      detail_url: `/scholarships/${s.id}`,
      official_source_url: s.official_source_url,
      deadline: '15 January 2027',
      deadline_date: s.deadline,
      deadline_precision: 'exact',
      days_to_deadline: 389,
      timing_bucket: 'COMFORTABLE',
      eligibility: 'ELIGIBLE',
      fit_score: 88,
      fit_label: 'VERY_STRONG_FIT',
      fit_label_display: 'Very strong fit',
      confidence_score: 81,
      confidence_label: 'HIGH',
      data_coverage: 0.9,
      readiness_score: 80,
      readiness_band: 'READY',
      readiness_label: 'Ready',
      verification_status: 'active',
      verified: true,
      verification_display: 'Verified',
      why: [],
      needs_attention: [],
      actions: [],
      unverified_requirements: [],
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
  const applications = scholarships.map((s, idx) => ({
    id: idx + 1,
    application_id: idx + 1,
    scholarship_id: s.id,
    title: s.title,
    name: s.title,
    country: s.country,
    degree: s.degree,
    provider: s.official_source || 'Example University',
    funding: s.funding,
    official_source_url: s.official_source_url,
    deadline: s.deadline,
    deadline_date: s.deadline,
    deadline_text: '15 January 2027',
    deadline_precision: 'exact',
    days_remaining: 389,
    is_overdue: false,
    is_actionable: true,
    state: 'saved',
    state_label: 'Saved',
    outcome: 'pending',
    outcome_label: 'Pending',
    readiness_label: 'Ready to review',
    fit_score: 88,
    fit_label_display: 'Very strong fit',
    verification_status: 'active',
    verified: true,
    verification_display: 'Verified',
    availability: { is_available: true, reason: null },
    progress_percent: 0,
    checklist_total: 0,
    checklist_completed: 0,
    next_open_task: null,
    updated_at: '2026-12-20T10:00:00Z',
    version: 1,
    detail_url: `/scholarships/${s.id}`,
  }));
  return {
    applications,
    count: applications.length,
    universe: 'user_applications',
    states: ['saved', 'planning', 'in_progress', 'submitted', 'withdrawn'],
    outcomes: ['pending', 'accepted', 'rejected', 'waitlisted', 'withdrawn'],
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
