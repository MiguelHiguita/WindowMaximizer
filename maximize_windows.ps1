$folder     = $PSScriptRoot
$script     = Join-Path $folder 'maximize_windows.pyw'
$vbs        = Join-Path $folder 'vigilante_maximize_windows.vbs'
$taskName   = 'Vigilante Maximizar Ventanas'
$user       = "$env:USERDOMAIN\$env:USERNAME"
$pythonw    = (Get-Command pythonw.exe -ErrorAction Stop).Source
$oldStartup = Join-Path ([Environment]::GetFolderPath('Startup')) 'start_maximize_windows.pyw'

@"
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='pythonw.exe' AND CommandLine LIKE '%maximize_windows.pyw%'")
If procs.Count = 0 Then
    CreateObject("WScript.Shell").Run """$pythonw"" ""$script""", 0, False
End If
"@ | Set-Content -Path $vbs -Encoding ASCII

if (Test-Path $oldStartup) { Remove-Item $oldStartup -Force }

Start-Process -FilePath $pythonw -ArgumentList "`"$script`" --stop" -Wait
Start-Sleep -Seconds 2

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition

$trigger2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)

$action    = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "//B //NoLogo `"$vbs`""
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
             -StartWhenAvailable -MultipleInstances IgnoreNew `
             -ExecutionTimeLimit (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $taskName -Trigger $trigger, $trigger2 -Action $action `
    -Principal $principal -Settings $settings -Force | Out-Null

Start-ScheduledTask -TaskName $taskName
Write-Host "Tarea '$taskName' creada e iniciada."
