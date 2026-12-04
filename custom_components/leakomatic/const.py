"""Constants for the Leakomatic integration."""
from enum import Enum

DOMAIN = "leakomatic"

# Default values
DEFAULT_NAME = "Leakomatic"

# Logging
LOGGER_NAME = "custom_components.leakomatic"

# LEAKOMATIC URLs
START_URL = "https://cloud.leakomatic.com/login"
LOGIN_URL = "https://cloud.leakomatic.com:443/login"
STATUS_URL = "https://cloud.leakomatic.com/devices"
WEBSOCKET_URL = "wss://ws-api.leakomatic.com/cable"

# Message types from the Leakomatic websocket
class MessageType(Enum):
    """Message types from the Leakomatic websocket.
    
    These types represent the various messages that can be received from the
    Leakomatic WebSocket API, including system messages and device updates.
    """
    WELCOME = "welcome"  # Initial connection welcome message
    PING = "ping"  # Keep-alive ping message
    CONFIRM_SUBSCRIPTION = "confirm_subscription"  # Subscription confirmation
    REJECT_SUBSCRIPTION = "reject_subscription"  # Subscription refused by the server
    DISCONNECT = "disconnect"  # Server is closing the connection
    DEVICE_UPDATED = "device_updated"  # General device status update
    ALARM_TRIGGERED = "alarm_triggered"  # Alarm event notification
    CONFIGURATION_ADDED = "configuration_added"  # Configuration change notification    
    QUICK_TEST_UPDATED = "quick_test_updated"  # Quick test status update
    TIGHTNESS_TEST_UPDATED = "tightness_test_updated"  # Tightness test status update
    FLOW_UPDATED = "flow_updated"  # Water flow status update
    FLOW_SENSOR_UPDATED = "flow_sensor_updated"  # Flow sensor status update
    ANALOG_SENSOR_MESSAGE = "analog_sensor_message"  # Analog sensor message
    DEVICE_OFFLINE = "device_offline"  # Device offline notification
    STATUS_MESSAGE = "status_message"  # General status message
    WATER_METER_CALIBRATION_UPDATED = "water_meter_calibration_updated"  # Water meter calibration update    

# Device operating modes
class DeviceMode(Enum):
    """Device operating modes, as numbers in the API.

    Only home, away and pause can be chosen in Home Assistant (see
    SELECTABLE_MODES). Closed (4) is how the integration closes the valve.
    Open (3) is never sent: what it does is unknown, probably the valve held
    open without leak protection. Leakomatic's web app names all six.
    """
    HOME = 0  # Normal operation
    AWAY = 1  # Away mode - stricter flow tests
    PAUSE = 2  # Monitoring paused
    OPEN = 3  # Unknown function - never sent
    CLOSED = 4  # Valve closed without an alarm
    UNKNOWN = 5

    @classmethod
    def from_string(cls, mode_str: str) -> "DeviceMode":
        """The selectable mode (home, away, pause) for a string.

        Raises:
            ValueError: If the string is not a selectable mode.
        """
        mode = cls.__members__.get(mode_str.upper())
        if mode not in SELECTABLE_MODES:
            raise ValueError(f"Invalid mode: {mode_str}. Must be one of: home, away, pause")
        return mode

    @classmethod
    def parse(cls, mode: object) -> "DeviceMode | None":
        """The mode for a numeric value from Leakomatic, or None if missing or unknown."""
        try:
            return cls(int(mode))
        except (TypeError, ValueError):
            return None

    @property
    def option(self) -> str:
        """The name used in Home Assistant (home, away, pause, open, closed, unknown)."""
        return self.name.lower()


# The modes that can be chosen in Home Assistant, in the select's order.
SELECTABLE_MODES = (DeviceMode.HOME, DeviceMode.AWAY, DeviceMode.PAUSE)

# Bit 7 of the device's port_state is set while the valve is closed.
VALVE_CLOSED_BIT = 1 << 7

# How long the valve shows opening/closing while waiting for the device to confirm
VALVE_CONFIRM_TIMEOUT = 30  # seconds

