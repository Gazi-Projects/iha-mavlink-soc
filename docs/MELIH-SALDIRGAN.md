# Melih için: saldırgan/operatör makinesi — kurulum, komutlar ve anlatım

Sunumda **senin bilgisayarın saldırgan/operatör makinesi**: saldırıları
(`attacks/*.py`) ve meşru operatör komutlarını (`tools/gcs_signed.py`) kendi
bilgisayarından, gerçek Wi-Fi üzerinden Ayşe'nin makinesine gönderirsin.
**Ayşe hedef/SOC makinesi**: drone simülatörü, SOC backend'i, panel, Wireshark
ve Suricata onda çalışır; sunum onun ekranından yapılır.

Bu dosya tek başına yeterli. Ayrıntı: [IKI-BILGISAYAR.md](IKI-BILGISAYAR.md).

---

## A) Kurulum (sunumdan önce, bir kez)

Saldırgan tarafında Wireshark/Suricata **gerekmez**; sadece Python ve depo yeter.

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

`Activate.ps1` "running scripts is disabled" hatası verirse bir kez şunu
çalıştır, sonra tekrar dene:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 3. Prova (sunumdan önce)

- Ayşe ile **aynı Wi-Fi'da** (veya aynı telefon hotspot'unda) ol.
- Ayşe sana kendi **Wi-Fi IP adresini** verecek (örn. `192.168.1.23`); o,
  `tools\ag_ayarla.ps1` çıktısından çıkıyor. Tüm saldırı komutlarında bu IP'yi
  hedef olarak kullanacaksın.
- Bağlantıyı test et: Ayşe backend'i başlattıktan sonra sende
  `ping <HEDEF-IP>` çalışmalı. Çalışmıyorsa okul Wi-Fi'ı izolasyonlu olabilir;
  telefon hotspot'una geçin.

---

## B) Sunum günü: hangi pencerede ne yazacaksın

Ayşe önce kendi tarafında backend + simülatör + paneli açar. Sen tek bir
PowerShell penceresi kullanırsın. `<HEDEF-IP>` yerine Ayşe'nin verdiği IP'yi yaz.

### Hazırlık (her pencerede bir kez)

```powershell
cd <depo-klasörü>
.venv\Scripts\Activate.ps1
```

### Seçenek 1 (önerilen): etkileşimli saldırı menüsü

```powershell
python tools/saldiri_menu.py --target <HEDEF-IP>
```

Menü açılır; numara yazıp Enter'a basarsın, ilgili gerçek betik çalışır ve
çıktısı aynı pencerede görünür. Menü seçenekleri:

| No | Senaryo | Port |
|----|---------|------|
| 1 | Komut enjeksiyonu (LAND) | 14561 |
| 2 | Sahte imza (rastgele anahtar, LAND) | 14561 |
| 3 | Sahte imza + kimlik taklidi (sysid=254) | 14561 |
| 4 | Keşif (PARAM/MISSION/DATA_STREAM) | 14561 |
| 5 | Flood / DoS (2000 msg/s, 5 sn) | 14560 |
| 6 | GPS spoof (2 km kayma, 10 sn) | 14560 |
| 7 | [OPERATÖR] İmzalı RTL komutu (meşru) | 14561 |
| 0 | Çıkış | |

> [!IMPORTANT]
> Menüdeki **6 numaralı GPS spoof 2 km kayma** kullanır; sahte konum
> haritanın dışına düşer ve Ayşe'nin ekranında görünmez. Haritada **kesikli
> kırmızı tehdit alanı** görünsün istiyorsan, GPS spoof'u menü yerine elle,
> küçük kaymayla çalıştır (aşağıdaki Seçenek 2, komut 8).

### Seçenek 2: komutları tek tek elle çalıştır

