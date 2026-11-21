<#
  Share the app through a TEMPORARY Cloudflare quick tunnel - the viewer installs nothing.

    powershell -File scripts\share.ps1            start: new https link + new random password
    powershell -File scripts\share.ps1 -Rebuild   ...and rebuild the frontend first
    powershell -File scripts\share.ps1 -Stop      stop the tunnel and close remote access

  What runs on :5173 is `vite preview` of the BUILT app - static files only. Do not tunnel the dev
  server: Vite 6.0.3's dev server can be tricked into reading files outside the project
  (e.g. backend\.secrets\upstox_token.json). Remote visitors must log in with the printed password
  (server-side, see frontend\vite.share.ts) and are then read-only (frontend\vite.guard.ts).
  This PC and its LAN keep full access with no login. The API stays on 127.0.0.1:8000.
#>
param([switch]$Stop, [switch]$Rebuild)
$ErrorActionPreference = "Stop"
$root  = Split-Path $PSScriptRoot -Parent
$fe    = Join-Path $root "frontend"
$cf    = Join-Path $root "tools\cloudflared.exe"
$port  = 5173
$npm   = (Get-Command npm.cmd).Source

function Stop-Port($p) {
  Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
}
function Stop-Tunnel { Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force }
function Start-Preview([string]$password) {
  Stop-Port $port; Start-Sleep -Seconds 1
  $env:SHARE_PASSWORD = $password          # empty => remote access refused (fail closed)
  Start-Process -FilePath $npm -ArgumentList "run", "preview", "--", "--host", "0.0.0.0", "--port", "$port" `
    -WorkingDirectory $fe -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $fe "preview.log") -RedirectStandardError (Join-Path $fe "preview.err.log")
  $env:SHARE_PASSWORD = ""
  for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { return }
  }
  throw "the preview server did not start - see frontend\preview.err.log"
}

if ($Stop) {
  Stop-Tunnel
  Start-Preview ""
  Write-Host "Sharing stopped: tunnel closed, remote access refused. This PC / LAN still works on :$port."
  return
}

# 1. static build without the old client-side passcode (the server-side login replaces it)
if ($Rebuild -or -not (Test-Path (Join-Path $fe "dist\index.html"))) {
  Write-Host "Building frontend..."
  Push-Location $fe
  try { $env:VITE_SHARE_MODE = "0"; & npx.cmd vite build | Out-Null; if ($LASTEXITCODE) { throw "vite build failed" } }
  finally { $env:VITE_SHARE_MODE = ""; Pop-Location }
}

# 2. cloudflared (single official binary, kept out of git under tools\)
if (-not (Test-Path $cf)) {
  New-Item -ItemType Directory -Force -Path (Split-Path $cf) | Out-Null
  Write-Host "Downloading cloudflared from Cloudflare's GitHub releases..."
  Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $cf
}

# 3. fresh random password (32-symbol alphabet, so no modulo bias)
$alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789".ToCharArray()
$bytes = New-Object byte[] 10
$rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider; $rng.GetBytes($bytes)
$password = -join ($bytes | ForEach-Object { $alphabet[$_ % $alphabet.Length] })

Stop-Tunnel
Start-Preview $password

# 4. quick tunnel -> the static preview
$tlog = Join-Path $fe "tunnel.log"; Remove-Item $tlog -ErrorAction SilentlyContinue
Start-Process -FilePath $cf -ArgumentList "tunnel", "--url", "http://127.0.0.1:$port", "--no-autoupdate" `
  -WindowStyle Hidden -RedirectStandardError $tlog -RedirectStandardOutput (Join-Path $fe "tunnel.out.log")
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
  Start-Sleep -Milliseconds 500
  if (Test-Path $tlog) { $m = Select-String -Path $tlog -Pattern "https://[-a-z0-9]+\.trycloudflare\.com" | Select-Object -First 1; if ($m) { $url = $m.Matches[0].Value } }
}
if (-not $url) { Stop-Tunnel; throw "no tunnel URL appeared - see frontend\tunnel.log" }

Write-Output ""
Write-Output "  Link     : $url"
Write-Output "  Password : $password"
Write-Output "  View-only. The link dies when the tunnel stops or this PC restarts."
Write-Output "  Stop it  : powershell -File scripts\share.ps1 -Stop"
