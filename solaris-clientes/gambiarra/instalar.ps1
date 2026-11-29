# Registra tarefas: subir com o Windows e acordar o PC diariamente as 08:00.
# Executar como Administrador.
$root = Split-Path -Parent $PSScriptRoot
$pyw = "C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\pythonw.exe"
$script = "$root\gambiarra\servidor_24h.pyw"

powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1
powercfg /setactive SCHEME_CURRENT

$action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$script`"" -WorkingDirectory $root
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName "Solaris Portal - Startup" -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings -RunLevel Highest -Force | Out-Null
$wake = New-ScheduledTaskTrigger -Daily -At 8:00am
$wakeSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -WakeToRun -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "Solaris Portal - Despertar" -Action $action -Trigger $wake -Settings $wakeSettings -RunLevel Highest -Force | Out-Null

Write-Output "Tarefas instaladas. O portal sobe no login e as 08:00 mesmo com o PC em suspensao."
Write-Output "Log: $root\data\server.log"