class TestState(Enum):
    """Test sensor states.
    
    These states represent the different conditions of test sensors.
    The string values are used in the Home Assistant UI and are translated
    through the translation files.
    
    This enum is used by various test sensors (flow test, quick test, etc.)
    to represent their common states:
    - CLEAR: Test passed or no issues detected
    - WARNING: Test indicates potential issues
    - ALARM: Test indicates critical issues
    """
    CLEAR = "clear"  # Test passed or no issues detected
    WARNING = "warning"  # Test indicates potential issues
    ALARM = "alarm"  # Test indicates critical issues

class AlarmType(Enum):
    """Alarm types for Leakomatic devices.
    
    These types represent the different kinds of alarms that can be triggered:
    - FLOW_TEST: Flow test alarm (type 0)
    - QUICK_TEST: Quick test alarm (type 1)
    - TIGHTNESS_TEST: Tightness test alarm (type 2)
    """
    FLOW_TEST = "0"  # Flow test alarm
    QUICK_TEST = "1"  # Quick test alarm
    TIGHTNESS_TEST = "2"  # Tightness test alarm

class AlarmLevel(Enum):
    """Alarm levels for Leakomatic devices.
    
    These levels represent the severity of an alarm:
    - CLEAR: No alarm (level 0)
    - WARNING: Warning threshold exceeded (level 1)
    - ALARM: Alarm threshold exceeded (level 2)
    """
    CLEAR = "0"  # No alarm
    WARNING = "1"  # Warning threshold exceeded
    ALARM = "2"  # Alarm threshold exceeded

# HTTP Headers
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Content-Type": "application/x-www-form-urlencoded"
}
XSRF_TOKEN_HEADER = "X-Xsrf-Token"

# WebSocket Headers
WEBSOCKET_HEADERS = {
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "en-US,en;q=0.9,sv;q=0.8",
    "Cache-Control": "no-cache",
    "Host": "ws-api.leakomatic.com",
    "Origin": "https://cloud.leakomatic.com",
    "Pragma": "no-cache",
    "User-Agent": "Mozilla/5.0"
}

# Reconnection Parameters - Multi-Phase Strategy
MAX_QUICK_RETRIES = 10  # Phase 1: Quick retries
INITIAL_RETRY_DELAY = 5  # Start with 5 seconds
MAX_RETRY_DELAY = 3600  # Maximum delay of 1 hour
RETRY_BACKOFF_FACTOR = 2  # Exponential backoff factor

# Phase 2: Medium-term retries (every 6 hours for 24 hours)
MEDIUM_RETRY_INTERVAL = 21600  # 6 hours in seconds
MAX_MEDIUM_RETRIES = 4  # 4 attempts = 24 hours

# Phase 3: Long-term retries (every 12 hours indefinitely)
LONG_RETRY_INTERVAL = 43200  # 12 hours in seconds

# Entities become unavailable when the websocket has been down this long. The
# server's scheduled (nightly) disconnect is reconnected within seconds.
UNAVAILABLE_AFTER_DISCONNECT = 300  # 5 minutes

# The device reports (quick test) every 5 minutes. Online Status turns off
# when nothing has been heard from it for this long: two missed reports.
DEVICE_OFFLINE_AFTER = 900  # 15 minutes

# The server sends every websocket message twice, a few milliseconds apart
# (byte-identical, including its own timestamps). A frame identical to one
# received within this window is dropped.
DUPLICATE_MESSAGE_WINDOW = 5  # seconds

# Stale connection detection: ActionCable pings ~every 3s, so this much total
# silence on an otherwise-open socket means the connection is dead.
STALE_CONNECTION_TIMEOUT = 120  # seconds of total silence -> reconnect

# Error Codes
ERROR_AUTH_TOKEN_MISSING = "auth_token_missing"
ERROR_INVALID_CREDENTIALS = "invalid_credentials"
ERROR_XSRF_TOKEN_MISSING = "xsrf_token_missing"
ERROR_NO_DEVICES_FOUND = "no_devices_found"
ERROR_CANNOT_CONNECT = "cannot_connect"

# HTTP status codes from the login form that mean the credentials were rejected.
# Anything else that is not 200 is treated as a temporary problem.
LOGIN_REJECTED_STATUSES = (401, 403, 422)

# Regex Patterns
XSRF_TOKEN_PATTERN = r'XSRF-TOKEN=([^;]+)'
