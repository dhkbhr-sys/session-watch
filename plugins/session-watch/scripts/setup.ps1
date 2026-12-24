# 세션 감시 깔기·켜기·끄기·지우기 (윈도우)
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 -Action Install [-Settings <settings.json 경로>]
#   -Action On | Off | Status | Remove
param(
  [ValidateSet('Install', 'On', 'Off', 'Status', 'Remove')][string]$Action = 'Status',
  [string]$Settings = '', [ValidateRange(1, 60)][int]$Every = 5, [string]$Task = '세션 감시'
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8; $env:PYTHONIOENCODING = 'utf-8'
$base = if ($env:SESSION_WATCH_HOME) { $env:SESSION_WATCH_HOME } else { Join-Path $env:USERPROFILE '.session-watch' }
$app = Join-Path $base 'app'; $off = Join-Path $base 'off'; $conf = Join-Path $base 'settings.json'
$pyw = (Get-Command pythonw.exe -All -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch 'WindowsApps' } | Select-Object -First 1).Source
if (-not $pyw) { throw '파이썬(pythonw.exe)을 못 찾았습니다. 파이썬 3.11 이상을 먼저 깔아 주세요.' }
$py = Join-Path (Split-Path $pyw) 'python.exe'
$old = Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue
if ($old -and $old.Actions[0].Arguments -notlike '*watch.py*tick*') { throw "이름이 같은 다른 예약이 있습니다: $Task" }

switch ($Action) {
  'Install' {
    [void](New-Item -ItemType Directory -Force -Path $app)
    Copy-Item -Path (Join-Path $PSScriptRoot '*') -Destination $app -Include '*.py', '*.ps1', '*.json' -Force
    if ($Settings) { Copy-Item -LiteralPath $Settings -Destination $conf -Force }
    elseif (-not (Test-Path -LiteralPath $conf)) {
      Copy-Item -LiteralPath (Join-Path $app 'settings.example.json') -Destination $conf
      "설정 본보기를 놓았습니다: $conf"; '방 이름과 경로를 채운 뒤 같은 명령을 한 번 더 부르세요. 아직 켜지 않았습니다.'; exit 2
    }
    $test = & $py -B -X utf8 (Join-Path $app 'selftest.py'); if ($LASTEXITCODE -ne 0) { $test; throw '스스로 시험이 안 돼서 켜지 않았습니다.' }
    "스스로 시험: $($test | Select-Object -Last 1)"
    & $py -B -X utf8 (Join-Path $app 'watch.py') status; if ($LASTEXITCODE -ne 0) { throw '설정을 못 읽어서 켜지 않았습니다.' }
    $a = New-ScheduledTaskAction -Execute $pyw -Argument ('-B -X utf8 "{0}" tick' -f (Join-Path $app 'watch.py')) -WorkingDirectory $app
    $t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $Every)
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -Hidden -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    [void](Register-ScheduledTask -TaskName $Task -Action $a -Trigger $t -Settings $s -Force -Description '혼자 서 있는 코덱스 방을 찾아 깨운다. 모델을 부르지 않는다.')
    if (Test-Path -LiteralPath $off) { Remove-Item -LiteralPath $off }
    "켰습니다: 예약 '$Task', ${Every}분마다"
  }
  'On' { if (-not $old) { throw '아직 안 깔렸습니다. -Action Install 부터 하세요.' }; if (Test-Path -LiteralPath $off) { Remove-Item -LiteralPath $off }; [void](Enable-ScheduledTask -TaskName $Task); '켰습니다' }
  'Off' { if (Test-Path -LiteralPath $base) { [void](New-Item -ItemType File -Force -Path $off) }; if ($old) { [void](Disable-ScheduledTask -TaskName $Task) }; '껐습니다' }
  'Remove' { if ($old) { Unregister-ScheduledTask -TaskName $Task -Confirm:$false }; "예약을 지웠습니다. 설정과 기록은 남아 있습니다: $base" }
  'Status' {
    if ($old) { $i = $old | Get-ScheduledTaskInfo; "예약: $($old.State), 마지막 $($i.LastRunTime.ToString('MM-dd HH:mm')) 끝 코드 $($i.LastTaskResult), 다음 $($i.NextRunTime)" } else { '예약: 없음' }
    if (Test-Path -LiteralPath $conf) { & $py -B -X utf8 (Join-Path $app 'watch.py') status } else { '설정: 없음' }
  }
}
