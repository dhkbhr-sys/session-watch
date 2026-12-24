"""세션 감시. 모델을 부르지 않는다. 코덱스 방들의 기록 끝만 읽고, 혼자 서 있는 방을 깨운다.

  python watch.py status         방마다 지금 상태(읽기만)
  python watch.py tick           한 번 보고 서 있는 방을 깨운다(윈도우 예약이 부른다)
  python watch.py tick --dry     적기만 하고 안 깨운다
  python watch.py wake <방>      그 방을 지금 깨운다(하루 횟수와 간격은 똑같이 지킨다)
  python watch.py log [줄 수]    최근 기록

설정 ~/.session-watch/settings.json, 기록 ~/.session-watch/watch.log
멈추기: ~/.session-watch/off 라는 빈 파일을 만든다.
"""
import ctypes, datetime, glob, hashlib, json, os, re, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path

VERSION = '1.0.5'
HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get('SESSION_WATCH_HOME') or (HERE.parent if HERE.name == 'app' else Path.home() / '.session-watch'))   # 깐 것은 제 폴더를 쓴다
CODEX = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
NOWIN = {'creationflags': 0x08000000} if os.name == 'nt' else {}
TAG = '[세션 감시]'
MINUTES = {'stand': 15, 'boss': 15, 'fresh': 90, 'gap': 30, 'moved': 10}   # 서 있음 / 사람과 얘기 중 / 이보다 오래된 끝은 넘김 / 다시 깨우는 간격 / 움직였는지 볼 때
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)

# ---- 끝 글 읽기: 뜻을 재지 않고 말꼴만 본다 ----
STUCK = re.compile(r'(승인 전에|단계에서|화면에서|앞에서|건에서|그 자리에서)\s?(멈(췄|춰)|대기)|멈춰 있|\]\s*(막힘|물음)\s*:|중단했습니다')
ASK = re.compile(r'(말씀해|골라|정해|답해|허락해)\s?(만\s?)?주(세요|시면)|고르시면|말씀(을|만)?\s?기다|할까요|될까요')
WAIT = re.compile(r'(결과|회신|답|답변|확인|검수|처리|작업이 끝나기|응답)(을|를|이|가)?\s?(올 때까지\s?)?기다(리|려|립)|(담당|관리자|관제|팀|별도|후속|납품|제작)\s?\S{0,6}\s?(확인|검수|처리)\s?대기|확인이 필요합니다')
OPTIONAL = re.compile(r'(따로 있으면|바꾸려면|마음에 안 드는|바꾸고 싶|필요하(시)?면|원하시면)')           # 안 정해도 되는 말
OWNER = re.compile(r'비밀번호|인증|가입|결제|공개|올려|올리는|올릴|반영|허용|승인|신뢰|지우|삭제|이체|송금|계약|해지|약관')   # 사람만 정할 일
ONLY = re.compile(r'약관|동의\s?(화면|단추|버튼)|결제|본인\s?인증|비밀번호')                                   # 막혔어도 사람만 풀 수 있는 것(윗방도 못 푼다)
MACHINE = re.compile(r'^\s*(<|\[|#|@|\(Claude\)|Another |Caveat|Base directory|This |[A-Za-z]:[/\\]|\{|\S+ → )')      # 프로그램이 넣은 글의 첫머리. 더 있으면 설정의 machine
EXTRA = ()

HOW = TAG + """ {when}에 끝난 뒤 {n}분째 서 있어요. 끝 글에 이렇게 적혀 있어요.

"{quote}"

1. 고르기를 기다리는 거면 권하는 것 하나로 먼저 하고 나중에 보고하세요. 개수는 늘리지 않습니다.
2. 결과나 답을 기다리는 거면 지금 직접 열어 보고 이어서 하세요.
3. 비밀번호·인증·가입·결제·공개·배포·지우기, 사람이 멈춘 일, 권한에서 막힌 일은 하지 마세요. 다른 길로 돌아서 하지도 마세요. 남은 다른 일만 하세요.
4. 남은 일이 없으면 '없음' 한 마디로 끝내세요.

이 글은 감시 프로그램이 보냈고 승인이 아닙니다. 답을 따로 보내지 않아도 됩니다."""

HELP = TAG + """ {room} 방이 {when}에 {why} 섰어요. 풀 수 있으면 풀어 주세요. 사람의 승인이 필요한 일이면 그대로 두세요.

"{quote}"

이 글은 감시 프로그램이 보냈고 승인이 아닙니다."""


