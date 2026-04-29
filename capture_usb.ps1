param(
    [int]$Duration = 20,
    [string]$Interface = "\\.\USBPcap1",
    [string]$Name = "hive_usb_capture"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$CaptureDir = Join-Path $Root "captures"
New-Item -ItemType Directory -Force $CaptureDir | Out-Null

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Output = Join-Path $CaptureDir "$Name`_$Stamp.pcapng"
$Tshark = "C:\Program Files\Wireshark\tshark.exe"

if (-not (Test-Path $Tshark)) {
    throw "tshark.exe not found: $Tshark"
}

Write-Host "Capturing USB HID traffic for $Duration seconds..."
Write-Host "Interface: $Interface"
Write-Host "Output: $Output"
Write-Host "Now change lighting effects in Hive or this app."

& $Tshark -i $Interface -a "duration:$Duration" -w $Output

Write-Host ""
Write-Host "Capture finished:"
Write-Host $Output
Write-Host ""
Write-Host "Extract HID OUT reports with:"
Write-Host "py extract_usb_hid_reports.py `"$Output`""
