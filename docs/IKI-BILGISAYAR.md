# İki bilgisayarlı canlı demo (Wi-Fi/LAN üzerinden gerçek saldırı)

Bu senaryoda simülasyon **tek makinede loopback üzerinden değil**, iki ayrı
Windows bilgisayar arasında gerçek ağ üzerinden çalışır: biri hedef/SOC,
diğeri saldırgan/operatör. Saldırı paketleri gerçekten ağdan geçer, Wireshark
ve Suricata ile de yakalanabilir.

## Roller

- **Hedef makine (Ayşe)** — sunum bu ekrandan yapılır:
  `backend/app.py`, `sim/drone_sim.py`, SOC paneli, Wireshark, Suricata.
- **Saldırgan/operatör makine (Melih)**: `attacks/*.py`,
  `tools/gcs_signed.py`, `tools/saldiri_menu.py`.

İki makine aynı Wi-Fi ağında veya aynı telefon hotspot'unda olmalı.

> [!WARNING]
> Bazı okul/kampüs Wi-Fi ağlarında **istemci izolasyonu (AP isolation)**
> açıktır: aynı ağdaki cihazlar birbirini göremez. Sunumdan **önce**, sınıfın
> kendi ağında deneyin. Çalışmazsa yedek plan: bir telefonu hotspot yapıp iki
> laptopu ona bağlayın — bu ortamlarda neredeyse her zaman çalışır.

## 1) Hedef makinede (Ayşe) hazırlık

1. Güvenlik duvarı kurallarını aç (Yönetici PowerShell, **bir kez**):
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1
   ```
   Çıktıda bu makinenin IP adresi listelenir (örn. `192.168.1.23`).
   Bunu Melih'e verin — saldırgan makine bu IP'yi hedef olarak kullanacak.

2. Backend'i **tüm arayüzlerde dinleyecek** şekilde başlatın:
   ```bash
   python backend/app.py --host 0.0.0.0 --tele-in 0.0.0.0:14560 --cmd-in 0.0.0.0:14561
   ```
   (`--auto-block` eklerseniz, adım 3/6'daki `IP ENGELLENDI` demosunu
   kullanabilirsiniz; Yönetici olarak çalıştırmanız gerekir.)

3. Drone simülatörünü başlatın (değişiklik gerekmez, backend aynı makinede):
   ```bash
   python sim/drone_sim.py --out 127.0.0.1:14560 --in 127.0.0.1:14571
   ```

4. Panel: tarayıcıda `http://localhost:8000` (hedef makinede, yani Ayşe'nin
   ekranında — sunum buradan yapılır).

5. (Opsiyonel) Wireshark ve Suricata'yı da bu makinede, gerçek ağ kartını
   dinleyecek şekilde başlatın — bkz. [WIRESHARK.md](WIRESHARK.md) ve
   [SURICATA.md](SURICATA.md). Suricata'yı başlatırken:
   ```bash
   python backend/app.py --host 0.0.0.0 --tele-in 0.0.0.0:14560 --cmd-in 0.0.0.0:14561 ^
       --suricata-eve suricata\log\eve.json
   ```

## 2) Saldırgan/operatör makinede (Melih)

`<HEDEF-IP>` yerine Ayşe'nin 1. adımda bulduğu IP'yi yazın.

```bash
# Meşru operatör (imzalı komut) — savunma açıkken bile geçer
python tools/gcs_signed.py --target <HEDEF-IP>:14561 --cmd RTL

# Saldırı: komut enjeksiyonu
python attacks/inject_land.py --target <HEDEF-IP>:14561 --cmd LAND

# Saldırı: sahte imza
python attacks/fake_sign.py --target <HEDEF-IP>:14561 --cmd LAND

# Saldırı: keşif
python attacks/recon.py --target <HEDEF-IP>:14561

# Saldırı: flood/DoS (dikkat: telemetri portuna gider)
python attacks/flood.py --target <HEDEF-IP>:14560

# Saldırı: GPS spoof (dikkat: telemetri portuna gider)
python attacks/spoof_gps.py --target <HEDEF-IP>:14560
```

Daha etkileyici bir sunum için saldırgan tarafında etkileşimli menüyü kullanın:

```bash
python tools/saldiri_menu.py --target <HEDEF-IP>
```

## 3) Demo akışı (önerilen sıra)

1. Savunma **kapalı** iken `inject_land.py` çalıştırın → Ayşe'nin panelinde
   "KOMUT ENJEKSIYONU" alarmı ve dronun gerçekten LAND moduna geçtiğini
   gösterin (uçuş ekranında).
2. Ayşe panelden **Savunma**'yı açsın.
3. Melih aynı saldırıyı tekrar çalıştırsın → bu sefer "KOMUT REDDEDILDI",
   drone etkilenmiyor.
4. `fake_sign.py` ile "rastgele anahtarla imzalı" saldırıyı gösterin →
   yine reddedilir (yalnızca "imzalı" bayrağına bakmanın yetmediğini kanıtlar).
5. `gcs_signed.py` ile meşru komutu gönderin → savunma açıkken bile geçer.
6. (Opsiyonel, `--auto-block` açıksa) Aynı saldırıyı 3 kez art arda
   gönderin → panelde yeşil "IP ENGELLENDI" olayı belirir ve Melih'in
   makinesinin IP'si Ayşe'nin güvenlik duvarında gerçekten engellenir
   (bir sonraki paket hiç ulaşmaz).
7. Wireshark'ta ve/veya Suricata'nın ürettiği alarmlarda (panelde
   "SURICATA: ..." etiketli olaylar) aynı saldırının bağımsız olarak da
   tespit edildiğini gösterin.

## Sunumdan sonra temizlik

- `--auto-block` kullandıysanız, eklenen güvenlik duvarı kurallarını kaldırın:
  ```bash
  curl -X POST http://localhost:8000/unblock-all
  ```
- Açtığınız güvenlik duvarı portlarını kapatmak isterseniz:
  ```powershell
  powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1 -Kaldir
  ```
