#!/usr/bin/env python3
"""Cross-check code-block lines against pdftotext -layout: report code lines whose
whitespace-separated tokens do not appear as consecutive tokens on their PDF page (or the one before
or after). Catches merged or scrambled characters in code blocks.

Usage: check_code_lines.py FULL.md MANUAL.pdf [MAX_SHOWN]
"""
import re, subprocess, sys
md, pdf = sys.argv[1], sys.argv[2]
lines = open(md).read().split('\n')
cache = {}
def toks(p):
    if p not in cache:
        t = subprocess.run(['pdftotext', '-f', str(p), '-l', str(p), '-layout', pdf, '-'], capture_output=True, text=True).stdout
        cache[p] = ' ' + ' '.join(t.split()) + ' '
    return cache[p]
page, fence, bad, total, spaced = None, False, [], 0, 0
for i, l in enumerate(lines, 1):
    m = re.match(r'\s*<!-- page (\d+) -->', l)
    if m:
        page = int(m.group(1)); continue
    if l.strip().startswith('```'):
        fence = not fence; continue
    if not fence or not l.strip() or page is None or l.strip() == '<!-- code block continues -->':
        continue
    total += 1
    s = ' ' + ' '.join(l.split()) + ' '
    if s not in toks(page) and s not in toks(page + 1) and s not in toks(page - 1):
        # letter-spaced listings in the PDF text layer (ch. 3; tools/manual_fixes.yaml) match only with
        # whitespace removed and the listing's minus signs read as hyphens
        squash = lambda t: ''.join(t.split()).replace('\u2212', '-')
        if any(squash(l) in squash(toks(q)) for q in (page, page + 1, page - 1)):
            spaced += 1
            continue
        bad.append((i, page, l.strip()))
print(f'{total} code lines, {len(bad)} not found token-for-token in pdftotext output'
      f' ({spaced} more match only with whitespace removed: letter-spaced listings)')
for b in bad[:int(sys.argv[3]) if len(sys.argv) > 3 else 50]:
    print(*b, sep=' | ')
