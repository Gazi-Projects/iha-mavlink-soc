# Ayşe için: kurulum, sunum günü komutları ve anlatım

Sunumda **senin bilgisayarın hedef/SOC makinesi**: drone simülatörü, SOC
backend'i, panel, Wireshark ve Suricata sende çalışır; sunum senin
ekranından yapılır. **Melih saldırgan/operatör**: saldırıları kendi
bilgisayarından, gerçek Wi-Fi üzerinden sana gönderir.

Bu dosya tek başına yeterli. Ayrıntı istersen:
[IKI-BILGISAYAR.md](IKI-BILGISAYAR.md), [WIRESHARK.md](WIRESHARK.md),
[SURICATA.md](SURICATA.md).

---

## A) Kurulum (sunumdan önce, bir kez)

### 1. Depoyu çek

```powershell
git clone https://github.com/Gazi-Projects/iha-mavlink-soc.git
cd iha-mavlink-soc
```

Daha önce klonladıysan klasöre girip sadece `git pull` yap.

### 2. Python ortamı

Python 3.11 veya üstü kurulu olmalı (`python --version` ile kontrol et).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`Activate.ps1` "running scripts is disabled" hatası verirse bir kez şunu çalıştır,
sonra tekrar dene:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 3. Wireshark + Npcap

```powershell
winget install --id WiresharkFoundation.Wireshark -e --accept-package-agreements --accept-source-agreements
```

- Kurulum `1603` hatasıyla biterse önce Visual C++ paketini kur, sonra
  Wireshark komutunu tekrarla:
  ```powershell
  winget install --id Microsoft.VCRedist.2015+.x64 -e --accept-package-agreements --accept-source-agreements
  ```
- **Npcap** kurulmamışsa [npcap.com](https://npcap.com/#download)'dan kur.
  Kurulum ekranında **"Install Npcap in WinPcap API-compatible Mode"**
  işaretli olsun (Suricata bunu ister); diğer iki kutu boş kalsın.

MAVLink eklentisini (dissector) Wireshark'a tanıt — depo klasöründeyken:

```powershell
New-Item -ItemType Directory -Force "$env:APPDATA\Wireshark\plugins" | Out-Null
Copy-Item tools\wireshark\mavlink2.lua "$env:APPDATA\Wireshark\plugins\"
```

Wireshark açıksa kapatıp yeniden aç. Kontrol: *Help → About → Plugins*
listesinde `mavlink2.lua` görünmeli.

### 4. Suricata

```powershell
winget install --id OISF.Suricata -e --accept-package-agreements --accept-source-agreements
```

Kural dosyasını test et (depo klasöründe, **Yönetici PowerShell**):

```powershell
& "C:\Program Files\Suricata\suricata.exe" -T -c "C:\Program Files\Suricata\suricata.yaml" -S "$PWD\suricata\mavlink.rules" -l "$PWD\suricata\log"
```

Sonda `Configuration provided was successfully loaded` görmelisin.
`threshold.config` uyarısı zararsız.

### 5. Güvenlik duvarı portlarını aç (Yönetici PowerShell, bir kez)

```powershell
powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1
```

Çıktıdaki **Wi-Fi IP adresini** (örn. `192.168.1.23`) Melih'e ver; saldırılar
bu adrese gidecek. Aynı IP'yi aşağıda Suricata için de kullanacaksın.

### 6. Prova (sunumdan önce mutlaka)

- Melih ile **aynı Wi-Fi'da** (veya aynı telefon hotspot'unda) dene.
  Okul Wi-Fi'ında cihazlar birbirini görmüyorsa (AP isolation) bir telefonu
  hotspot yapıp iki laptopu ona bağlayın.
- Paneldeki harita internetten yüklenir. Sınıfta internet yoksa harita boş
  görünür; telemetri, alarmlar ve AI raporu yine çalışır.

---

## B) Sunum günü: hangi pencerede ne yazacaksın

