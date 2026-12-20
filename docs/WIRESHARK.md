# Wireshark ile MAVLink trafiğini canlı izleme

Projeye üçüncü parti, gerçekten var olan bir araç entegre ediyoruz: **Wireshark**.
Saldırı ve savunma sırasında ağdaki ham MAVLink 2 paketlerini (komut, imza
baytları, tekrar/flood trafiği) canlı olarak gösterir — SOC panelinin "arkasında
ne olduğunu" kanıtlar.

## 1) Kurulum

1. [wireshark.org](https://www.wireshark.org/download.html) üzerinden Windows
   sürümünü indirin, kurulumda **Npcap**'i de birlikte kurun (varsayılan
   seçenek).
2. Bu depoda hazır bir MAVLink 2 ayrıştırıcısı (dissector) var:
   [`tools/wireshark/mavlink2.lua`](../tools/wireshark/mavlink2.lua).
   Bu dosya `pymavlink`'in resmi `mavgen --lang WLua` üretecinin çıktısıdır
   (bkz. aşağıdaki "yeniden üretme" bölümü) — üçüncü parti indirilmiş bir
   dosya değil, projenin kendi araç zincirinden üretilmiştir. Standart
   üretece ek olarak, projenin kendi portlarını (**14560, 14561**) da
   otomatik tanıyacak şekilde iki satır eklendi; bu sayede Wireshark'ta
   elle "Decode As" yapmaya gerek kalmaz, paketler port açılır açılmaz
   `MAVLink protocol` olarak görünür.

## 2) Dissector'ı Wireshark'a tanıtma

1. Wireshark'ta **Help → About Wireshark → Folders** ile *Personal Lua
   Plugins* klasörünün yolunu bulun (genelde
   `%APPDATA%\Wireshark\plugins`).
2. `tools/wireshark/mavlink2.lua` dosyasını o klasöre kopyalayın.
3. Wireshark'ı yeniden başlatın. **Analyze → Enabled Protocols** içinde
   `mavlink_proto` görünmelidir.

## 3) Yakalama

- Arayüz: demo tek makinede ise **Npcap Loopback Adapter / Adapter for
  loopback traffic capture**; iki makineli LAN demosunda gerçek ağ kartı
  (Wi-Fi/Ethernet).
- Yakalama filtresi: `udp port 14560 or udp port 14561`
  (14560 = drone→backend telemetri, 14561 = operatör/saldırgan→backend komut).
- Başlatın, sonra bir saldırı çalıştırın (`python attacks/inject_land.py ...`).
- Not: loopback'te (tek makine demosu) yakalama Yönetici gerektirmez; test
  ettiğimizde normal kullanıcıyla sorunsuz çalıştı. İki makineli LAN
  demosunda gerçek ağ kartını dinlerken bazı sistemlerde Yönetici
  gerekebilir — gerekirse Wireshark'ı "Yönetici olarak çalıştır" ile açın.

## 4) Demoda ne gösterilecek

| Senaryo | Wireshark'ta görünen |
|---|---|
| Komut enjeksiyonu | `COMMAND_LONG` paketi, `incompat_flags` içinde imza biti **0** |
| Sahte imza | Aynı paket ama imza biti **1**; imza baytları rastgele, backend yine de reddeder |
| Tekrar (replay) | Aynı imza baytlarına sahip paket ikinci kez görülür |
| Flood/DoS | `udp port 14560` filtresiyle saniyede binlerce `HEARTBEAT` |
| GPS spoof | `GLOBAL_POSITION_INT` paketlerinde `lat/lon` alanının sıçraması |

İsteğe bağlı: yakalamayı `.pcapng` olarak kaydedip ("olay sonrası adli analiz"
bölümü olarak) sunumda ayrıca açabilirsiniz (`File → Save As`).

## Dissector'ı yeniden üretmek (opsiyonel)

Depodaki `.lua` dosyası güncelliğini yitirirse veya başka bir MAVLink lehçesi
(örn. `ardupilotmega.xml`) için üretmek isterseniz:

```bash
pip install pymavlink
python -m pymavlink.tools.mavgen --lang WLua --wire-protocol 2.0 \
    -o tools/wireshark/mavlink2.lua common.xml
```

`common.xml`, pymavlink'in kurulu olduğu ortamda
`site-packages/pymavlink/message_definitions/v1.0/common.xml` yolunda bulunur.