```powershell
# Keşif — parametre/görev/veri akışı listesi çeker
python attacks/recon.py --target <HEDEF-IP>:14561

# Komut enjeksiyonu — sahte LAND komutu (imzasiz)
python attacks/inject_land.py --target <HEDEF-IP>:14561 --cmd LAND

# Sahte imza — rastgele anahtarla imzalı LAND
python attacks/fake_sign.py --target <HEDEF-IP>:14561 --cmd LAND

# Sahte imza + kimlik taklidi — meşru operatör gibi görünür (sysid=254)
python attacks/fake_sign.py --target <HEDEF-IP>:14561 --cmd LAND --kimlik-taklidi

# GPS spoof — küçük kayma ki haritada görünsün
python attacks/spoof_gps.py --target <HEDEF-IP>:14560 --offset-km 0.15 --duration 15

# Flood / DoS — telemetri portuna
python attacks/flood.py --target <HEDEF-IP>:14560

# MEŞRU OPERATÖR — doğru anahtarla imzalı RTL; savunma açıkken bile geçer
python tools/gcs_signed.py --target <HEDEF-IP>:14561 --cmd RTL
```

Komut portları: komut saldırıları `14561` (komut kanalı), telemetri sahteleme
(`flood`, `spoof_gps`) `14560` (telemetri kanalı). Script'ler bu portları
varsayılan olarak biliyor ama LAN'da IP'yi mutlaka yaz.

---

## C) Demo akışı: sen ne çalıştırırsın, Ayşe ne gösterir

`<HEDEF-IP>` = Ayşe'nin IP'si. Her saldırıdan önce Ayşe'nin ekranına bir an
bakın; alarm oraya düşüyor.

