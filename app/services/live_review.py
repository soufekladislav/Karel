"""On-demand GitHub evidence. Never give the model authority to set a status."""
from collections import defaultdict
from datetime import datetime, timezone
import re
from urllib.parse import quote

import httpx

from . import github_issue_editor as editor
from .github_connector import GitHubSyncError, validate_repository, _scrub_document
from .github_deep_audit import _read_file
from .github_status import projection
from .github_workspace import LANES

KAREL = "soufekladislav/karel"
# Only fixed public health endpoints. No credentials or user-controlled hosts.
SERVICES = {
    KAREL: ("Karel", "app/main.py", "APP_VERSION", "https://ai-coder.freshcrackers.cz/healthz", "karel"),
    "soufekladislav/ai---chat": ("Fresh Chat", "app.py", "APP_VERSION", "https://chat.freshcrackers.cz/health", "fresh-ai-chat"),
    "soufekladislav/ai-engine": ("AI Engine", "app/diagnostics.py", "VERSION", "https://aiengine.freshcrackers.cz/v1/health", "fresh-ai-engine"),
}
# Traceable implementation checks, not automatic acceptance of whole issues.
CHECKS = {
    40: [("Předání z chatu", "app/main.py", ("/v1/chat/work", "issue_commands.handle")),
         ("Potvrzení a publikace Issue", "app/services/issue_commands.py", ("signer.loads", "editor.create", "editor.save"))],
    10: [("Generování přes DeepSeek", "scripts/karel_coding.py", ("coding_provider", "deepseek", "validate(result")),
         ("Testy a návrh PR", ".github/workflows/karel-coding.yml", ("needs: generate", "needs: verify", "karel_coding.py publish"))],
    20: [("Kontrola revize a čtení po zápisu", "app/services/github_issue_editor.py", ("revision(current)", "verified=load")),
         ("Ověření přesunu", "app/services/github_status.py", ("def move(", "verified=load"))],
    9: [("Ruční vytvoření Issue", "app/services/github_issue_editor.py", ("def create(", "verified=load"))],
    8: [("Periodická synchronizace", "app/services/github_sync_job.py", ("def run(", "age_minutes"))],
}
LABELS = dict(LANES)


def intent(text):
    return bool(re.search(r'\b(?:reviz[ei]|audit|zkontroluj|prover|porovnej|projdi|kontrola)\b', text)
                and re.search(r'projekt|karl|github|ukol|realizac|nasazen|produkci|verz|hotov|stav|#\d', text)
                or re.search(r'\bco (?:uz )?(?:je|mame) hotov|^reviz[ei]$|^stav projektu\b',text))


def summary(rows, partial=False):
    groups=defaultdict(list)
    unique={x['number']:x for x in rows if 'pull_request' not in x}
    closed=0
    for n,item in unique.items():
        key,conflict=projection(item)
        if item['state']=='closed':
            closed+=1
        else:
            groups['conflict' if conflict else key].append(n)
    lines=[('Neúplný vzorek' if partial else 'GitHub Issues')+
           f' · otevřeno {len(unique)-closed} · uzavřeno {closed}']
    for key,label in (*LANES,('conflict','Konflikt štítků')):
        ids=sorted(groups[key])
        if key=='conflict' and not ids:
            continue
        if key=='done':
            label+=' (otevřené)'
        lines.append(f'{label} · {len(ids)}'+(' · '+', '.join('#'+str(n) for n in ids[:25]) if ids else '')+
                     (' …' if len(ids)>25 else ''))
    return lines,groups


def head(reader,repo):
    root='/repos/'+repo
    info=reader._request('GET',root)
    if info.get('full_name','').lower()!=repo.lower():
        raise GitHubSyncError('Nelze ověřit identitu repozitáře.')
    branch=info.get('default_branch') or 'main'
    sha=reader._request('GET',root+'/commits/'+quote(branch,safe=''))['sha']
    if not re.fullmatch('[a-f0-9]{40}',sha):
        raise GitHubSyncError('Nelze ověřit zdrojovou revizi.')
    return branch,sha


def runtime(url,service):
    try:
        r=httpx.get(url,timeout=6,follow_redirects=False,headers={'Cache-Control':'no-cache'})
        r.raise_for_status()
        data=r.json()
        if not isinstance(data,dict) or data.get('ok') is not True or data.get('service')!=service:
            return None
        version=str(data.get('version','')).removesuffix('-cpanel-wsgi')
        if re.fullmatch(r'\d+(?:\.\d+){2,4}',version):
            return version
    except (httpx.HTTPError,ValueError):
        pass
    return None


