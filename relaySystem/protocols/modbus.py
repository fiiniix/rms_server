"""
relaySystem/protocols/modbus.py

Modbus RTU protocol support for the NR Electric PCS-9611 numerical
protection relay.

The PCS-9611 is shipped with a documented register map (consult the
"PCS-9611 Communication Protocol Manual" for the authoritative
register layout).  The table below is a representative subset that
covers the most common measurements (currents, voltages, power,
frequency, breaker status, protection flags).  The exact register
addresses may need to be adjusted to match the firmware revision that
is installed in the field.

Register naming follows the convention used by NR Electric:
    0x0xxx = coil        (read/write single bit)
    0x1xxx = discrete input  (read-only single bit)
    0x3xxx = input register  (read-only 16-bit)
    0x4xxx = holding register (read/write 16-bit)
"""
import struct
import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Modbus exception codes
# ---------------------------------------------------------------------------
EXCEPTION_CODES = {
    0x01: "Illegal Function",
    0x02: "Illegal Data Address",
    0x03: "Illegal Data Value",
    0x04: "Slave Device Failure",
    0x05: "Acknowledge",
    0x06: "Slave Device Busy",
    0x08: "Memory Parity Error",
    0x0A: "Gateway Path Unavailable",
    0x0B: "Gateway Target No Response",
}

# Function codes
FUNC_READ_COILS = 0x01
FUNC_READ_DISCRETE_INPUTS = 0x02
FUNC_READ_HOLDING_REGS = 0x03
FUNC_READ_INPUT_REGS = 0x04
FUNC_WRITE_SINGLE_COIL = 0x05
FUNC_WRITE_SINGLE_REG = 0x06
FUNC_WRITE_MULTIPLE_REGS = 0x10


