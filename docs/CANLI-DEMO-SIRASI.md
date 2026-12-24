# Canlı demo — tam sıra (Melih için hızlı bakış)

`<AYŞE-IP>` yerine Ayşe'nin verdiği gerçek IP'yi yaz (örn. `10.12.152.199`).

## 1) Ayşe (hedef/SOC) — kurulum

```powershell
powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1
```

```bash
git pull
python backend/app.py --host 0.0.0.0 --tele-in 0.0.0.0:14560 --cmd-in 0.0.0.0:14561
```

Yeni terminalde:

```bash
python sim/drone_sim.py --out 127.0.0.1:14560 --in 127.0.0.1:14571
```

Tarayıcı: `http://localhost:8000` — panel açık, Savunma PASİF.

## 2) Sen (saldırgan) — hazırlık

```powershell
cd c:\vscodeProjects\iha-mavlink-soc
.venv\Scripts\Activate.ps1
ping <AYŞE-IP>
python tools/saldiri_menu.py --target <AYŞE-IP>
```

## 3) Canlı sunum sırası

| # | Kim | Ne yapar | Ne görülür |
|---|---|---|---|
| 1 | Ayşe | Paneli tanıtır | Savunma PASİF |
| 2 | Sen | Menü `4` (keşif) | Logda KEŞİF olayları |
| 3 | Sen | Menü `1` (komut enjeksiyonu LAND) | KOMUT ENJEKSİYONU alarmı, drone gerçekten iniyor |
| 4 | Ayşe | Panelde **YENİDEN KALKIŞ** butonuna bas | Drone tekrar tırmanıp devriyeye döner |
| 5 | Ayşe | Panelden **Savunma**'yı aç | Savunma AKTİF |
| 6 | Sen | Aynı menü `1`'i tekrar çalıştır | KOMUT REDDEDİLDİ, drone etkilenmez |
| 7 | Sen | Menü `2` (sahte imza) | Yine reddedilir |
| 8 | Sen | Menü `7` (meşru imzalı RTL) | Geçer, drone eve döner |
| 9 | Ayşe | (drone eve dönüp indiyse) **YENİDEN KALKIŞ** butonuna tekrar bas | Devriyeye döner |
| 10 | Sen | `python attacks/spoof_gps.py --target <AYŞE-IP>:14560 --offset-km 0.15 --duration 15` | Haritada kesikli kırmızı sahte GPS alanı |
| 11 | Sen | Menü `5` (flood) | FLOOD/DoS alarmı, jamming grafiğinde tepe |
| 12 | Sen | Menü `1`'i art arda 3 kez (hızlı) | Yeşil IP ENGELLENDİ olayı |
| 13 | Ayşe | Wireshark/Suricata ekranına geç | Aynı saldırıların bağımsız tespiti |
| 14 | Ayşe | `curl.exe -X POST http://localhost:8000/unblock-all` | Senin IP'nin engeli kalkar |

## Not

- `<AYŞE-IP>` her yerde gerçek IP ile değiştirilecek.
- Her komuttan önce `cd c:\vscodeProjects\iha-mavlink-soc` ve `.venv\Scripts\Activate.ps1` çalıştığından emin ol.
- GPS spoof için menüdeki 6 numara değil, elle yukarıdaki komut kullanılacak (menü 2 km kayma kullanır, haritada görünmez).
