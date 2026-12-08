# Process-scoped ApolloExplorer containment: explicit install, verify and rollback.
# The script never self-elevates. Install and Rollback refuse unless the operator
# has explicitly opened an elevated PowerShell for that narrowly scoped action.
[CmdletBinding()]
param(
    [ValidateSet("Install", "Verify", "Rollback")]
    [string]$Action = "Verify",
    [Alias("WinUaeExe")]
    [string]$ProgramPath = "D:\Program Files\WinUAE\winuae64.exe",
    [string]$Tag = "rrc",
    [int[]]$AmiGentPorts = @(),
    [string]$Target,
    [string]$UaeConfig,
    [string]$EvidenceOut,
    [string]$PythonCommand = "python"
)

$ErrorActionPreference = "Stop"
$rulePrefix = "ATEST-AE-CONTAIN"
# IPv4 loopback only. New-NetFirewallRule rejects ::1 as Allow RemoteAddress.
$loopback = @("127.0.0.1")
# Exhaustive non-loopback ranges. Never replace these with RemoteAddress Any:
# Windows Firewall explicit Block rules override the loopback Allow rules.
# IPv4 omits 127.0.0.0/8. IPv6 is the full span (::-ffff:…); "::-::" is rejected.
$nonLoopback = @(
    "0.0.0.0-126.255.255.255",
    "128.0.0.0-255.255.255.255",
    "::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"
)

if ($Tag -notmatch "^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$") {
    throw "Invalid Tag. Use 1..41 alphanumeric, dot, underscore or hyphen characters."
}
$tagPrefix = "$rulePrefix-$Tag"
$ruleGroup = "$tagPrefix-rules"

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )
}

function Assert-ExplicitElevation([string]$RequestedAction) {
    if (Test-IsAdministrator) {
        return
    }
    if ($RequestedAction -eq "Rollback") {
        $exactAsk = (
            "with -Action Rollback -Tag '$Tag'. This removes only the " +
            "$ruleGroup group and exact legacy names for that tag."
        )
    }
    else {
        $ports = if ($AmiGentPorts.Count) { $AmiGentPorts -join "," } else { "<endpoint-port>" }
        $exactAsk = (
            "with -Action $RequestedAction -ProgramPath '$ProgramPath' -Tag " +
            "'$Tag' -AmiGentPorts $ports. This changes only the $ruleGroup group."
        )
    }
    throw (
        "Operator authorisation required: approve one elevated Windows PowerShell " +
        "invocation of this script $exactAsk No elevation was attempted."
    )
}

function Remove-TaggedRules {
    $exactNames = @(
        "$tagPrefix-allow-loopback-tcp-in",
        "$tagPrefix-allow-loopback-discovery-udp-in",
        "$tagPrefix-allow-loopback-tcp-out",
        "$tagPrefix-allow-loopback-udp-out",
        "$tagPrefix-block-nonloopback-in",
        "$tagPrefix-block-nonloopback-out",
        # Exact legacy names are cleaned up without matching a derived tag such
        # as rrc-probe when rolling back rrc.
        "$tagPrefix-allow-loopback-in",
        "$tagPrefix-block-inbound",
        "$tagPrefix-allow-loopback-out",
        "$tagPrefix-block-outbound"
    )
    $rules = @(
        Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction SilentlyContinue |
            Where-Object {
                $_.Group -eq $ruleGroup -or $_.DisplayName -in $exactNames
            }
    )
    if ($rules.Count) {
        $rules | Remove-NetFirewallRule -ErrorAction Stop
    }
}

function New-ContainedRule(
    [string]$Name,
    [string]$Direction,
    [string]$ActionValue,
    [string]$Protocol,
    [string[]]$RemoteAddress,
    [string[]]$LocalPort = @("Any")
) {
    $parameters = @{
        DisplayName = "$tagPrefix-$Name"
        Group = $ruleGroup
        Direction = $Direction
        Action = $ActionValue
        Program = $script:resolvedProgram
        Protocol = $Protocol
        RemoteAddress = $RemoteAddress
        Profile = "Any"
        Enabled = "True"
        PolicyStore = "PersistentStore"
    }
    if ($LocalPort -notcontains "Any") {
        $parameters.LocalPort = $LocalPort
    }
    # Named splat only — never rely on positional array binding (arrays unroll).
    New-NetFirewallRule @parameters -ErrorAction Stop | Out-Null
}

