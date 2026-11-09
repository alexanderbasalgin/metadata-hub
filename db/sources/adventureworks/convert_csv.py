import glob, re, os, sys
os.chdir(sys.argv[1])
done = 0
for p in glob.glob('*.csv'):
    raw = open(p,'rb').read()
    try: s = raw.decode('utf-8')
    except UnicodeDecodeError: continue
    lines = s.splitlines(keepends=True) if False else re.findall(r'[^\n]*\n|[^\n]+$', s)
    if not lines: continue
    first = lines[0]; needed=False; pipes=False; clean=False
    if '+|' in first: pipes=needed=clean=True
    if first[0]=='﻿': lines[0]=first=first[1:]; needed=True
    if '&|' in first or '\tE6100000010C' in first: needed=clean=True
    if not needed: continue
    out=[]; text=''
    for line in lines:
        if pipes:
            line=line.replace('|474946383961','|\\x474946383961').replace('"','""')
            while '&|' in line:
                i=line.index('&|'); text+=line[:i].strip()
                parts=[]
                for k,part in enumerate(text.split('+|')):
                    part='00' if k==0 and part=='\0' else part.replace('\0','')
                    if part[:1]=='<' and part[-1:]=='>': part='"'+part+'"'
                    elif part[1:2]=='<' and part[-1:]=='>': part='"'+part[1:]+'"'
                    elif '\t' in part: part='"'+part+'"'
                    parts.append(part)
                out.append('\t'.join(parts)+'\n'); text=''; line=line[i+2:]
            if line.strip(): text+=re.sub(r'\r?\n','\\\\n',line)
        elif clean:
            out.append(line.replace('"','""').replace('&|\r\n','\n').replace('&|\n','\n').replace('\tE6100000010C','\t\\xE6100000010C').replace('\r\n','\n'))
        else: out.append(line)
    open(p,'w',encoding='utf-8',newline='').write(''.join(out)); done+=1
print('converted', done)
