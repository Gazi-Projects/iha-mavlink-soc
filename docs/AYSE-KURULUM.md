# Ayşe için kurulum notu (hedef/SOC makinesi)

Merhaba Ayşe 👋 — sunumda senin bilgisayarın **hedef/SOC makinesi** olacak
(panel senin ekranında açılacak, sunumu buradan yapacağız). Melih kendi
bilgisayarından saldırı gönderecek. Aşağıdakileri kendi bilgisayarına
kurman yeterli; detaylı adımlar [docs/IKI-BILGISAYAR.md](IKI-BILGISAYAR.md)'de.

## 1) Depoyu çek

```bash
git clone https://github.com/Gazi-Projects/iha-mavlink-soc.git
cd iha-mavlink-soc
```

Daha önce klonladıysan sadece güncelle: `git pull`.

## 2) Python ortamı

Python 3.12 (veya 3.11+) kurulu olmalı.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 3) Wireshark (Npcap ile birlikte)

[wireshark.org/download](https://www.wireshark.org/download.html) üzerinden
Windows sürümünü kur, kurulum ekranında **Npcap**'i de işaretli bırak.
Sonra: [docs/WIRESHARK.md](WIRESHARK.md) — MAVLink dissector'ını
(`tools/wireshark/mavlink2.lua`) Wireshark'ın Lua eklenti klasörüne kopyala.

## 4) Suricata (bağımsız IDS)

```powershell
winget install --id OISF.Suricata -e --accept-package-agreements --accept-source-agreements
```

Ardından Npcap'i (3. adımda zaten kurduysan tekrar gerekmez) **"Install Npcap
in WinPcap API-compatible Mode"** seçeneği işaretli şekilde kur — Suricata bu
mod olmadan çalışmaz. Detaylar: [docs/SURICATA.md](SURICATA.md).

## 5) Güvenlik duvarını aç (Yönetici PowerShell, bir kez)

```powershell
powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1
```

Çıktıda çıkan IP adresini (örn. `192.168.1.23`) Melih'e ver — o, saldırı
komutlarında bu IP'yi hedef olarak kullanacak.

## 6) Sunum günü nasıl çalıştırılır

Tam komutlar ve akış: [docs/IKI-BILGISAYAR.md](IKI-BILGISAYAR.md) — özetle
sende: `backend/app.py --host 0.0.0.0 ...` ve `sim/drone_sim.py` çalışır,
tarayıcıda `http://localhost:8000` açılır; Melih'in tarafında saldırı
betikleri/`tools/saldiri_menu.py` çalışır.

Bir sorun çıkarsa (port/firewall/Wi-Fi izolasyonu) [docs/IKI-BILGISAYAR.md](IKI-BILGISAYAR.md)
içindeki uyarı kutusuna bak — yedek plan (telefon hotspot) orada yazıyor.
