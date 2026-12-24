#!/usr/bin/env python3
"""
SOC Backend — köprü + tespit + web panel + yapay zeka raporu, tek serviste.

Bu servis:
  - Telemetriyi drondan alır (14560), komutları yer istasyonundan alır (14561),
    ikisini de ilgili tarafa iletir (köprü görevi).
  - Her paketi inceler, saldırı tespit ederse olay üretir.
  - Olayları ve canlı telemetriyi tarayıcıdaki panele WebSocket ile yayınlar.
  - Her olay için Türkçe bir "yapay zeka" raporu üretir (LLM anahtarı varsa onu,
    yoksa şablon tabanlı yedeği kullanır) — demo internetsiz de çalışır.

Çalıştırma:
  python backend/app.py
  Tarayıcı:  http://localhost:8000
Drone:   python sim/drone_sim.py --out 127.0.0.1:14560 --in 127.0.0.1:14571
Saldırı: python attacks/inject_land.py --target 127.0.0.1:14561 --cmd LAND
"""
import argparse
import asyncio
import atexit
import errno
import hashlib
import hmac
import json
import math
from contextlib import asynccontextmanager
import os
import socket
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from queue import Queue, Empty

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymavlink import mavutil
from pymavlink.dialects.v20 import common as mavlink2

# ----------------------------- Tespit (SOC çekirdeği) -----------------------
LEGIT_GCS_SYSID = 254
CRITICAL = {
    mavlink2.MAV_CMD_NAV_LAND: "LAND",
    mavlink2.MAV_CMD_NAV_RETURN_TO_LAUNCH: "RTL",
    mavlink2.MAV_CMD_COMPONENT_ARM_DISARM: "ARM/DISARM",
}
RECON_MSGS = {"PARAM_REQUEST_LIST", "MISSION_REQUEST_LIST", "REQUEST_DATA_STREAM"}

def _imza_anahtarini_yukle():
    """Operatör (tools/gcs_signed.py) ile köprünün paylaştığı gizli anahtar.

    IHA_SOC_SIGNING_KEY ortam değişkeninden (64 hex karakter = 32 bayt)
    okunur. Tanımlı değilse veya geçersizse demo amaçlı sabit anahtara
    düşer ve bunu açıkça uyarır — gerçek sistemde anahtar koda gömülmemeli,
    güvenli bir yerde saklanmalı ve her araca ayrı verilmelidir.
    """
    hexkey = os.environ.get("IHA_SOC_SIGNING_KEY")
    if hexkey:
        try:
            key = bytes.fromhex(hexkey)
            if len(key) != 32:
                raise ValueError(f"anahtar 32 bayt olmali, {len(key)} bayt geldi")
            return key
        except ValueError as e:
            print(f"[backend] UYARI: IHA_SOC_SIGNING_KEY gecersiz ({e}), "
                  f"demo sabit anahtarina donuluyor.")
    else:
        print("[backend] UYARI: IHA_SOC_SIGNING_KEY tanimli degil, demo SABIT "
              "anahtar kullaniliyor. Gercek kullanimda: "
              "python -c \"import secrets;print(secrets.token_hex(32))\" ile "
              "uretip IHA_SOC_SIGNING_KEY olarak tum araclara (backend, "
              "gcs_signed.py) ayni degeri tanimlayin.")
    return bytes([0x01]) * 32


SIGNING_KEY = _imza_anahtarini_yukle()

# ArduCopter uçuş modu numaraları (HEARTBEAT.custom_mode)
MODLAR = {3: "AUTO", 6: "RTL", 9: "LAND"}


def mesafe_m(a, b, c, d):
    dlat = (c - a) * 111320.0
    dlon = (d - b) * 111320.0 * math.cos(math.radians(a))
    return math.hypot(dlat, dlon)


class RawSender:
    def __init__(self, host, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.addr = (host, int(port))

    def send(self, data):
        if data:
            self.sock.sendto(data, self.addr)

    def write(self, data):
        self.send(data)


def son_adresi_takip_et(baglanti):
    """pymavlink'in udpin (sunucu) modu, paket basina gonderen IP'yi
    saklamaz (last_address yalnizca broadcast modunda guncellenir).
    Saldirgan IP'sini yakalayip otomatik engelleyebilmek icin recv()
    metodunu, adresi de kaydedecek sekilde yeniden tanimliyoruz.
    """
    def recv(n=None):
        try:
            data, adres = baglanti.port.recvfrom(mavutil.UDP_MAX_PACKET_LEN)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.ECONNREFUSED):
                return ""
            raise
        baglanti.last_address = adres
        if baglanti.udp_server:
            baglanti.clients.add(adres)
            baglanti.clients_last_alive[adres] = time.time()
        return data
    baglanti.recv = recv


