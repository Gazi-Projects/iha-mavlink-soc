# Suricata ile bağımsız IDS tespiti

Bu entegrasyon, backend'in kendi kural tabanlı tespitinin yanına **gerçek,
endüstri standardı bir IDS** (Suricata) ekler. Suricata, ağdaki ham MAVLink
paketlerini kendi kurallarıyla (`suricata/mavlink.rules`) bağımsız olarak
inceler; backend bu alarmları `eve.json` log dosyasından okuyup SOC
paneline, kendi olaylarıyla aynı formatta basar (`SURICATA: ...` etiketiyle).

Böylece demoda iki bağımsız sistemin **aynı saldırıyı ayrı ayrı** tespit
ettiği gösterilebilir.

## 1) Kurulum (Windows)

1. [suricata.io/download](https://suricata.io/download/) üzerinden Windows
   kurulum paketini indirin (resmi OISF dağıtımı) ve kurun. Kurulum sırasında
   Npcap zaten varsa (Wireshark kurduysanız) tekrar kurmanıza gerek kalmaz.
2. Kurulum testi (Yönetici PowerShell):
   ```powershell
   suricata --build-info
   ```

## 2) Kural dosyasını devreye alma

Depodaki kural dosyası: [`suricata/mavlink.rules`](../suricata/mavlink.rules).
Devreye almadan önce **mutlaka** sözdizimini doğrulayın:

```powershell
suricata -T -c "<suricata-kurulum-dizini>\suricata.yaml" -S "<repo>\suricata\mavlink.rules"
```

Hata verirse çıktıdaki satırı okuyup `mavlink.rules` içindeki ilgili `sid`'i
düzeltin veya o kuralı yorum satırı yapın; diğer kurallar bağımsız çalışır.

## 3) Çalıştırma

> [!WARNING]
> `-i "Wi-Fi"` gibi **arayüz adıyla** çalıştırmak bu ortamda (Suricata
> 7.0.10, Windows build 26100+, Npcap 1.80) çöküyor: birkaç başlangıç
> satırından sonra hiçbir hata basmadan sessizce kapanıyor, Windows Olay
> Günlüğü'nde (`Get-WinEvent -FilterHashtable @{LogName='Application';
> ProviderName='Application Error'}`) `suricata.exe` için `msvcrt.dll`
> içinde `0xc0000005` (access violation) kaydı görülür. Yönetici olarak
> çalıştırmak bunu çözmez; hem loopback hem gerçek Wi-Fi adaptöründe aynı
> çöküş yaşanır. **Çözüm:** arayüzü isimle değil, o arayüzün **IP
> adresiyle** vermek:
> ```powershell
> Get-NetIPAddress -AddressFamily IPv4   # kendi arayüz IP'nizi bulun
> suricata ... -i 10.12.154.211 ...      # isim yerine IP
> ```
> `-T` ile sözdizimi testi veya `-r` ile kayıtlı bir `.pcap` okutmak bu
> sorundan etkilenmez, admin de gerektirmez.

Hedef makinede, backend ve drone simülatörünün dinlediği arayüzde (tek
makine demosunda loopback, iki makineli LAN demosunda gerçek ağ kartı):

```powershell
suricata -c "<suricata-kurulum-dizini>\suricata.yaml" `
         -i 10.12.154.211 `
         -S "<repo>\suricata\mavlink.rules" `
         -l "<repo>\suricata\log"
```

- `-i` : dinlenecek arayüzün **IP adresi** (`Get-NetIPAddress -AddressFamily
  IPv4` ile görebilirsiniz — arayüz **adı** değil, yukarıdaki uyarıya bakın).
- `-l` : log dizini — burada oluşan `eve.json` dosyası backend'e verilecek.

> [!NOTE]
> `127.0.0.1`'e (loopback) giden trafik gerçek ağ kartından hiç geçmez,
> Windows onu NIC sürücüsüne uğratmadan doğrudan işler. Tek makinede test
> ederken saldırı paketini `127.0.0.1` yerine o makinenin gerçek IP'sine
> göndermek gerekir; yoksa Suricata DNS/TLS gibi gerçek trafiği yakaladığı
> halde saldırı paketini hiç görmez. Asıl sunumda iki makine kullanıldığı
> için bu sorun zaten oluşmaz.

> [!TIP]
> Suricata, varsayılan kurallarının (`suricata.yaml` içindeki
> `default-rule-path` ve `rule-files`) yanına kendi kuralınızı **ekler**.
> Sadece MAVLink kurallarını çalıştırmak isterseniz `suricata.yaml`'da
> `rule-files` listesini `mavlink.rules` ile sınırlayın; demo için varsayılan
> kurallarla birlikte çalışması da sorun değildir (sadece daha gürültülü
> olabilir).

## 4) Backend'e bağlama

```bash
python backend/app.py --suricata-eve "<repo>\suricata\log\eve.json"
```

Artık Suricata'nın tespit ettiği her alarm panelde "SURICATA: ..." etiketiyle
görünür ve `--auto-block` açıksa aynı IP engelleme mekanizmasını tetikler.

## 5) Demoda ne gösterilecek

1. `attacks/inject_land.py` çalıştırın.
2. Panelde **iki ayrı** olay belirir:
   - Backend'in kendi tespiti: "KOMUT ENJEKSIYONU" (`T0855`).
   - Suricata'nın tespiti: "SURICATA: ... IMZASIZ" (`sid=1000002`).
3. `attacks/flood.py` çalıştırın → backend "FLOOD/DoS" + Suricata
   "flood/DoS şüphesi" (threshold kuralı, sid 1000006) aynı anda tetiklenir.
4. İsterseniz Suricata'nın terminal çıktısını (`-v` ile) ayrı bir ekranda
   canlı gösterin — "üç bağımsız sistem (backend, Suricata, Wireshark) aynı
   saldırıyı doğruluyor" vurgusu güçlü bir sunum anıdır.

## Kuralların sağlamlığı

`mavlink.rules`, önceden "imzasız komut" kuralında (`sid:1000002`) Suricata
sürümüne göre davranışı değişebilen bir `byte_test` bitwise negasyonu
(`!&`) kullanıyordu. Artık bunun yerine incompat_flags baytının tam olarak
`0x00` olduğunu kontrol eden düz bir `content` eşleşmesi var — bu demoda
imza biti dışında başka bir bayrak hiç kullanılmadığı için eşdeğer, ama
tüm Suricata sürümlerinde aynı davranır. COMMAND_LONG kuralları ayrıca
payload uzunluğunun (offset 1) sabit 33 bayt (`0x21`) olduğunu da
doğruluyor; bu, msgid'in rastgele bir UDP paketinde tesadüfen eşleşmesini
pratikte imkansız hale getirir.

## Sınırlamalar (dürüstçe belirtilmeli)

Suricata MAVLink'in anlamını bilmez; yalnızca bayt kalıpları ve imza bitini
görür. **GPS spoof** gibi "değerin kendisi anlamlı mı" sorusuna dayanan
tespitler (konumun gerçek izden sıçraması) imza tabanlı bir IDS ile doğası
gereği yakalanamaz — bu nedenle GPS spoof tespiti yalnızca backend'in
uygulama katmanı mantığında kalır. Sunumda bu ayrımı (imza tabanlı IDS'in
sınırları) vurgulamak, projeyi daha gerçekçi gösterir.
