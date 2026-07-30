"""
relaySystem/protocols/iec103.py

IEC 60870-5-103 protocol support for the NR Electric PCS-9611.

This is a *minimal* IEC-103 codec sufficient for:
  * parsing the spontaneous / cyclic / general-interrogation data
    that the relay sends on its secondary (supervisory) port,
  * encoding a General Interrogation (ASDU 7, COT 9) request,
  * decoding the standard measurement information objects used by
    PCS-9611 (M_AA, M_AN, M_NN, M_ST, M_BO, M_IT, M_IT_TA, M_SP, M_DP).

The full IEC-103 spec is large; the goal here is to give the field
device (Raspberry Pi Pico / Arduino Nano) a small, deterministic
implementation that can be kept in C / MicroPython and that produces
JSON output that the Django server can persist directly.

Reference: IEC 60870-5-103:1997.
"""
import struct
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Common ASDU type identifiers used by the PCS-9611
# ---------------------------------------------------------------------------
ASDU_M_SP_NA_1 = 1    # Single-point information
ASDU_M_DP_NA_1 = 3    # Double-point information
ASDU_M_ST_NA_1 = 5    # Step position
ASDU_M_BO_NA_1 = 7    # Bitstring of 32 bits
ASDU_M_ME_NA_1 = 9    # Measured value, normalised
ASDU_M_ME_NB_1 = 11   # Measured value, scaled
ASDU_M_ME_NC_1 = 13   # Measured value, short floating point
ASDU_M_IT_NA_1 = 15   # Integrated totals
ASDU_M_EP_TA_1 = 17   # Event of protection equipment with time tag
ASDU_M_EP_TD_1 = 18   # Event of protection equipment with relative time
ASDU_M_PS_NA_1 = 20   # Packed single-point information with status
ASDU_M_ME_ND_1 = 21   # Measured value, normalised without quality
ASDU_ASDU_7 = 7       # General Interrogation (control direction)

# Cause of transmission
COT_PERIODIC = 1
COT_SPOONTANEOUS = 3
COT_GENERAL_INTERROGATION = 9
COT_RETURN_INFO_REMOTE = 11

# Some common Function Types (FUN) / Information Numbers (INF)
PCS9611_IEC103_FUNCTIONS = {
    # (fun, inf) -> {"name": ..., "type": "measurement"|"event"|"status", "unit": ...}
    (1, 1):   {"name": "ia",   "type": "measurement", "unit": "A"},
    (1, 2):   {"name": "ib",   "type": "measurement", "unit": "A"},
    (1, 3):   {"name": "ic",   "type": "measurement", "unit": "A"},
    (1, 4):   {"name": "in",   "type": "measurement", "unit": "A"},
    (1, 5):   {"name": "uab",  "type": "measurement", "unit": "kV"},
    (1, 6):   {"name": "ubc",  "type": "measurement", "unit": "kV"},
    (1, 7):   {"name": "uca",  "type": "measurement", "unit": "kV"},
    (1, 8):   {"name": "ua",   "type": "measurement", "unit": "kV"},
    (1, 9):   {"name": "ub",   "type": "measurement", "unit": "kV"},
    (1, 10):  {"name": "uc",   "type": "measurement", "unit": "kV"},
    (1, 100): {"name": "p",    "type": "measurement", "unit": "MW"},
    (1, 101): {"name": "q",    "type": "measurement", "unit": "MVAr"},
    (1, 102): {"name": "s",    "type": "measurement", "unit": "MVA"},
    (1, 103): {"name": "pf",   "type": "measurement", "unit": ""},
    (1, 104): {"name": "freq", "type": "measurement", "unit": "Hz"},
    # Status (FUN=2, INF=n)
    (2, 1):   {"name": "breaker_closed",  "type": "status"},
    (2, 2):   {"name": "breaker_open",    "type": "status"},
    (2, 3):   {"name": "trip_coil_ok",    "type": "status"},
    (2, 4):   {"name": "close_coil_ok",   "type": "status"},
    (2, 5):   {"name": "spring_charged",  "type": "status"},
    (2, 6):   {"name": "sf6_pressure_ok", "type": "status"},
    # Events (FUN=3)
    (3, 1):   {"name": "trip_general",       "type": "event", "severity": "critical"},
    (3, 2):   {"name": "pickup_overcurrent", "type": "event", "severity": "warning"},
    (3, 3):   {"name": "pickup_earth_fault", "type": "event", "severity": "warning"},
    (3, 4):   {"name": "pickup_distance",    "type": "event", "severity": "warning"},
    (3, 5):   {"name": "pickup_differential","type": "event", "severity": "warning"},
}


# ---------------------------------------------------------------------------
# Frame parsing
# ---------------------------------------------------------------------------
def _iec103_crc(frame: bytes) -> int:
    """Compute the IEC-103 checksum (mod-256 sum)."""
    return sum(frame) & 0xFF


def parse_iec103_frame(frame: bytes):
    """
    Parse a complete IEC-103 frame (FT 2 / FT 3 variable-length).

    The frame layout is::

        0x10 | L | L | <L bytes of ASDU> | checksum | 0x16

    Returns a dict with 'link_address', 'cot', 'asdu_type', 'common_addr',
    'fun', 'inf', 'value' and 'raw'.  Raises ValueError on malformed input.
    """
    if len(frame) < 5:
        raise ValueError("Frame too short")
    if frame[0] != 0x10 or frame[-1] != 0x16:
        raise ValueError("Invalid start/stop character")

    length = frame[1]
    if length != frame[2]:
        raise ValueError("Length fields disagree")
    if length < 4:
        raise ValueError("Invalid length")

    asdu = frame[3:3 + length - 2]  # exclude length bytes and checksum
    checksum = frame[3 + length - 2]
    if checksum != _iec103_crc(asdu):
        raise ValueError("Checksum mismatch")

    return decode_iec103_asdu(asdu)


