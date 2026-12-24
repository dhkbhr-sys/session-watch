"""가짜 방으로 규칙을 하나씩 본다. 진짜 방이나 설정은 건드리지 않는다.  python selftest.py"""
import datetime, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent; BOX = Path(tempfile.mkdtemp(prefix='session-watch-')); os.environ['SESSION_WATCH_HOME'] = str(BOX / 'home'); os.environ['CODEX_HOME'] = str(BOX / 'codex')
sys.path.insert(0, str(HERE)); import watch as W

T = W.now(); ago = lambda m: T - datetime.timedelta(minutes=m); iso = lambda t: t.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
IDS = {n: f'{i:08d}-0000-4000-8000-000000000000' for i, n in enumerate(('관리방', '팀A', '팀B'), 1)}
GOT = BOX / 'got.txt'; CATCH = BOX / 'catch.py'; CATCH.write_text('import sys\nopen(sys.argv[1], "a", encoding="utf-8").write(sys.argv[2] + "\\t" + open(sys.argv[3], encoding="utf-8").read().replace("\\n", " ") + "\\n")\n', encoding='utf-8')
OPEN = BOX / 'open.txt'; OPENER = BOX / 'opener.py'; OPENER.write_text('import sys\nopen(sys.argv[1], "a").write(sys.argv[2])\n', encoding='utf-8')
U = lambda m, s: ('message', m, s); E = lambda m, s: ('task_complete', m, s); X = lambda m: ('turn_aborted', m, ''); S = lambda m: ('task_started', m, '')
PICK, SEE = '다 찾았습니다. 보고 싶은 것을 번호로 말씀해 주세요.', '회신 결과를 기다리는 중입니다.'
(BOX / 'home').mkdir(parents=True); (BOX / 'route.json').write_text(json.dumps({'default': IDS['관리방'], 'a': {'thread': IDS['팀A']}}), encoding='utf-8'); (BOX / 'b.md').write_text(f'지금 방: codex://threads/{IDS["팀B"].upper()}', encoding='utf-8')
BASE = {'rooms': {'관리방': {'json': str(BOX / 'route.json'), 'key': 'default'}, '팀A': {'json': str(BOX / 'route.json'), 'key': 'a.thread'}, '팀B': {'text': str(BOX / 'b.md')}}, 'above': '관리방',
        'wake': [sys.executable.replace('pythonw', 'python'), str(CATCH), str(GOT), '{thread}', '{file}']}


def put(**rooms):
    shutil.rmtree(BOX / 'codex', ignore_errors=True); d = BOX / 'codex/sessions/2026/01/01'; d.mkdir(parents=True)
    for n, i in IDS.items():
        rows = []
        for kind, m, s in rooms.get(n, [E(5000, '끝났습니다.')]):
            p = {'type': kind, 'role': 'user', 'content': [{'type': 'input_text', 'text': s}]} if kind == 'message' else {'type': kind, 'last_agent_message': s}
            rows.append(json.dumps({'timestamp': iso(ago(m)), 'payload': p}, ensure_ascii=False, separators=(',', ':')))
        (d / f'rollout-2026-01-01T00-00-00-{i}.jsonl').write_text('\n'.join(rows) + '\n', encoding='utf-8')


def tick(fresh=True, args=('tick',), **more):
    """한 번 돌리고, 깨운 방 이름들"""
    if fresh:
        for f in ('state.json', 'watch.log'): (BOX / 'home' / f).unlink(missing_ok=True)
    GOT.unlink(missing_ok=True); (BOX / 'home/settings.json').write_text(json.dumps({**BASE, **more}, ensure_ascii=False), encoding='utf-8')
    r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(HERE / 'watch.py'), *args], capture_output=True, **W.NOWIN); assert r.returncode == 0, (r.returncode, r.stdout.decode('utf-8', 'replace'))
    names = {i: n for n, i in IDS.items()}; tick.out = r.stdout.decode('utf-8'); tick.text = GOT.read_text('utf-8') if GOT.exists() else ''; return sorted(names[x.split('\t')[0]] for x in tick.text.splitlines())


