# 세션 감시 (session-watch)

일이 끝났는데 조용하거나, 답을 기다리거나, 막혀서 **혼자 서 있는 코덱스 방**을 프로그램이 찾아 깨웁니다. 세션이 아니라 프로그램이라서 지켜보는 동안에는 사용량이 들지 않습니다. 깨어난 방이 일을 이어서 할 때만 듭니다.

A small Windows watcher for Codex. It finds threads that finished but went quiet, are waiting for an answer, or got stuck, and wakes them up. It only reads local session logs on a schedule, so watching costs no tokens. It recognises Korean sentence endings only.

## 필요한 것
- 윈도우 10 또는 11
- 파이썬 3.11 이상
- 코덱스 데스크톱 앱과 `codex` 명령

## 깔기
코덱스에게 이렇게 말하면 됩니다.

> 이 저장소 설치해: dhkbhr-sys/session-watch

손으로 할 때:
```powershell
codex plugin marketplace add dhkbhr-sys/session-watch
codex plugin add session-watch@session-watch
```
그다음 코덱스에게 "세션 감시 깔아 줘"라고 하면 스킬이 설정을 채우고 윈도우 예약을 겁니다.

새 판을 받을 때:
```powershell
codex plugin marketplace upgrade session-watch
codex plugin add session-watch@session-watch
```
받은 뒤 코덱스에게 "감시 업데이트해"라고 하면 도는 프로그램까지 새 판으로 바뀝니다. 설정은 그대로 남습니다.

## 언제 누구를 깨우나
| 보이는 것 | 깨우는 곳 |
|---|---|
| "번호로 말씀해 주세요"로 끝내고 15분째 조용 | 그 방. 권하는 것 하나로 먼저 하고 나중에 보고 |
| "결과를 기다리는 중"으로 끝내고 15분째 조용 | 그 방. 지금 직접 열어 보고 이어서 |
| "막힘", "승인 전에 멈췄습니다", 또는 깨웠는데 또 섬 | 윗방(`above`) |
| 우편함에 답이 옴(설정했을 때) | 물은 방 |
| 공개·돈·비밀번호·배포·지우기를 기다림, 약관 동의·결제·본인인증 앞에서 막힘 | 안 깨움. 기록에 '사람 차례'로만 남김 |

사람이 15분 안에 썼거나, 사람이 멈춘 차례거나, 일하는 중이거나, 맡긴 일꾼이 도는 중이면 깨우지 않습니다. 같은 끝 글로는 한 번만, 같은 방은 30분에 한 번만, 모두 합쳐 하루 12번까지입니다.

## 묻기
| 말 | 답 |
|---|---|
| 지금 누가 서 있어 | 방마다 서 있음 / 일하는 중 / 쉬는 중 |
| 누구를 깨웠어 | 언제 어느 방을 왜 깨웠는지 |
| ○○ 방 깨워 | 그 방을 한 번 깨움 |

## 설정
`%USERPROFILE%\.session-watch\settings.json`. 컴퓨터마다 따로 적고 깃허브에는 올리지 않습니다.

| 칸 | 뜻 |
|---|---|
| `rooms` | 방 이름마다 방 번호를 찾는 법. `id`(번호 그대로), `json`+`key`(표 파일과 그 안의 자리), `text`(글 파일에서 처음 나오는 번호) 가운데 하나 |
| `above` | 막힌 방을 봐 줄 윗방 이름 |
| `wake` | 깨우는 법. `"queue"`면 코덱스 앱 대기열에 바로 넣음. 목록이면 그 명령을 부름(`{thread}`, `{file}`, `{uuid}`가 채워짐). 비우면 적기만 함 |
| `open` | 깨웠는데 10분째 그대로인 방을 여는 명령(없으면 적기만). 코덱스 앱은 다시 켠 뒤 안 연 방의 대기열을 꺼내지 않는다 |
| `machine` | 프로그램이 방에 넣는 글의 첫머리들. 이 말로 시작하는 글은 사람이 쓴 것으로 치지 않음 |
| `workers` | 맡긴 일꾼 장부(없으면 비움) |
| `mail` | 우편함 답 파일과 이름표(없으면 비움) |
| `minutes` | `stand` 서 있다고 볼 때, `boss` 사람이 쓴 뒤 기다릴 때, `fresh` 이보다 오래된 끝은 넘김, `gap` 같은 방을 다시 깨우는 간격, `moved` 깨운 뒤 움직였는지 볼 때 |
| `per_day` | 하루에 깨우는 수 |

## 읽고 쓰는 곳
- 읽는 곳: 코덱스가 이 컴퓨터에 남긴 대화 기록(`%USERPROFILE%\.codex\sessions`)과 설정에 적은 파일
- 쓰는 곳: `%USERPROFILE%\.session-watch` 한 곳
- 프로그램이 인터넷으로 보내는 것은 없습니다. 깨우는 글만 그 방에 들어갑니다.

## 끄기와 지우기
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.session-watch\app\setup.ps1" -Action Off
```
다시 켤 때는 `-Action On`, 예약을 지울 때는 `-Action Remove`입니다. 기록은 `%USERPROFILE%\.session-watch\watch.log`에 남습니다.

## 못 하는 것
- 기다린다는 말 없이 그냥 조용한 방은 못 잡습니다.
- 끝 글을 한국어 말꼴로 봅니다. 영어로 끝낸 방은 못 잡습니다.
- 윈도우와 코덱스 데스크톱 앱에서만 시험했습니다.
