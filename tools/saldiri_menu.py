#!/usr/bin/env python3
"""Etkilesimli saldirgan terminali (demo icin).

Mevcut saldiri betiklerini (attacks/*.py) ve mesru operatoru
(tools/gcs_signed.py) tek bir menuden, hedef IP'yi bir kez yazarak
calistirir. Sadece bir arayuzdur; tespit/savunma mantigi degismez,
tum is yine backend/app.py'de yapilir.

Kullanim:
    python tools/saldiri_menu.py --target 192.168.1.23
    python tools/saldiri_menu.py --target 127.0.0.1   # tek makine demosu
"""
import argparse
import subprocess
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt

ROOT = Path(__file__).resolve().parent.parent

if sys.platform == "win32":
    # Eski conhost.exe (ör. "Yönetici: Windows PowerShell") pencereleri ANSI
    # kodlarını varsayılan işlemez; legacy_windows=False ile üretilen renk
    # kodları bu pencerelerde çıplak "←[31m" gibi görünür. VT işlemeyi burada
    # açarak aynı pencerede doğru render edilmesini sağlıyoruz. Windows
    # Terminal zaten VT destekler, bu çağrı orada etkisiz/zararsızdır.
    import ctypes
    try:
        h = ctypes.windll.kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if ctypes.windll.kernel32.GetConsoleMode(h, ctypes.byref(mode)):
            ctypes.windll.kernel32.SetConsoleMode(h, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        pass

# legacy_windows=False: eski Windows konsolunun (cp1254 vb.) Türkçe karakter ve
# pipe/redirect ile çakışan özel render yolunu devre dışı bırakır.
console = Console(legacy_windows=False)

# (anahtar, baslik, betik, hedef-port, ek-argumanlar)
SECENEKLER = [
    ("1", "Komut enjeksiyonu (LAND)", ROOT / "attacks" / "inject_land.py", 14561,
     ["--cmd", "LAND"]),
    ("2", "Sahte imza (rastgele anahtar, LAND)", ROOT / "attacks" / "fake_sign.py", 14561,
     ["--cmd", "LAND"]),
    ("3", "Sahte imza + kimlik taklidi (sysid=254)", ROOT / "attacks" / "fake_sign.py", 14561,
     ["--cmd", "LAND", "--kimlik-taklidi"]),
    ("4", "Kesif (PARAM/MISSION/DATA_STREAM)", ROOT / "attacks" / "recon.py", 14561, []),
    ("5", "Flood / DoS (2000 msg/s, 5sn)", ROOT / "attacks" / "flood.py", 14560, []),
    ("6", "GPS spoof (2 km kayma, 10sn)", ROOT / "attacks" / "spoof_gps.py", 14560, []),
    ("7", "[OPERATOR] Imzali RTL komutu (mesru)", ROOT / "tools" / "gcs_signed.py", 14561,
     ["--cmd", "RTL"]),
]


def menu_goster(target_ip):
    tablo = Table(title=f"🛩️  İHA SOC — Saldırgan/Operatör Terminali  (hedef: {target_ip})",
                  show_lines=False)
    tablo.add_column("No", style="bold cyan", width=4)
    tablo.add_column("Senaryo")
    tablo.add_column("Port", justify="right", style="dim")
    for anahtar, baslik, _, port, _ in SECENEKLER:
        tablo.add_row(anahtar, baslik, str(port))
    tablo.add_row("0", "Çıkış", "")
    console.print(tablo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True,
                    help="hedef makinenin IP'si (port menuden secilir)")
    args = ap.parse_args()

    console.print(Panel.fit(
        "[bold]İHA Haberleşme Güvenliği — canlı saldırı terminali[/bold]\n"
        "Her seçim ilgili gerçek Python betiğini çalıştırır; çıktısı aynen "
        "burada görünür.", style="red"))

    secim_map = {s[0]: s for s in SECENEKLER}
    while True:
        menu_goster(args.target)
        secim = Prompt.ask("Seçim", choices=list(secim_map) + ["0"], default="1")
        if secim == "0":
            console.print("[dim]Çıkılıyor.[/dim]")
            return
        _, baslik, betik, port, ekler = secim_map[secim]
        hedef = f"{args.target}:{port}"
        komut = [sys.executable, str(betik), "--target", hedef] + ekler
        console.rule(f"[bold yellow]{baslik}[/bold yellow] -> {hedef}")
        console.print(f"[dim]$ {' '.join(komut)}[/dim]")
        try:
            subprocess.run(komut, check=False)
        except FileNotFoundError:
            console.print(f"[red]Betik bulunamadı: {betik}[/red]")
        console.rule()


if __name__ == "__main__":
    main()
