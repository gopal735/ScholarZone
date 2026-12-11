#!/usr/bin/env python3
"""Add data-testid to ScholarshipCard"""

with open('frontend/src/components/ScholarshipCard.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

old = """  return (
    <article
      className={`scholarship-card p-card scholarship-card--${deadlineStatus.className}`}
    >"""

new = """  return (
    <article
      className={`scholarship-card p-card scholarship-card--${deadlineStatus.className}`}
      data-testid=\"scholarship-card\">"""

if old in content:
    content = content.replace(old, new)
    with open('frontend/src/components/ScholarshipCard.jsx', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Added data-testid to ScholarshipCard')
else:
    print('Pattern not found')
