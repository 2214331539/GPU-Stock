$ErrorActionPreference = 'Stop'
$collectorRoot = Join-Path $env:LOCALAPPDATA 'GPU-Stock-Collector'
$runnerRoot = Join-Path $collectorRoot 'market-runner'
$pythonExecutable = Join-Path $collectorRoot '.venv\Scripts\pythonw.exe'
$runnerSource = Join-Path $PSScriptRoot 'refresh-market.py'
$runnerScript = Join-Path $runnerRoot 'refresh-market.py'
$stateFile = Join-Path $runnerRoot 'status.json'
$logFile = Join-Path $runnerRoot 'logs\refresh.log'
$taskName = 'GPU-Stock-Market-Refresh'
if (!(Test-Path -LiteralPath $pythonExecutable)) { throw 'Collector Python is missing.' }
New-Item -ItemType Directory -Path $runnerRoot -Force | Out-Null
New-Item -ItemType Directory -Path (Split-Path -Parent $logFile) -Force | Out-Null
Copy-Item -LiteralPath $runnerSource -Destination $runnerScript -Force
$taskArguments = '-X utf8 "{0}" --interval 60 --log-file "{1}" --state-file "{2}"' -f $runnerScript,$logFile,$stateFile
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing -and !($existing.Actions.Arguments -like ('*' + $runnerScript + '*'))) {
    throw 'A task with this name belongs to another command.'
}
if ($existing -and $existing.State -eq 'Running') {
    Stop-ScheduledTask -TaskName $taskName
    for ($attempt=0; $attempt -lt 25; $attempt++) {
        if ((Get-ScheduledTask -TaskName $taskName).State -ne 'Running') { break }
        Start-Sleep -Milliseconds 200
    }
}
$action = New-ScheduledTaskAction -Execute $pythonExecutable -Argument $taskArguments -WorkingDirectory $runnerRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
try {
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Refresh GPU Stock provider snapshots every minute.' -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    $startupMode = 'scheduled-task'
} catch [System.UnauthorizedAccessException] {
    # Same-user startup fallback, without elevation or stored account credentials.
    $startupFolder = [Environment]::GetFolderPath('Startup')
    $shortcutPath = Join-Path $startupFolder 'GPU Stock Refresh.lnk'
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $pythonExecutable
    $shortcut.Arguments = $taskArguments
    $shortcut.WorkingDirectory = $runnerRoot
    $shortcut.WindowStyle = 7
    $shortcut.Description = 'Refresh GPU Stock snapshots every minute'
    $shortcut.Save()
    Start-Process -FilePath $pythonExecutable -ArgumentList $taskArguments -WorkingDirectory $runnerRoot -WindowStyle Hidden
    $startupMode = 'user-startup-shortcut'
}
[pscustomobject]@{ mode=$startupMode; task=$taskName; state=$stateFile; log=$logFile } | ConvertTo-Json -Compress