ok = 0
def eq(what, got, want):
    global ok
    assert got == want, f'{what}: {got} (바라던 것 {want})'; ok += 1; print('됨', what)


try:
    put(팀A=[U(60, '찾아봐'), E(20, PICK)]); eq('고르기를 기다리며 20분 → 그 방을 깨움', tick(), ['팀A']); eq('깨우는 글에 승인이 아니라고 적힘', '승인이 아닙니다' in tick.text and PICK[12:20] in tick.text, True)
    eq('같은 끝 글로 두 번은 안 깨움', tick(False), [])
    put(팀A=[U(60, '찾아봐'), E(20, PICK), U(-1, W.TAG)]); tick(False); eq('깨운 방이 움직인 것을 적음', '움직임 | 팀A' in (BOX / 'home/watch.log').read_text('utf-8'), True)
    def later(m):
        f = BOX / 'home/state.json'; s = json.loads(f.read_text('utf-8')); s['wait']['팀A']['at'] = ago(m).isoformat(); f.write_text(json.dumps(s, ensure_ascii=False), encoding='utf-8')
    go = {'open': [sys.executable, str(OPENER), str(OPEN), 'codex://threads/{thread}']}; put(팀A=[U(60, '찾아봐'), E(20, PICK)]); tick(**go); later(11); tick(False, **go); eq('깨웠는데 10분째 그대로 → 방을 한 번 엶', OPEN.read_text() if OPEN.exists() else '', 'codex://threads/' + IDS['팀A'])
    later(12); tick(False, **go); later(21); tick(False, **go); eq('그래도 그대로 → 적고 끝', (OPEN.read_text().count('codex'), (BOX / 'home/watch.log').read_text('utf-8').count('안 움직임 | 팀A'), json.loads((BOX / 'home/state.json').read_text('utf-8'))['wait']), (1, 2, {}))
    put(팀A=[U(60, '찾아봐'), E(10, PICK)]); eq('10분밖에 안 됨 → 안 깨움', tick(), [])
    put(팀A=[U(14, '찾아봐'), E(15.5, PICK)]); eq('사람이 방금 씀 → 안 깨움', tick(), [])
    put(팀A=[U(14, '순찰: 새 일을 보세요'), E(15.5, PICK)]); eq('프로그램이 넣은 글(machine)은 사람이 쓴 것으로 안 봄', (tick(), tick(machine=['순찰:'])), ([], ['팀A']))
    put(팀A=[U(300, '찾아봐'), E(200, PICK)]); eq('세 시간 전에 끝난 것 → 안 깨움', tick(), [])
    put(팀A=[U(60, '고쳐'), E(20, '고쳤습니다. 시험도 통과했습니다.')]); eq('그냥 다 끝남 → 안 깨움', tick(), [])
    put(팀A=[E(70, PICK), U(60, '나눠'), X(20)]); eq('사람이 멈춘 차례 → 안 깨움', tick(), [])
    put(팀A=[U(60, '써'), E(20, PICK), S(1)]); eq('일하는 중 → 안 깨움', tick(), [])
    put(팀A=[U(60, '써'), E(20, '올리는 것은 말씀을 기다립니다.')]); eq('공개 허락을 기다림 → 적기만', (tick(), '사람 차례' in (BOX / 'home/watch.log').read_text('utf-8')), ([], True))
    put(팀A=[U(40, W.TAG), E(20, '생성은 확인됐습니다. “서비스 약관” 동의 화면에서 멈췄습니다. 추가 진행은 하지 않았습니다.')]); eq('약관 동의 앞에서 막힘 → 윗방도 안 깨우고 적기만', (tick(), '사람 차례 | 팀A' in (BOX / 'home/watch.log').read_text('utf-8')), ([], True))
    put(팀A=[U(60, '열어'), E(20, '인증값을 넣을 길을 못 찾아 승인 전에 멈췄습니다.')]); eq('승인 전에 막힘 → 윗방을 깨움', tick(), ['관리방'])
    put(팀A=[U(60, '열어'), E(20, '[팀A] 막힘: 화면이 안 열립니다.')]); eq('막힘 → 윗방을 깨움', tick(), ['관리방'])
    eq('윗방을 못 읽으면 적기만', (tick(rooms={**BASE['rooms'], '관리방': {'id': '없음'}}), '못 읽어 못 깨움' in (BOX / 'home/watch.log').read_text('utf-8')), ([], True))
    put(팀A=[U(60, '열어'), E(20, '[팀A] 끝남: 확인 화면에서 대기하다 끝난 것을 봤습니다.')]); eq('끝남이라고 적은 첫 줄 → 안 깨움', tick(), [])
    put(팀A=[U(40, W.TAG + ' 서 있어요'), E(20, SEE)]); eq('깨웠는데 또 섬 → 윗방을 깨움', tick(), ['관리방'])
    put(관리방=[U(60, 'x'), E(20, '승인 전에 멈췄습니다.')]); eq('윗방이 막힘 → 윗방 스스로', tick(), ['관리방'])
    put(관리방=[U(40, W.TAG), E(20, SEE)]); eq('윗방이 또 섬 → 적기만', tick(), [])
    put(팀A=[U(60, 'x'), E(20, SEE)], 팀B=[U(60, 'x'), E(20, SEE)]); eq('두 방이 섬 → 둘 다', tick(), ['팀A', '팀B']); eq('하루 한 번까지면 한 방만', len(tick(per_day=1)), 1); eq('시험(--dry) → 안 깨우고 안 적힘', (tick(args=('tick', '--dry')), (BOX / 'home/state.json').exists()), ([], False)); eq('wake 설정이 없음 → 못 깨움을 적음', (tick(wake=None), 'wake가 없음' in (BOX / 'home/watch.log').read_text('utf-8')), ([], True))
    tick(); put(팀A=[U(60, 'x'), E(20, SEE), U(19, '<알림>'), E(16, PICK)]); eq('30분 안에 또 → 다음 차례로', tick(False), [])
    led = BOX / 'ledger.json'; led.write_text(json.dumps({'workers': {'w': {'thread': IDS['팀A'], 'deadline': 9e9}}}), encoding='utf-8'); put(팀A=[U(60, 'x'), E(20, SEE)]); eq('그 방 일꾼이 도는 중 → 안 깨움', tick(workers=str(led)), [])
    led.write_text(json.dumps({'workers': {'w': {'thread': IDS['팀A'], 'deadline': None, 'started': T.timestamp() - 60}}}), encoding='utf-8'); eq('기한 없는 일꾼도 도는 중으로 봄', tick(workers=str(led)), [])
    led.write_text(json.dumps({'workers': {'w': None}}), encoding='utf-8'); eq('장부가 깨져도 멈추지 않고 적음', (tick(workers=str(led)), '일꾼 장부를 못 읽음' in (BOX / 'home/watch.log').read_text('utf-8')), (['팀A'], True))
    put(팀A=[U(60, 'x'), E(20, SEE)], 팀B=[U(60, 'x'), E(20, SEE)]); (BOX / 'home/state.json').write_text(json.dumps({'wait': {'팀A': '깨진 값'}}, ensure_ascii=False), encoding='utf-8'); (BOX / 'home/watch.log').unlink(missing_ok=True); eq('한 방에서 틀려도 나머지는 봄', (tick(False), '못 봄 | 팀A' in (BOX / 'home/watch.log').read_text('utf-8')), (['팀B'], True))
    box = BOX / 'mail.json'; mail = {'json': str(box), 'names': {'에이': '팀A'}}; box.write_text('[]', encoding='utf-8'); put(); tick(mail=mail); box.write_text(json.dumps([{'id': 'd1', 'from': '에이', 'replies': [{'text': '답'}]}], ensure_ascii=False), encoding='utf-8'); eq('우편함에 답이 옴 → 물은 방을 깨움', tick(False, mail=mail), ['팀A']); eq('같은 답으로 두 번은 안 깨움', tick(False, mail=mail), [])
    put(팀A=[U(5000, 'x'), E(4000, SEE)]); eq('시켜서 깨우기는 오래된 것도 됨', tick(args=('wake', '팀A')), ['팀A']); eq('없는 방 이름', '그런 방이 없' in (tick(args=('wake', '팀Z')), tick.out)[1], True)
    (BOX / 'home/off').touch(); put(팀A=[U(60, 'x'), E(20, SEE)]); eq('꺼 두면 안 깨움', tick(), []); (BOX / 'home/off').unlink()
    put(팀A=[U(60, 'x'), E(20, SEE)]); tick(args=('status',)); eq('상태 보기', '팀A: 서 있음 · 기다림' in tick.out and '팀B: 쉬는 중' in tick.out, True)
    q = [{'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}}, {'method': 'notifications/initialized'}, {'id': 2, 'method': 'tools/list'}, {'id': 3, 'method': 'tools/call', 'params': {'name': 'session_status', 'arguments': {}}}, {'id': 4, 'method': 'tools/call', 'params': {'name': 'wake_session', 'arguments': {'room': '팀A'}}}, {'id': 5, 'method': '없는것'}]
    GOT.unlink(missing_ok=True); r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(HERE / 'mcp_server.py')], input='\n'.join(json.dumps({'jsonrpc': '2.0', **x}) for x in q).encode(), capture_output=True, timeout=60, **W.NOWIN); a = {x['id']: x for x in map(json.loads, r.stdout.decode('utf-8').splitlines())}
    eq('묻는 문(MCP): 도구 셋', [x['name'] for x in a[2]['result']['tools']], ['session_status', 'session_log', 'wake_session']); eq('묻는 문: 누가 서 있나', '팀A: 서 있음' in a[3]['result']['content'][0]['text'], True); eq('묻는 문: 깨우기', (a[4]['result']['content'][0]['text'], GOT.exists()), ('팀A: 깨움', True)); eq('묻는 문: 모르는 것은 오류로', (a[5]['error']['code'], len(a)), (-32601, 5))
    if os.name == 'nt':
        import ctypes; k = ctypes.windll.kernel32; hold = lambda b: k.CreateMutexW(None, False, W.lock_name(b))
        put(팀A=[U(60, 'x'), E(20, SEE)]); h = hold(BOX / '다른 자리'); eq('다른 자리에 깔린 감시가 도는 중이어도 돎', tick(), ['팀A']); k.CloseHandle(h)
        h = hold(BOX / 'home'); r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(HERE / 'watch.py'), 'tick'], capture_output=True, **W.NOWIN); k.CloseHandle(h); eq('같은 자리에서는 겹쳐 안 돎', r.returncode, 3)
    plug = BOX / 'plug'; shutil.copytree(HERE, plug / 'scripts', ignore=shutil.ignore_patterns('__pycache__')); m = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', './scripts/mcp_server.py'], cwd=plug, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **W.NOWIN)
    try:
        m.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'); m.stdin.flush(); m.stdout.readline()
        try: plug.rename(BOX / 'plug-2'); free = True
        except OSError: free = False
        eq('묻는 문이 떠 있어도 폴더를 새 판으로 바꿀 수 있음', free, True)
    finally: m.stdin.close(); m.wait(20); m.stdout.close()
    print(f'{ok}개 모두 됨')
finally: shutil.rmtree(BOX, ignore_errors=True)