# ---------------------------------------------------------------------------
# Register map (representative subset; adjust to your firmware revision)
# ---------------------------------------------------------------------------
PCS9611_MODBUS_REGISTERS = {
    # ----- Measurements (Input Registers, FC 0x04) -----
    0x0000: {'name': 'ia',        'desc': 'Phase A current (A, primary)',  'type': 'float32', 'unit': 'A'},
    0x0002: {'name': 'ib',        'desc': 'Phase B current (A, primary)',  'type': 'float32', 'unit': 'A'},
    0x0004: {'name': 'ic',        'desc': 'Phase C current (A, primary)',  'type': 'float32', 'unit': 'A'},
    0x0006: {'name': 'in',        'desc': 'Neutral current (A, primary)',  'type': 'float32', 'unit': 'A'},
    0x0008: {'name': 'uab',       'desc': 'Line voltage Uab (kV)',         'type': 'float32', 'unit': 'kV'},
    0x000A: {'name': 'ubc',       'desc': 'Line voltage Ubc (kV)',         'type': 'float32', 'unit': 'kV'},
    0x000C: {'name': 'uca',       'desc': 'Line voltage Uca (kV)',         'type': 'float32', 'unit': 'kV'},
    0x000E: {'name': 'ua',        'desc': 'Phase voltage Uan (kV)',        'type': 'float32', 'unit': 'kV'},
    0x0010: {'name': 'ub',        'desc': 'Phase voltage Ubn (kV)',        'type': 'float32', 'unit': 'kV'},
    0x0012: {'name': 'uc',        'desc': 'Phase voltage Ucn (kV)',        'type': 'float32', 'unit': 'kV'},
    0x0014: {'name': 'p',         'desc': 'Active power (MW)',             'type': 'float32', 'unit': 'MW'},
    0x0016: {'name': 'q',         'desc': 'Reactive power (MVAr)',         'type': 'float32', 'unit': 'MVAr'},
    0x0018: {'name': 's',         'desc': 'Apparent power (MVA)',           'type': 'float32', 'unit': 'MVA'},
    0x001A: {'name': 'pf',        'desc': 'Power factor (-1..+1)',          'type': 'float32', 'unit': ''},
    0x001C: {'name': 'freq',      'desc': 'System frequency (Hz)',         'type': 'float32', 'unit': 'Hz'},
    0x001E: {'name': 'p_demand',  'desc': 'Active power demand (MW)',      'type': 'float32', 'unit': 'MW'},
    0x0020: {'name': 'q_demand',  'desc': 'Reactive power demand (MVAr)',  'type': 'float32', 'unit': 'MVAr'},
    0x0022: {'name': 'kwh_imp',   'desc': 'Active energy import (MWh)',    'type': 'float32', 'unit': 'MWh'},
    0x0024: {'name': 'kwh_exp',   'desc': 'Active energy export (MWh)',    'type': 'float32', 'unit': 'MWh'},
    0x0026: {'name': 'kvarh_imp', 'desc': 'Reactive energy import (MVArh)','type': 'float32', 'unit': 'MVArh'},
    0x0028: {'name': 'kvarh_exp', 'desc': 'Reactive energy export (MVArh)','type': 'float32', 'unit': 'MVArh'},

    # ----- Diagnostics (Input Registers) -----
    0x0100: {'name': 'relay_temp_c', 'desc': 'Relay internal temperature',  'type': 'float32', 'unit': 'C'},
    0x0102: {'name': 'battery_v',    'desc': 'Battery voltage (V)',        'type': 'float32', 'unit': 'V'},

    # ----- Status (Discrete Inputs, FC 0x02) -----
    0x0200: {'name': 'breaker_closed',     'desc': 'Breaker closed',          'type': 'bit'},
    0x0201: {'name': 'breaker_open',       'desc': 'Breaker open',            'type': 'bit'},
    0x0202: {'name': 'trip_coil_ok',       'desc': 'Trip coil healthy',       'type': 'bit'},
    0x0203: {'name': 'close_coil_ok',      'desc': 'Close coil healthy',      'type': 'bit'},
    0x0204: {'name': 'spring_charged',     'desc': 'Spring charged',          'type': 'bit'},
    0x0205: {'name': 'sf6_pressure_ok',    'desc': 'SF6 pressure OK',         'type': 'bit'},
    0x0206: {'name': 'self_test_ok',       'desc': 'Self-test OK',            'type': 'bit'},

    # ----- Protection pickup / trip flags (Discrete Inputs) -----
    0x0300: {'name': 'pickup_overcurrent', 'desc': 'Overcurrent pickup',      'type': 'bit'},
    0x0301: {'name': 'pickup_distance',    'desc': 'Distance (impedance) pickup','type': 'bit'},
    0x0302: {'name': 'pickup_differential','desc': 'Differential pickup',     'type': 'bit'},
    0x0303: {'name': 'pickup_earth_fault', 'desc': 'Earth-fault pickup',      'type': 'bit'},
    0x0304: {'name': 'pickup_undervoltage','desc': 'Under-voltage pickup',    'type': 'bit'},
    0x0305: {'name': 'pickup_overvoltage', 'desc': 'Over-voltage pickup',     'type': 'bit'},
    0x0306: {'name': 'pickup_frequency',   'desc': 'Frequency pickup',        'type': 'bit'},
    0x0307: {'name': 'trip_general',       'desc': 'General trip',            'type': 'bit'},
}


def _decode_value(raw_bytes, value_type):
    """Decode a sequence of bytes into a Python value."""
    if value_type == 'float32':
        if len(raw_bytes) < 4:
            return None
        # PCS-9611 uses big-endian by default
        return struct.unpack('>f', raw_bytes[:4])[0]
    if value_type == 'uint16':
        return struct.unpack('>H', raw_bytes[:2])[0]
    if value_type == 'int16':
        return struct.unpack('>h', raw_bytes[:2])[0]
    if value_type == 'bit':
        return bool(raw_bytes[0] & 0x01)
    return raw_bytes