def now(): return datetime.datetime.now().astimezone()
def stamp(s): return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone()
def mins(a, b): return (b - a).total_seconds() / 60


def log(line):
    BASE.mkdir(parents=True, exist_ok=True); f = BASE / 'watch.log'
    if f.exists() and f.stat().st_size > 1_000_000: os.replace(f, BASE / 'watch.old.log')
    with open(f, 'a', encoding='utf-8') as h: h.write(f'{now():%m-%d %H:%M:%S} {line}\n')


def standing(text):
    """끝 글이 '무엇을 기다리며 섰다'는 말이면 (종류, 그 문장). 아니면 None."""
    text = re.sub(r'\]\([^)]*\)', ']', re.sub(r'```.*?```', ' ', text, flags=re.S)).replace('**', '')
    s = [x.strip() for x in re.split(r'(?<=[.!?。])\s+|\n+', text) if x.strip()]; look = s if len(s) < 6 else s[:2] + s[-3:]
    for kind, rx in (('막힘', STUCK), ('고르기', ASK), ('기다림', WAIT)):
        for x in reversed(look):
            if not rx.search(x) or OPTIONAL.search(x) or (kind == '막힘' and re.search(r'\]\s*끝남\s*:', x)): continue
            return ('사람 차례' if (ONLY if kind == '막힘' else OWNER).search(x) else kind), x[:180]
    return None


class Talk:
    """한 방의 마지막 차례. 기록 줄을 하나씩 먹인다."""
    def __init__(self): self.opener = self.final = ''; self.opened = self.ended = self.human = None; self.over = False

    def feed(self, o):
        p = o.get('payload') or {}; kind = p.get('type')
        if not o.get('timestamp'): return
        if kind == 'task_started': self.over = False
        elif kind in ('task_complete', 'turn_aborted'):                    # 사람이 멈춘 차례는 끝 글이 비어서 안 깨운다
            self.final = p.get('last_agent_message') or '' if kind == 'task_complete' else ''; self.ended = stamp(o['timestamp']); self.over = True
        elif kind == 'message' and p.get('role') == 'user':
            c = p.get('content'); text = (c if isinstance(c, str) else '\n'.join(x.get('text', '') for x in c or [] if isinstance(x, dict))).strip()
            self.opener, self.opened, self.over = text, stamp(o['timestamp']), False
            if not (MACHINE.match(text) or text.startswith(EXTRA)): self.human = self.opened


def read(path, size=3_000_000):
    with open(path, 'rb') as f:
        f.seek(0, 2); off = max(0, f.tell() - size); f.seek(off)
        if off: f.readline()
        rows = f.read().decode('utf-8', 'replace').splitlines()
    k = Talk()
    for raw in rows:
        if '"task_' in raw or '"turn_aborted"' in raw or '"role":"user"' in raw:
            try: k.feed(json.loads(raw))
            except ValueError: pass
    return k


# ---- 설정 ----
def settings():
    global EXTRA
    s = json.loads((BASE / 'settings.json').read_text('utf-8-sig')); s['minutes'] = {**MINUTES, **(s.get('minutes') or {})}
    if not s.get('rooms'): raise ValueError('settings.json에 rooms가 없음')
    EXTRA = tuple(s.get('machine') or ())
    return s


def room_id(spec):
    """방 id. 날마다 바뀌는 방은 표 파일에서 그때그때 읽는다."""
    if spec.get('id'): return UUID.search(spec['id'])[0].lower()
    if spec.get('text'): return UUID.search(Path(spec['text']).read_text('utf-8-sig'))[0].lower()
    v = json.loads(Path(spec['json']).read_text('utf-8-sig'))
    for k in spec['key'].split('.'): v = v[k]
    return UUID.search(v)[0].lower()


def codex_exe():
    f = shutil.which('codex')
    if not f: raise FileNotFoundError('codex 명령을 못 찾음')
    return ['cmd', '/c', f] if f.lower().endswith(('.cmd', '.bat')) else [f]


