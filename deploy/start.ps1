# Start PayGuard locally on Windows (single worker, loopback only)
# Supports three operating modes:
#   -Mode software  : Simulator Key + Software OLED Monitor (zero USB hardware)
#   -Mode hybrid    : Either USB Key + Software Monitor, or Simulator Key + USB Monitor
#   -Mode hardware  : Dual USB ESP32 rig (PG2 Key signer + ESP32 Monitor Console)
param(
    [ValidateSet("software", "hybrid", "hardware")]
    [string]$Mode = "",
    [ValidateSet("simulator", "serial")]
    [string]$SignerMode = "simulator",
    [string]$SerialPort = "",
    [int]$SerialBaud = 115200,
    [string]$MonitorPort = "",
    [int]$MonitorBaud = 115200,
    [int]$Port = 8000,
    [string]$DataDir = "data/default"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

# Resolve unified -Mode preset while preserving backward compatibility with -SignerMode.
$EffectiveSigner = $SignerMode
if ($Mode -eq "software") {
    $EffectiveSigner = "simulator"
    $SerialPort = ""
    $MonitorPort = ""
} elseif ($Mode -eq "hardware") {
    $EffectiveSigner = "serial"
    if (-not $SerialPort) {
        throw "Hardware-combined mode requires -SerialPort <COMx> for the PayGuard Key signer."
    }
    if (-not $MonitorPort) {
        throw "Hardware-combined mode requires -MonitorPort <COMy> for the ESP32 Monitor Console."
    }
} elseif ($Mode -eq "hybrid") {
    if ($SerialPort -and -not $MonitorPort) {
        $EffectiveSigner = "serial"
    } elseif ($MonitorPort -and -not $SerialPort) {
        $EffectiveSigner = "simulator"
    } elseif (-not $SerialPort -and -not $MonitorPort) {
        throw "Hybrid mode requires either -SerialPort (USB Key) or -MonitorPort (USB Monitor)."
    }
}

if ($EffectiveSigner -eq "serial" -and $MonitorPort -and ($SerialPort.Trim().ToLower() -eq $MonitorPort.Trim().ToLower())) {
    throw "Port conflict: -SerialPort and -MonitorPort cannot use the same port ($SerialPort)."
}

$env:SIGNER_MODE = $EffectiveSigner
$env:PG_PORT = "$Port"
$env:PG_DATA_DIR = $DataDir
$env:PG_DEMO_MODE = "true"
$env:PG_LOCAL_DEMO_BOOTSTRAP = "true"
$env:PG_SERIAL_PORT = if ($EffectiveSigner -eq "serial") { $SerialPort } else { "" }
$env:PG_SERIAL_BAUD = "$SerialBaud"
$env:PG_MONITOR_PORT = if ($MonitorPort) { $MonitorPort } else { "" }
$env:PG_MONITOR_BAUD = "$MonitorBaud"

$ProfileLabel = if ($EffectiveSigner -eq "serial" -and $MonitorPort) {
    "HARDWARE-COMBINED"
} elseif ($EffectiveSigner -eq "serial" -or $MonitorPort) {
    "HYBRID"
} else {
    "SOFTWARE-ONLY"
}

Write-Host "Starting PayGuard [$ProfileLabel] (SIGNER_MODE=$EffectiveSigner, PG_SERIAL_PORT=$($env:PG_SERIAL_PORT), PG_MONITOR_PORT=$($env:PG_MONITOR_PORT)) at http://127.0.0.1:$Port"
& ".\.venv\Scripts\python.exe" -m payguard
