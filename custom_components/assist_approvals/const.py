"""Constants for Assist Approvals."""

from __future__ import annotations

DOMAIN = "assist_approvals"

CONF_ENTITIES = "entities"
CONF_LABELS = "labels"
CONF_APPROVERS = "approvers"
CONF_DEVICES = "devices"
CONF_SELF_APPROVE = "self_approve"
CONF_REQUIRE_UNLOCK = "require_unlock"
CONF_TIMEOUT = "timeout"
DEFAULT_TIMEOUT = 60

EVENT_REQUESTED = f"{DOMAIN}_requested"
EVENT_DECIDED = f"{DOMAIN}_decided"

# Notification action identifiers (mobile_app_notification_action event).
ACTION_APPROVE = "ASSIST_APPROVALS_APPROVE_"
ACTION_REJECT = "ASSIST_APPROVALS_REJECT_"

MAX_PENDING = 5

# Actions the model may propose, per domain: name -> (service domain, service, required feature bit or None).
ACTIONS: dict[str, dict[str, tuple[str, str, int | None]]] = {
    "lock": {"lock": ("lock", "lock", None), "unlock": ("lock", "unlock", None), "open": ("lock", "open", 1)},
    "cover": {
        "open": ("cover", "open_cover", 1),
        "close": ("cover", "close_cover", 2),
        "stop": ("cover", "stop_cover", 8),
    },
    "alarm_control_panel": {
        "arm_home": ("alarm_control_panel", "alarm_arm_home", 1),
        "arm_away": ("alarm_control_panel", "alarm_arm_away", 2),
        "arm_night": ("alarm_control_panel", "alarm_arm_night", 4),
        "disarm": ("alarm_control_panel", "alarm_disarm", None),
    },
    "valve": {"open": ("valve", "open_valve", 1), "close": ("valve", "close_valve", 2)},
    "script": {"run": ("script", "turn_on", None)},
    "button": {"press": ("button", "press", None)},
    "switch": {"turn_on": ("switch", "turn_on", None), "turn_off": ("switch", "turn_off", None)},
    "input_boolean": {
        "turn_on": ("input_boolean", "turn_on", None),
        "turn_off": ("input_boolean", "turn_off", None),
    },
    "light": {"turn_on": ("light", "turn_on", None), "turn_off": ("light", "turn_off", None)},
    "siren": {"turn_on": ("siren", "turn_on", None), "turn_off": ("siren", "turn_off", None)},
}

ACTION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "lock": "lock", "unlock": "unlock", "open": "open", "close": "close", "stop": "stop",
        "arm_home": "arm (home)", "arm_away": "arm (away)", "arm_night": "arm (night)", "disarm": "disarm",
        "run": "run", "press": "press", "turn_on": "turn on", "turn_off": "turn off",
    },
    "pl": {
        "lock": "zamknąć na zamek", "unlock": "otworzyć zamek", "open": "otworzyć", "close": "zamknąć",
        "stop": "zatrzymać", "arm_home": "uzbroić (w domu)", "arm_away": "uzbroić (poza domem)",
        "arm_night": "uzbroić (noc)", "disarm": "rozbroić", "run": "uruchomić", "press": "nacisnąć",
        "turn_on": "włączyć", "turn_off": "wyłączyć",
    },
}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Approval needed",
        "ask": "{requester}: {device}: {action}?{reason} Expires in {seconds} s.",
        "reason": " ({reason})",
        "approve": "Approve",
        "reject": "Reject",
        "approved": "Approved by {who}: {device}: {action}. Done.",
        "failed": "Approved by {who}: {device}: {action}. Failed: {error}",
        "rejected": "Rejected by {who}: {device}: {action}. Nothing was done.",
        "speaker": "Voice assistant",
        "assistant": "Assistant",
        "log_requested": "{requester} asks: {action}{reason}",
        "log_approved": "approved ({who}, {via}): {action}, done",
        "log_failed": "approved ({who}): {action}, failed: {error}",
        "log_rejected": "rejected ({who}, {via}): {action}",
        "log_expired": "expired without approval: {action}",
        "via_phone": "phone {phone}",
        "via_action": "action",
    },
    "pl": {
        "title": "Prośba o zgodę",
        "ask": "{requester}: {device}: {action}?{reason} Wygasa za {seconds} s.",
        "reason": " ({reason})",
        "approve": "Zatwierdź",
        "reject": "Odrzuć",
        "approved": "Zatwierdzone ({who}): {device}: {action}. Wykonane.",
        "failed": "Zatwierdzone ({who}): {device}: {action}. Nie udało się: {error}",
        "rejected": "Odrzucone ({who}): {device}: {action}. Nic nie zrobiono.",
        "speaker": "Głośnik",
        "assistant": "Asystent",
        "log_requested": "{requester} prosi: {action}{reason}",
        "log_approved": "zatwierdzone ({who}, {via}): {action}, wykonane",
        "log_failed": "zatwierdzone ({who}): {action}, błąd: {error}",
        "log_rejected": "odrzucone ({who}, {via}): {action}",
        "log_expired": "wygasło bez zgody: {action}",
        "via_phone": "telefon {phone}",
        "via_action": "akcja",
    },
}
