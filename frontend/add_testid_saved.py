#!/usr/bin/env python3
"""Add data-testid to SavedScholarshipsPage"""

with open('src/pages/SavedScholarshipsPage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

old = """  return (
    <section className="saved-scholarships-page">"""

new = """  return (
    <section className="saved-scholarships-page" data-testid="saved-scholarships">"""

if old in content:
    content = content.replace(old, new)
    with open('src/pages/SavedScholarshipsPage.jsx', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Added data-testid to SavedScholarshipsPage')
else:
    print('Pattern not found')
