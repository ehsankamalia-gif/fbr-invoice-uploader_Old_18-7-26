' Starts the customer portal in the background after Windows sign-in.
' Waits briefly so Laragon/XAMPP MySQL can come up first.

Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

portalDir = fso.GetParentFolderName(WScript.ScriptFullName)
batPath = portalDir & "\start_portal_live.bat"

If Not fso.FileExists(batPath) Then
    WScript.Quit 1
End If

WScript.Sleep 90000
WshShell.CurrentDirectory = portalDir
WshShell.Run "cmd.exe /c """ & batPath & """", 0, False

Set fso = Nothing
Set WshShell = Nothing
