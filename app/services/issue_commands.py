"""Fresh Chat proposals. Only the server-signed, reviewed operation is executable."""
from datetime import datetime
import hashlib
import re
import unicodedata
from uuid import UUID

from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import select

from ..config import settings
from ..models import GitHubRepoLink, ProjectEvent
from . import github_issue_editor as editor, github_status as status
from .github_connector import GitHubReader, GitHubSyncError, _scrub_document, validate_repository
from .github_snapshot_codec import decode_snapshot, encode_snapshot

LANES = dict(zip(status.LANES, ('Backlog','K realizaci','Ve vývoji','K testování','K nasazení','Hotovo')))
TARGET = {'backlog':'backlog','realizac':'ready','vyvoj':'working','test':'testing',
          'nasazen':'release','hotov':'done'}
VERB = re.compile(r'^(?:karle[, ]+)?(?:prosim(?: te)?[, ]+)?(presunout|presun|pesun|prehod|dej|zaloz|vytvor|pridej|zadej|novy|prepis|uprav|dopln|prejmenuj|zmen|nahrad|spust|zacni|naprogramuj|ukaz|nacti|zobraz|zastav|stav|opakuj)\b')
NUMBER = re.compile(r'(?:#|\b(?:issue|ukol(?:u)?|kartu|kart[ey])\s*(?:c\.?|cislo)?\s*#?)\s*([1-9]\d{0,8})\b')
WORKFLOW = 'karel-coding.yml'


def fold(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if not unicodedata.combining(c))


def recognized(body):
    return 'approval_token' in body or VERB.match(fold(str(body.get('message','')).strip()))


def parse(message, previous=''):
    raw = message.strip()
    text = fold(raw)
    match = VERB.match(text)
    if not match:
        return None
    verb = match[1]
    if verb in ('zaloz','vytvor','zadej','novy','pridej') and re.search(r'\b(ukol|issue|kartu)\b',text) and not re.search(r'\bdo (ukolu|issue)',text):
        title = re.split(r'\b(?:úkol|ukol|issue|kartu)\b',raw,1,flags=re.I)[1].lstrip(' :–-')
        name, _, desc = title.partition('\n')
        if not name or len(name)>250:
            raise GitHubSyncError('Napiš „Vytvoř úkol: název“ a na další řádek popis.')
        return dict(op='create',title=name,body=desc)
    head, sep, value = raw.partition(':')
    h = fold(head)
    code = bool(re.search(r'\b(programovat|programovani|naprogramuj|vyvoj|deepseek)\b',h))
    if not (code or '#' in h or re.search(r'\b(ukol\w*|issue|kart\w*)\b',h) or verb in ('pesun','presun','prehod','presunout')):
        return None
    numbers = set(NUMBER.findall(h))
    if not numbers and (plain := re.search(r'^(?:presun|pesun|prehod|presunout)\s+([1-9]\d{0,8})\b',h)):
        numbers.add(plain[1])
    if not numbers and not re.search(r'\d',h):
        numbers = set(NUMBER.findall(fold(previous)))
    if len(numbers) != 1 or re.search(r'\w+/\w+|https?://',h):
        raise GitHubSyncError('Upřesni jeden úkol v aktivním projektu, třeba „Přesuň #40 do testování“.')
    n = int(numbers.pop())
    if verb in ('ukaz','nacti','zobraz','stav'):
        return dict(op='runs' if code else 'read',number=n)
    if verb in ('prepis','uprav','dopln','prejmenuj','zmen','nahrad','pridej'):
        pair = re.search(r'[„"]([^“”"]+)[“”"]\s+(?:za|na)\s+[„"]([^“”"]+)[“”"]\s*$',raw,re.I)
        if pair:
            return dict(op='replace',number=n,old=pair[1],value=pair[2])
        if not sep or not value.strip():
            raise GitHubSyncError('Použij „Přepiš v úkolu #40 „původní“ na „nové““, „Doplň do #40: text“ nebo „Přepiš popis #40: text“.')
        op = 'append' if verb in ('dopln','pridej') else 'title' if 'nazev' in h or verb=='prejmenuj' else 'body'
        if op=='body' and 'popis' not in h and 'zadani' not in h:
            raise GitHubSyncError('Mám přepsat celý popis, název, nebo jen konkrétní část? Uveď prosím i číslo úkolu.')
        return dict(op=op,number=n,value=value.strip())
    if verb=='zastav':
        return dict(op='stop',number=n)
    if verb in ('spust','zacni','naprogramuj','opakuj') or re.search(r'\b(zacni|spust|naprogramuj)\b',h):
        if not code or re.search(r'\b(ne|nezacni|nespoustej|neprogramuj|bez)\b',h):
            raise GitHubSyncError('Pro spuštění napiš například „Začni programovat #40“.')
        return dict(op='run',number=n)
    targets = {v for k,v in TARGET.items() if k in h}
    if len(targets)!=1:
        raise GitHubSyncError('Do kterého sloupce mám úkol přesunout? Uveď číslo a cílový stav.')
    return dict(op='move',number=n,lane=targets.pop())


