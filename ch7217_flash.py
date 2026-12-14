#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Flasher Linux per Chrontel CH7217A (dock JSAUX HB0603) via USB Billboard.

Replica "FW UPDATE" di cmd/CH7216.exe (fcn.0043b970 / fcn.0043b0a0 / fcn.0043b260):
  bootloader A5:F0<-A5 (0,5 s) -> 04:10<-5D5C5B5A -> 07:34<-090D0702
  per ogni blocco da 32 byte, ESCLUSI 0x7200-0x7FDF:  07:38 <- A6 addrH addrL + 32 byte, poi 5 ms
L'area 0x7200-0x7FDF (descrittori/VID + chiavi HDCP) non viene MAI scritta.

Protezioni aggiuntive rispetto al tool originale:
  * senza --write fa solo un dry-run (dump + confronto, nessuna scrittura EEPROM)
  * dump completo di backup prima di scrivere (dumps/pre_flash_*.bin)
  * blocco se l'area chiavi sul device differisce dal backup di riferimento
  * dopo la scrittura: dump completo, verifica dell'area scritta = IMG e dell'area protetta = invariata

Uso: sudo .venv/bin/python ch7217_flash.py --read                     (solo lettura, nessuna scrittura)
     sudo .venv/bin/python ch7217_flash.py firmware/XXX.IMG            (dry-run)
     sudo .venv/bin/python ch7217_flash.py firmware/XXX.IMG --write    (flash)
