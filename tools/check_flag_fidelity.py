"""Check that flag descriptions in the reference files match the PDF text of their page.

Usage: check_flag_fidelity.py REF_DIR MANUAL.pdf
Prints "X/Y flag descriptions found verbatim ..." and the first misses. Needs pdftotext.
"""
import re,glob,subprocess,collections,sys
refdir, pdf = sys.argv[1], sys.argv[2]
pdftxt={}
def page(p):
    if p not in pdftxt:
        pdftxt[p]=subprocess.run(['pdftotext','-f',str(p),'-l',str(p+1),pdf,'-'],capture_output=True,text=True).stdout
    return pdftxt[p]
norm=lambda s: re.sub(r'[^A-Za-z0-9]','',s).lower()
tot=ok=0; bad=[]
for f in sorted(glob.glob(refdir+'/[0-9]*.md')):
    pg=None; fence=False
    for l in open(f):
        m=re.match(r'<!-- page (\d+) -->',l)
        if m: pg=int(m.group(1)); continue
        if l.strip().startswith('```'): fence=not fence; continue
        if fence or pg is None: continue
        m=re.match(r'^\s*- (?:\*\*|`)([^*`]+)(?:\*\*|`):? (.+)',l)
        if not m: continue
        desc=re.sub(r'[*`]','',m.group(2))
        words=desc.split()[:12]
        if len(words)<4: continue
        snippet=norm(' '.join(words))
        tot+=1
        P=norm(page(pg-1)+page(pg)) if pg>15 else norm(page(pg))
        if snippet in P: ok+=1
        else: bad.append((f.split('/')[-1],pg,m.group(1),' '.join(words)))
print(f'{ok}/{tot} flag descriptions found verbatim in PDF text of their page(s)')
for b in bad[:15]: print(b)
