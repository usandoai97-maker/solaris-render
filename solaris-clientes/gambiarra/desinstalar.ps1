Unregister-ScheduledTask -TaskName "Solaris Portal - Startup" -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "Solaris Portal - Despertar" -Confirm:$false -ErrorAction SilentlyContinue
Write-Output "Tarefas removidas."
