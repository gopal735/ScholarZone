#!/usr/bin/env python3
"""Check ComparePage for data-testid"""

with open('src/pages/ComparePage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

idx = content.find('<section className="compare-page"')
if idx >= 0:
    print('Found at:', idx)
    print(repr(content[idx:idx+100]))
else:
    print('Not found')