def decode_modbus_frame(frame: bytes):
    """
    Decode a Modbus RTU response frame.

    Parameters
    ----------
    frame : bytes
        The full response frame received from the slave (including slave
        address, function code, data, and CRC).

    Returns
    -------
    dict
        A dictionary with the following keys::

            {
                'slave_id': int,
                'function': int,
                'is_exception': bool,
                'exception_code': int or None,
                'exception_text': str or None,
                'values': dict   # {register_name: value, ...}
            }
    """
    if len(frame) < 5:
        raise ValueError('Modbus frame too short')

    slave_id = frame[0]
    function = frame[1]

    # Exception response
    if function & 0x80:
        exception_code = frame[2]
        return {
            'slave_id': slave_id,
            'function': function & 0x7F,
            'is_exception': True,
            'exception_code': exception_code,
            'exception_text': EXCEPTION_CODES.get(exception_code, 'Unknown'),
            'values': {},
        }

    values = {}

    if function in (FUNC_READ_HOLDING_REGS, FUNC_READ_INPUT_REGS):
        # PDU = [func, byte_count, data...]
        byte_count = frame[2]
        data = frame[3:3 + byte_count]
        idx = 0
        # Walk through every known register, look for matches
        # We do not know the starting address without context, so we
        # return a raw register list and let the caller map by index.
        values['_raw'] = list(data)
        values['_count'] = byte_count // 2

    elif function in (FUNC_READ_COILS, FUNC_READ_DISCRETE_INPUTS):
        byte_count = frame[2]
        data = frame[3:3 + byte_count]
        # Each bit is a coil/discrete input
        bit_values = []
        for byte in data:
            for i in range(8):
                bit_values.append(bool((byte >> i) & 0x01))
        values['_bits'] = bit_values

    return {
        'slave_id': slave_id,
        'function': function,
        'is_exception': False,
        'exception_code': None,
        'exception_text': None,
        'values': values,
    }


def _crc16_modbus(data: bytes) -> bytes:
    """Compute the Modbus RTU CRC16 (poly 0xA001, little-endian)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return struct.pack('<H', crc)


def encode_modbus_read_holding(slave_id: int, address: int, quantity: int) -> bytes:
    """Encode a Read Holding Registers (FC 0x03) request."""
    pdu = struct.pack('>BHH', FUNC_READ_HOLDING_REGS, address, quantity)
    frame = bytes([slave_id]) + pdu
    return frame + _crc16_modbus(frame)


def encode_modbus_read_input(slave_id: int, address: int, quantity: int) -> bytes:
    """Encode a Read Input Registers (FC 0x04) request."""
    pdu = struct.pack('>BHH', FUNC_READ_INPUT_REGS, address, quantity)
    frame = bytes([slave_id]) + pdu
    return frame + _crc16_modbus(frame)


def decode_register_block(values_raw: list, start_address: int) -> dict:
    """
    Decode a list of register values into a dictionary keyed by
    register name, using the PCS-9611 register map.

    Parameters
    ----------
    values_raw : list[int]
        A flat list of 16-bit register values (big-endian) returned
        by the slave.  Each float32 occupies two consecutive
        registers.
    start_address : int
        The first register address returned by the slave.

    Returns
    -------
    dict
        A mapping ``{register_name: value}``.
    """
    out = {}
    # Build a list of 16-bit words
    words = list(values_raw)

    for address, info in PCS9611_MODBUS_REGISTERS.items():
        if info['type'] == 'bit':
            continue
        offset = address - start_address
        if offset < 0:
            continue
        if info['type'] == 'float32':
            if offset + 1 >= len(words):
                continue
            # float32 = 2 consecutive 16-bit registers, big-endian
            raw_bytes = struct.pack('>HH', words[offset], words[offset + 1])
            out[info['name']] = struct.unpack('>f', raw_bytes)[0]
        elif info['type'] in ('uint16', 'int16'):
            if offset >= len(words):
                continue
            if info['type'] == 'uint16':
                out[info['name']] = words[offset]
            else:
                # interpret as signed
                v = words[offset]
                out[info['name']] = v - 0x10000 if v & 0x8000 else v

    return out


def decode_discrete_block(bits: list, start_address: int) -> dict:
    """Decode a list of discrete input bit values into a name-keyed dict."""
    out = {}
    for address, info in PCS9611_MODBUS_REGISTERS.items():
        if info['type'] != 'bit':
            continue
        offset = address - start_address
        if 0 <= offset < len(bits):
            out[info['name']] = bits[offset]
    return out
