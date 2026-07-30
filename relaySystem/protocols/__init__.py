"""
relaySystem/protocols/

Protocol-level modules for the Relay Monitor System.

The two modules in this package expose a uniform `decode(payload)` /
`encode(payload)` interface to the rest of the system, so the rest of
the application does not need to know whether a value came from a
Modbus register or an IEC-103 information object.

  * modbus.py  - Modbus RTU register map for PCS-9611
  * iec103.py  - IEC 60870-103 ASDU decoder/encoder
"""

from .modbus import (
    PCS9611_MODBUS_REGISTERS,
    decode_modbus_frame,
    encode_modbus_read_holding,
    encode_modbus_read_input,
)
from .iec103 import (
    PCS9611_IEC103_FUNCTIONS,
    decode_iec103_asdu,
    encode_iec103_general_interrogation,
)

__all__ = [
    'PCS9611_MODBUS_REGISTERS',
    'decode_modbus_frame',
    'encode_modbus_read_holding',
    'encode_modbus_read_input',
    'PCS9611_IEC103_FUNCTIONS',
    'decode_iec103_asdu',
    'encode_iec103_general_interrogation',
]