def deployment(reader,repo,owners,read):
    key=repo.lower()
    if key not in SERVICES:
        return ['Pro tento repozitář není nastavena důvěryhodná kontrola produkce.']
    lines=[]
    for target in (SERVICES if key==KAREL else [key]):
        name,path,variable,url,service=SERVICES[target]
        actual=runtime(url,service)
        expected=None
        try:
            if key==target:
                source=read(path)
            else:
                other=validate_repository(target,owners)
                other_sha=head(reader,other)[1]
                source=_read_file(reader,other,other_sha,path)[0]
            match=re.search(r'^'+variable+r'''\s*=\s*['"](\d+(?:\.\d+){2,4})['"]''',source or '',re.M)
            expected=match[1] if match else None
        except (GitHubSyncError,KeyError,TypeError):
            pass
        verdict='neověřeno' if not (actual and expected) else ('shoda verze' if actual==expected else 'rozdíl verzí')
        lines.append(f'{name} · GitHub {expected or "?"} · produkce {actual or "?"} · {verdict}')
    return lines+['Shoda verze sama nepotvrzuje shodu commitu ani funkční přejímku.']


def ci(reader,root,sha):
    result=reader._request('GET',root+'/actions/runs',params={'head_sha':sha,'per_page':50},optional=True)
    if not isinstance(result,dict):
        return 'CI nelze načíst',False
    runs=[r for r in result.get('workflow_runs',[]) if r.get('head_sha')==sha]
    if not runs:
        return 'Pro tento commit nejsou doložené běhy CI',False
    bad=[r for r in runs if r.get('conclusion') not in ('success','skipped','neutral',None)]
    pending=sum(r.get('status')!='completed' for r in runs)
    passed=sum(r.get('conclusion')=='success' for r in runs)
    partial=result.get('total_count',len(runs))>len(runs)
    return (f'CI · úspěšné {passed} z {len(runs)} · neúspěšné {len(bad)} · čeká nebo běží {pending}'+
            (' · neúplné' if partial else '')), bool(passed and not (bad or pending or partial))


def linked(pr,repo,n):
    if pr.get('head',{}).get('ref','').startswith(f'karel/issue-{n}-'):
        return True
    content=(pr.get('title') or '')+'\n'+(pr.get('body') or '')
    return bool(re.search(r'(?<![\w/.-])(?:'+re.escape(repo)+r')?#'+str(n)+r'\b',content,re.I))


def excerpt(text):
    return re.sub(r'[\[\]<>*_`\\]','', ' '.join(_scrub_document(text or '').split()))[:180]


def compare_patch(source,patch):
    """Count substantive additions still present in the pinned source."""
    if not source or not patch:
        return None
    added={line[1:].strip() for line in patch.splitlines()
           if line.startswith('+') and not line.startswith('+++') and len(line.strip())>12}
    if not added:
        return None
    return len(added.intersection(line.strip() for line in source.splitlines())),len(added)


