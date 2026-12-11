"""Wake-on-LAN magic packet (standard library only) for the home server."""

from __future__ import annotations

import re
import socket

MAC = re.compile(r"^[0-9a-fA-F]{12}$")


def magic_packet(mac: str) -> bytes:
    hexmac = mac.replace(":", "").replace("-", "")
    if not MAC.match(hexmac):
        raise ValueError("The home server's network card (MAC) address in Settings looks wrong")
    return bytes.fromhex("ff" * 6 + hexmac * 16)


def wake(mac: str, broadcast: str) -> int:
    """Send the packet to the LAN broadcast and the global broadcast, ports 7 and 9. Returns copies sent."""
    packet = magic_packet(mac)
    sent = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for addr in dict.fromkeys((broadcast, "255.255.255.255")):
            for port in (7, 9):
                try:
                    s.sendto(packet, (addr, port))
                    sent += 1
                except OSError:
                    continue
    return sent
