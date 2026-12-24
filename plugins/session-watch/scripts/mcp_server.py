"""세션 감시에 묻는 문(MCP, 표준 입출력). 지켜보는 일은 watch.py가 하고, 여기는 물어볼 때만 답한다."""
import json, os, subprocess, sys
from pathlib import Path
import watch

WATCH = str(Path(watch.__file__).resolve())
ROOM = {'type': 'object', 'properties': {'room': {'type': 'string', 'description': 'session_status에 나온 방 이름'}}, 'required': ['room'], 'additionalProperties': False}
TOOLS = [
    {'name': 'session_status', 'description': '지금 어느 방이 서 있고, 일하고, 쉬는지 보여 준다. 읽기만 한다.', 'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False}, 'annotations': {'readOnlyHint': True, 'openWorldHint': False}},
    {'name': 'session_log', 'description': '세션 감시가 최근에 누구를 언제 왜 깨웠는지 보여 준다. 읽기만 한다.', 'inputSchema': {'type': 'object', 'properties': {'lines': {'type': 'integer', 'minimum': 1, 'maximum': 200}}, 'additionalProperties': False}, 'annotations': {'readOnlyHint': True, 'openWorldHint': False}},
    {'name': 'wake_session', 'description': '서 있는 방 하나를 정해진 글로 깨운다. 사람이 시켰을 때만 쓴다. 하루 횟수와 간격 제한이 있다.', 'inputSchema': ROOM, 'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False}},
]


def call(name, a):
    if name == 'session_log': return watch.tail_log(a.get('lines', 20))
    w = watch.Watch(watch.settings())
    if name == 'session_status': return w.report()
    if name == 'wake_session':                                             # 예약과 겹치지 않게 따로 띄워 한 번만 돌린다
        r = subprocess.run([sys.executable, '-B', '-X', 'utf8', WATCH, 'wake', str(a.get('room', ''))], stdin=subprocess.DEVNULL, capture_output=True, timeout=90, **watch.NOWIN)
        return r.stdout.decode('utf-8', 'replace').strip() or f'끝 코드 {r.returncode}'
    raise ValueError(f'없는 도구 {name}')


def answer(o):
    m = o.get('method'); p = o.get('params') or {}
    if m == 'initialize': return {'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'session-watch', 'version': watch.VERSION}}
    if m == 'ping': return {}
    if m == 'tools/list': return {'tools': TOOLS}
    if m == 'tools/call':
        try: return {'content': [{'type': 'text', 'text': call(p.get('name'), p.get('arguments') or {})}]}
        except Exception as e: return {'content': [{'type': 'text', 'text': f'{type(e).__name__}: {e}'}], 'isError': True}
    raise LookupError(m)


def main():
    os.chdir(Path.home())                                                  # 제 폴더 안에 서 있으면 윈도우가 그 폴더를 새 판으로 못 바꾼다
    for raw in sys.stdin.buffer:
        try: o = json.loads(raw)
        except ValueError: continue
        if 'id' not in o: continue                                         # 알림에는 답하지 않는다
        try: r = {'result': answer(o)}
        except LookupError as e: r = {'error': {'code': -32601, 'message': f'없는 방법 {e}'}}
        sys.stdout.buffer.write(json.dumps({'jsonrpc': '2.0', 'id': o['id'], **r}, ensure_ascii=False).encode('utf-8') + b'\n'); sys.stdout.buffer.flush()


if __name__ == '__main__': main()