class IpEngelleyici:
    """Kisa surede tekrarlayan saldiri goren kaynak IP'yi Windows Guvenlik
    Duvari ile gercekten engeller (netsh advfirewall). Varsayilan kapali;
    --auto-block ile acilir ve backend'in Yonetici olarak calismasini ister.
    """

    def __init__(self, enabled=False, esik=3, pencere=5.0):
        self.enabled = enabled
        self.esik = esik
        self.pencere = pencere
        self.gecmis = {}            # (sysid, ip) -> [zamanlar] — IP tek basina degil
        self.engelli = set()        # fiilen engellenen IP'ler
        self.engelleyen_sysid = {}  # ip -> engele neden olan sysid (raporlama)

    def kayit(self, ip, sysid=None):
        """Eşik, aynı IP ARKASINDAKİ AYNI sysid'in tekrarına bakılarak
        sayılır (IP tek başına değil): aynı NAT/ağ arkasındaki farklı/masum
        sysid'lerin olayları birbirine karışıp yanlışlıkla o IP'yi
        engellemez. Fiilen engelleme yine de IP düzeyindedir (Windows
        Güvenlik Duvarı sysid'i göremez, yalnızca IP/port görür)."""
        if not self.enabled or not ip or ip == "127.0.0.1" or ip in self.engelli:
            return False
        anahtar = (sysid, ip)
        now = time.time()
        z = self.gecmis.setdefault(anahtar, [])
        z.append(now)
        while z and now - z[0] > self.pencere:
            z.pop(0)
        if len(z) >= self.esik:
            self.engelli.add(ip)
            self.engelleyen_sysid[ip] = sysid
            self._kural_ekle(ip)
            return True
        return False

    def _kural_ekle(self, ip):
        try:
            subprocess.run(
                ["netsh", "advfirewall", "firewall", "add", "rule",
                 f"name=IHA_SOC_BLOCK_{ip}", "dir=in", "action=block",
                 f"remoteip={ip}"],
                capture_output=True, timeout=5, check=False)
            print(f"[backend] IP engellendi (netsh): {ip}")
        except Exception as e:
            print(f"[backend] IP engelleme basarisiz ({ip}): {e}")

    def temizle(self):
        for ip in list(self.engelli):
            try:
                subprocess.run(
                    ["netsh", "advfirewall", "firewall", "delete", "rule",
                     f"name=IHA_SOC_BLOCK_{ip}"],
                    capture_output=True, timeout=5, check=False)
            except Exception:
                pass
        self.engelli.clear()


SURICATA_SEV = {1: "KRITIK", 2: "YUKSEK", 3: "ORTA"}


def suricata_tail_thread(eve_path):
    """Bagimsiz bir IDS olan Suricata'nin eve.json log dosyasini canli izler
    (tail -f gibi) ve 'alert' kayitlarini SOC paneline, backend'in kendi
    olaylariyla ayni formatta ekler. Suricata'nin gormesi icin ayni
    trafigi (UDP 14560/14561) gercekten dinliyor olmasi gerekir — bkz.
    docs/SURICATA.md. Kural dosyasi: suricata/mavlink.rules.
    """
    print(f"[backend] Suricata izleniyor: {eve_path}")
    while not Path(eve_path).exists():
        time.sleep(1.0)
    with open(eve_path, "r", encoding="utf-8", errors="ignore") as f:
        f.seek(0, 2)  # yalnizca BUNDAN SONRA yazilan satirlari oku
        while True:
            satir = f.readline()
            if not satir:
                time.sleep(0.3)
                continue
            satir = satir.strip()
            if not satir:
                continue
            try:
                kayit = json.loads(satir)
            except ValueError:
                continue
            if kayit.get("event_type") != "alert":
                continue
            alert = kayit.get("alert", {})
            src_ip = kayit.get("src_ip")
            siddet = SURICATA_SEV.get(alert.get("severity", 2), "ORTA")
            e = {
                "zaman": time.strftime("%H:%M:%S"),
                "tur": f"SURICATA: {alert.get('signature', 'alarm')}",
                "siddet": siddet,
                "aciklama": f"Bagimsiz IDS imzasi tetiklendi (sid={alert.get('signature_id')})",
                "kaynak": f"ip={src_ip}",
                "mitre": "IDS tespiti (Suricata)",
            }
            e["ai"] = ai_rapor(e)
            STATS["alarm"] += 1
            EVENT_LOG.appendleft(e)
            RAW_Q.put({"tip": "olay", "veri": e})
            ip_engel = STATE.get("ip_engel")
            if ip_engel and ip_engel.kayit(src_ip):
                be = {
                    "zaman": time.strftime("%H:%M:%S"), "tur": "IP ENGELLENDI",
                    "siddet": "ENGELLENDI",
                    "aciklama": f"{src_ip} Suricata + tekrarlayan saldiri "
                                f"nedeniyle Windows Guvenlik Duvari ile engellendi",
                    "kaynak": f"ip={src_ip}", "mitre": "Savunma: otomatik IP engelleme",
                }
                be["ai"] = ai_rapor(be)
                EVENT_LOG.appendleft(be)
                RAW_Q.put({"tip": "olay", "veri": be})


