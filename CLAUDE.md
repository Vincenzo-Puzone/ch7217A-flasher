# Dock JSAUX HB0603 (Chrontel CH7217A) — workspace

Dock **JSAUX HB0603** 6-in-1 (HDMI 4K@120Hz, Ethernet, 3×USB-A, PD 100W) usato con
**Steam Deck OLED** + TV **LG 50UA751C0LA**. Convertitore USB-C→HDMI: **Chrontel CH7217A**.

## Problema di partenza
La Deck dice che la TV non supporta il risveglio da standby (HDMI-CEC).
- TV: SimpLink, Sincronizzazione accensione automatica e Quick Start+ attivi → nessun cambiamento.
- Firmware C002 e C01A provati → **il CEC non funziona con nessuno dei due**. Il video funziona.
- 15 nov 2026: mail inviata a JSAUX (official@jsaux.com) con il modello della TV e le versioni
  provate. **In attesa di risposta.**

## Contenuto della cartella

| Percorso | Cosa contiene |
|---|---|
| `firmware/` | Le 3 immagini (32 KiB ciascuna, solo in locale, non nel repo) + `SHA256SUMS`. |
| `originali/pacchetto_2022/` | Pacchetto JSAUX originale (C001, C002, istruzioni, UpdateTool, .NET 4.8 installer). |
| `originali/pacchetto_2023_C01A/` | UpdateTool (identico byte per byte) + immagine C01A. |
| `notes/` | `lsusb -v` dopo il flash C01A, log kernel del flash. |

## Versioni firmware (bcdDevice nel descrittore USB dentro ogni immagine)

| File | bcdDevice | Note |
|---|---|---|
| `CH7217A-IMG.C001.IMG` | 96.8b | originale/recovery secondo JSAUX |
| `CH7217A-IMG.C002.IMG` | 96.0d | era installato sul dock all'acquisto |
| `CH7217A-IMG.C01A.09.06.21.IMG` | 96.15 | **installato ora** (flash del 15 nov 2026, 18:44) |

Tutte contengono la stringa build `20160313`, "Chrontel / CH7217 / Billboard / C->HDMI".
Nessuna stringa "CEC".
Il descrittore si trova cercando `12 01 01 02 11 00 00 40 39 06 17 72 <bcdDevice LE>`.

## Dispositivo USB
- Si vede come **Billboard** (class 0x11, full-speed, senza endpoint) quando il PC è collegato
  alla **porta USB-C PD** (quella di ricarica) del dock. Sull'HB0602 invece si usa il cavo a gomito.
- Prima del flash: `0639:7217` (Chrontel). Dopo C01A: `0000:7217`. **Ripristinato a `0639` il 15 nov 2026 (18:55) con VID UPDATE** dal tool Windows: dopo l'update serve scollegare e ricollegare il dock. Il Vendor ID è
  programmato separatamente: UpdateTool ha GET VID / **VID UPDATE** ("new VID1:0x", "VID2").
  Il valore `0000` non compare nei file .IMG.
- Su questo PC (VM 100) il dock compare su bus 009 (porta 9-1.3, controller in passthrough).

## UpdateTool 2.1.9 (Windows)
- `UpdateTool2.1.9.exe` = GUI **.NET** ("UpdateTool For CH7216/7217"), decompilabile con ilspycmd.
  Pulsanti: FW UPDATE (~10 s), GET VERSION, VID UPDATE, GET VID, checkbox INTEL_AUX / AMD_AUX.
- `CH_USB.dll` = libreria USB nativa (API "WinUSB-like"/HID, SetupDi*), presumibilmente
  control transfer verso il Billboard.
- `ftd2xx.dll` / `FT232H_IIC_DLL_FAST.dll` = programmazione via I2C con FT232H (non serve).
- FAQ JSAUX: "None device found" = tool che non vede il dock. Probabile con VID 0000.

## Flasher Linux: stato al 15 nov 2026

### Fatto: lettore in sola lettura, funzionante
(Lettore originale `ch7217_read.py` ora integrato in `ch7217_flash.py --read`; output storico in `notes/ch7217_read_output.txt`.)
Legge i descrittori USB, il BOS/Billboard (alt mode DisplayPort SVID 0xFF01) e la versione firmware.
Sul dock risulta **09.06.21**, uguale al nome del file C01A, quindi il protocollo è confermato.

### Strumenti (installati il 15 nov 2026)
- `.venv/` con pyusb, pefile e capstone; `tools/ilspycmd` (dotnet tool, richiede il pacchetto dotnet-sdk);
  radare2 di sistema.