Alla fine scollegare e ricollegare il dock (il chip resta in bootloader).
"""
import argparse
import hashlib
import os
import sys
import time
import usb.core

HERE = os.path.dirname(os.path.abspath(__file__))
PID, VIDS = 0x7217, (0x0639, 0x0000)
T = 5000
BLOCK = 0x20
SIZE = 0x8000
PROT_LO, PROT_HI = 0x7200, 0x7FE0            # [lo, hi) mai scritto
KEYS_LO, KEYS_HI = 0x7800, 0x7F60
KEYS_REF = os.path.join(HERE, "dumps", "area_0x7800_0x7f5f_CHIAVI.bin")
ALLOWED = {(0xA5, 0xF0): {1}, (0x04, 0x10): {4}, (0x07, 0x34): {4}, (0x07, 0x38): {1, 3, 35}}


def find_dev():
    for vid in VIDS:
        d = usb.core.find(idVendor=vid, idProduct=PID)
        if d is not None:
            return d
    return None


def rd(dev, page, reg, n):
    return bytes(dev.ctrl_transfer(0xC0, 0xB0, 0, (page << 8) | reg, n, T))


def wr(dev, page, reg, data):
    data = bytes(data)
    assert len(data) in ALLOWED.get((page, reg), ()), f"scrittura non consentita {page:02x}:{reg:02x} len {len(data)}"
    n = dev.ctrl_transfer(0x40, 0xA0, 0, (page << 8) | reg, data, T)
    if n != len(data):
        raise IOError(f"scrittura corta {page:02x}:{reg:02x}: {n}/{len(data)}")


def bos_info(dev):
    """Legge il BOS descriptor (standard GET_DESCRIPTOR, type 0x0F) e decodifica Billboard."""
    try:
        hdr = bytes(dev.ctrl_transfer(0x80, 6, 0x0F00, 0, 5, T))
        total = hdr[2] | (hdr[3] << 8)
        bos = bytes(dev.ctrl_transfer(0x80, 6, 0x0F00, 0, total, T))
    except usb.core.USBError as e:
        return [f"BOS non leggibile: {e}"]
    out, i = [], 5
    while i + 3 <= len(bos):
        ln, cap = bos[i], bos[i + 2]
        body = bos[i:i + ln]
        if cap == 0x0D and ln >= 44:      # Billboard capability
            n_alt = body[4]
            cfg = int.from_bytes(body[8:40], "little")
            out.append(f"Billboard: {n_alt} alternate mode, preferred={body[5]}, VCONN={body[6:8].hex()}")
            for k in range(n_alt):
                o = 44 + 4 * k
                if o + 4 > len(body):
                    break
                svid = body[o] | (body[o + 1] << 8)
                state = (cfg >> (2 * k)) & 3
                st = {0: "errore non specificato", 1: "non tentato / uscito", 2: "tentato ma fallito", 3: "configurato OK"}[state]
                out.append(f"  alt mode {k}: SVID=0x{svid:04x}"
                           f"{' (DisplayPort)' if svid == 0xFF01 else ''} index={body[o + 2]} -> {st}")
        elif cap == 0x0F and ln >= 8:     # Billboard AltMode capability (BB 1.2)
            out.append(f"Billboard AltMode: index={body[3]} VDO=0x{int.from_bytes(body[4:8], 'little'):08x}")
        elif cap == 0x02:
            out.append("USB 2.0 Extension")
        elif cap == 0x04:
            out.append(f"Container ID: {body[4:20].hex()}")
        else:
            out.append(f"capability 0x{cap:02x} ({ln} byte): {body[3:].hex()}")
        i += max(ln, 1)
    return out


def show_info(dev):
    """Solo lettura: descrittori, BOS/Billboard, versione firmware (0x50:02/03)."""
    import usb.util

    def s(idx):
        try:
            return usb.util.get_string(dev, idx) if idx else "-"
        except (usb.core.USBError, ValueError):
            return "?"

    print(f"Dispositivo   : {dev.idVendor:04x}:{dev.idProduct:04x}  bus {dev.bus} addr {dev.address}")
    print(f"Stringhe      : {s(dev.iManufacturer)} / {s(dev.iProduct)} / {s(dev.iSerialNumber)}")
    print(f"bcdDevice     : {dev.bcdDevice >> 8:02x}.{dev.bcdDevice & 0xFF:02x}   bcdUSB {dev.bcdUSB:04x}")
    if dev.idVendor == 0:
        print("ATTENZIONE    : Vendor ID 0x0000 (vedi VID UPDATE nel tool Windows)")
    for line in bos_info(dev):
        print("BOS           :", line)
    v = rd(dev, 0x50, 0x02, 2)
    print(f"Registri 0x50 : [02]=0x{v[0]:02x} [03]=0x{v[1]:02x}")
    print(f"Application Firmware Version: {v[0] >> 4:02d}.{v[0] & 15:02d}.{v[1]:02d}")
    if v in (b"\x1f\x34", b"\x00\x00"):   # 01.15.52 / 00.00.00 = bootloader
        print("NOTA          : sembra in bootloader: scollega e ricollega il dock")


def enter_bootloader(dev):
    wr(dev, 0xA5, 0xF0, [0xA5])
    time.sleep(0.5)
    try:
        b = rd(dev, 0x50, 0x02, 2)
    except usb.core.USBError:
        time.sleep(1.5)
        dev = find_dev()
        if dev is None:
            sys.exit("Il dock è sparito dopo l'entrata in bootloader: scollegalo e ricollegalo.")
        b = rd(dev, 0x50, 0x02, 2)
    print(f"  bootloader {b[0] >> 4:02d}.{b[0] & 15:02d}.{b[1]:02d}")
    wr(dev, 0x04, 0x10, [0x5D, 0x5C, 0x5B, 0x5A])
    time.sleep(0.005)
    wr(dev, 0x07, 0x34, [0x09, 0x0D, 0x07, 0x02])
    return dev


def read_block(dev, addr):
    wr(dev, 0x07, 0x38, [0xA6, addr >> 8, addr & 0xFF])
    time.sleep(0.0003)
    wr(dev, 0x07, 0x38, [0xA7])
    time.sleep(0.0003)
    data = rd(dev, 0x07, 0x05, BLOCK)
    time.sleep(0.0005)
    return data


def dump(dev, label):
    out = bytearray()
    for addr in range(0, SIZE, BLOCK):
        out += read_block(dev, addr)
        if addr % 0x1000 == 0:
            print(f"\r  {label}: 0x{addr:04x}", end="", flush=True)
    print(f"\r  {label}: completato ({len(out)} byte)")
    return bytes(out)


def save(data, name):
    p = os.path.join(HERE, "dumps", name)
    with open(p, "wb") as f:
        f.write(data)
    os.chmod(p, 0o444)
    print(f"  salvato {p}  sha256 {hashlib.sha256(data).hexdigest()[:16]}…")
    return p


def writable(addr):
    return not (PROT_LO <= addr < PROT_HI)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("img", nargs="?")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--read", action="store_true", help="solo lettura di info/versione ed esce")
    g.add_argument("--write", action="store_true", help="scrive davvero (altrimenti dry-run)")
    a = ap.parse_args()

    if a.read:
        dev = find_dev()
        if dev is None:
            sys.exit("Dock non trovato (0639:7217 / 0000:7217). Collegalo dalla porta USB-C PD.")
        show_info(dev)
        return
    if not a.img:
        ap.error("serve il file IMG (oppure --read)")

    img = open(a.img, "rb").read()
    if len(img) != SIZE:
        sys.exit(f"IMG di {len(img)} byte, attesi {SIZE}")
    if b"CH7217" not in img or b"\x12\x01\x01\x02\x11\x00\x00\x40\x39\x06\x17\x72" not in img:
        sys.exit("IMG non sembra un firmware CH7217 (mancano stringa/descrittore)")
    ver = img.find(b"\x12\x01\x01\x02\x11\x00\x00\x40\x39\x06\x17\x72")
    print(f"IMG {os.path.basename(a.img)}: bcdDevice {img[ver + 13]:02x}.{img[ver + 12]:02x}")
    keys_ref = open(KEYS_REF, "rb").read()

    dev = find_dev()
    if dev is None:
        sys.exit("Dock non trovato.")
    v = rd(dev, 0x50, 0x02, 2)
    print(f"Dock {dev.idVendor:04x}:{dev.idProduct:04x}, versione attuale {v[0] >> 4:02d}.{v[0] & 15:02d}.{v[1]:02d}")

    print("1) bootloader + dump di backup")
    dev = enter_bootloader(dev)
    pre = dump(dev, "dump pre")
    ts = time.strftime("%Y%m%d_%H%M%S")
    save(pre, f"pre_flash_{ts}.bin")
    if pre[KEYS_LO:KEYS_HI] != keys_ref:
        sys.exit("STOP: l'area chiavi sul device differisce dal backup di riferimento. Nessuna scrittura.")
    print("  area chiavi = backup di riferimento: OK")

    blocks = [x for x in range(0, SIZE, BLOCK) if writable(x)]
    diff = [x for x in blocks if pre[x:x + BLOCK] != img[x:x + BLOCK]]
    print(f"  blocchi da scrivere: {len(blocks)}, di cui diversi dal contenuto attuale: {len(diff)}")

    if not a.write:
        print("DRY-RUN: nessuna scrittura. Rilancia con --write per flashare.")
        print("Scollega e ricollega il dock per uscire dal bootloader.")
        return

    print("2) scrittura")
    t0 = time.time()
    for i, x in enumerate(blocks):
        wr(dev, 0x07, 0x38, bytes([0xA6, x >> 8, x & 0xFF]) + img[x:x + BLOCK])
        time.sleep(0.005)
        if i % 64 == 0 or i == len(blocks) - 1:
            print(f"\r  0x{x:04x}  {100 * (i + 1) // len(blocks):3d}%", end="", flush=True)
    print(f"  ({time.time() - t0:.1f} s)")

    print("3) verifica")
    post = dump(dev, "dump post")
    save(post, f"post_flash_{ts}.bin")
    bad_w = [x for x in blocks if post[x:x + BLOCK] != img[x:x + BLOCK]]
    bad_p = post[PROT_LO:PROT_HI] != pre[PROT_LO:PROT_HI]
    if bad_w or bad_p:
        print(f"Burn eeprom FAIL: blocchi scritti errati={len(bad_w)} {[hex(x) for x in bad_w[:8]]}, "
              f"area protetta cambiata={bad_p}")
        print(f"Backup pre-flash: dumps/pre_flash_{ts}.bin. NON scollegare: rilancia il flash.")
        sys.exit(1)
    print("Burn eeprom PASS! (area scritta = IMG, area 0x7200-0x7FDF invariata)")
    print("Ora scollega e ricollega il dock.")


if __name__ == "__main__":
    main()