class ImzaDogrulayici:
    """MAVLink 2 imzasını gerçekten doğrular.

    Sadece "imzalı" işaretine bakmak yetmez: saldırgan rastgele bir anahtarla
    imzalayıp işareti koyabilir. Burada imza, bizim anahtarımızla yeniden
    hesaplanıp karşılaştırılır (SHA-256(anahtar + mesaj) ilk 6 bayt).
    Ayrıca her kaynak için zaman damgası artmak zorundadır; böylece kaydedilip
    yeniden gönderilen eski imzalı mesajlar (replay) da reddedilir.

    Dönüş: "yok" | "gecerli" | "gecersiz" | "tekrar"

    son_zaman, replay korumasının belleğidir. Varsayılan olarak yalnızca
    RAM'de tutulur — backend yeniden başlarsa sıfırlanır ve o ana kadar
    görülen en yeni zaman damgası unutulur (eski bir imzalı paket bu kısa
    pencerede yanlışlıkla "yeni" sayılabilir). durum_dosyasi verilirse bu
    bellek diske de yazılır ve başlangıçta geri yüklenir.
    """

    def __init__(self, key, durum_dosyasi=None):
        self.key = key
        self.son_zaman = {}
        self.durum_dosyasi = Path(durum_dosyasi) if durum_dosyasi else None
        self._son_yazim = 0.0
        self._yukle()

    def _yukle(self):
        if not self.durum_dosyasi or not self.durum_dosyasi.exists():
            return
        try:
            veri = json.loads(self.durum_dosyasi.read_text(encoding="utf-8"))
            for k, v in veri.items():
                link_id, sysid, compid = (int(x) for x in k.split(","))
                self.son_zaman[(link_id, sysid, compid)] = v
            print(f"[backend] replay/tekrar durumu yuklendi: "
                  f"{self.durum_dosyasi} ({len(self.son_zaman)} kaynak)")
        except Exception as e:
            print(f"[backend] UYARI: replay durumu yuklenemedi ({e})")

    def _kaydet(self, zorla=False):
        if not self.durum_dosyasi:
            return
        now = time.time()
        if not zorla and now - self._son_yazim < 0.5:
            return  # cok sik diske yazmayi onlemek icin debounce (0.5 sn)
        self._son_yazim = now
        try:
            self.durum_dosyasi.parent.mkdir(parents=True, exist_ok=True)
            veri = {f"{k[0]},{k[1]},{k[2]}": v for k, v in self.son_zaman.items()}
            self.durum_dosyasi.write_text(json.dumps(veri), encoding="utf-8")
        except Exception as e:
            print(f"[backend] UYARI: replay durumu kaydedilemedi ({e})")

    def kontrol(self, msg):
        if not komut_imzali(msg):
            return "yok"
        buf = bytes(msg.get_msgbuf())
        if len(buf) < 13 + 10:
            return "gecersiz"
        beklenen = hashlib.sha256(self.key + buf[:-6]).digest()[:6]
        if not hmac.compare_digest(buf[-6:], beklenen):
            return "gecersiz"
        link_id = buf[-13]
        zaman = int.from_bytes(buf[-12:-6], "little")
        anahtar = (link_id, msg.get_srcSystem(), msg.get_srcComponent())
        if anahtar in self.son_zaman and zaman <= self.son_zaman[anahtar]:
            return "tekrar"
        self.son_zaman[anahtar] = zaman
        self._kaydet()
        return "gecerli"


