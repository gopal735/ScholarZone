#!/usr/bin/env python3
"""Add data-testid to ComparePage"""

with open('src/pages/ComparePage.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

old = """  return (
    <section className="compare-page">"""

new = """  return (
    <section className="compare-page" data-testid="compare-page">"""

if old in content:
    content = content.replace(old, new)
    with open('src/pages/ComparePage.jsx', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Added data-testid to ComparePage')
else:
    print('Pattern not found')
