#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dump della EEPROM del Chrontel CH7217A via USB Billboard.

Replica la sequenza di "GET VID" di cmd/CH7216.exe (fcn.0043b4d0, fcn.0043b3f0, fcn.0043b640),
estesa a tutto lo spazio 0x0000-0x7FFF (immagine da 32 KiB).

Le scritture vanno SOLO nei registri di comando, MAI nella EEPROM:
  1. A5:F0 <- A5                (entrata in bootloader, poi attesa di 0,5 s)
  2. 04:10 <- 5D 5C 5B 5A       (parola magica)
  3. 07:34 <- 09 0D 07 02       (configurazione)
  per ogni blocco da 32 byte:
  4. 07:38 <- A6 addrH addrL    (indirizzo di lettura)
  5. 07:38 <- A7                (avvio lettura)
  6. lettura di 32 byte da 07:05

Alla fine il chip resta in bootloader: scollegare e ricollegare il dock.

Uso: sudo .venv/bin/python ch7217_dump.py [file_output] [--start 0x0000 --end 0x8000]
"""
import argparse
import sys
import time
import usb.core

PID, VIDS = 0x7217, (0x0639, 0x0000)
T = 5000
BLOCK = 0x20


def find_dev():
    for vid in VIDS:
        d = usb.core.find(idVendor=vid, idProduct=PID)
        if d is not None:
            return d
    return None


def rd(dev, page, reg, n):
    return bytes(dev.ctrl_transfer(0xC0, 0xB0, 0, (page << 8) | reg, n, T))


def wr(dev, page, reg, data):
    # Usata SOLO per i registri di comando elencati nel docstring.
    assert (page, reg) in {(0xA5, 0xF0), (0x04, 0x10), (0x07, 0x34), (0x07, 0x38)}, "registro non consentito"
    n = dev.ctrl_transfer(0x40, 0xA0, 0, (page << 8) | reg, bytes(data), T)
    if n != len(data):
        raise IOError(f"scrittura corta su {page:02x}:{reg:02x}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=f"dumps/eeprom_{time.strftime('%Y%m%d_%H%M%S')}.bin")
    ap.add_argument("--start", type=lambda x: int(x, 0), default=0x0000)
    ap.add_argument("--end", type=lambda x: int(x, 0), default=0x8000)
    a = ap.parse_args()
    assert a.start % BLOCK == 0 and a.end % BLOCK == 0 and 0 <= a.start < a.end <= 0x10000

    dev = find_dev()
    if dev is None:
        sys.exit("Dock non trovato (0639:7217 / 0000:7217).")
    v = rd(dev, 0x50, 0x02, 2)
    print(f"Dock {dev.idVendor:04x}:{dev.idProduct:04x}, firmware {v[0] >> 4:02d}.{v[0] & 15:02d}.{v[1]:02d}")

    # 1. bootloader
    wr(dev, 0xA5, 0xF0, [0xA5])
    time.sleep(0.5)
    try:
        b = rd(dev, 0x50, 0x02, 2)
    except usb.core.USBError:
        # Se il chip si è ri-enumerato, riapro il dispositivo
        time.sleep(1.5)
        dev = find_dev()
        if dev is None:
            sys.exit("Il dock è sparito dopo l'entrata in bootloader: scollegalo e ricollegalo.")
        b = rd(dev, 0x50, 0x02, 2)
    print(f"BootLoader version {b[0] >> 4:02d}.{b[0] & 15:02d}.{b[1]:02d}")

    # 2-3. sblocco + configurazione
    wr(dev, 0x04, 0x10, [0x5D, 0x5C, 0x5B, 0x5A])
    time.sleep(0.01)
    wr(dev, 0x07, 0x34, [0x09, 0x0D, 0x07, 0x02])

    out = bytearray()
    total = (a.end - a.start) // BLOCK
    for i, addr in enumerate(range(a.start, a.end, BLOCK)):
        wr(dev, 0x07, 0x38, [0xA6, addr >> 8, addr & 0xFF])
        time.sleep(0.001)
        wr(dev, 0x07, 0x38, [0xA7])
        time.sleep(0.001)
        out += rd(dev, 0x07, 0x05, BLOCK)
        time.sleep(0.001)
        if i % 64 == 0 or i == total - 1:
            print(f"\r  0x{addr:04x}  {100 * (i + 1) // total:3d}%", end="", flush=True)
    print()

    import os
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "wb") as f:
        f.write(out)
    print(f"Salvati {len(out)} byte in {a.out} (start 0x{a.start:04x})")
    print("Ora scollega e ricollega il dock per uscire dal bootloader.")


if __name__ == "__main__":
    main()