class Detector:
    def __init__(self, jump_m=100.0, flood_per_s=200):
        self.jump_m = jump_m
        self.flood_per_s = flood_per_s
        self.guvenilir = None        # son güvenilir konum (lat, lon)
        self.guvenilir_zaman = 0.0
        self.msg_times = {}          # kaynak (sysid) -> deque(son 1 sn zaman damgaları)
        self.flood_active = {}       # kaynak -> bool
        self.last_spoof = 0.0

    def _event(self, tur, siddet, aciklama, kaynak, mitre):
        return {"zaman": time.strftime("%H:%M:%S"), "tur": tur, "siddet": siddet,
                "aciklama": aciklama, "kaynak": kaynak, "mitre": mitre}

    def flood_check(self, src):
        """Kaynak (sysid) başına saniyelik hız sayacı. Eşik aşılınca sadece
        alarm üretmekle kalmaz, akışı GERÇEKTEN kısar: bu çağrı için
        izin_var=False döner ve çağıran paketi iletmeden düşürür — diğer
        kaynaklar (ör. gerçek drone telemetrisi) etkilenmeden devam eder.

        Dönüş: (olay|None, izin_var: bool)
        """
        now = time.time()
        dq = self.msg_times.setdefault(src, deque())
        dq.append(now)
        while dq and now - dq[0] > 1.0:
            dq.popleft()
        hiz = len(dq)
        aktif = self.flood_active.get(src, False)
        olay = None
        if hiz > self.flood_per_s:
            if not aktif:
                self.flood_active[src] = True
                olay = self._event(
                    "FLOOD/DoS", "YUKSEK",
                    f"mesaj hizi {hiz}/s esigi ({self.flood_per_s}) asti, "
                    f"fazla paket dusuruluyor",
                    f"sysid={src}", "T0814 Denial of Service")
            return olay, False
        if aktif and hiz <= self.flood_per_s * 0.5:
            self.flood_active[src] = False
        return None, True

    def on_command(self, msg, imza="yok"):
        out = []
        src = msg.get_srcSystem()
        t = msg.get_type()
        kaynak = f"sysid={src}"
        if t == "COMMAND_LONG":
            krit = CRITICAL.get(msg.command)
            ek = f" ({krit})" if krit else ""
            if imza == "gecersiz":
                out.append(self._event("SAHTE IMZA", "KRITIK",
                          f"yanlis anahtarla imzalanmis komut{ek}", kaynak,
                          "T0855 Unauthorized Command Message"))
            elif imza == "tekrar":
                out.append(self._event("TEKRAR SALDIRISI", "KRITIK",
                          f"eski imzali komut yeniden gonderildi{ek}", kaynak,
                          "T0855 Unauthorized Command Message"))
            elif imza == "yok" and src == LEGIT_GCS_SYSID:
                out.append(self._event("KIMLIK TAKLIDI", "KRITIK",
                          f"operator kimligiyle imzasiz komut{ek}", kaynak,
                          "T0849 Masquerading"))
            elif imza == "yok":
                out.append(self._event("KOMUT ENJEKSIYONU", "KRITIK",
                          f"yetkisiz kaynaktan komut{ek}", kaynak,
                          "T0855 Unauthorized Command Message"))
            elif krit:
                out.append(self._event("KRITIK KOMUT", "BILGI",
                          f"dogru imzali {krit} komutu", kaynak, "T0855"))
        elif t in RECON_MSGS and imza != "gecerli":
            out.append(self._event("KESIF", "ORTA", f"{t} istegi", kaynak,
                      "T0888 Remote System Information Discovery"))
        return out

    def on_telemetry(self, msg):
        """(olaylar, supheli_mi) döndürür.

        Konum, son *güvenilir* konumla karşılaştırılır. Böylece sahte konumlar
        gerçek izi bozmaz: gerçek paketler güvenilir konumu güncel tutar, uzağa
        sıçrayan sahte paketler şüpheli işaretlenir. 3 sn boyunca hiç güvenilir
        paket gelmezse (ör. simülatör yeniden başladı) referans sıfırlanır.
        """
        out = []
        supheli = False
        if msg.get_type() == "GLOBAL_POSITION_INT":
            lat, lon = msg.lat / 1e7, msg.lon / 1e7
            now = time.time()
            if self.guvenilir is None or now - self.guvenilir_zaman > 3.0:
                d = 0.0
            else:
                d = mesafe_m(self.guvenilir[0], self.guvenilir[1], lat, lon)
            if d > self.jump_m:
                supheli = True
                if now - self.last_spoof > 1.5:
                    self.last_spoof = now
                    out.append(self._event("GPS SPOOF", "YUKSEK",
                              f"konum gercek izden {int(d)} m uzaga sicradi",
                              f"sysid={msg.get_srcSystem()}",
                              "T0830 Adversary-in-the-Middle / spoofing"))
            else:
                self.guvenilir = (lat, lon)
                self.guvenilir_zaman = now
        return out, supheli