- `re/updatetool/`: sorgente C# decompilato di UpdateTool (solo in locale, non nel repo).

### Architettura del tool originale
- La GUI .NET (`Form1.cs`) si limita a lanciare `cmd\CH7216.exe`:
  - `-t 0 -v 1`: GET VERSION (USB)
  - `-t 0 -a 0`: GET VID
  - `-t 0 -f <img>`: FW UPDATE
  - `-t 0 -i 0x<VID2> -b 0x<VID1>`: VID UPDATE
  - `-t 1`: I2C via FT232H; `409uptatetool.exe -i/-A`: AUX Intel/AMD (non usati).
- `CH_USB.dll` contiene libusb linkata staticamente. Funzioni esportate:
  - `CH_USB_ReadRegMap(page, reg, len, buf)` → `libusb_control_transfer(h, 0xC0, 0xB0, wValue=0, wIndex=(page<<8)|reg, buf, len, 5000)`
  - `CH_USB_WriteRegMap(page, reg, len, buf)` → stessi parametri, ma con `0x40, 0xA0`.

### Sequenze ricavate da CH7216.exe
- **Versione app** (`fcn.0043a980`): sole letture di `0x50:02` e `0x50:03`.
  Formato `(r2>>4).(r2&0xF).r3`. È l'unica sequenza vendor usata dal lettore.
- **Versione bootloader** (`fcn.0043b4d0`): scrive `0xA5:0xF0 = 0xA5` (probabile entrata in bootloader),
  attende 500 ms, poi legge `0x50:02`. **Non è in sola lettura.**
- **GET VID** (`fcn.0043bcd0`, che chiama `fcn.0043b3f0(0x5d5c5b5a)` e `fcn.0043b640`):
  - scrive la parola magica in `0x04:0x10`;
  - scrive `09 0d 07 02` in `0x07:0x34`;
  - poi per 5 blocchi da 32 byte: scrive `a6 <addr hi> <addr lo>` in `0x07:0x38` (addr = 0x7200 + 32·i),
    poi `a7` in `0x07:0x38`, quindi legge 32 byte da `0x07:0x05`.

  Il risultato è un dump EEPROM di 0x7200–0x729F: VID1 ai byte [0..1], VID2 ai byte [0x92..0x93].
  **Usa scritture nei registri di comando**: non è in sola lettura, anche se non scrive nella EEPROM.
- Ancora da analizzare: FW UPDATE (`-f`) e VID UPDATE (`-i/-b`), per ora non toccati.

### Dump EEPROM (15 nov 2026): fatto
`sudo .venv/bin/python ch7217_dump.py [out] [--start --end]` replica la sequenza di GET VID
(con una whitelist dei soli registri di comando scrivibili) su 0x0000–0x7FFF.
Dopo il dump il chip resta in bootloader: va scollegato e ricollegato.
In bootloader i registri `0x50:02/03` riportano `01.15.52`, cioè la versione del bootloader.
- `dumps/eeprom_full_C01A.bin`: dump completo da 32 KiB (sola lettura, SHA256 in `dumps/SHA256SUMS`).
  C'è una copia in `dumps_backup_20261115/`.
- Confronto con `CH7217A-IMG.C01A.09.06.21.IMG`: **identico** in 0x0000–0x77FF e 0x7F60–0x7FFF.
  Il protocollo di lettura è quindi verificato.
- **0x7800–0x7F5F (1888 B)**: nei file .IMG è tutto a zero, sul dock contiene dati ad alta
  entropia (7,76 bit/byte), con una parte finale tipo configurazione da 0x7F40.
  Quasi certamente sono **chiavi HDCP o dati unici del singolo dock**, che il tool originale
  conserva durante il flash. Il backup è in `dumps/area_0x7800_0x7f5f_CHIAVI.bin`.
  **Un flasher NON deve mai scrivere quest'area con il contenuto del .IMG**: perderebbe l'HDCP.

