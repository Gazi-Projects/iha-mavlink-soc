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
import hashlib
import hmac
import math
from contextlib import asynccontextmanager
import os
import socket
import threading
import time
from collections import deque
from pathlib import Path
from queue import Queue, Empty

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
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

# Operatör (tools/gcs_signed.py) ile köprünün paylaştığı gizli anahtar.
# İkisinde de aynı olmalıdır. Demo amaçlı sabit; gerçek sistemde güvenli
# bir yerde saklanır ve her araca ayrı anahtar verilir.
SIGNING_KEY = bytes([0x01]) * 32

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


class ImzaDogrulayici:
    """MAVLink 2 imzasını gerçekten doğrular.

    Sadece "imzalı" işaretine bakmak yetmez: saldırgan rastgele bir anahtarla
    imzalayıp işareti koyabilir. Burada imza, bizim anahtarımızla yeniden
    hesaplanıp karşılaştırılır (SHA-256(anahtar + mesaj) ilk 6 bayt).
    Ayrıca her kaynak için zaman damgası artmak zorundadır; böylece kaydedilip
    yeniden gönderilen eski imzalı mesajlar (replay) da reddedilir.

    Dönüş: "yok" | "gecerli" | "gecersiz" | "tekrar"
    """

    def __init__(self, key):
        self.key = key
        self.son_zaman = {}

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
        return "gecerli"


class Detector:
    def __init__(self, jump_m=100.0, flood_per_s=200):
        self.jump_m = jump_m
        self.flood_per_s = flood_per_s
        self.guvenilir = None        # son güvenilir konum (lat, lon)
        self.guvenilir_zaman = 0.0
        self.msg_times = deque()
        self.flood_active = False
        self.last_spoof = 0.0

    def _event(self, tur, siddet, aciklama, kaynak, mitre):
        return {"zaman": time.strftime("%H:%M:%S"), "tur": tur, "siddet": siddet,
                "aciklama": aciklama, "kaynak": kaynak, "mitre": mitre}

    def _flood_check(self, src):
        now = time.time()
        self.msg_times.append(now)
        while self.msg_times and now - self.msg_times[0] > 1.0:
            self.msg_times.popleft()
        hiz = len(self.msg_times)
        if hiz > self.flood_per_s and not self.flood_active:
            self.flood_active = True
            return self._event("FLOOD/DoS", "YUKSEK",
                               f"mesaj hizi {hiz}/s esigi ({self.flood_per_s}) asti",
                               f"sysid={src}", "T0814 Denial of Service")
        if hiz <= self.flood_per_s * 0.5:
            self.flood_active = False
        return None

    def on_command(self, msg, imza="yok"):
        out = []
        src = msg.get_srcSystem()
        f = self._flood_check(src)
        if f:
            out.append(f)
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
        f = self._flood_check(msg.get_srcSystem())
        if f:
            out.append(f)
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
              "mode": None, "armed": None}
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
    ph, pp = args.to_panel.split(":")
    dh, dp = args.to_drone.split(":")
    to_panel = RawSender(ph, pp)
    to_drone = RawSender(dh, dp)
    det = Detector(jump_m=args.jump, flood_per_s=args.flood)
    imza_dog = ImzaDogrulayici(SIGNING_KEY)
    son_red = {}   # kaynak -> son "reddedildi" olayı zamanı (olay selini önler)
    print(f"[backend] kopru calisiyor: tele {args.tele_in}, cmd {args.cmd_in}")

    def push(mesaj):
        RAW_Q.put(mesaj)

    red_nedeni = {
        "yok": "imzasiz komut dusuruldu (drone korundu)",
        "gecersiz": "yanlis anahtarla imzali komut dusuruldu (drone korundu)",
        "tekrar": "tekrar gonderilen eski komut dusuruldu (drone korundu)",
    }

    while True:
        got = False
        m = tele.recv_match(blocking=False)
        if m is not None:
            got = True
            STATS["paket"] += 1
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
            for e in olaylar:
                STATS["alarm"] += 1
                e["ai"] = ai_rapor(e)
                EVENT_LOG.appendleft(e)
                push({"tip": "olay", "veri": e})
        m = cmd.recv_match(blocking=False)
        if m is not None:
            got = True
            STATS["paket"] += 1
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
                continue  # drona GÖNDERME
            to_drone.send(m.get_msgbuf())
            for e in det.on_command(m, imza):
                STATS["alarm"] += 1
                e["ai"] = ai_rapor(e)
                EVENT_LOG.appendleft(e)
                push({"tip": "olay", "veri": e})
        if not got:
            time.sleep(0.002)


# ----------------------------- Web / API ------------------------------------
@asynccontextmanager
async def lifespan(app):
    asyncio.create_task(fanout())
    yield


app = FastAPI(title="İHA SOC", lifespan=lifespan)
PANEL = Path(__file__).resolve().parent.parent / "panel" / "index.html"
subscribers = set()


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
    args = ap.parse_args()

    t = threading.Thread(target=bridge_thread, args=(args,), daemon=True)
    t.start()
    print(f"[backend] panel: http://localhost:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
