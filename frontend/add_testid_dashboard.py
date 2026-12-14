#!/usr/bin/env python3
"""Add data-testid to DashboardPage"""

with open('src/pages/DashboardPage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

old = '''return (
      <div className="dashboard" aria-busy="true">
        <p className="sz-sr-only" role="status">
          Loading your dashboard
        </p>'''

new = '''return (
      <div className="dashboard" aria-busy="true" data-testid="dashboard">
        <p className="sz-sr-only" role="status">
          Loading your dashboard
        </p>'''

with open('src/pages/DashboardPage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

if old in content:
    content = content.replace(old, new)
    with open('src/pages/DashboardPage.jsx', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Added data-testid to DashboardPage')
else:
    print('Pattern not found')
