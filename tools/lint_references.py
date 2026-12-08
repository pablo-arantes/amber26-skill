"""Lint reference files: flag names left as plain text, value lists (= 1, < 0) with no flag above them.
Usage: lint_references.py REF_DIR"""
import re,sys,glob
for f in sorted(glob.glob(sys.argv[1]+'/*.md')):
    L=open(f).read().split('\n'); fence=False; prev=''
    for i,l in enumerate(L):
        if l.strip().startswith('```'): fence=not fence; continue
        if fence or not l.strip(): continue
        if re.match(r'^`[\w()]+` [A-Z]',l): print(f.split('/')[-1],i+1,'MISSED-TERM',l[:90])
        if re.match(r'^- \*\*(?:=|[<>](?![A-Za-z_#]))',l) and not (re.match(r'^- (\*\*|`)',prev) or re.match(r'^\s+',prev)): print(f.split('/')[-1],i+1,'ORPHAN-VALUE',l[:90])
        if not l.startswith('<!--'): prev=l
