param([switch]$WithBackend)
$ErrorActionPreference = 'Stop'
$line = ssh -o BatchMode=yes home-server-remote 'journalctl --user -u gaze-board-tunnel -b -o cat --no-pager | grep -F https:// | grep -F .trycloudflare.com | tail -1'
if ($LASTEXITCODE -or $line -notmatch 'https://[a-z0-9-]+\.trycloudflare\.com') {throw 'No leaderboard tunnel URL'}
$board = $Matches[0]
$result = Invoke-RestMethod "$board/leaderboard" -TimeoutSec 15
if ($null -eq $result.players) {throw 'Leaderboard unavailable'}
$options = @('--build-env', "GAZE_BOARD=$board")
if ($WithBackend) {
    $line = ssh home-server-remote 'journalctl --user -u gaze-tunnel -b -o cat --no-pager | grep -E "INF .+https://[a-z0-9-]+\.trycloudflare\.com " | tail -1'
    if ($line -notmatch 'https://[a-z0-9-]+\.trycloudflare\.com') {throw 'No tunnel URL'}
    $api = $Matches[0]
    $health = Invoke-RestMethod "$api/health" -TimeoutSec 15
    if ($health.model -ne 'p06-eye-v1' -or $health.stream -ne '/stream') {throw 'API not ready'}
    $options += @('--build-env', "GAZE_API=$api")
} else {
    $options += @('--build-env', 'GAZE_CLIENT_ONLY=1')
}
Push-Location "$PSScriptRoot/../frontend"
$staged = $false
try {
    if (!(Test-Path .vercel/project.json)) {throw 'Link the existing gaze-lab-mvp project first.'}
    if (Test-Path -LiteralPath './p06.onnx') {throw 'Unexpected local p06.onnx in frontend directory'}
    Copy-Item -LiteralPath '../api/p06.onnx' -Destination './p06.onnx'
    $staged = $true
    npx.cmd --yes vercel deploy --prod --yes @options
    if ($LASTEXITCODE) {throw 'Deployment failed'}
} finally {
    if ($staged) {Remove-Item -LiteralPath './p06.onnx'}
    Pop-Location
}