Her terminalde önce depo klasörüne gir. Python komutlarından önce
`.venv\Scripts\Activate.ps1` ile ortamı aç. `<BENIM-IP>` yerine A-5'teki
kendi Wi-Fi IP'ni yaz.

### Terminal 1: SOC backend (Yönetici PowerShell)

Otomatik IP engelleme Windows güvenlik duvarına kural eklediği için yönetici
olmalı.

```powershell
cd <depo-klasörü>
.venv\Scripts\Activate.ps1
python backend/app.py --host 0.0.0.0 --tele-in 0.0.0.0:14560 --cmd-in 0.0.0.0:14561 --auto-block --suricata-eve suricata\log\eve.json
```

Görmen gereken: `kopru calisiyor`, `otomatik IP engelleme ACIK`,
`Suricata izleniyor` ve `Uvicorn running on http://0.0.0.0:8000`.
Bu pencere açık kalsın.

### Terminal 2: drone simülatörü (normal PowerShell)

```powershell
cd <depo-klasörü>
.venv\Scripts\Activate.ps1
python sim/drone_sim.py --out 127.0.0.1:14560 --in 127.0.0.1:14571
```

Her 2 saniyede bir `mod=AUTO armed=True irtifa=... hız=... batarya=...`
satırı akar. Drone 50 m'ye tırmanır, sonra ev noktası etrafında 120 m
yarıçaplı devriye atar.

### Terminal 3: Suricata (Yönetici PowerShell)

> [!IMPORTANT]
> `-i` parametresine arayüz **adı** ("Wi-Fi") değil, **IP adresi** ver.
> Adla verince Suricata hiç hata yazmadan kapanıyor (Windows'ta
> `msvcrt.dll` çökmesi); IP ile sorunsuz çalışıyor.

```powershell
cd <depo-klasörü>
& "C:\Program Files\Suricata\suricata.exe" -c "C:\Program Files\Suricata\suricata.yaml" -S "$PWD\suricata\mavlink.rules" -i <BENIM-IP> -l "$PWD\suricata\log"
```

Son satırda `Engine started.` görünmeli ve komut **geri dönmemeli**
(imleç beklemede kalır). Durdurmak için `Ctrl+C`.

### Tarayıcı: SOC paneli

`http://localhost:8000` adresini aç, `F11` ile tam ekran yap.
Sol üstte yeşil **BAĞLI - AKTİF GÖREV** yazmalı, haritada uçak ikonu
devriye atmalı.

### Wireshark

1. Wireshark'ı aç, arayüz listesinden **Wi-Fi**'ye çift tıkla.
2. Üstteki yeşil **display filter** çubuğuna yaz, Enter'a bas:
   ```
   mavlink_proto
   ```
3. Melih saldırı gönderince satırlar düşer. Protocol sütununda
   **MAVLink 2.0**, Info sütununda ör. `COMMAND_LONG: MAV_CMD_NAV_LAND`
   görürsün. Satıra tıklayıp alttaki ağaçta **MAVLink Protocol** →
   `System id: 255` (saldırgan) ve `Incompatibility flag: 0x00` (imzasız;
   imzalı pakette `0x01` olur) alanlarını göster.

---

## C) Demo akışı: kim ne yapar

`<HEDEF-IP>` = senin IP'n. Melih saldırı komutlarını kendi makinesinde
çalıştırır (istersen `python tools/saldiri_menu.py --target <HEDEF-IP>`
menüsüyle).