| # | Sen (saldırgan) çalıştırırsın | Ayşe (SOC) gösterir |
|---|---|---|
| 1 | — | Paneli tanıtır. **Savunma PASİF**. |
| 2 | `recon.py` (menü 4) | Logda **KEŞİF** olayları. |
| 3 | `inject_land.py --cmd LAND` (menü 1) | **KOMUT ENJEKSİYONU** alarmı; drone gerçekten LAND moduna geçip iner. |
| 4 | — | Ayşe simülatörü yeniden başlatır, **SAVUNMA**'yı **AKTİF** yapar. |
| 5 | Aynı `inject_land.py` (menü 1) | Bu kez **KOMUT REDDEDİLDİ**; drone etkilenmez. |
| 6 | `fake_sign.py --cmd LAND` (menü 2) | Sahte anahtarla imzalı komut da reddedilir. |
| 7 | `gcs_signed.py --cmd RTL` (menü 7) | **Meşru** imzalı komut geçer; drone eve döner. |
| 8 | `spoof_gps.py --offset-km 0.15 --duration 15` | Haritada kesikli kırmızı **SAHTE GPS TESPİT ALANI**; gerçek iz bozulmaz. |
| 9 | `flood.py` (menü 5) | **FLOOD/DoS** alarmı; jamming grafiğinde tepe. |
| 10 | 3–5 sn içinde art arda 3 saldırı (ör. menü 1'i üç kez) | Yeşil **IP ENGELLENDİ**; senin IP'n Ayşe'nin güvenlik duvarında gerçekten engellenir, sonraki paketlerin ulaşmaz. |
| 11 | — | Ayşe `SURICATA: ...` olaylarını gösterir. |

> [!NOTE]
> 10. adımdan sonra IP'n engellenmiş olur; sonraki saldırıların ulaşmaz. Ayşe
> `curl.exe -X POST http://localhost:8000/unblock-all` çalıştırınca engel
> kalkar. Demo sırasında 10. adımı en sona bırakmak en temizi.

---

## D) Sunumda senin anlatacakların (saldırgan perspektifi)

**Neden bu saldırılar mümkün?**
"MAVLink, drone ile yer istasyonu arasındaki standart protokol. Varsayılan
haliyle şifresiz ve kimlik doğrulamasız: aynı ağa giren biri drone'un
dinlediği UDP portuna paket yollayabilir. Ben de tam bunu yapıyorum —
başka bir bilgisayardan, Wi-Fi üzerinden."

**Her saldırının ne yaptığı ve MITRE ATT&CK for ICS eşlemesi:**
- **Keşif** (`recon.py`): drone'dan parametre, görev ve veri akışı listesi
  isterim; sistemi tanımak için. → **T0888** Remote System Information Discovery
- **Komut enjeksiyonu** (`inject_land.py`): sysid=255 ile sahte bir
  COMMAND_LONG (LAND) yollarım; drone kimliğimi doğrulamadığı için indirmeye
  çalışır. → **T0855** Unauthorized Command Message
- **Sahte imza / kimlik taklidi** (`fake_sign.py`): paketi "imzalı" olarak
  işaretlerim ama rastgele anahtarla; `--kimlik-taklidi` ile meşru operatörün
  sysid'sini (254) taklit ederim. Sadece "imzalı mı" bakan bir sistem
  kanardı. → **T0849** Masquerading
- **GPS spoof** (`spoof_gps.py`): gerçek konumdan sapan sahte
  GLOBAL_POSITION_INT paketleri yollarım. → **T0830** Adversary-in-the-Middle
- **Flood / DoS** (`flood.py`): saniyede binlerce paketle telemetri kanalını
  boğarım. → **T0814** Denial of Service

**Savunma neden çalışıyor?** (Ayşe savunmayı açınca)
"Savunma açılınca backend MAVLink 2 imzalamayı zorunlu kılıyor. Benim
paketlerimde gizli anahtar olmadığı için imza doğrulaması başarısız; imzasız
ve yanlış imzalı komutlarım düşürülüyor. `fake_sign` ile 'imzalı' bayrağını
koymak da yetmiyor, çünkü imzanın kendisi HMAC-SHA256 ile doğrulanıyor.
Sadece doğru anahtarı bilen meşru operatör (`gcs_signed`) geçebiliyor."

**Olası sorular:**
- *"Anahtarı nasıl elde edersin?"*: Edemem — olayın özü bu. İmzalama,
  anahtarı bilmeyen saldırganı dışarıda tutuyor. Gerçek risk anahtarın
  sızması; o yüzden anahtar yönetimi (güvenli dağıtım, periyodik değişim)
  ayrı ve kritik bir konu.
- *"GPS spoof'u imzalama neden durdurmuyor?"*: Sahte GPS, MAVLink komutu
  değil; alıcının radyo katmanından geliyor. Bu yüzden onu imzalama
  engelleyemez, SOC **tespit** eder (konum tutarlılığı kontrolü).
- *"Flood neden hâlâ geçiyor?"*: İmzalama kimlik doğrular ama bant genişliği
  tüketimini durdurmaz. Flood'a karşı savunma hız sınırlama / IP engelleme;
  o yüzden otomatik IP engelleme devrede.

---

## E) Sorun çıkarsa

| Belirti | Çözüm |
|---|---|
| `ping <HEDEF-IP>` başarısız | Aynı ağda mısınız? Ayşe `ag_ayarla.ps1` çalıştırdı mı? Wi-Fi izolasyonluysa telefon hotspot'una geçin. |
| Saldırı çalışıyor ama Ayşe'de alarm yok | Doğru IP ve port mu? Komut saldırıları `:14561`, telemetri sahteleme `:14560`. Backend `--host 0.0.0.0` ile mi başlatıldı? |
| GPS spoof haritada görünmüyor | Menü yerine elle `--offset-km 0.15` ile çalıştır. |
| `saldiri_menu.py` açılmıyor / rich hatası | `pip install -r requirements.txt` eksik; sanal ortam açık mı (`.venv\Scripts\Activate.ps1`)? |
| Saldırılarım aniden ulaşmaz oldu | IP'n otomatik engellenmiş olabilir (10. adım). Ayşe `curl.exe -X POST http://localhost:8000/unblock-all` çalıştırsın. |

Senin tarafında sunum sonrası ayrı bir temizlik gerekmez; güvenlik duvarı ve
IP engelleme Ayşe'nin makinesinde.
