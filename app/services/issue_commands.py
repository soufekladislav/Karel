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
from . import github_issue_editor as editor, github_status as status, live_review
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
    text=fold(str(body.get('message','')).strip())
    return 'approval_token' in body or VERB.match(text) or live_review.intent(text) or state_request(text)


def state_request(text):
    return re.match(r'^(?:karle[, ]+)?(?:prosim(?: te)?[, ]+)?(?:nastav|zmen|prehod|presun|posun|zarad|vrat)\b',text) and (
        'stav' in text or any(word in text for word in TARGET))


def parse(message, previous=''):
    raw = message.strip()
    text = fold(raw)
    match = VERB.match(text)
    if 'stav' in text and state_request(text) and not re.search(r'\b(nazev|popis|zadani)\b',text):
        head_only=text.replace(':',' ')
        raw=head_only
        text=head_only
    if state_request(text) and ':' not in text and not re.search(r'\b(zacni|spust|naprogramuj|programovat|programovani|nazev|popis|zadani)\b',text):
        text = 'presun '+text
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
    destination=re.split(r'\s+(?:do|na)\s+',h)[-1]
    targets = {v for k,v in TARGET.items() if k in destination}
    if len(targets)!=1:
        raise GitHubSyncError('Do kterého sloupce mám úkol přesunout? Uveď číslo a cílový stav.')
    return dict(op='move',number=n,lane=targets.pop())


def content_hash(row):
    return hashlib.sha256((row['title']+'\n'+(row.get('body') or '')).encode()).hexdigest()


def latest(reader, repo, n):
    runs = reader._request('GET',f'/repos/{repo}/actions/workflows/{WORKFLOW}/runs',
                           params={'per_page':100,'event':'workflow_dispatch'})['workflow_runs']
    return next((r for r in runs if r['display_title'].startswith(f'Karel #{n} · ')),None)


