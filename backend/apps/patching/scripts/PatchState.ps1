# Odyssey portal - Patch state script (PST-01, PST-02), format version 2.
#
# Reports, from Windows itself, whether a restart is pending and which updates failed to install. Read-only: it
# changes nothing on the device, makes no network calls and does not search for new updates.
#
# Set up in VSA X (Automation > Scripts > new PowerShell script):
#   1. Under Outputs, add six Text variables with exactly these names:
#        PatchStateVersion, RebootPending, RebootReasons, LastInstallAt, FailedAttempts30d, FailingUpdates
#   2. Paste this script below the Inputs/Outputs section.
#   3. In Set-PortalOutput below, replace the marked line with the code VSA X pastes from
#      "Insert Output Variable Code" (that code is VSA X's own; the portal does not guess it).
#   4. Schedule the script daily on the patched devices (a Task on the ring scopes).
#   5. In the portal: Settings > Script collectors > add this script with "Patch state" ticked.

$ErrorActionPreference = 'Stop'
$Version = '2'
$WindowDays = 30
$MaxFailing = 8

function Set-PortalOutput([string]$Name, [string]$Value) {
    # >>> Replace the next line with the code from VSA X "Insert Output Variable Code" for $Name / $Value. <<<
    Write-Output "$Name=$Value"
}

function ConvertTo-PortalTime([datetime]$When) {
    # Windows Update history dates are already UTC (DateTime kind Unspecified): format, do not convert.
    return $When.ToString('yyyy-MM-ddTHH:mm:ss', [Globalization.CultureInfo]::InvariantCulture) + 'Z'
}

# --- Pending restart -------------------------------------------------------------------------------------------
$reasons = @()
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') {
    $reasons += 'ComponentServicing'
}
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') {
    $reasons += 'WindowsUpdate'
}
$renames = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' `
    -Name PendingFileRenameOperations -ErrorAction SilentlyContinue).PendingFileRenameOperations
if ($renames) { $reasons += 'FileRename' }  # reported, but many installers leave it: it alone is not "pending"
$rebootPending = ($reasons -contains 'ComponentServicing') -or ($reasons -contains 'WindowsUpdate')

# --- Windows Update history ------------------------------------------------------------------------------------
# ResultCode: 2 succeeded, 3 succeeded with errors, 4 failed, 5 aborted. Operation 1 = installation.
$lastInstall = $null
$failedAttempts = 0
$latestByUpdate = @{}
$failsByUpdate = @{}
try {
    $searcher = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
    $total = $searcher.GetTotalHistoryCount()
    if ($total -gt 0) {
        $since = (Get-Date).ToUniversalTime().AddDays(-$WindowDays)
        foreach ($entry in $searcher.QueryHistory(0, [Math]::Min($total, 500))) {
            if ($entry.Operation -ne 1) { continue }
            $when = $entry.Date  # UTC
            if ($entry.ResultCode -in 2, 3) {
                if ($null -eq $lastInstall -or $when -gt $lastInstall) { $lastInstall = $when }
            }
            if ($when -lt $since) { continue }
            $id = $entry.UpdateIdentity.UpdateID
            if ($entry.ResultCode -in 4, 5) {
                $failedAttempts++
                $failsByUpdate[$id] = 1 + [int]$failsByUpdate[$id]
            }
            if (-not $latestByUpdate.ContainsKey($id) -or $when -gt $latestByUpdate[$id].Date) {
                $latestByUpdate[$id] = $entry
            }
        }
    }
} catch {
    # Windows Update history unreadable: leave these outputs empty (the portal shows "not collected").
    $failedAttempts = $null
}

$failing = @()
foreach ($entry in ($latestByUpdate.Values | Where-Object { $_.ResultCode -in 4, 5 } | Sort-Object Date -Descending |
        Select-Object -First $MaxFailing)) {
    $kb = if ($entry.Title -match '\b(KB\d{5,8})\b') { $Matches[1] } else { '-' }
    $code = if ($entry.HResult -ne 0) { '0x{0:X8}' -f ($entry.HResult -band 0xFFFFFFFFL) } else { 'aborted' }
    # at|KB|code|failed attempts of this update in the window (the portal alerts when an update fails twice)
    $attempts = [int]$failsByUpdate[$entry.UpdateIdentity.UpdateID]
    $failing += '{0}|{1}|{2}|{3}' -f (ConvertTo-PortalTime $entry.Date), $kb, $code, $attempts
}

Set-PortalOutput 'PatchStateVersion' $Version
Set-PortalOutput 'RebootPending' $(if ($rebootPending) { 'Yes' } else { 'No' })
Set-PortalOutput 'RebootReasons' ($reasons -join ',')
Set-PortalOutput 'LastInstallAt' $(if ($lastInstall) { ConvertTo-PortalTime $lastInstall } else { '' })
Set-PortalOutput 'FailedAttempts30d' $(if ($null -ne $failedAttempts) { [string]$failedAttempts } else { '' })
Set-PortalOutput 'FailingUpdates' ($failing -join ';')
