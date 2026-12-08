# Arrête le serveur MusicBot lancé par start_musicbot.ps1 (la publication Tailscale reste configurée).
# Pour retirer aussi la publication : & "C:\Program Files\Tailscale\tailscale.exe" serve --https=8790 off
$procs = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -match "musicbot serve" }
if (-not $procs) { Write-Output "MusicBot n'est pas lancé."; exit }
foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force; Write-Output "MusicBot arrêté (PID $($p.ProcessId))." }