| # | Melih (saldırgan) çalıştırır | Sen (SOC) gösterirsin |
|---|---|---|
| 1 | — | Paneli tanıt: canlı harita, telemetri, sinyal kalitesi, log. **Savunma PASİF**. |
| 2 | `python attacks/recon.py --target <HEDEF-IP>:14561` | Logda **KEŞİF** olayları; parametre/görev listesi isteniyor. |
| 3 | `python attacks/inject_land.py --target <HEDEF-IP>:14561 --cmd LAND` | **KOMUT ENJEKSİYONU** alarmı. Drone gerçekten LAND moduna geçip iner (STATE ve MOD değişir). Wireshark'ta paketin kendisi görünür. |
| 4 | — | Terminal 2'yi `Ctrl+C` ile kapatıp aynı komutla tekrar başlat (drone yeniden kalkar). Sağ üstten **SAVUNMA SİSTEMLERİ** anahtarını **AKTİF** yap. |
| 5 | Aynı `inject_land.py` komutunu tekrarlar | Bu kez **KOMUT REDDEDİLDİ**. Drone etkilenmez, "Reddedilen Sahte Paket" sayacı artar. |
| 6 | `python attacks/fake_sign.py --target <HEDEF-IP>:14561 --cmd LAND` | Sahte anahtarla imzalı komut da reddedilir: sadece "imzalı mı" diye bakmıyoruz, imzayı gerçekten doğruluyoruz. |
| 7 | `python tools/gcs_signed.py --target <HEDEF-IP>:14561 --cmd RTL` | Doğru anahtarla imzalı **meşru** komut savunma açıkken bile geçer. Drone eve döner. |
| 8 | `python attacks/spoof_gps.py --target <HEDEF-IP>:14560 --offset-km 0.15 --duration 15` | Haritada kesikli kırmızı **SAHTE GPS TESPİT ALANI**, GPS rozeti kırmızıya döner, "Konum tutarlılığı" düşer. Gerçek iz bozulmaz. |
| 9 | `python attacks/flood.py --target <HEDEF-IP>:14560` | **FLOOD/DoS** alarmı, jamming grafiğinde tepe, İHA etrafında turuncu halka. |
| 10 | 3–5 sn içinde art arda 3 saldırı | Yeşil **IP ENGELLENDİ** olayı. Melih'in IP'si Windows güvenlik duvarında gerçekten engellendi, sonraki paketler hiç ulaşmaz. |
| 11 | — | Logda `SURICATA: ...` olaylarını göster: Suricata aynı saldırıları **bağımsız** olarak da yakaladı. |

Not: `spoof_gps.py` varsayılan olarak konumu 2 km kaydırır, o zaman
sahte konum haritanın dışında kalır. Haritada görünsün diye
`--offset-km 0.15` kullanın.

---

## D) Sunumda anlatılacaklar (konuşma metni)

**Proje ne?**
"İnsansız hava araçları yer istasyonuyla MAVLink protokolü üzerinden
haberleşir. MAVLink varsayılan olarak şifresiz ve kimlik doğrulamasızdır:
aynı ağdaki herkes drone'a komut gönderebilir veya sahte konum verisi
yollayabilir. Biz bu saldırıları gerçek ağ üzerinden yapıyor, bir güvenlik
operasyon merkezi (SOC) ile tespit ediyor ve kriptografik imzalama ile
engelliyoruz."

**Neyi gerçek, neyi simüle ediyoruz?**
"Drone fiziği simülasyon. Ama ağ trafiği, protokol, saldırılar ve savunma
gerçek. Paketler iki ayrı bilgisayar arasında Wi-Fi'dan geçiyor. Bunu
endüstri standardı iki araçla kanıtlıyoruz: Wireshark paketi bayt düzeyinde
gösteriyor, Suricata IDS kendi kurallarıyla bağımsız olarak alarm üretiyor.
IP engelleme de gerçek Windows güvenlik duvarı kuralı."

**Saldırılar ve MITRE ATT&CK for ICS eşlemesi:**
- Keşif (parametre/görev listesi çekme): **T0888** Remote System Information Discovery
- Komut enjeksiyonu (sahte LAND/RTL): **T0855** Unauthorized Command Message
- Kimlik taklidi / sahte imza: **T0849** Masquerading
- GPS spoofing: **T0830** Adversary-in-the-Middle
- Flood / DoS: **T0814** Denial of Service

