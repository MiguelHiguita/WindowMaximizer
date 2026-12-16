Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='pythonw.exe' AND CommandLine LIKE '%maximize_windows.pyw%'")
If procs.Count = 0 Then
    CreateObject("WScript.Shell").Run """pythonw.exe"" """ & folder & "\maximize_windows.pyw""", 0, False
End If
