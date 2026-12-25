"""Safety allowlists protecting essential Windows OS, security, and driver processes."""

from __future__ import annotations

import re

# Core Windows OS processes that must NEVER be classified as unnecessary.
_ESSENTIAL_OS_EXACT: frozenset[str] = frozenset(
    {
        "system",
        "system idle process",
        "registry",
        "memory compression",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "services.exe",
        "lsass.exe",
        "lsaiso.exe",
        "svchost.exe",
        "fontdrvhost.exe",
        "dwm.exe",
        "explorer.exe",
        "taskhostw.exe",
        "sihost.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "runtimebroker.exe",
        "applicationframehost.exe",
        "audiodg.exe",
        "ctfmon.exe",
        "conhost.exe",
        "dllhost.exe",
        "spoolsv.exe",
        "wmiprvse.exe",
        "wlanext.exe",
        "dashost.exe",
        "lsm.exe",
        "tiworker.exe",
        "trustedinstaller.exe",
        "desktop.ini",
        "thumbs.db",
    }
)

_SECURITY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(msmpeng|mpcmdrun|nissrv|securityhealth|windefend|smartscreen|defender)", re.I),
    re.compile(r"(crowdstrike|csfalcon|sentinel|bitdefender|kaspersky|norton|mcafee|avast|avg|malwarebytes|eset|sophos)", re.I),
    re.compile(r"(windows security|firewall|antivirus|anti-malware)", re.I),
)

_DRIVER_HARDWARE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(igfx|intel|ipf|jhi_service|oneapp\.igcc)", re.I),
    re.compile(r"^(nvcontainer|nvdisplay|nvidia|nvtelemetry)", re.I),
    re.compile(r"^(amd|radeon|atiesrxx|atieclxx)", re.I),
    re.compile(r"^(rtk|realtek|rax|dolby|nahimic|waves|synaptics|elan|hid)", re.I),
    re.compile(r"(chipset|thermal|bluetooth|audio driver|graphics driver|touchpad|hotkey|bios|firmware)", re.I),
)

# Commonly optional startup categories (always framed for user review, never auto-disabled).
_OPTIONAL_STARTUP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(update|updater|helper|launcher|tray|cloud|sync|onedrive|dropbox|googledrive)", re.I),
    re.compile(r"(discord|slack|teams|zoom|skype|spotify|steam|epic|origin|ubisoft|battle\.net)", re.I),
    re.compile(r"(adobe|acrobat|creative cloud|ccxprocess|cortana|copilot|edge.*auto)", re.I),
)


def classify_process(name: str | None) -> str:
    """Classify a process as essential_os, security, driver_hardware, or user_application."""
    normalized = (name or "").strip().lower()
    if not normalized or normalized == "<unknown>":
        return "unknown"
    if normalized in _ESSENTIAL_OS_EXACT:
        return "essential_os"
    if any(pattern.search(normalized) for pattern in _SECURITY_PATTERNS):
        return "security"
    if any(pattern.search(normalized) for pattern in _DRIVER_HARDWARE_PATTERNS):
        return "driver_hardware"
    return "user_application"


def is_protected_process(name: str | None) -> bool:
    """Return True when a process must never be recommended for termination or flagged unnecessary."""
    return classify_process(name) in {"essential_os", "security", "driver_hardware"}


def classify_startup_app(name: str | None, source: str | None = None) -> str:
    """Classify a startup entry conservatively for read-only review."""
    normalized = (name or "").strip().lower()
    if not normalized:
        return "unknown"
    if normalized in _ESSENTIAL_OS_EXACT:
        return "essential_os"
    if any(pattern.search(normalized) for pattern in _SECURITY_PATTERNS):
        return "security"
    if any(pattern.search(normalized) for pattern in _DRIVER_HARDWARE_PATTERNS):
        return "driver_hardware"
    if any(pattern.search(normalized) for pattern in _OPTIONAL_STARTUP_PATTERNS):
        return "review_optional"
    return "user_review"


def is_protected_startup(name: str | None, source: str | None = None) -> bool:
    """Return True when a startup item belongs to Windows core, security, or hardware drivers."""
    return classify_startup_app(name, source) in {"essential_os", "security", "driver_hardware"}
