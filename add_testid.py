#!/usr/bin/env python3
"""Add data-testid to ScholarshipList"""

with open('frontend/src/components/ScholarshipList.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

old = """    return (
    <section className="scholarship-list" aria-label="Scholarship directory\">"""

new = """    return (
    <section className="scholarship-list" aria-label="Scholarship directory" data-testid="scholarship-list">"""

if old in content:
    content = content.replace(old, new)
    with open('frontend/src/components/ScholarshipList.jsx', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Added data-testid to ScholarshipList')
else:
    print('Pattern not found')