def content_hash(row):
    return hashlib.sha256((row['title']+'\n'+(row.get('body') or '')).encode()).hexdigest()


def latest(reader, repo, n):
    runs = reader._request('GET',f'/repos/{repo}/actions/workflows/{WORKFLOW}/runs',
                           params={'per_page':100,'event':'workflow_dispatch'})['workflow_runs']
    return next((r for r in runs if r['display_title'].startswith(f'Karel #{n} · ')),None)


def prepare(reader, repo, owners, cmd):
    n = cmd.get('number')
    op = cmd['op']
    args = {'Repozitář':repo}
    if op=='create':
        args.update(title=cmd['title'],description=cmd['body'])
        return 'Vytvořit GitHub Issue',args
    row = editor.load(reader,repo,n,owners)
    cmd['revision'] = editor.revision(row)
    lane, conflict = status.projection(row)
    args['Úkol'] = f"#{n} {row['title']}"
    if op=='read':
        return f"{args['Úkol']} · {LANES[lane] if not conflict else 'konflikt štítků'}\n\n"+_scrub_document(row.get('body') or '')[:6000]+f'\n\nhttps://github.com/{repo}/issues/{n}',None
    if op in ('run','runs','stop'):
        if repo.lower()!='soufekladislav/karel':
            raise GitHubSyncError('Programování je v pilotu povoleno pouze pro repozitář Karla.')
        run = latest(reader,repo,n)
        if op=='runs':
            if not run:
                return 'V posledních 100 bězích jsem pro tento úkol nenašel vývoj.',None
            return f"Vývoj #{n} · {run['conclusion'] or run['status']}\n{run['html_url']}",None
        active = run and run['status']!='completed'
        if op=='stop':
            if not active:
                raise GitHubSyncError('Nemám potvrzený aktivní běh.')
            cmd['run_id']=int(run['id'])
            args['Běh']=cmd['run_id']
            return 'Zastavit vývoj',args
        if active:
            raise GitHubSyncError('Vývoj už čeká nebo běží. '+run['html_url'])
        cmd['sha']=reader._request('GET',f'/repos/{repo}/commits/main')['sha']
        args['Vývoj']='Ve vývoji · DeepSeek přes AI Engine · návrh PR'
        args['Zdroj']=cmd['sha'][:12]
        args['Zadání']=_scrub_document(row.get('body') or '')[:1500]
    if op in ('move','run'):
        if conflict or row.get('state')!='open':
            raise GitHubSyncError('Nejprve vyřeš konflikt štítků nebo zavřené Issue.')
        args['Stav']=LANES[lane]+' → '+LANES[cmd.get('lane','working')]
        return ('Přesunout a spustit programování' if op=='run' else 'Přesunout úkol'),args
    if op=='replace':
        if (row.get('body') or '').count(cmd['old'])!=1:
            raise GitHubSyncError('Původní text se musí v popisu vyskytovat právě jednou.')
        args['Původní text']=cmd['old']
    args['Nový text']=cmd['value']
    return {'title':'Přejmenovat','append':'Doplnit popis','body':'Nahradit celý popis','replace':'Nahradit část popisu'}[op],args


def execute(reader, repo, owners, cmd):
    op = cmd['op']
    if op=='create':
        return editor.create(reader,repo,owners,cmd['title'],cmd['body']), 'Vytvořeno', True
    n = cmd['number']
    row = editor.load(reader,repo,n,owners)
    if editor.revision(row)!=cmd['revision']:
        raise GitHubSyncError('Úkol se od návrhu změnil. Načti jej znovu.')
    if op=='stop':
        reader._request('POST',f"/repos/{repo}/actions/runs/{cmd['run_id']}/cancel")
        return row,'GitHub přijal požadavek na zastavení',True
    if op in ('move','run'):
        if op=='run':
            run=latest(reader,repo,n)
            if run and run['status']!='completed':
                raise GitHubSyncError('Vývoj již běží.')
            if reader._request('GET',f'/repos/{repo}/commits/main')['sha']!=cmd['sha']:
                raise GitHubSyncError('Main se změnil. Připrav nový návrh.')
        lane=cmd.get('lane','working')
        saved=status.move(reader,repo,n,owners,status.projection(row)[0],lane)
        if op=='move':
            return saved,'GitHub potvrdil stav „'+LANES[lane]+'“',True
        if content_hash(row)!=content_hash(saved):
            return saved,'Stav změněn, zadání se změnilo. Vývoj nezahájen',False
        try:
            reader._request('POST',f'/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches',
                data={'ref':'main','inputs':{'issue':str(n),'base':cmd['sha'],'digest':content_hash(row)}})
        except GitHubSyncError as exc:
            return saved,'Stav Ve vývoji uložen. Spuštění nepotvrzeno. '+str(exc),False
        return saved,'GitHub potvrdil stav Ve vývoji a přijal požadavek. Běh ověř přes „Stav programování #'+str(n)+'“',True
    body = row.get('body') or ''
    title = row['title']
    if op=='title':
        title=cmd['value']
    elif op=='append':
        body=(body+'\n\n'+cmd['value']).strip()
    elif op=='replace':
        body=body.replace(cmd['old'],cmd['value'],1)
    elif op=='body':
        body=cmd['value']
    else:
        raise ValueError()
    return editor.save(reader,repo,n,owners,cmd['revision'],title,body,row['state']),'GitHub potvrdil úpravu',True