### FW UPDATE (`-t 0 -f img`): analizzato il 15 nov 2026
Funzione principale `fcn.0043b970`. Le attese (`fcn.0043ab20`) sono in **microsecondi**:
il contatore di performance viene moltiplicato per 1e6.
1. Legge l'IMG (massimo 0xA000 byte) e apre il device.
2. Entra in bootloader: `A5:F0 ← A5`, attesa di 0,5 s (`fcn.0043b4d0`, stampa la versione bootloader).
3. `04:10 ← 5D 5C 5B 5A`, attesa di 5 ms.
4. **Scrittura** (`fcn.0043b0a0`):
   - `07:34 ← 09 0D 07 02`;
   - per ogni blocco i da 32 byte (i < len/32), **saltando i = 0x390..0x3FE**, cioè 0x7200–0x7FDF:
     `07:38 ← A6 addrH addrL + 32 byte di dati` (35 byte in un solo control transfer), poi attesa di 5 ms.
   - Non c'è un comando di erase. Si scrive pagina per pagina, come su una EEPROM I2C tipo 24C256:
     A6 = scrivi all'indirizzo (senza dati serve solo a impostare il puntatore), A7 = leggi.
5. **Readback** (`fcn.0043b260`): stessi blocchi, ciascuno con `A6 addr`, 300 µs, `A7`, 300 µs,
   lettura di 32 byte da `07:05`, 500 µs.
6. Confronto byte per byte **escludendo 0x7200–0x7FDF**, poi stampa "Burn eeprom PASS/FAIL".
7. `CH_USB_Close` (`fcn.0043a920`): **nessun reset**, si esce dal bootloader scollegando il dock.

Il tool scrive quindi solo **0x0000–0x71FF e 0x7FE0–0x7FFF**. L'area 0x7200–0x7FDF
(descrittori/VID + chiavi) non viene mai toccata dal flash. Questo è coerente con il dump:
0x0000–0x71FF e 0x7FE0–0x7FFF sono uguali al C01A.

### VID UPDATE (`fcn.0043bde0` → `fcn.0043b7d0`)
Legge 0x7200–0x729F (160 byte), modifica i byte [0..1] e [0x92..0x93], e riscrive i 5 blocchi
con lo stesso comando A6 + 32 byte. Poi rilegge e confronta.
0x7292 è il campo **idVendor del descrittore USB** che sta a 0x728A (`12 01 01 02 11 00 00 40 [39 06] 17 72`).
Nel dump attuale: [0x7200..01] = `00 00`, [0x7292..93] = `39 06` → il dispositivo enumera 0639.
Ipotesi, non verificata: il campo valeva 0000 già prima; il C002 usava un VID scritto nel codice,
mentre il C01A usa quello della EEPROM. Il VID UPDATE ha poi scritto 0639 in 0x7292.

### Flasher Linux `ch7217_flash.py`: COLLAUDATO il 15 nov 2026
`sudo .venv/bin/python ch7217_flash.py --read` = sola lettura (info + versione, ha sostituito ch7217_read.py, rimosso).
`sudo .venv/bin/python ch7217_flash.py firmware/XXX.IMG [--write]` (senza `--write` = dry-run).
- Stessa sequenza di FW UPDATE, esclude 0x7200–0x7FDF, dump pre/post in `dumps/` (pre_flash_*/post_flash_*),
  si ferma se l'area chiavi differisce da `dumps/area_0x7800_0x7f5f_CHIAVI.bin`.
- Scrittura + verifica ~20 s. Dopo il flash scollegare e ricollegare il dock.
- Collaudo: C01A → **C002** (PASS; dopo il replug 09.06.13, bcdDevice 96.0d, VID 0639, video ok sulla TV)
  → **C01A** (PASS; dump post identico, sha256 855017a2…, al dump originale).
- Nota: col C002 caricato il bootloader riporta la versione 00.00.00 (col C01A riporta 01.15.52). Il flash funziona lo stesso.
- Il VID resta invariato dopo il flash (sta a 0x7292, nell'area protetta).

Il rischio è il brick del video del dock. In caso di problemi resta il tool Windows; i dump di backup sono in `dumps/`.

## Repo git
GitHub `ch7217A-flasher`. `originali/` (pacchetti JSAUX), `firmware/*.IMG`, `re/` (decompilato), `dumps/` e i file `*.bin` sono esclusi dal repo (chiavi HDCP): il backup va tenuto solo in locale.
Setup: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`.

## Licenza
Il codice di questo repo (`ch7217_flash.py`, `ch7217_dump.py` e i file scritti da noi) è rilasciato sotto
**GNU GPL v3 o successiva** (`LICENSE`, SPDX `GPL-3.0-or-later`).
Non sono coperti dalla GPL i file di terze parti: le immagini firmware in `firmware/` (Chrontel/JSAUX)
e il sorgente decompilato di UpdateTool in `re/updatetool/`.
