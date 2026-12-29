# Stop any running PayGuard backend listening on the local port
param([int]$Port = 8000)

$conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $conns) {
    Write-Host "No PayGuard listener found on port $Port."
    exit 0
}
foreach ($c in $conns) {
    Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
    Write-Host "Stopped PID $($c.OwningProcess) on port $Port."
}
