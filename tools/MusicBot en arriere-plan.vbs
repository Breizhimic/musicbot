' Lance MusicBot au demarrage de la session, sans aucune fenetre (raccourci dans le dossier Demarrage).
' Avec /demarrage : attend 20 s que le reseau (Tailscale) et la carte son soient prets.
Option Explicit
Dim shell, fso, dossier, script
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dossier = fso.GetParentFolderName(WScript.ScriptFullName)
script = fso.BuildPath(dossier, "start_musicbot.ps1")

If WScript.Arguments.Count > 0 Then
    If LCase(WScript.Arguments(0)) = "/demarrage" Then WScript.Sleep 20000
End If

shell.Run "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & script & """", 0, False
