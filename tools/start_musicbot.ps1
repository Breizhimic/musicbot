# Démarre le serveur MusicBot en arrière-plan (sans fenêtre) et le publie sur le tailnet en HTTPS.
# Usage : powershell -ExecutionPolicy Bypass -File tools\start_musicbot.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
$port = 8790

$running = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -match "musicbot serve" }
if ($running) {
    Write-Output "MusicBot tourne déjà (PID $($running.ProcessId -join ', '))."
} else {
    $logDir = Join-Path $root "exports"
    New-Item -ItemType Directory -Force $logDir | Out-Null
    Start-Process -FilePath $pyw -ArgumentList "-m", "musicbot", "serve", "--port", "$port" -WorkingDirectory $root `
        -WindowStyle Hidden -RedirectStandardError (Join-Path $logDir "server.err.log") -RedirectStandardOutput (Join-Path $logDir "server.out.log")
    Write-Output "Serveur MusicBot lancé (port $port)."
}

$tailscale = "C:\Program Files\Tailscale\tailscale.exe"
if (Test-Path $tailscale) {
    # Au démarrage de Windows, Tailscale peut ne pas être encore connecté : la publication est de toute façon
    # mémorisée par Tailscale, on la réapplique seulement si possible.
    try {
        & $tailscale serve --bg --https=$port "http://127.0.0.1:$port" 2>$null | Out-Null
        $dns = ((& $tailscale status --json 2>$null) | ConvertFrom-Json).Self.DNSName.TrimEnd(".")
        Write-Output "Sur l'iPhone (Tailscale actif) : https://${dns}:$port"
    } catch {
        Write-Output "Tailscale indisponible pour l'instant (publication existante conservée)."
    }
}
Write-Output "Sur ce PC : http://127.0.0.1:$port"
