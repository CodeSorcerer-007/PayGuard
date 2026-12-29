# Run full local PayGuard verification suite (pytest, ruff, frontend build/test)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "=== 1. Ruff lint ==="
& ".\.venv\Scripts\ruff.exe" check payguard tests

Write-Host "=== 2. Pytest suite ==="
& ".\.venv\Scripts\python.exe" -m pytest -v

Write-Host "=== 3. Frontend build & unit tests ==="
Push-Location web
npm run build
npm test
Pop-Location

Write-Host "=== Done ==="