def dispatch_ready(reader,repo,row,sha=None,check_active=True):
    n=row['number']
    if repo.lower()!='soufekladislav/karel' or status.projection(row)!=('ready',False):
        return 'Úkol čeká. Programování je povoleno pouze pro schválený pilot Karla.',False
    try:
        if check_active:
            run=latest(reader,repo,n)
            if run and run['status']!='completed':
                return 'Vývoj už čeká nebo běží. Ověř historii operací.',False
        if len(row['title']+'\n'+(row.get('body') or ''))>16000:
            return 'Zadání přesahuje 16 000 znaků. Rozděl úkol.',False
        sha=sha or reader._request('GET',f'/repos/{repo}/commits/main')['sha']
        reader._request('POST',f'/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches',
            data={'ref':'main','inputs':{'issue':str(n),'base':sha,'digest':content_hash(row)}})
    except GitHubSyncError:
        return 'Stav K realizaci uložen. Spuštění nepotvrzeno; ověř historii operací.',False
    return 'Úkol zařazen. GitHub přijal požadavek; skutečné zahájení potvrdí běh.',True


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
        try:
            run = latest(reader,repo,n)
        except GitHubSyncError as exc:
            raise GitHubSyncError('Ověř přístup k Actions a workflow karel-coding.yml ve výchozí větvi. '+str(exc)) from exc
        if op=='runs':
            if not run:
                return 'V posledních 100 bězích jsem pro tento úkol nenašel vývoj.',None
            from datetime import timezone
            names={'in_progress':'běží','queued':'ve frontě','waiting':'čeká','success':'dokončeno',
                   'failure':'chyba','cancelled':'zastaveno','skipped':'přeskočeno','timed_out':'vypršel čas','completed':'dokončeno'}
            output=f"Realizace #{n} · {names.get(run.get('conclusion') or run['status'],'čeká')}"
            start=run.get('run_started_at') or run.get('created_at')
            end=run.get('updated_at') if run.get('status')=='completed' else datetime.now(timezone.utc).isoformat()
            try:
                seconds=max(0,int((datetime.fromisoformat(end.replace('Z','+00:00'))-datetime.fromisoformat(start.replace('Z','+00:00'))).total_seconds()))
                output+=f" · čas {seconds//60} min {seconds%60} s"
            except (TypeError,ValueError,AttributeError): pass
            output+='\nHistorie operací (GitHub Actions):'
            runs=reader._request('GET',f'/repos/{repo}/actions/workflows/{WORKFLOW}/runs',params={'per_page':100,'event':'workflow_dispatch'})['workflow_runs']
            for previous in [r for r in runs if r['display_title'].startswith(f'Karel #{n} · ')][:5]:
                output+=f"\n{str(previous.get('created_at',''))[:19].replace('T',' ')} UTC · {names.get(previous.get('conclusion') or previous.get('status'),'čeká')} · běh {int(previous['id'])} · pokus Actions {int(previous.get('run_attempt') or 1)}"
                if previous['id']==run['id']:
                    jobs=reader._request('GET',f"/repos/{repo}/actions/runs/{int(run['id'])}/jobs",optional=True) or {}
                    for job in jobs.get('jobs',[]):
                        label={'claim':'Zahájení realizace','generate':'Kontrola a programování','verify':'Automatické testy','publish':'Příprava PR','handoff':'Předání do testování'}.get(job.get('name'))
                        if label:
                            output+='\n'+label+' · '+names.get(job.get('conclusion') or job.get('status'),'čeká')
                            for step in job.get('steps',[]):
                                if step.get('name') in ('Kontrola zadání Karlem','Programování a revize Karlem · pokus 1','Vráceno k opravě · pokus 2','Automatické testy','Příprava Pull Requestu','Předání do testování'):
                                    output+='\n  '+step['name']+' · '+names.get(step.get('conclusion') or step.get('status'),'čeká')
                output+=f"\nhttps://github.com/{repo}/actions/runs/{int(previous['id'])}"
            if run.get('conclusion')=='success':
                prs=reader._request('GET',f'/repos/{repo}/pulls',params={'state':'all','head':f"soufekladislav:karel/issue-{n}-{int(run['id'])}"},optional=True)
                if prs: output+=f"\nhttps://github.com/{repo}/pull/{int(prs[0]['number'])}"
            return output,None
        active = run and run['status']!='completed'
        if op=='stop':
            if not active:
                raise GitHubSyncError('Nemám potvrzený aktivní běh.')
            cmd['run_id']=int(run['id'])
            args['Běh']=cmd['run_id']
            return 'Zastavit vývoj',args
        if active:
            raise GitHubSyncError('Vývoj už čeká nebo běží. '+run['html_url'])
        if len(row['title']+'\n'+(row.get('body') or ''))>16000:
            raise GitHubSyncError('Zadání přesahuje 16 000 znaků. Rozděl ho před spuštěním vývoje.')
        cmd['sha']=reader._request('GET',f'/repos/{repo}/commits/main')['sha']
        args['Vývoj']='K realizaci · Karel zkontroluje zadání a spustí vývoj'
        args['Zpracování']='Kontrola zadání, programování, revize, automatické testy a předání do testování.'
        args['Zdroj']=cmd['sha'][:12]
        args['Zadání']=_scrub_document(row.get('body') or '')[:1500]
    if op in ('move','run'):
        if conflict or row.get('state')!='open':
            raise GitHubSyncError('Nejprve vyřeš konflikt štítků nebo zavřené Issue.')
        args['Stav']=LANES[lane]+' → '+LANES[cmd.get('lane','ready')]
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
        lane=cmd.get('lane','ready')
        saved=status.move(reader,repo,n,owners,status.projection(row)[0],lane)
        if op=='move' and not (lane=='ready' and status.projection(row)[0]!=lane and repo.lower()=='soufekladislav/karel'):
            return saved,'GitHub potvrdil stav „'+LANES[lane]+'“',True
        if op=='move':
            return saved,*dispatch_ready(reader,repo,saved)
        if content_hash(row)!=content_hash(saved):
            return saved,'Stav změněn, zadání se změnilo. Vývoj nezahájen',False
        return saved,*dispatch_ready(reader,repo,saved,cmd['sha'],check_active=False)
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


def audit_request(body):
    if 'approval_token' in body:
        return None
    text=fold(str(body.get('message','')).strip())
    if not live_review.intent(text) or (VERB.match(text) and VERB.match(text)[1] not in ('stav','ukaz','zobraz','nacti')):
        return None
    numbers=set(NUMBER.findall(text))
    if len(numbers)>1:
        raise GitHubSyncError('Pro kontrolu realizace zadej jedno číslo úkolu.')
    n=int(numbers.pop()) if numbers else None
    return n,bool(not n and re.search(r'nasazen|produkci|verz',text) and 'reviz' not in text)


def run_review(link, n=None, deploy_only=False):
    with GitHubReader(token=settings.github_read_token or settings.github_projects_write_token) as reader:
        return live_review.review(reader,link.repository_full_name,settings.github_allowed_owners,n,deploy_only)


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
            if 'expected_revision' in body and cmd.get('revision')!=body['expected_revision']:
                raise GitHubSyncError('Zadání bylo změněno. Otevři detail znovu.')
            if args is None:
                return {'output':label}
            return {'output':'Zkontroluj prosím návrh a potvrď provedení. Platí 10 minut.',
                    'work':dict(request_id=rid,label=label,operation='github.'+cmd['op'],arguments=args),
                    'approval_token':signer.dumps([scope,cmd])}
        saved,cmd=signer.loads(body['approval_token'],max_age=600)
        if saved!=scope or ('expected_number' in body and body['expected_number']!=cmd.get('number')):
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