# ----------------------------- Yapay zeka raporu ----------------------------
MUDAHALE = {
    "KOMUT ENJEKSIYONU": "Mesaj imzalamayi (MAVLink 2) etkinlestir; yetkisiz sysid'i "
                         "engelle; komut kaynagini dogrula.",
    "GPS SPOOF": "Konum tutarliligini capraz kontrol et (IMU/bariyer); supheli "
                 "telemetriyi karantinaya al; sinyal kaynagini izle.",
    "FLOOD/DoS": "Kaynak sysid'e hiz sinirlama uygula; beyaz liste disini dusur; "
                 "kanal kapasitesini izle.",
    "KESIF": "Yetkisiz bilgi isteklerini reddet; kaynagi logla ve alarma bagla.",
    "KRITIK KOMUT": "Komut dogru imzali, yetkili operatorden geldi. Kayit altina al.",
    "KOMUT REDDEDILDI": "Saldiri MAVLink imzalama ile engellendi; drone etkilenmedi. "
                        "Kaynagi logla ve engel listesine ekle.",
    "SAHTE IMZA": "Imza dogrulamasini acik tut; kaynagi engelle. Anahtarin "
                  "sizip sizmadigini kontrol et.",
    "TEKRAR SALDIRISI": "Zaman damgasi kontrolunu acik tut; hattin dinlendigini "
                        "varsay, anahtari yenile.",
    "KIMLIK TAKLIDI": "Kimlik numarasina (sysid) guvenme; yalnizca dogru imzali "
                      "komutlari kabul et (savunmayi ac).",
}


def ai_rapor(olay):
    """Olay icin Turkce rapor. LLM_API_KEY tanimli ise LLM, yoksa sablon."""
    key = os.environ.get("LLM_API_KEY")
    if key:
        try:
            return _llm_rapor(olay, key)
        except Exception:  # LLM hatasinda sablona dus
            pass
    m = MUDAHALE.get(olay["tur"], "Olayi incele ve kaynagi dogrula.")
    return (f"Ne oldu: {olay['tur']} ({olay['siddet']}). {olay['aciklama']}. "
            f"Kaynak {olay['kaynak']}.\n"
            f"ATT&CK: {olay['mitre']}.\n"
            f"Onerilen mudahale: {m}")


