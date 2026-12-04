"""PAT-01: the starting cause library (spec §8.2, §12): common Windows Update and system error codes.

"meaning" is the documented meaning of the code (Microsoft's Windows Update error reference, the common Windows Update
errors article, the system error codes and the WinINet error list; each row records which). "likely_cause" and "fix"
are general guidance, not vendor statements; administrators can edit every row. The seed runs once (migration
patching 0005) and only adds codes that are missing, so it never overwrites an administrator's edit.
"""

from __future__ import annotations

import re
from typing import Any

WU = "https://learn.microsoft.com/en-us/windows/deployment/update/windows-update-error-reference"
COMMON = (
    "https://learn.microsoft.com/en-us/troubleshoot/windows-client/installing-updates-features-roles/"
    "common-windows-update-errors"
)
SYS = "https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes"
WININET = "https://learn.microsoft.com/en-us/windows/win32/wininet/wininet-errors"

_RESET = "Reset the Windows Update components (stop the services, rename SoftwareDistribution and catroot2) and retry."
_REPAIR = "Run DISM /Online /Cleanup-Image /RestoreHealth, then sfc /scannow, and retry the update."
_NETWORK = "Check DNS, proxy and firewall rules for the Microsoft Update or WSUS endpoints, then retry."

SEED: list[dict[str, str]] = [
    {
        "code": "0x80070643",
        "meaning": "ERROR_INSTALL_FAILURE: fatal error during installation.",
        "likely_cause": "The installer of the update failed; common with .NET Framework updates, Defender platform "
        "updates and Windows Recovery Environment updates when the recovery partition is too small.",
        "fix": "Check the update's known issues; repair .NET Framework, or resize the recovery partition for WinRE "
        "updates, then retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x800f0922",
        "meaning": "CBS_E_INSTALLERS_FAILED: processing of advanced installers and generic commands failed.",
        "likely_cause": "Often the System Reserved partition is too small, or the device could not "
        "reach the update servers (VPN, proxy) while installing.",
        "fix": "Free space on the System Reserved partition and check the connection to the update servers, then "
        "retry.",
        "reference_url": COMMON,
    },
    {
        "code": "0x800f081f",
        "meaning": "CBS_E_SOURCE_MISSING: the source for the package or file was not found.",
        "likely_cause": "Component store corruption, or a feature (such as .NET Framework 3.5) whose source files are "
        "not available.",
        "fix": _REPAIR,
        "reference_url": COMMON,
    },
    {
        "code": "0x800f0831",
        "meaning": "CBS_E_STORE_CORRUPTION: the manifest of a previous update is missing.",
        "likely_cause": "A prerequisite update was not installed or its files are missing from the component store.",
        "fix": "Install the missing prerequisite (servicing stack) update, or run DISM /RestoreHealth, then retry.",
        "reference_url": COMMON,
    },
    {
        "code": "0x80073712",
        "meaning": "ERROR_SXS_COMPONENT_STORE_CORRUPT: the component store is in an inconsistent state.",
        "likely_cause": "Damaged or missing files in the component store (WinSxS).",
        "fix": _REPAIR,
        "reference_url": COMMON,
    },
    {
        "code": "0x80070002",
        "meaning": "ERROR_FILE_NOT_FOUND: the system cannot find the file specified.",
        "likely_cause": "Damaged or incomplete files in the Windows Update download cache.",
        "fix": _RESET,
        "reference_url": SYS,
    },
    {
        "code": "0x80070003",
        "meaning": "ERROR_PATH_NOT_FOUND: the system cannot find the path specified.",
        "likely_cause": "Damaged Windows Update download cache or a removed folder.",
        "fix": _RESET,
        "reference_url": SYS,
    },
    {
        "code": "0x80070005",
        "meaning": "E_ACCESSDENIED: access is denied.",
        "likely_cause": "Security software or changed permissions stop the update writing files or registry keys.",
        "fix": "Check antivirus/endpoint protection exclusions and file permissions, then retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x8007000e",
        "meaning": "E_OUTOFMEMORY: not enough memory resources are available.",
        "likely_cause": "The device ran out of memory while installing.",
        "fix": "Restart the device, close heavy applications and retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x80070020",
        "meaning": "ERROR_SHARING_VIOLATION: the file is being used by another process.",
        "likely_cause": "Another program, often antivirus or backup software, held a file open.",
        "fix": "Restart the device and retry; check security and backup software exclusions.",
        "reference_url": SYS,
    },
    {
        "code": "0x80070070",
        "meaning": "ERROR_DISK_FULL: there is not enough space on the disk.",
        "likely_cause": "Too little free space on the system drive to download or install the update.",
        "fix": "Free space on the system drive (Disk Cleanup, old update files), then retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x80070422",
        "meaning": "ERROR_SERVICE_DISABLED: the service cannot be started because it is disabled.",
        "likely_cause": "The Windows Update service (or a service it depends on) is disabled.",
        "fix": "Set the Windows Update and BITS services to Manual or Automatic and retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x8007045b",
        "meaning": "ERROR_SHUTDOWN_IN_PROGRESS: a system shutdown is in progress.",
        "likely_cause": "The device was restarting or shutting down during the installation.",
        "fix": "Retry after the device is back online.",
        "reference_url": SYS,
    },
    {
        "code": "0x800705b4",
        "meaning": "ERROR_TIMEOUT: this operation returned because the timeout period expired.",
        "likely_cause": "A slow download or installation exceeded its time limit.",
        "fix": "Check network speed and the update source, then retry.",
        "reference_url": SYS,
    },
    {
        "code": "0x80070bc2",
        "meaning": "ERROR_SUCCESS_REBOOT_REQUIRED: the operation is successful; changes take effect after a restart.",
        "likely_cause": "Not a failure: the update needs a restart to finish.",
        "fix": "Restart the device in a maintenance window.",
        "reference_url": SYS,
    },
    {
        "code": "0x80070bc9",
        "meaning": "ERROR_FAIL_REBOOT_REQUIRED: the operation failed because a restart is required.",
        "likely_cause": "A previous installation is waiting for a restart.",
        "fix": "Restart the device, then retry the update.",
        "reference_url": SYS,
    },
    {
        "code": "0x8024000b",
        "meaning": "WU_E_CALL_CANCELLED: the operation was cancelled.",
        "likely_cause": "The installation was cancelled by a user, a policy or a shutdown.",
        "fix": "Retry; check that maintenance windows leave enough time.",
        "reference_url": WU,
    },
    {
        "code": "0x80240017",
        "meaning": "WU_E_NOT_APPLICABLE: the operation is not applicable to this computer.",
        "likely_cause": "The update does not apply (wrong edition, architecture or already superseded).",
        "fix": "Check the update's applicability; approve the correct update for this OS.",
        "reference_url": WU,
    },
    {
        "code": "0x80240022",
        "meaning": "WU_E_ALL_UPDATES_FAILED: the operation failed for all the updates.",
        "likely_cause": "A shared problem (disk space, services, download cache) stopped every update.",
        "fix": "Look at the device's other errors for the shared cause; " + _RESET.lower(),
        "reference_url": WU,
    },
    {
        "code": "0x80240fff",
        "meaning": "WU_E_UNEXPECTED: an operation failed due to reasons not covered by another error code.",
        "likely_cause": "Often a WSUS or update-source configuration problem.",
        "fix": "Check the update source configuration and the device's WindowsUpdate log.",
        "reference_url": WU,
    },
    {
        "code": "0x8024200d",
        "meaning": "WU_E_UH_NEEDANOTHERDOWNLOAD: the update handler needs more content downloaded.",
        "likely_cause": "The download was incomplete (express or delta content missing).",
        "fix": "Retry; if it repeats, reset the Windows Update components.",
        "reference_url": WU,
    },
    {
        "code": "0x80246007",
        "meaning": "WU_E_DM_NOTDOWNLOADED: the update has not been downloaded.",
        "likely_cause": "The download did not finish before the installation started.",
        "fix": "Check the connection to the update source and retry.",
        "reference_url": WU,
    },
    {
        "code": "0x80246008",
        "meaning": "WU_E_DM_BITSTRANSFERERROR: a failure occurred when trying to create a BITS job.",
        "likely_cause": "The Background Intelligent Transfer Service is stopped or damaged.",
        "fix": "Start BITS (Manual or Automatic) and retry.",
        "reference_url": WU,
    },
    {
        "code": "0x8024401c",
        "meaning": "WU_E_PT_HTTP_STATUS_REQUEST_TIMEOUT: the server timed out waiting for the request (HTTP 408).",
        "likely_cause": "A slow or overloaded update server or proxy.",
        "fix": _NETWORK,
        "reference_url": WU,
    },
    {
        "code": "0x80244022",
        "meaning": "WU_E_PT_HTTP_STATUS_SERVICE_UNAVAIL: the service is temporarily overloaded (HTTP 503).",
        "likely_cause": "The update server (often WSUS) is overloaded or its application pool stopped.",
        "fix": "Check the update server's health and retry later.",
        "reference_url": WU,
    },
    {
        "code": "0x8024402c",
        "meaning": "WU_E_PT_WINHTTP_NAME_NOT_RESOLVED: the proxy or target server name cannot be resolved.",
        "likely_cause": "DNS or proxy settings stop the device from finding the update server.",
        "fix": _NETWORK,
        "reference_url": WU,
    },
    {
        "code": "0x80240438",
        "meaning": "WU_E_PT_ENDPOINT_UNREACHABLE: there is no route or network connectivity to the endpoint.",
        "likely_cause": "A firewall, proxy or missing network route blocks the update endpoint.",
        "fix": _NETWORK,
        "reference_url": WU,
    },
    {
        "code": "0x80072efd",
        "meaning": "ERROR_INTERNET_CANNOT_CONNECT: the attempt to connect to the server failed.",
        "likely_cause": "A firewall or proxy blocks the connection to the update server.",
        "fix": _NETWORK,
        "reference_url": WININET,
    },
    {
        "code": "0x80072ee2",
        "meaning": "ERROR_INTERNET_TIMEOUT: the request has timed out.",
        "likely_cause": "A slow or blocked connection to the update server.",
        "fix": _NETWORK,
        "reference_url": WININET,
    },
    {
        "code": "0x80072f8f",
        "meaning": "ERROR_INTERNET_SECURE_FAILURE: one or more errors were found in the "
        "certificate sent by the server.",
        "likely_cause": "A wrong system date/time, missing root certificates, or TLS inspection by a proxy.",
        "fix": "Correct the device clock, update root certificates and exclude the update "
        "endpoints from TLS inspection.",
        "reference_url": WININET,
    },
]

_CODE = re.compile(r"^(?:0x)?([0-9a-f]{8})$", re.IGNORECASE)


def normalize_code(raw: str) -> str | None:
    """'0x' + 8 lowercase hex digits, or None when ``raw`` is not such a code."""
    m = _CODE.match((raw or "").strip())
    return f"0x{m.group(1).lower()}" if m else None


def apply(model: Any) -> int:
    """Add the seed codes that are missing; existing rows are never changed. Returns the number of rows added.

    ``model`` is the PatchErrorCause model (the historical one in migrations)."""
    present = set(model.objects.values_list("code", flat=True))
    rows = [model(**row, seeded=True) for row in SEED if row["code"] not in present]
    model.objects.bulk_create(rows)
    return len(rows)
