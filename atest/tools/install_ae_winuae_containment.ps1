# Requires elevation. Installs process-scoped Windows Firewall rules for WinUAE.
# Bound to the ApolloExplorer RRC containment contract (ATEST-AE-CONTAIN-rrc-*).
param(
    [string]$WinUaeExe = "D:\Program Files\WinUAE\winuae64.exe",
    [int[]]$AmiGentPorts = @(16816, 16817)
)

$ErrorActionPreference = "Stop"
$prefix = "ATEST-AE-CONTAIN-rrc"
$ports = @(30302) + $AmiGentPorts | Select-Object -Unique
$localPorts = ($ports -join ",")

foreach ($n in @(
        "$prefix-allow-loopback-in",
        "$prefix-block-inbound",
        "$prefix-allow-loopback-out",
        "$prefix-block-outbound"
    )) {
    Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue | Remove-NetFirewallRule
}

New-NetFirewallRule -DisplayName "$prefix-allow-loopback-in" -Direction Inbound -Action Allow `
    -Program $WinUaeExe -Protocol TCP -LocalPort $localPorts -RemoteAddress 127.0.0.1 `
    -Profile Any -Enabled True | Out-Null
New-NetFirewallRule -DisplayName "$prefix-block-inbound" -Direction Inbound -Action Block `
    -Program $WinUaeExe -Protocol TCP -Profile Any -Enabled True | Out-Null
New-NetFirewallRule -DisplayName "$prefix-allow-loopback-out" -Direction Outbound -Action Allow `
    -Program $WinUaeExe -RemoteAddress 127.0.0.1 -Profile Any -Enabled True | Out-Null
New-NetFirewallRule -DisplayName "$prefix-block-outbound" -Direction Outbound -Action Block `
    -Program $WinUaeExe -Profile Any -Enabled True | Out-Null

Write-Host "Installed $prefix rules for $WinUaeExe"
Get-NetFirewallRule -DisplayName "$prefix*" | Format-Table DisplayName, Enabled, Direction, Action