def _llm_rapor(olay, key):
    """OpenAI uyumlu bir LLM API'si ile kisa Turkce rapor (opsiyonel).

    Ortam degiskenleri:
      LLM_API_KEY  : API anahtari (zorunlu)
      LLM_API_URL  : chat/completions ucu (varsayilan OpenAI uyumlu)
      LLM_MODEL    : model adi
    """
    import json
    import urllib.request
    url = os.environ.get("LLM_API_URL", "https://api.openai.com/v1/chat/completions")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    prompt = (
        "Bir İHA SOC analistisin. Aşağıdaki MAVLink güvenlik olayını Türkçe, "
        "kısa ve madde madde raporla (Ne oldu / Risk / Önerilen müdahale / "
        "MITRE ATT&CK). Olay: " + json.dumps(olay, ensure_ascii=False)
    )
    body = json.dumps({
        "model": model,
        "max_tokens": 300,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Authorization": f"Bearer {key}",
                 "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"]["content"]


# ----------------------------- Paylaşılan durum -----------------------------
EVENT_LOG = deque(maxlen=200)
LATEST_TEL = {"lat": None, "lon": None, "alt": None, "hdg": None,
              "mode": None, "armed": None, "batarya": None, "gnss_sat": None}
RAW_Q = Queue()          # köprü thread'inden -> async yayına
STATS = {"paket": 0, "alarm": 0, "reddedilen": 0}
STATE = {"defense": False}   # savunma (MAVLink imzalama) açık/kapalı


def komut_imzali(msg):
    """MAVLink 2 mesaji imzali mi? (incompat_flags bit0 = imzali)"""
    try:
        return bool(msg.get_header().incompat_flags & 0x01)
    except Exception:
        return False


def bridge_thread(args):
    tele = mavutil.mavlink_connection("udpin:" + args.tele_in, dialect="common")
    cmd = mavutil.mavlink_connection("udpin:" + args.cmd_in, dialect="common")
    son_adresi_takip_et(tele)
    son_adresi_takip_et(cmd)
    ph, pp = args.to_panel.split(":")
    dh, dp = args.to_drone.split(":")
    to_panel = RawSender(ph, pp)
    to_drone = RawSender(dh, dp)
    STATE["relaunch_mav"] = mavlink2.MAVLink(to_drone, srcSystem=1, srcComponent=1)
    det = Detector(jump_m=args.jump, flood_per_s=args.flood)
    imza_dog = ImzaDogrulayici(SIGNING_KEY, durum_dosyasi=args.imza_durum or None)
    atexit.register(imza_dog._kaydet, zorla=True)
    ip_engel = IpEngelleyici(enabled=args.auto_block, esik=args.block_esik,
                             pencere=args.block_pencere)
    STATE["ip_engel"] = ip_engel
    son_red = {}   # kaynak -> son "reddedildi" olayı zamanı (olay selini önler)
    son_red_tele = {}  # aynısı, telemetri kanalı için
    print(f"[backend] kopru calisiyor: tele {args.tele_in}, cmd {args.cmd_in}")
    if args.auto_block:
        print(f"[backend] otomatik IP engelleme ACIK (esik={args.block_esik}/"
              f"{args.block_pencere}s) — Yonetici olarak calistirin.")

    def ip_takip_ve_engelle(e, kaynak_ip):
        """Olayin ciddiyetine gore (sysid, IP) ciftini sayar; esik asilirsa
        IP'yi gercekten engeller ve panele ek bir 'IP ENGELLENDI' olayi
        gonderir. Sayim sysid'e gore ayrildigi icin ayni IP arkasindaki
        farkli/masum bir sysid'in olaylari bu esige karismaz."""
        if e["siddet"] not in ("KRITIK", "YUKSEK") or not kaynak_ip:
            return
        sysid = None
        kaynak_str = e.get("kaynak", "")
        if kaynak_str.startswith("sysid="):
            try:
                sysid = int(kaynak_str.split("=", 1)[1])
            except ValueError:
                sysid = None
        if ip_engel.kayit(kaynak_ip, sysid=sysid):
            sysid_metni = f" (sysid={sysid})" if sysid is not None else ""
            be = det._event("IP ENGELLENDI", "ENGELLENDI",
                            f"{kaynak_ip}{sysid_metni} tekrarlayan saldiri "
                            f"nedeniyle Windows Guvenlik Duvari ile engellendi",
                            f"ip={kaynak_ip}",
                            "Savunma: otomatik IP engelleme")
            be["ai"] = ai_rapor(be)
            EVENT_LOG.appendleft(be)
            push({"tip": "olay", "veri": be})

    def push(mesaj):
        RAW_Q.put(mesaj)

    red_nedeni = {
        "yok": "imzasiz komut dusuruldu (drone korundu)",
        "gecersiz": "yanlis anahtarla imzali komut dusuruldu (drone korundu)",
        "tekrar": "tekrar gonderilen eski komut dusuruldu (drone korundu)",
    }
    tele_red_nedeni = {
        "yok": "imzasiz telemetri/GPS paketi dusuruldu (sahte konum goz ardi edildi)",
        "gecersiz": "yanlis anahtarla imzali telemetri paketi dusuruldu",
        "tekrar": "tekrar gonderilen eski telemetri paketi dusuruldu",
    }

    while True:
        got = False
        m = tele.recv_match(blocking=False)
        if m is not None:
            got = True
            STATS["paket"] += 1
            src = m.get_srcSystem()
            tele_ip = tele.last_address[0] if tele.last_address else None
            f_olay, izin_var = det.flood_check(src)
            if f_olay:
                STATS["alarm"] += 1
                f_olay["ai"] = ai_rapor(f_olay)
                EVENT_LOG.appendleft(f_olay)
                push({"tip": "olay", "veri": f_olay})
                ip_takip_ve_engelle(f_olay, tele_ip)
            if not izin_var:
                STATS["reddedilen"] += 1  # flood: fazla paket dusuruldu
            else:
                tele_imza = imza_dog.kontrol(m)
                # SAVUNMA: açıkken yalnızca DOĞRU imzalı telemetri/GPS işlenir —
                # GPS spoof (T0830) imzasız/sahte imzalı ise panele hiç yansımaz.
                if STATE["defense"] and tele_imza != "gecerli":
                    STATS["reddedilen"] += 1
                    now = time.time()
                    if now - son_red_tele.get(src, 0.0) >= 1.0:
                        son_red_tele[src] = now
                        e = det._event("SAHTE TELEMETRI REDDEDILDI", "ENGELLENDI",
                                       tele_red_nedeni[tele_imza], f"sysid={src}",
                                       "Savunma: MAVLink 2 mesaj imzalama (telemetri)")
                        e["ai"] = ai_rapor(e)
                        EVENT_LOG.appendleft(e)
                        push({"tip": "olay", "veri": e})
                        ip_takip_ve_engelle({**e, "siddet": "KRITIK"}, tele_ip)
                else:
                    to_panel.send(m.get_msgbuf())
                    olaylar, supheli = det.on_telemetry(m)
                    t = m.get_type()
                    if t == "GLOBAL_POSITION_INT":
                        lat, lon = round(m.lat / 1e7, 6), round(m.lon / 1e7, 6)
                        if supheli:
                            push({"tip": "sahte_konum", "veri": {"lat": lat, "lon": lon}})
                        else:
                            LATEST_TEL["lat"], LATEST_TEL["lon"] = lat, lon
                            LATEST_TEL["alt"] = round(m.relative_alt / 1000.0, 1)
                            LATEST_TEL["hdg"] = None if m.hdg == 65535 else m.hdg / 100.0
                            push({"tip": "telemetri", "veri": dict(LATEST_TEL)})
                    elif (t == "HEARTBEAT" and m.get_srcSystem() == 1
                          and m.type == mavlink2.MAV_TYPE_QUADROTOR):
                        LATEST_TEL["mode"] = MODLAR.get(m.custom_mode, str(m.custom_mode))
                        LATEST_TEL["armed"] = bool(
                            m.base_mode & mavlink2.MAV_MODE_FLAG_SAFETY_ARMED)
                    elif t == "SYS_STATUS":
                        LATEST_TEL["batarya"] = m.battery_remaining
                        push({"tip": "telemetri", "veri": dict(LATEST_TEL)})
                    elif t == "GPS_RAW_INT":
                        LATEST_TEL["gnss_sat"] = m.satellites_visible
                        push({"tip": "telemetri", "veri": dict(LATEST_TEL)})
                    for e in olaylar:
                        STATS["alarm"] += 1
                        e["ai"] = ai_rapor(e)
                        EVENT_LOG.appendleft(e)
                        push({"tip": "olay", "veri": e})
                        ip_takip_ve_engelle(e, tele_ip)
        m = cmd.recv_match(blocking=False)
        if m is not None:
            got = True
            STATS["paket"] += 1
            cmd_ip = cmd.last_address[0] if cmd.last_address else None
            f_olay, izin_var = det.flood_check(m.get_srcSystem())
            if f_olay:
                STATS["alarm"] += 1
                f_olay["ai"] = ai_rapor(f_olay)
                EVENT_LOG.appendleft(f_olay)
                push({"tip": "olay", "veri": f_olay})
                ip_takip_ve_engelle(f_olay, cmd_ip)
            if not izin_var:
                STATS["reddedilen"] += 1  # flood: fazla paket dusuruldu
                continue
            imza = imza_dog.kontrol(m)
            # SAVUNMA: açıkken yalnızca DOĞRU imzalı komutlar drona iletilir
            if (STATE["defense"] and m.get_type() == "COMMAND_LONG"
                    and imza != "gecerli"):
                STATS["reddedilen"] += 1
                src = m.get_srcSystem()
                now = time.time()
                if now - son_red.get(src, 0.0) >= 1.0:
                    son_red[src] = now
                    e = det._event("KOMUT REDDEDILDI", "ENGELLENDI",
                                   red_nedeni[imza], f"sysid={src}",
                                   "Savunma: MAVLink 2 mesaj imzalama")
                    e["ai"] = ai_rapor(e)
                    EVENT_LOG.appendleft(e)
                    push({"tip": "olay", "veri": e})
                    ip_takip_ve_engelle({**e, "siddet": "KRITIK"}, cmd_ip)
                continue  # drona GÖNDERME
            to_drone.send(m.get_msgbuf())
            for e in det.on_command(m, imza):
                STATS["alarm"] += 1
                e["ai"] = ai_rapor(e)
                EVENT_LOG.appendleft(e)
                push({"tip": "olay", "veri": e})
                ip_takip_ve_engelle(e, cmd_ip)
        if not got:
            time.sleep(0.002)


# ----------------------------- Web / API ------------------------------------
@asynccontextmanager
async def lifespan(app):
    asyncio.create_task(fanout())
    yield


app = FastAPI(title="İHA SOC", lifespan=lifespan)
PANEL_DIR = Path(__file__).resolve().parent.parent / "panel"
PANEL = PANEL_DIR / "index.html"
subscribers = set()
app.mount("/assets", StaticFiles(directory=str(PANEL_DIR / "assets")), name="assets")


@app.get("/")
def index():
    return FileResponse(str(PANEL))


@app.get("/events")
def events():
    return JSONResponse({"stats": STATS, "defense": STATE["defense"],
                         "olaylar": list(EVENT_LOG)[:50]})


@app.post("/defense")
def set_defense(on: bool):
    STATE["defense"] = bool(on)
    return {"defense": STATE["defense"]}


@app.post("/relaunch")
def relaunch():
    """Operatör yetkisiyle drone'u yeniden kaldırır (örn. LAND/RTL sonrası
    zeminde kalmışsa). Köprü, komutu savunma denetiminden bağımsız olarak
    doğrudan drona iletir; gerçek bir saha operasyonunda böyle bir eylem
    yetkili erişim ve denetim gerektirir, burada demo kolaylığı için anlıktır.
    """
    mav = STATE.get("relaunch_mav")
    if mav is None:
        return JSONResponse({"ok": False, "hata": "kopru henuz hazir degil"},
                             status_code=503)
    mav.command_long_send(
        1, mavlink2.MAV_COMP_ID_AUTOPILOT1,
        mavlink2.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, 0, 0)
    return {"ok": True}


@app.get("/blocked")
def blocked():
    ip_engel = STATE.get("ip_engel")
    if not ip_engel:
        return JSONResponse({"enabled": False, "ips": []})
    return JSONResponse({
        "enabled": ip_engel.enabled,
        "ips": sorted(ip_engel.engelli),
        "sysid": {ip: ip_engel.engelleyen_sysid.get(ip) for ip in ip_engel.engelli},
    })


@app.post("/unblock-all")
def unblock_all():
    ip_engel = STATE.get("ip_engel")
    if ip_engel:
        ip_engel.temizle()
    return {"ok": True}


@app.websocket("/ws")
async def ws(ws: WebSocket):
    await ws.accept()
    q = asyncio.Queue()
    subscribers.add(q)
    # anlık durum
    await ws.send_json({"tip": "durum", "veri": dict(LATEST_TEL)})
    for e in list(EVENT_LOG)[:20][::-1]:
        await ws.send_json({"tip": "olay", "veri": e})
    try:
        while True:
            mesaj = await q.get()
            await ws.send_json(mesaj)
    except WebSocketDisconnect:
        pass
    finally:
        subscribers.discard(q)


async def fanout():
    """RAW_Q'dan al, tüm abonelere dağıt."""
    while True:
        try:
            while True:
                mesaj = RAW_Q.get_nowait()
                for q in list(subscribers):
                    q.put_nowait(mesaj)
        except Empty:
            pass
        await asyncio.sleep(0.03)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tele-in", default="127.0.0.1:14560")
    ap.add_argument("--cmd-in", default="127.0.0.1:14561")
    ap.add_argument("--to-panel", default="127.0.0.1:14570")
    ap.add_argument("--to-drone", default="127.0.0.1:14571")
    ap.add_argument("--jump", type=float, default=100.0)
    ap.add_argument("--flood", type=int, default=200)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1",
                    help="panel/WS icin dinlenecek arayuz. Iki bilgisayarli "
                         "LAN demosunda 0.0.0.0 verin.")
    ap.add_argument("--auto-block", action="store_true",
                    help="tekrarlayan saldiri goren kaynak IP'yi Windows "
                         "Guvenlik Duvari ile otomatik engelle (Yonetici gerekir)")
    ap.add_argument("--block-esik", type=int, default=3,
                    help="otomatik engelleme icin esik (kac olay)")
    ap.add_argument("--block-pencere", type=float, default=5.0,
                    help="otomatik engelleme pencere suresi (saniye)")
    ap.add_argument("--suricata-eve", default=None,
                    help="Suricata'nin eve.json log dosyasi yolu; verilirse "
                         "IDS alarmlari da panele akar (bkz. docs/SURICATA.md)")
    ap.add_argument("--imza-durum", default="backend/.durum/imza_durum.json",
                    help="replay/tekrar korumasi icin son zaman damgalarinin "
                         "kaydedildigi dosya; backend yeniden baslayinca "
                         "sifirlanmamasi icin kullanilir. Devre disi birakmak "
                         "icin bos string verin: --imza-durum=''")
    args = ap.parse_args()

    t = threading.Thread(target=bridge_thread, args=(args,), daemon=True)
    t.start()
    if args.suricata_eve:
        ts = threading.Thread(target=suricata_tail_thread,
                              args=(args.suricata_eve,), daemon=True)
        ts.start()
    print(f"[backend] panel: http://localhost:{args.port}  (dinleme: {args.host})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
