import pytest

PACKET_LENGTH_LIMIT = 2
SECTION_LENGTH_LIMIT = 1
LOOP_HEADER = 0x02
DEMO_HEADER = 0x01
LOOP_PAYLOAD = 0x67


class Uart_Packet:
    def __init__(self, header, payload):
        self.header = header
        self.payload = payload
        self.packet_length_limit = PACKET_LENGTH_LIMIT
        self.section_length_limit = SECTION_LENGTH_LIMIT
        self.valid_headers = [LOOP_HEADER, DEMO_HEADER]
        
    def validate_packet(self):
        if self.header not in self.valid_headers:
            print("ERRORCODE 1:Not a valid header")
            return 1
        payload_len = max(1, (self.payload.bit_length() + 7) // 8)
        header_len = max(1, (self.header.bit_length() + 7) // 8)
        if payload_len + header_len > self.packet_length_limit:
            print("ERRORCODE 2:Packet length overflow")
            return 2
        if header_len > self.section_length_limit or payload_len > self.section_length_limit:
            print("ERRORCODE 3:Section overflow")
            return 3
        return 0
    def to_raw(self):
        buf = bytearray()  
        # Pack a 2-byte packet (little-endian)
        buf.extend(self.header.to_bytes(SECTION_LENGTH_LIMIT, byteorder="little", signed=False))
        buf.extend(self.payload.to_bytes(SECTION_LENGTH_LIMIT, byteorder="little", signed=False))
        
        return buf    

    def print_packet(self):
        print(f"Header: {self.header}")
        print(f"Payload: {self.payload}")
        print(f"Raw: {self.to_raw()}")

def to_obj(raw_packet, section_length):
    header_bytes = raw_packet[0:section_length]
    payload_bytes = raw_packet[section_length : section_length * 2]
    header = int.from_bytes(header_bytes, byteorder="little", signed=False)
    payload = int.from_bytes(payload_bytes, byteorder="little", signed=False)

    return Uart_Packet(header, payload)       

############################################tests############################################################

obj = Uart_Packet(LOOP_HEADER, LOOP_PAYLOAD)
def test_validate():
    print(f"Returncode: {obj.validate_packet()}")
    assert obj.validate_packet() == 0
def test_raw():
    raw_packet = obj.to_raw()
    #in hex 02, 0x67 = letter g = 103
    print(f"w/o hex: {raw_packet}")
    print(f"with hex: {raw_packet.hex(" ")}")
    assert raw_packet.hex(" ") == "02 67"
def test_print():
    obj.print_packet()
def test_obj():
    raw_packet = obj.to_raw()
    packet = to_obj(raw_packet, SECTION_LENGTH_LIMIT)
    print(type(packet))
    packet.print_packet()
    assert type(packet) is Uart_Packet