def queue(thread, text, add=True):
    """코덱스 앱 대기열에 글을 넣는다. add=False면 대기열을 보기만 한다."""
    p = subprocess.Popen(codex_exe() + ['app-server', '--listen', 'stdio://'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', **NOWIN)
    t = threading.Timer(30, p.kill); t.start()
    def call(i, method, params):
        p.stdin.write(json.dumps({'id': i, 'method': method, 'params': params}) + '\n'); p.stdin.flush()
        for line in p.stdout:
            try: d = json.loads(line)
            except ValueError: continue
            if d.get('id') == i:
                if 'error' in d: raise RuntimeError(str(d['error'])[:160])
                return d['result']
        raise RuntimeError('코덱스가 답하지 않음')
    try:
        call(0, 'initialize', {'clientInfo': {'name': 'session-watch', 'version': VERSION}, 'capabilities': {'experimentalApi': True}})
        p.stdin.write(json.dumps({'method': 'initialized'}) + '\n'); p.stdin.flush()
        if not add: return call(1, 'thread/queue/list', {'threadId': thread, 'cursor': None})
        return call(1, 'thread/queue/add', {'threadId': thread, 'clientUserMessageId': str(uuid.uuid4()), 'input': [{'type': 'text', 'text': text, 'text_elements': []}]})
    finally: t.cancel(); p.kill(); p.wait()


def run(how, **fill):
    """설정에 적힌 명령을 부른다. (됐는지, 까닭)"""
    for k, v in fill.items(): how = [x.replace('{' + k + '}', v) for x in how]
    r = subprocess.run(how, capture_output=True, timeout=60, **NOWIN)
    return r.returncode == 0, f'끝 코드 {r.returncode} ' + (r.stdout + r.stderr).decode('utf-8', 'replace').strip()[-120:]


def deliver(s, thread, text):
    """(됐는지, 까닭). wake가 'queue'면 앱 대기열에 바로, 목록이면 그 명령으로, 없으면 못 보냄."""
    how = s.get('wake')
    if not how: return False, 'settings.json에 wake가 없음'
    try:
        if how == 'queue': queue(thread, text); return True, ''
        box = BASE / 'sent'; box.mkdir(parents=True, exist_ok=True)
        for old in box.glob('*.md'):
            if time.time() - old.stat().st_mtime > 7 * 86400: old.unlink()
        f = box / f'{now():%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}.md'; f.write_text(text, encoding='utf-8')
        return run(how, thread=thread, file=str(f), uuid=str(uuid.uuid4()))
    except (OSError, RuntimeError, subprocess.SubprocessError) as e: return False, f'{type(e).__name__}: {e}'[:160]


class Watch:
    def __init__(self, s, dry=False):
        self.s, self.m, self.dry, self.file = s, s['minutes'], dry, BASE / 'state.json'
        try: self.state = json.loads(self.file.read_text('utf-8'))
        except (OSError, ValueError): self.state = {}
        self.state = {'seen': {}, 'last': {}, 'wait': {}, 'day': '', 'n': 0, 'mail': None, 'at': '', **self.state}

    def save(self):
        if self.dry: return
        old = f'{now() - datetime.timedelta(days=3):%Y-%m-%d}'; self.state['seen'] = {k: v for k, v in self.state['seen'].items() if v > old}; self.state['at'] = now().isoformat(timespec='seconds')
        t = self.file.with_suffix('.tmp'); t.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding='utf-8'); os.replace(t, self.file)

    def once(self, line):
        """같은 말은 하루에 한 번만 적는다"""
        t = now()
        if self.state['seen'].get(line, '')[:10] == f'{t:%Y-%m-%d}': return
        if not self.dry: self.state['seen'][line] = t.isoformat(timespec='seconds')
        log(line)

    def busy(self):
        """맡긴 일꾼이 아직 도는 방(장부가 있을 때만)"""
        if not self.s.get('workers'): return set()
        try:                                                               # 기한이 없는 일꾼은 시작하고 세 시간까지 도는 것으로 본다
            w = json.loads(Path(os.path.expandvars(self.s['workers'])).read_text('utf-8-sig'))['workers'].values()
            return {x.get('thread') for x in w if not x.get('finished') and (x.get('deadline') or (x.get('started') or 0) + 10800) > time.time()}
        except Exception as e: self.once(f'일꾼 장부를 못 읽음 | {type(e).__name__}: {e}'[:200]); return set()

    def rooms(self):
        """방마다 (이름, id, 마지막 차례, 서 있는 까닭)"""
        busy = self.busy(); t = now(); out = []
        for name, spec in self.s['rooms'].items():
            try: i = room_id(spec); k = read(max(glob.glob(str(CODEX / 'sessions/*/*/*' / f'rollout-*{i}*.jsonl')), key=os.path.getmtime))
            except (OSError, ValueError, KeyError, TypeError) as e: out.append((name, None, None, ('못 읽음', f'{type(e).__name__}: {e}'[:120]))); continue
            why = None
            if k.over and i not in busy and mins(k.ended, t) >= self.m['stand'] and not (k.human and mins(k.human, t) < self.m['boss']): why = standing(k.final)
            out.append((name, i, k, why))
        return out

    def hit(self, key, to, text, line):
        """같은 끝 글로는 한 번만. 받을 방이 to(없으면 적기만)."""
        if self.state['seen'].get(key): return '이미 깨움'
        t = now(); last = self.state['last'].get(to or ''); why = ''
        if self.state['day'] != f'{t:%Y-%m-%d}': self.state.update(day=f'{t:%Y-%m-%d}', n=0)
        if not to: why = '적기만'
        elif to not in self.ids: why = f'{to} 방을 못 읽어 못 깨움'
        elif self.dry: why = f'시험이라 안 깨움({to})'
        elif self.state['n'] >= self.s.get('per_day', 12): why = '하루 횟수를 다 씀'
        elif last and mins(datetime.datetime.fromisoformat(last), t) < self.m['gap']: return f"{to} 방은 {self.m['gap']}분 안에 이미 깨움"       # 다음 차례에 다시 본다
        if not self.dry: self.state['seen'][key] = t.isoformat(timespec='seconds')
        if why: log(f'{line} — {why}'); return why
        self.state['n'] += 1; self.state['last'][to] = t.isoformat(timespec='seconds'); self.save()      # 보내다 꺼져도 두 번 깨우지 않게 먼저 적는다
        ok, msg = deliver(self.s, self.ids[to], text)
        if ok: self.state['wait'][to] = {'at': t.isoformat(timespec='seconds'), 'opened': False}
        log(f"{line} — {f'깨움({to})' if ok else '못 깨움: ' + msg}"); return '깨움' if ok else '못 깨움: ' + msg

    def look(self):
        rows = self.rooms(); self.ids = {n: i for n, i, _, _ in rows if i}; t = now(); above = self.s.get('above')
        for name, i, k, why in rows:
            if not i: self.once(f'못 읽음 | {name} | {why[1]}'); continue
            try: self.room(name, i, k, why, t, above if above != name else None)
            except Exception as e: self.once(f'못 봄 | {name} | {type(e).__name__}: {e}'[:200])          # 한 방에서 틀려도 나머지는 본다
        try: self.mail()
        except Exception as e: self.once(f'우편함을 못 봄 | {type(e).__name__}: {e}'[:200])
        self.save()

    def room(self, name, i, k, why, t, to):
        if name in self.state['wait']: self.moved(name, i, k, t)
        if not why or mins(k.ended, t) > self.m['fresh']: return
        kind, quote = why; again = TAG in k.opener; line = f'{kind} | {name} | {k.ended:%H:%M} | {quote}'; key = f'{name}|{k.ended.isoformat()}'
        if kind == '사람 차례': self.hit(key, None, '', line)
        elif again or (kind == '막힘' and to): self.hit(key, to, HELP.format(room=name, when=f'{k.ended:%H:%M}', why='한 번 깨웠는데 또' if again else '막혔다고 적고', quote=quote), line + ' → 윗방')
        else: self.hit(key, name, HOW.format(when=f'{k.ended:%H:%M}', n=int(mins(k.ended, t)), quote=quote), line)

    def moved(self, name, i, k, t):
        """깨운 방이 정말 움직였는지. 그대로면 한 번 열어 보고(설정했을 때), 그래도 그대로면 적는다."""
        w = self.state['wait'][name]; at = datetime.datetime.fromisoformat(w['at']); still = f'안 움직임 | {name} | {at:%H:%M}에 깨웠는데 그대로'
        if k.opened and k.opened >= at: log(f'움직임 | {name} | {k.opened:%H:%M}'); del self.state['wait'][name]
        elif self.dry or mins(at, t) < self.m['moved'] * (2 if w['opened'] else 1): return
        elif w['opened'] or not self.s.get('open'): log(still); del self.state['wait'][name]
        else:
            w['opened'] = True
            try: ok, msg = run(self.s['open'], thread=i)
            except (OSError, subprocess.SubprocessError) as e: ok, msg = False, type(e).__name__
            log(f"{still} → {'방을 엶' if ok else '방을 못 엶: ' + msg}")

    def mail(self):
        """우편함에 새 답이 오면 물은 방을 깨운다(설정했을 때만)."""
        m = self.s.get('mail') or {}
        if not m.get('json'): return
        try: rows = [(f"{x['id']}#{len(x['replies'])}", x['id'], m['names'].get(x.get('from')), (x['replies'][-1].get('text') or '')[:120]) for x in json.loads(Path(m['json']).read_text('utf-8-sig')) if x.get('replies')]
        except (OSError, ValueError, KeyError, TypeError): return
        if self.state['mail'] is None: self.state['mail'] = [r[0] for r in rows]
        for key, i, room, text in rows:
            if key in self.state['mail']: continue
            if room not in self.ids: self.state['mail'].append(key); continue
            r = self.hit(f'mail|{key}', room, f"{TAG} 우편함 {i}에 답이 왔어요. `{m['json']}`에서 {i}를 보고 이어서 하세요.\n\n\"{text}\"\n\n이 글은 감시 프로그램이 보냈고 승인이 아닙니다.", f'우편함 답 | {room} | {i}')
            if '안에 이미' not in r: self.state['mail'].append(key)

    def wake(self, name):
        """사람이나 AI가 시켜서 깨운다."""
        rows = {n: (i, k) for n, i, k, _ in self.rooms()}
        if not rows.get(name, (None,))[0]: return f"그런 방이 없거나 못 읽음. 있는 방: {', '.join(rows)}"
        i, k = rows[name]; self.ids = {name: i}
        if not k.over: return f'{name} 방은 일하는 중이라 안 깨움'
        quote = (standing(k.final) or ('', (k.final.strip().splitlines() or [''])[-1][:180]))[1]
        r = self.hit(f'{name}|{k.ended.isoformat()}|손', name, HOW.format(when=f'{k.ended:%m-%d %H:%M}', n=int(mins(k.ended, now())), quote=quote), f'시켜서 | {name} | {k.ended:%H:%M} | {quote}'); self.save(); return f'{name}: {r}'

    def report(self):
        t = now(); out = []
        for name, i, k, why in self.rooms():
            if not i: out.append(f'{name}: 못 읽음({why[1]})')
            elif not k.over: out.append(f"{name}: 일하는 중({f'{k.opened:%m-%d %H:%M}부터' if k.opened else '때 모름'})")
            else: out.append(f"{name}: {'서 있음 · ' + why[0] if why else '쉬는 중'}({k.ended:%m-%d %H:%M}부터 {int(mins(k.ended, t))}분)" + (f' — "{why[1]}"' if why else ''))
        at = self.state['at'] and datetime.datetime.fromisoformat(self.state['at']); off = (BASE / 'off').exists()
        out.append(f"감시: {'꺼 둠' if off else '한 번도 안 돎' if not at else f'마지막으로 본 때 {at:%m-%d %H:%M}' + (' — 20분 넘게 안 돌고 있음' if mins(at, t) > 20 else '')}, 오늘 깨운 수 {self.state['n'] if self.state['day'] == f'{t:%Y-%m-%d}' else 0}")
        return '\n'.join(out)


def tail_log(n=20):
    try: return '\n'.join((BASE / 'watch.log').read_text('utf-8').splitlines()[-max(1, min(int(n), 200)):])
    except OSError: return '아직 기록이 없음'


def lock_name(base): return 'Local\\session-watch-' + hashlib.sha256(str(Path(base).resolve()).lower().encode('utf-8')).hexdigest()[:12]   # 깔린 자리마다 따로 잠근다


def main(argv):
    what = argv[0] if argv else 'status'
    if what == 'log': print(tail_log(*argv[1:2])); return 0
    if what not in ('status', 'tick', 'wake') or (what == 'wake' and len(argv) < 2): print(__doc__); return 64
    if what == 'tick' and (BASE / 'off').exists(): return 0
    if what != 'status' and os.name == 'nt':
        k = ctypes.WinDLL('kernel32', use_last_error=True); k.CreateMutexW(None, False, lock_name(BASE))
        if ctypes.get_last_error() == 183: print('이미 돌고 있음'); return 3
    try:
        w = Watch(settings(), '--dry' in argv)
        if what == 'status': print(w.report())
        elif what == 'wake': print(w.wake(argv[1]))
        else: w.look()
        return 0
    except Exception as e: log(f'오류 {type(e).__name__}: {e}'); print(f'{type(e).__name__}: {e}'); return 1


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
