#!/usr/bin/env python3
"""Check SavedScholarshipsPage for data-testid"""

with open('src/pages/SavedScholarshipsPage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

idx = content.find('<section className="saved-scholarships-page"')
if idx >= 0:
    print('Found at:', idx)
    print(repr(content[idx:idx+100]))
else:
    print('Not found')