def lock(db, link, repo):
    current=db.scalar(select(GitHubRepoLink).where(GitHubRepoLink.id==link.id)
                      .with_for_update().execution_options(populate_existing=True))
    if not current or current.repository_full_name!=repo:
        raise GitHubSyncError('Propojení s GitHubem se změnilo.')
    return current


def handle(db, user, link, body, revision):
    if not recognized(body):
        return {'handled':False}
    owners=settings.github_allowed_owners
    repo=validate_repository(link.repository_full_name,owners)
    rid=str(UUID(body['request_id']))
    scope=[user.id,link.project_id,repo,revision,str(UUID(body['conversation_id'])),rid]
    signer=URLSafeTimedSerializer(settings.secret,salt='karel-github-work-v1')
    with GitHubReader(token=settings.github_projects_write_token) as reader:
        if 'approval_token' not in body:
            cmd=parse(body['message'],body.get('previous',''))
            if not cmd:
                return {'handled':False}
            label,args=prepare(reader,repo,owners,cmd)
            if args is None:
                return {'output':label}
            return {'output':'Zkontroluj prosím návrh a potvrď provedení. Platí 10 minut.',
                    'work':dict(request_id=rid,label=label,operation='github.'+cmd['op'],arguments=args),
                    'approval_token':signer.dumps([scope,cmd])}
        saved,cmd=signer.loads(body['approval_token'],max_age=600)
        if saved!=scope:
            raise ValueError()
        lock(db,link,repo)
        used=db.scalar(select(ProjectEvent.id).where(ProjectEvent.project_id==link.project_id,
            ProjectEvent.event_type=='github_chat_intent',ProjectEvent.detail==rid).limit(1).with_for_update())
        if cmd['op']=='run':
            from datetime import timedelta
            key=f"{repo}#{cmd['number']}"
            recent=db.scalar(select(ProjectEvent.id).where(ProjectEvent.project_id==link.project_id,
                ProjectEvent.event_type=='github_chat_dispatch',ProjectEvent.detail==key,
                ProjectEvent.created_at>datetime.utcnow()-timedelta(seconds=60)).limit(1).with_for_update())
            if recent:
                raise GitHubSyncError('Požadavek na vývoj již byl přijat. Ověř stav za minutu.')
            db.add(ProjectEvent(project_id=link.project_id,user_id=user.id,event_type='github_chat_dispatch',detail=key))
        if used:
            raise GitHubSyncError('Tento požadavek již byl přijat. Ověř GitHub.')
        db.add(ProjectEvent(project_id=link.project_id,user_id=user.id,event_type='github_chat_intent',detail=rid))
        db.commit()
        row,reply,ok=execute(reader,repo,owners,cmd)
    n=row['number']
    try:
        current=lock(db,link,repo)
        snap=decode_snapshot(current.snapshot_json)
        if snap.get('repository','').lower()==repo.lower():
            rows=snap.setdefault('issues',[])
            item=editor._issue(row)
            if snap.get('overview_only'):
                item.pop('body_excerpt',None)
            for i,old in enumerate(rows):
                if old.get('number')==n:
                    rows[i]=item
                    break
            else:
                rows.insert(0,item)
                counts=snap.setdefault('counts',{})
                counts['issues_loaded']=len(rows)
                if cmd['op']=='create':
                    counts['open_issues']=counts.get('open_issues',len(rows)-1)+1
            current.snapshot_json=encode_snapshot(snap)
        current.last_synced_at=None
        current.updated_at=datetime.utcnow()
        db.add(ProjectEvent(project_id=link.project_id,user_id=user.id,event_type='github_chat_result',
                            detail=f"{rid} #{n} {cmd['op']} ok={ok}"))
        db.commit()
    except Exception:
        db.rollback()
        reply+=' Synchronizaci nástěnky obnov ručně.'
    return {'output':reply+f'\n\nhttps://github.com/{repo}/issues/{n}','executed':ok}
