<div align="center">

# 🛩️ İHA Haberleşme Güvenliği ve Yapay Zeka Destekli SOC

**MAVLink saldırılarını gerçekleştiren, canlı tespit eden, raporlayan ve imzalama ile önleyen uçtan uca güvenlik demosu**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![MAVLink](https://img.shields.io/badge/Protocol-MAVLink%202-FF6F00)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![MITRE ATT&CK](https://img.shields.io/badge/Mapping-MITRE%20ATT%26CK%20for%20ICS-C7222A)
![Lisans](https://img.shields.io/badge/Lisans-MIT-informational)

[Öne çıkanlar](#-öne-çıkanlar) •
[Mimari](#-mimari) •
[Kurulum](#-kurulum) •
[Çalıştırma](#-çalıştırma) •
[MITRE eşlemesi](#-saldırı--savunma--mitre-eşlemesi) •
[Dokümanlar](#-dokümanlar) •
[Geliştiriciler](#-geliştiriciler)

<br>

![SOC Paneli](docs/panel.png)

<sub>Canlı SOC paneli: uçuş ekranı, telemetri, olay akışı, yapay zeka raporu ve savunma anahtarı</sub>

</div>

---

Simüle bir İHA'nın **MAVLink** haberleşmesine yapılan saldırıları gerçekleştiren,
canlı tespit eden, bir **SOC panelinde** gösteren, **MITRE ATT&CK for ICS** ile
eşleyen, yapay zeka ile raporlayan ve **MAVLink 2 mesaj imzalama** ile savunan
uçtan uca bir güvenlik demosu. Her şey tek bir dizüstü bilgisayarda, ek donanım
gerekmeden çalışır.

> [!WARNING]
> Eğitim ve savunma (defansif) güvenlik amaçlıdır. Saldırı betikleri yalnızca
> `127.0.0.1` üzerindeki yerel simülatöre yöneliktir.

> [!NOTE]
> Sunum rehberleri — depoyu çekince ilk bakılacak yer:
> **Ayşe (hedef/SOC):** [docs/AYSE-KURULUM.md](docs/AYSE-KURULUM.md) ·
> **Melih (saldırgan/operatör):** [docs/MELIH-SALDIRGAN.md](docs/MELIH-SALDIRGAN.md)

## ✨ Öne çıkanlar

| | |
|---|---|
| ⚔️ **Ofansif** | 5 farklı saldırı: komut enjeksiyonu, sahte imza / kimlik taklidi, GPS spoof, keşif, flood/DoS |
| 🛡️ **Defansif** | Kural tabanlı canlı tespit + MAVLink 2 imza **doğrulaması** (HMAC-SHA256) ve tekrar (replay) koruması |
| 📊 **SOC paneli** | Tarayıcıda canlı **uçuş ekranı** (drone izi + sahte GPS), telemetri, olay akışı ve MITRE etiketleri (WebSocket) |
| 🤖 **Yapay zeka** | Her olay için Türkçe müdahale raporu; anahtar yoksa şablon moduna düşer |
| 🗺️ **Çerçeve eşlemesi** | Her saldırı/savunma MITRE ATT&CK for ICS, ders konuları ve BG Rehberi tedbirleriyle eşlenir |

## 🏗️ Mimari

```mermaid
flowchart LR
    D["🛩️ Drone simülatörü<br/><code>sim/drone_sim.py</code>"]
    B["🛡️ Köprü / SOC<br/><code>backend/app.py</code>"]
    G["🎮 Operatör (GCS)<br/><code>tools/gcs_signed.py</code>"]
    P["📊 SOC paneli<br/><code>panel/index.html</code>"]
    A["☠️ Saldırganlar<br/><code>attacks/*.py</code>"]

    D <-- "imzalı telemetri" --> B
    G -- "imzalı komut" --> B
    A -. "imzasız / sahte / flood" .-> B
    B -- WebSocket --> P
```

Ortadaki köprü hem telemetriyi hem komutları görür:

- kural tabanlı tespit yapar,
- savunma açıkken **imzasız/sahte komutları ve imzasız/sahte telemetriyi (GPS spoof) drona ve panele iletmeden reddeder**, imzalı meşru trafiği geçirir,
- her kaynağın mesaj hızını ayrı ayrı izler; flood/DoS eşiği aşılınca fazla paketi **gerçekten düşürür** (yalnızca alarm değil),
- tekrar (replay) koruması için görülen son zaman damgalarını diske yazar — backend yeniden başlasa da sıfırlanmaz,
- tekrarlayan saldırı kaynağını (sysid + IP ikilisiyle, yanlış pozitifi azaltacak şekilde) Windows Güvenlik Duvarı ile gerçekten engelleyebilir,
- her alarm için yapay zeka destekli olay raporu üretir,
- tüm olayları WebSocket üzerinden panele aktarır.

## 📁 Dizin yapısı

```
sim/       drone_sim.py     – gerçek MAVLink konuşan drone simülatörü (kalkış, dairesel devriye, gerçek RTL navigasyonu)
attacks/   inject_land.py   – imzasız komut enjeksiyonu (T0855)
           fake_sign.py     – sahte imza / kimlik taklidi (T0855 / T0849)
           spoof_gps.py     – GPS/konum sahteciliği (T0830)
           recon.py         – keşif / bilgi toplama (T0888)
           flood.py         – flood / DoS (T0814)
backend/   app.py           – FastAPI + WebSocket SOC servisi (tespit + imzalama + YZ rapor)
panel/     index.html       – canlı SOC paneli (tarayıcı)
tools/     gcs_signed.py    – imzalı komut gönderen meşru operatör
           monitor.py       – bağımsız telemetri/anomali konsolu
           saldiri_menu.py  – etkileşimli saldırgan terminali (demo)
           ag_ayarla.ps1    – iki bilgisayarlı LAN demosu için güvenlik duvarı kurulumu
           wireshark/       – hazır MAVLink 2 Wireshark dissector'ı
suricata/  mavlink.rules    – bağımsız IDS (Suricata) için MAVLink kuralları
docs/      proje, uygulama, demo, eşleme, kurulum, Wireshark, Suricata ve LAN demo belgeleri
```

## ⚙️ Kurulum

```bash
# Sanal ortam
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

> [!TIP]
> Windows için ayrıntılı adımlar: [docs/WINDOWS-KURULUM.md](docs/WINDOWS-KURULUM.md)

## ▶️ Çalıştırma

4 terminal açın (hepsinde sanal ortam aktif olsun):

```bash
# T1 — Backend + SOC paneli  →  http://localhost:8000
python backend/app.py

# T2 — Drone simülatörü
python sim/drone_sim.py --out 127.0.0.1:14560 --in 127.0.0.1:14571

# T3 — Saldırı (örnek: komut enjeksiyonu)
python attacks/inject_land.py --target 127.0.0.1:14561 --cmd LAND

# T4 — Meşru operatör (imzalı komut)
python tools/gcs_signed.py --target 127.0.0.1:14561 --cmd RTL
```

Tarayıcıda **http://localhost:8000** adresini açın. Panelin sağ üstündeki
**Savunma (imzalama)** düğmesi ile imzalama önlemini canlı olarak açıp kapatabilirsiniz.

📽️ Adım adım sunum senaryosu: [docs/DEMO.md](docs/DEMO.md)

## 🎯 Saldırı ↔ savunma ↔ MITRE eşlemesi

| Saldırı | Betik | MITRE ATT&CK (ICS) | Hedef ilke | Savunma |
|---|---|---|---|---|
| 💉 Komut enjeksiyonu | `inject_land.py` | T0855 Unauthorized Command Message | Bütünlük | MAVLink 2 imza doğrulaması |
| 🎭 Sahte imza / kimlik taklidi | `fake_sign.py` | T0855 / T0849 Masquerading | Bütünlük | İmzanın anahtarla doğrulanması |
| 📡 GPS spoof | `spoof_gps.py` | T0830 Adversary-in-the-Middle | Bütünlük | Girdi/sensör doğrulama |
| 🔍 Keşif | `recon.py` | T0888 Remote System Information Discovery | Gizlilik | En az yetki |
| 🌊 Flood / DoS | `flood.py` | T0814 Denial of Service | Erişilebilirlik | Kaynak başına hız sınırlama (gerçekten düşürülür) |

Tam eşleme (ders konuları ve BG Rehberi tedbir alanları ile birlikte):
[docs/ESLEME.md](docs/ESLEME.md)

## 🔐 Savunma: MAVLink 2 mesaj imzalama

Savunma açıkken köprü, bir komutu drona iletmeden önce imzasını **paylaşılan
anahtarla yeniden hesaplayıp doğrular**. Sadece "imzalı" bayrağına bakmak
yetmez — saldırgan rastgele bir anahtarla imzalayıp bayrağı koyabilir; köprü
imzayı doğruladığı için bu da reddedilir. Komut yalnızca şu durumda geçer:
imza doğru anahtarla atılmış **ve** zaman damgası bir öncekinden büyük (tekrar
saldırısına karşı).

| Komut | Sonuç |
|---|---|
| İmzasız | ❌ reddedilir (KOMUT REDDEDİLDİ) |
| Rastgele anahtarla imzalı | ❌ reddedilir (sahte imza) |
| Operatör kimliğiyle (sysid 254) ama yanlış imzalı | ❌ reddedilir — kimlik numarasına güvenilmez |
| Eski imzalı komut tekrar gönderilmiş | ❌ reddedilir (tekrar/replay) |
| Doğru anahtarla imzalı, taze | ✅ geçer |

Böylece savunma her komutu değil, **yalnızca gerçekten doğrulanamayanı** engeller.
Bu, komut enjeksiyonunun (T0855) kök çözümüdür.

Aynı imza doğrulaması artık **telemetri kanalında da** çalışır: drone
(`sim/drone_sim.py`) gönderdiği tüm telemetriyi aynı anahtarla imzalar;
savunma açıkken köprü, imzasız/sahte imzalı GPS paketlerini (GPS spoof,
T0830) panele hiç yansıtmadan düşürür — önceden yalnızca "100 m sıçrama"
sezgisiyle işaretlenip yine de gösteriliyordu.

> [!NOTE]
> Anahtar varsayılan olarak demo amaçlı **sabittir** (koda gömülü). Gerçek
> kullanımda `IHA_SOC_SIGNING_KEY` ortam değişkenini (64 hex karakter = 32
> bayt) tanımlayın — hem `backend/app.py` hem `tools/gcs_signed.py` aynı
> değeri okur:
> ```bash
> python -c "import secrets; print(secrets.token_hex(32))"   # yeni anahtar üret
> export IHA_SOC_SIGNING_KEY=...                              # Windows: setx IHA_SOC_SIGNING_KEY ...
> ```
> Tanımsızsa her iki araç da uyarı basıp demo sabit anahtarına düşer.

## 🤖 Yapay zeka olay raporu

Her alarm için **ne oldu / etki / MITRE tekniği / müdahale önerisi** biçiminde
Türkçe bir rapor üretilir. LLM sağlayıcısı ortam değişkenleriyle yapılandırılır.
Anahtar tanımlı değilse sistem şablon tabanlı rapora düşer, böylece demo
internetsiz de çalışır.

<details>
<summary><b>LLM yapılandırması (opsiyonel)</b></summary>

```bash
# OpenAI-uyumlu bir sağlayıcı
export LLM_API_KEY=...            # Windows: setx LLM_API_KEY ...
export LLM_API_URL=...            # varsayılan: OpenAI uyumlu uç nokta
export LLM_MODEL=...              # örn. gpt-4o-mini
```

</details>

## 🧪 Gerçek araç entegrasyonları

Simülasyon çekirdeği (sim/backend/panel) korunur; etrafına gerçekten var olan
güvenlik araçları eklenir — böylece demo yalnızca "kendi kodumuzun ürettiği
sahte olaylar" değil, endüstri standardı araçlarla da doğrulanmış olur.

| Araç | Ne için | Nasıl |
|---|---|---|
| 🦈 **Wireshark** | Ham MAVLink 2 paketlerini, imza baytlarını, flood'u canlı görmek | [docs/WIRESHARK.md](docs/WIRESHARK.md) — hazır dissector: [tools/wireshark/mavlink2.lua](tools/wireshark/mavlink2.lua) |
| 🧪 **Suricata** | Bağımsız, imza tabanlı IDS ile aynı saldırıyı ayrıca tespit etmek | [docs/SURICATA.md](docs/SURICATA.md) — kurallar: [suricata/mavlink.rules](suricata/mavlink.rules), bağlama: `backend/app.py --suricata-eve <eve.json>` |
| 🧱 **Windows Güvenlik Duvarı** | Tekrarlayan saldırı gören kaynak IP'yi gerçekten ağdan engellemek | `backend/app.py --auto-block` (bkz. aşağıda) |
| 💻 **İki bilgisayar (LAN)** | Saldırının gerçekten ağdan geldiği canlı demo | [docs/IKI-BILGISAYAR.md](docs/IKI-BILGISAYAR.md), kurulum: [tools/ag_ayarla.ps1](tools/ag_ayarla.ps1) |
| ⌨️ **Saldırgan terminali** | Etkileyici, tek ekrandan çok seçenekli canlı saldırı menüsü | `python tools/saldiri_menu.py --target <IP>` |

### Otomatik IP engelleme

`backend/app.py` artık her paketin **gerçek kaynak IP'sini** yakalar (yalnızca
MAVLink `sysid`'ine değil). `--auto-block` açıldığında, kısa sürede tekrar eden
kritik/yüksek şiddetli bir saldırının kaynağı **gerçekten** Windows Güvenlik
Duvarı'na (`netsh advfirewall`) eklenir ve panelde yeşil bir
**"IP ENGELLENDI"** olayı belirir — bir sonraki paket hedefe hiç ulaşmaz.

```bash
# Yonetici olarak calistirin (netsh kural ekler)
python backend/app.py --auto-block --block-esik 3 --block-pencere 5
```

Sunum sonrası eklenen kuralları kaldırmak için: `POST /unblock-all`
(veya `curl -X POST http://localhost:8000/unblock-all`).

## 📚 Dokümanlar

| Belge | İçerik |
|---|---|
| [PROJE.md](docs/PROJE.md) | Proje tanımı ve kapsam |
| [UYGULAMA.md](docs/UYGULAMA.md) | Teknik uygulama ayrıntıları |
| [DEMO.md](docs/DEMO.md) | Canlı sunum senaryosu |
| [ESLEME.md](docs/ESLEME.md) | MITRE + ders + BG Rehberi eşlemesi |
| [WINDOWS-KURULUM.md](docs/WINDOWS-KURULUM.md) | Windows kurulum rehberi |
| [WIRESHARK.md](docs/WIRESHARK.md) | MAVLink paketlerini Wireshark'ta canlı izleme |
| [SURICATA.md](docs/SURICATA.md) | Bağımsız IDS (Suricata) entegrasyonu |
| [AYSE-KURULUM.md](docs/AYSE-KURULUM.md) | Hedef/SOC makinesi (Ayşe): kurulum, sunum günü komutları, demo akışı ve anlatım |
| [MELIH-SALDIRGAN.md](docs/MELIH-SALDIRGAN.md) | Saldırgan/operatör makinesi (Melih): kurulum, saldırı komutları, demo akışı ve anlatım |
| [IKI-BILGISAYAR.md](docs/IKI-BILGISAYAR.md) | İki bilgisayarlı LAN üzerinden canlı saldırı demosu |

## ⚠️ Bilinen sınırlılıklar

Sunum sonrası giderilenler:

- ~~Telemetri kanalında imza denetimi yok~~ → artık imzalı, savunma açıkken GPS spoof gerçekten reddediliyor.
- ~~Flood tespiti yalnızca alarm üretiyor~~ → artık kaynak başına hız sınırlanıp fazla paket düşürülüyor.
- ~~Replay koruması bellek içi, restart'ta sıfırlanıyor~~ → artık diske yazılıp geri yükleniyor.
- ~~Auto-block yalnızca IP tabanlı~~ → artık sysid + IP ikilisiyle ilişkilendiriliyor.
- ~~İmza anahtarı koda gömülü~~ → artık `IHA_SOC_SIGNING_KEY` ortam değişkeninden okunabiliyor.
- ~~Suricata kuralları sürüme bağımlı `byte_test` kullanıyordu~~ → taşınabilir `content` eşlemesine geçildi.

Hâlâ açık olanlar:

- **Gizlilik yok.** İmza bütünlük/kimlik doğrular, trafiği şifrelemez; aynı ağdaki biri telemetriyi ve komutları okuyabilir.
- **Simülasyon fiziği basit.** Dairesel devriye + düz RTL/LAND modeli; gerçek bir otopilot/firmware'in PID/sensör gürültüsü/denge dinamiklerini taşımaz.
- **Demo tek anahtarlıdır.** `IHA_SOC_SIGNING_KEY` tüm araçlara aynı anahtarı verir; gerçek bir dağıtımda her araca ayrı anahtar ve anahtar yenileme (rotation) gerekir.
- **Suricata kuralları hâlâ ham bayt kalıbına dayanır**, gerçek bir MAVLink ayrıştırıcısı değildir; mesaj yapısı/offseti değişirse kurallar da güncellenmelidir.

## 👥 Geliştiriciler

Bu proje birlikte geliştirilmiştir:

| | |
|---|---|
| **Ayşe Akdoğan**  | [@ayseakdogann](https://github.com/ayseakdogann) |
| **Melih Ali Çağman**  | [@MelihAliCagman](https://github.com/MelihAliCagman) |

## 📄 Lisans

MIT. Eğitim ve araştırma amaçlıdır; yalnızca kendi kontrolünüzdeki sistemlerde
kullanın.