**Savunma nasıl çalışıyor?**
"MAVLink 2'nin imzalama özelliğini kullanıyoruz. Her pakete gizli anahtarla
SHA-256 tabanlı 6 baytlık bir imza ve zaman damgası ekleniyor. İmzasız,
yanlış anahtarla imzalanmış veya tekrar gönderilmiş (replay) komutlar
düşürülüyor. Meşru operatör doğru anahtarı bildiği için geçiyor."

**Tespit nasıl çalışıyor?**
"Üç katman var:
1. Backend'in kendi kural tabanlı dedektörü. Konum sıçraması 100 m'yi
   aşarsa GPS spoof, mesaj hızı eşiği aşarsa flood, kritik komut görürse
   alarm veriyor.
2. Suricata: ham MAVLink baytlarına yazdığımız özel kurallar
   (`suricata/mavlink.rules`). Örneğin imzasız COMMAND_LONG'u
   `incompat_flags` baytından tanıyor.
3. Yapay zeka raporu: her olay için ne olduğunu, ATT&CK eşlemesini ve
   önerilen müdahaleyi Türkçe özetliyor."

**Paneldeki veriler:**
"Ekrandaki her değer canlı. İrtifa, hız, batarya ve uydu sayısı drone'dan
gelen gerçek MAVLink mesajlarından okunuyor. Sinyal kalitesi gerçek paket
akış hızından hesaplanıyor. Jamming indeksi de gerçek flood tespitine bağlı.
Harita gerçek uydu görüntüsü; ev noktası Ankara'da."

**Olası sorular:**
- *"Gerçek drone'da çalışır mı?"*: Evet. ArduPilot/PX4 aynı MAVLink'i
  kullanıyor. Simülatörün yerine gerçek uçuş kontrolcüsü bağlanabilir,
  saldırı ve savunma kodu değişmez.
- *"Anahtar çalınırsa?"*: İmzalama kimlik doğrulama sağlar, gizlilik
  sağlamaz. Anahtar yönetimi (güvenli dağıtım, periyodik değişim)
  ayrı bir konu.
- *"GPS spoof'u imzalama neden engellemiyor?"*: Sahte GPS sinyali
  uydudan, yani radyo katmanından gelir, MAVLink'ten değil. Bu yüzden onu
  engellemiyoruz, **tespit** ediyoruz (konum tutarlılığı kontrolü).

---

## E) Sorun çıkarsa

| Belirti | Çözüm |
|---|---|
| Panel "BAĞLANTI YOK" | Terminal 1 (backend) açık mı? Tarayıcıda adres `http://localhost:8000` mi? |
| Haritada uçak yok | Terminal 2 (simülatör) açık mı? |
| Melih'in saldırıları gelmiyor | Aynı ağda mısınız? A-5'teki `ag_ayarla.ps1` çalıştı mı? Melih doğru IP'yi mi yazdı? Okul Wi-Fi'ı izolasyonlu olabilir, telefon hotspot'una geçin. |
| Suricata hemen kapanıyor | `-i` parametresine ad değil **IP** ver. Pencere **Yönetici** mi? |
| Wireshark'ta paket yok | Wi-Fi arayüzünü mü seçtin? Filtre `mavlink_proto` mu? Saldırı gerçekten gönderildi mi? |
| Harita gri/boş | İnternet yok. Sunum yine yapılır, sadece arka plan görüntüsü gelmez. |
| GPS spoof haritada görünmüyor | Melih `--offset-km 0.15` eklesin. |

## F) Sunumdan sonra temizlik

```powershell
curl.exe -X POST http://localhost:8000/unblock-all
powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1 -Kaldir
```

İlki eklenen IP engelleme kurallarını, ikincisi açtığımız portları kaldırır
(ikisi de Yönetici PowerShell).