def review(reader,repo,owners,n=None,deploy_only=False):
    repo=validate_repository(repo,owners)
    root='/repos/'+repo
    branch,sha=head(reader,repo)
    lines=[f'{repo} · {branch} · {sha[:12]} · '+datetime.now(timezone.utc).strftime('%d. %m. %Y %H:%M UTC')]
    cache={}
    def read(path):
        if path not in cache:
            cache[path]=_read_file(reader,repo,sha,path)[0]
        return cache[path]
    if deploy_only:
        return dict(output='\n\n'.join(lines+deployment(reader,repo,owners,read)))
    report,green=ci(reader,root,sha)
    pulls=reader.pages(root+'/pulls',state='all',limit=50)
    lines.append(report+f' · otevřené PR v posledních 50: {sum(p.get("state")=="open" for p in pulls)}')
    checks=CHECKS if repo.lower()==KAREL else {}
    suggestion=None
    if n:
        row=editor.load(reader,repo,n,owners)
        lane,conflict=projection(row)
        lines.extend([f'#{n} · {excerpt(row["title"])} · '+('konflikt' if conflict else LABELS[lane]),
                      'Zadání · '+(excerpt(row.get('body')) or 'chybí popis')])
        checklist=re.findall(r'(?m)^\s*[-*]\s+\[([ xX])\]\s+(.+)$',row.get('body') or '')
        if checklist:
            pending=[excerpt(task) for flag,task in checklist if flag==' ']
            lines.append(f'Checklist v zadání · odškrtnuto {len(checklist)-len(pending)} z {len(checklist)}')
            lines.extend('Zbývá ověřit · '+task for task in pending[:5])
        matches=[p for p in pulls if linked(p,repo,n)]
        merged=next((p for p in matches if p.get('merged_at') and p.get('base',{}).get('ref')==branch),None)
        for p in matches[:5]:
            state='sloučeno' if p.get('merged_at') else ('otevřeno' if p['state']=='open' else 'uzavřeno bez sloučení')
            lines.append(f'PR #{p["number"]} · {state} · https://github.com/{repo}/pull/{p["number"]}')
        if not matches:
            lines.append('V posledních 50 PR chybí přímý odkaz na úkol. Stav realizace je neověřený.')
        files=[]
        if merged:
            files=reader._request('GET',root+f'/pulls/{merged["number"]}/files',params={'per_page':100},optional=True) or []
        evidence=0
        for label,path,markers in checks.get(n,[]):
            source=read(path)
            found=source is not None and all(m in source for m in markers)
            evidence+=int(found)
            lines.append(f'{label} · {path} · '+('nalezeno v kódu' if found else 'neověřeno'))
        # Compare references in the acceptance text and actual merged diff against HEAD.
        refs=re.findall(r'(?<![\w./-])(?:[\w-]+/)+[\w-]+\.(?:py|js|ts|php|tsx|css|html|md)\b',row.get('body') or '')
        changed=[f['filename'] for f in files if f.get('status')!='removed' and
                 re.fullmatch(r'[\w/-]+\.(?:py|js|php|tsx?|css|html)',f.get('filename',''))]
        patches={f['filename']:f.get('patch') for f in files}
        checked=0
        incomplete=False
        for path in list(dict.fromkeys(refs+changed))[:4]:
            source=read(path)
            symbols=re.findall(r'(?m)^\s*(?:async )?(?:def|class|function)\s+(\w+)',source or '')
            expected=[x for x in symbols if re.search(r'\b'+re.escape(x)+r'\b',row.get('body') or '')]
            diff=compare_patch(source,patches.get(path))
            if diff:
                lines.append(f'{path} · nalezené přidané řádky z PR {diff[0]} z {diff[1]}')
                if diff[0]==diff[1]:
                    checked+=1
                else:
                    incomplete=True
            if not source:
                incomplete=True
            lines.append(path+' · '+('soubor ověřen' if source else 'nelze ověřit')+
                         (' · odkazy v zadání: '+', '.join(expected[:5]) if expected else ''))
        lines.append('Kontrola zdrojů neprokazuje splnění všech kritérií. Ověř chování v aplikaci.')
        if row['state']=='open' and not conflict and lane in ('backlog','ready','working') and green and merged and not incomplete and (
                evidence==len(checks[n]) if n in checks else checked>0):
            suggestion='testing'
            lines.append(f'Návrh po ověření rozsahu · Přesuň #{n} do testování.')
        elif row['state']=='open' and lane=='ready' and not conflict and not matches:
            lines.append('Další krok · ověř rozsah zadání a případné rozpracované větve před spuštěním vývoje.')
    else:
        rows=reader.pages(root+'/issues',state='all',limit=500)
        counts,groups=summary(rows,len(rows)>=500)
        lines+=counts
        doc='docs/IMPLEMENTATION_PLAN.md' if repo.lower()==KAREL else 'README.md'
        source=read(doc)
        lines.append('Dokumentace · '+doc+(' načtena' if source else ' nedostupná'))
        for number in [x for x in checks if any(x in g for g in groups.values())]:
            found=[label for label,path,markers in checks[number] if all(m in (read(path) or '') for m in markers)]
            lines.append(f'#{number} · '+(', '.join(found)+' · nalezeno v kódu' if found else 'chybí důkaz v kontrolovaných souborech'))
        lines+=deployment(reader,repo,owners,read)
        if groups['ready'] or groups['working']:
            for number in (groups['working']+groups['ready'])[:6]:
                pr=next((pr for pr in pulls if linked(pr,repo,number)),None)
                if pr:
                    state='sloučeno, ověř rozsah před přesunem do testování' if pr.get('merged_at') else ('otevřeno' if pr.get('state')=='open' else 'uzavřeno bez sloučení')
                    lines.append(f'#{number} · PR #{pr["number"]} · {state}')
        priority=groups['conflict'] or groups['working'] or groups['ready'] or groups['testing'] or groups['backlog']
        if priority:
            lines.append(f'Další krok · '+('vyřešit konflikt štítků' if groups['conflict'] else 'zkontrolovat realizaci')+f' #{priority[0]}.')
    return dict(output='\n\n'.join(lines),suggestion=suggestion)
