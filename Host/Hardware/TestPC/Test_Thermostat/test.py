#Use pytest, failures produce sigrok scope output on uart input
#Pyserial i/o to uart for sending over usb out of pi
#Test 1 is passing regular
#Test 2 is fault injection (jumps/bounds inserted)
#outputs CLI style report 

#todo: get serial ports from pi loop ends, ls -l /dev/serial/by-id/

import pytest
from uart import *
import serial
from pathlib import Path
import os
import time

LOOP_HEADER = 0x02
DEMO_HEADER = 0x01
LOOP_PAYLOAD = 0x67

PICO_PORT = os.environ.get("PICO_PORT") or "/dev/serial/by-id/usb-Raspberry_Pi_Pico_E6614C311B82A631-if00"
STM32_PORT = os.environ.get("STM32_PORT") or "/dev/serial/by-id/usb-STMicroelectronics_STM32_STLink_0669FF564971874967162542-if02"

@pytest.fixture(scope="session", autouse=True)
def verify_ports():
    # Wait for USB CDC enumeration after flashing; reject identical devices.
    deadline = time.monotonic() + 30
    pico, dut = Path(PICO_PORT), Path(STM32_PORT)
    while time.monotonic() < deadline:
        if pico.exists() and dut.exists():
            break
        time.sleep(0.5)
    assert pico.exists() and dut.exists(), f"Serial ports unavailable: {pico}, {dut}"
    assert pico.resolve() != dut.resolve(), "Pico and STM32 ports must differ"


def send_from_pi(header, payload, ser):
    packet = Uart_Packet(header, payload)
    ser.write(packet.to_raw())
    ser.flush()
    print("====SENT====")
    packet.print_packet()


def recv_from_dut(ser):
    raw_packet = ser.read(PACKET_LENGTH_LIMIT)
    assert len(raw_packet) == PACKET_LENGTH_LIMIT, (
        f"Expected {PACKET_LENGTH_LIMIT} bytes, got {raw_packet.hex(' ')}"
    )
    packet = to_obj(bytearray(raw_packet), SECTION_LENGTH_LIMIT)
    print("====RECV====")
    packet.print_packet()
    return packet


def uart_loop(header, payload):
    print("LOOP START")
    # Open the return path before transmitting so a fast echo is not lost.
    with serial.Serial(STM32_PORT, 115200, timeout=2) as dut, \
         serial.Serial(PICO_PORT, 115200, timeout=2, write_timeout=2) as pico:
        time.sleep(0.2)  # Allow USB CDC connection to settle.
        send_from_pi(DEMO_HEADER, STOP_MODEL, pico)
        time.sleep(0.4)
        dut.reset_input_buffer()
        send_from_pi(header, payload, pico)
        packet = recv_from_dut(dut)
    assert packet.header == header
    print("LOOP DONE")
    return packet.payload

# Plant commands and DUT responses share the existing two-byte format.
RISE_MODEL, DROP_MODEL, STOP_MODEL, RESET_MODEL, FAST_RISE_MODEL = range(5)
FAULT, OFF, ON = 1, 2, 3


def _wait_response(dut, expected, allowed, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        packet = recv_from_dut(dut)
        assert packet.header == DEMO_HEADER
        assert packet.payload in allowed, f"Unexpected thermostat state: {packet.payload}"
        if packet.payload == expected:
            assert time.monotonic() <= deadline, "Response arrived after deadline"
            return
    pytest.fail(f"Timed out waiting for thermostat state {expected}")


def _check_pins(analyzer, on, fault):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if (analyzer.read_channel("DUT_ON"), analyzer.read_channel("DUT_FAULT")) == (on, fault):
            return
        time.sleep(0.02)
    pytest.fail(f"GPIO mismatch: expected ON={on}, FAULT={fault}")


def _behavior(fault_test):
    import analyzer
    name = "fault" if fault_test else "regular"
    with serial.Serial(STM32_PORT, 115200, timeout=1) as dut, \
         serial.Serial(PICO_PORT, 115200, timeout=2, write_timeout=2) as pico:
        time.sleep(0.2)
        send_from_pi(DEMO_HEADER, STOP_MODEL, pico)
        time.sleep(0.4)
        dut.reset_input_buffer()
        try:
            analyzer.start_recording(name)
            analyzer.insert_break(name)
            send_from_pi(DEMO_HEADER, RESET_MODEL, pico)
            _wait_response(dut, OFF, {OFF}, 3)
            _check_pins(analyzer, 0, 0)
            send_from_pi(DEMO_HEADER, RISE_MODEL, pico)
            _wait_response(dut, ON, {OFF, ON}, 35)
            _check_pins(analyzer, 1, 0)
            if fault_test:
                send_from_pi(DEMO_HEADER, FAST_RISE_MODEL, pico)
                _wait_response(dut, FAULT, {ON, FAULT}, 3)
                send_from_pi(DEMO_HEADER, STOP_MODEL, pico)
                _check_pins(analyzer, 0, 1)
            else:
                send_from_pi(DEMO_HEADER, DROP_MODEL, pico)
                _wait_response(dut, OFF, {ON, OFF}, 10)
                send_from_pi(DEMO_HEADER, STOP_MODEL, pico)
                _check_pins(analyzer, 0, 0)
        finally:
            try:
                send_from_pi(DEMO_HEADER, STOP_MODEL, pico)
            finally:
                analyzer.stop_recording()
                analyzer.print_analyzer_output()
    return analyzer.get_transitions()


def regular_behavior():
    return _behavior(False)


def fault_behavior():
    return _behavior(True)


def test_uart_loop():
    assert uart_loop(LOOP_HEADER, LOOP_PAYLOAD) == LOOP_PAYLOAD


def test_regular_behavior():
    assert regular_behavior()


def test_fault_behavior():
    assert fault_behavior()