def decode_iec103_asdu(asdu: bytes) -> dict:
    """
    Decode an IEC-103 ASDU (Application Service Data Unit).

    Returns a dictionary with parsed fields.  The actual measurement
    values are converted to engineering units; the raw payload is
    kept under the 'raw' key.
    """
    if len(asdu) < 4:
        raise ValueError("ASDU too short")

    asdu_type = asdu[0]
    # byte 1 = variable structure qualifier (number of objects + sequence)
    # byte 2..3 = cause of transmission (COT) + originator address
    cot = asdu[2] & 0x3F
    common_addr = asdu[3]

    # Information object address: FUN (1 byte) + INF (2 bytes) for IEC-103
    if len(asdu) < 7:
        return {
            "asdu_type": asdu_type,
            "cot": cot,
            "common_addr": common_addr,
            "raw": asdu.hex(),
        }

    fun = asdu[4]
    inf = asdu[5] | (asdu[6] << 8)
    body = asdu[7:]

    info = PCS9611_IEC103_FUNCTIONS.get((fun, inf), {})

    value = _decode_iec103_value(asdu_type, body, info)
    timestamp = _decode_iec103_cp56time(body) if len(body) >= 7 else None

    return {
        "asdu_type": asdu_type,
        "cot": cot,
        "common_addr": common_addr,
        "fun": fun,
        "inf": inf,
        "name": info.get("name"),
        "kind": info.get("type"),
        "value": value,
        "timestamp": timestamp,
        "raw": asdu.hex(),
    }


def _decode_iec103_value(asdu_type: int, body: bytes, info: dict):
    """Decode the value field of an IEC-103 ASDU based on its type."""
    if asdu_type == ASDU_M_SP_NA_1:
        # 1 byte: ON/OFF + quality
        if not body:
            return None
        return bool(body[0] & 0x01)

    if asdu_type == ASDU_M_DP_NA_1:
        # 1 byte: double point (0=indeterminate, 1=off, 2=on, 3=indeterminate)
        if not body:
            return None
        return (body[0] >> 1) & 0x03

    if asdu_type == ASDU_M_ST_NA_1:
        if len(body) < 2:
            return None
        v = (body[0] & 0x7F) | ((body[1] & 0x7F) << 7)
        return v

    if asdu_type == ASDU_M_ME_NC_1:
        # 5 bytes: 32-bit IEEE 754 float + quality
        if len(body) < 5:
            return None
        try:
            return struct.unpack('>f', body[:4])[0]
        except struct.error:
            return None

    if asdu_type == ASDU_M_ME_NA_1:
        if len(body) < 3:
            return None
        return struct.unpack('>h', body[:2])[0] / 32768.0

    if asdu_type == ASDU_M_ME_NB_1:
        if len(body) < 3:
            return None
        return struct.unpack('>h', body[:2])[0]

    if asdu_type == ASDU_M_IT_NA_1:
        if len(body) < 5:
            return None
        return struct.unpack('>i', body[:4])[0]

    if asdu_type == ASDU_M_EP_TA_1:
        # Event of protection equipment + CP56Time (7 bytes) - first byte
        # is the single-point status, then CP56Time2a.
        if not body:
            return None
        return bool(body[0] & 0x01)

    return None


def _decode_iec103_cp56time(body: bytes) -> str:
    """Decode a CP56Time2a timestamp (7 bytes) from the tail of a body."""
    if len(body) < 7:
        return None
    ms = ((body[1] & 0xFF) << 8) | (body[0] & 0xFF)
    minutes = body[2] & 0x3F
    hours = body[3] & 0x1F
    day = body[4] & 0x1F
    month = body[5] & 0x0F
    year = (body[6] & 0x7F) + 2000
    try:
        return datetime(year, month, day, hours, minutes, ms // 1000,
                        (ms % 1000) * 1000).isoformat()
    except (ValueError, OverflowError):
        return None


# ---------------------------------------------------------------------------
# Frame encoding
# ---------------------------------------------------------------------------
def encode_iec103_general_interrogation(link_address: int = 1,
                                         common_addr: int = 1) -> bytes:
    """
    Build a fixed-length General Interrogation command (FT 0) for IEC-103.

    Direction: control (master -> slave)
    COT: 9 (general interrogation)
    FUN: 255, INF: 0  (global GI)
    """
    # ASDU: type=7, vsq=0x81 (1 object, sq=1), cot=9, oa=0,
    #       common_addr, fun=255, inf=0, sco=0x00 (qualifier)
    asdu = bytes([
        ASDU_ASDU_7,           # type id
        0x81,                  # vsq: 1 object, sq=1
        COT_GENERAL_INTERROGATION,
        0,                     # originator address
        common_addr,
        0xFF, 0x00,            # fun=255, inf=0 (global)
        0x20,                  # scan number / qualifier (QOI=20 = global)
    ])
    return _wrap_iec103_frame(link_address, asdu)


def encode_iec103_command(link_address: int, asdu: bytes) -> bytes:
    """Wrap an arbitrary ASDU into a complete IEC-103 frame."""
    return _wrap_iec103_frame(link_address, asdu)


def _wrap_iec103_frame(link_address: int, asdu: bytes) -> bytes:
    """Add the link-layer header + checksum + 0x16 stop char around an ASDU."""
    length = len(asdu) + 4  # length(2) + asdu + checksum(1)
    body = bytes([length, length]) + asdu
    checksum = _iec103_crc(asdu)
    return bytes([0x10, link_address]) + body + bytes([checksum, 0x16])