function Assert-CompleteActiveRuleSet {
    $expectedNames = @(
        "$tagPrefix-allow-loopback-tcp-in",
        "$tagPrefix-allow-loopback-discovery-udp-in",
        "$tagPrefix-allow-loopback-tcp-out",
        "$tagPrefix-allow-loopback-udp-out",
        "$tagPrefix-block-nonloopback-in",
        "$tagPrefix-block-nonloopback-out"
    )
    foreach ($name in $expectedNames) {
        $found = @(
            Get-NetFirewallRule -PolicyStore ActiveStore -DisplayName $name `
                -ErrorAction SilentlyContinue
        )
        if ($found.Count -ne 1) {
            throw "Expected one effective ActiveStore rule '$name'; found $($found.Count)."
        }
        $application = Get-NetFirewallApplicationFilter `
            -AssociatedNetFirewallRule $found[0]
        if (
            [IO.Path]::GetFullPath([string]$application.Program) -ne
            [IO.Path]::GetFullPath($script:resolvedProgram)
        ) {
            throw "Effective rule '$name' is bound to the wrong executable."
        }
    }
}

if ($Action -eq "Rollback") {
    Assert-ExplicitElevation "Rollback"
    Remove-TaggedRules
    Write-Host "Rolled back all $tagPrefix-* rules."
    exit 0
}

if ($Action -eq "Verify") {
    if (-not $Target -or -not $UaeConfig -or -not $EvidenceOut) {
        throw "Verify requires -Target, -UaeConfig and -EvidenceOut."
    }
    if ($AmiGentPorts.Count -ne 1) {
        throw "Verify requires exactly one registered AmiGent endpoint port."
    }
    $verifier = Join-Path $PSScriptRoot "verify_ae_network_isolation.py"
    $arguments = @(
        $verifier,
        "--target", $Target,
        "--uae", $UaeConfig,
        "--winuae-exe", $ProgramPath,
        "--tag", $Tag,
        "--amigent-port", [string]$AmiGentPorts[0],
        "--out", $EvidenceOut
    )
    & $PythonCommand @arguments
    exit $LASTEXITCODE
}

Assert-ExplicitElevation "Install"
if ($AmiGentPorts.Count -ne 1) {
    throw "Install requires exactly one registered AmiGent endpoint port."
}
if (-not (Test-Path -LiteralPath $ProgramPath -PathType Leaf)) {
    throw "ProgramPath is not a file: $ProgramPath"
}
$resolvedProgram = (Resolve-Path -LiteralPath $ProgramPath).Path
$inboundTcpPorts = @("30302", [string]$AmiGentPorts[0]) |
    Sort-Object -Unique

try {
    # A failed replacement leaves no ambiguous partial policy for this tag.
    Remove-TaggedRules
    # Named parameters required: PowerShell unrolls [string[]] positional args.
    New-ContainedRule -Name "allow-loopback-tcp-in" -Direction "Inbound" `
        -ActionValue "Allow" -Protocol "TCP" -RemoteAddress $loopback `
        -LocalPort $inboundTcpPorts
    New-ContainedRule -Name "allow-loopback-discovery-udp-in" -Direction "Inbound" `
        -ActionValue "Allow" -Protocol "UDP" -RemoteAddress $loopback `
        -LocalPort @("30301")
    New-ContainedRule -Name "allow-loopback-tcp-out" -Direction "Outbound" `
        -ActionValue "Allow" -Protocol "TCP" -RemoteAddress $loopback
    New-ContainedRule -Name "allow-loopback-udp-out" -Direction "Outbound" `
        -ActionValue "Allow" -Protocol "UDP" -RemoteAddress $loopback
    New-ContainedRule -Name "block-nonloopback-in" -Direction "Inbound" `
        -ActionValue "Block" -Protocol "Any" -RemoteAddress $nonLoopback
    New-ContainedRule -Name "block-nonloopback-out" -Direction "Outbound" `
        -ActionValue "Block" -Protocol "Any" -RemoteAddress $nonLoopback
    Assert-CompleteActiveRuleSet
}
catch {
    $installError = $_
    try {
        Remove-TaggedRules
    }
    catch {
        throw (
            "Containment install failed and rollback also failed. Inspect only " +
            "$tagPrefix-* rules before any launch. Install error: $installError; " +
            "rollback error: $_"
        )
    }
    throw (
        "Containment install failed; all $tagPrefix-* rules were rolled back. " +
        "No launch is authorised. Error: $installError"
    )
}

$identity = Get-FileHash -LiteralPath $resolvedProgram -Algorithm SHA256
Write-Host "Installed transactional $tagPrefix rules."
Write-Host "Program: $resolvedProgram"
Write-Host "SHA256: $($identity.Hash.ToLowerInvariant())"
Write-Host "Run -Action Verify without elevation to produce launch-gate evidence."
