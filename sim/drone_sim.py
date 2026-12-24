#!/usr/bin/env python3
"""İHA MAVLink simülatörü.

Kalkış yapar, ev noktası etrafında dairesel devriye (AUTO) uçar; RTL
komutuyla gerçekten eve döner (sadece tırmanıp/alçalmaz, ev noktasına
seyahat eder), LAND ile bulunduğu yerde iner. Başlık (heading) yumuşak
döner, konuma küçük bir GPS gürültüsü eklenir — panoldaki uçuş ekranında
gerçekçi, kapalı bir devriye izi görünür (sonsuza kaçan düz bir çizgi yerine).
"""
import argparse
import math
import os
import random
import socket
import time

from pymavlink import mavutil
from pymavlink.dialects.v20 import common as mavlink2

SYSID = 1
COMPID = mavlink2.MAV_COMP_ID_AUTOPILOT1

M_PER_DEG_LAT = 111320.0


def _imza_anahtarini_yukle():
    """backend/app.py ve tools/gcs_signed.py ile aynı mantık:
    IHA_SOC_SIGNING_KEY (64 hex karakter) tanımlıysa onu, değilse demo
    sabit anahtarı kullanır. Üçünde de aynı anahtar olmalı."""
    hexkey = os.environ.get("IHA_SOC_SIGNING_KEY")
    if hexkey:
        try:
            key = bytes.fromhex(hexkey)
            if len(key) != 32:
                raise ValueError(f"anahtar 32 bayt olmali, {len(key)} bayt geldi")
            return key
        except ValueError as e:
            print(f"[sim] UYARI: IHA_SOC_SIGNING_KEY gecersiz ({e}), "
                  f"demo sabit anahtarina donuluyor.")
    else:
        print("[sim] UYARI: IHA_SOC_SIGNING_KEY tanimli degil, demo SABIT "
              "anahtar kullaniliyor (backend ile ayni olmali).")
    return bytes([0x01]) * 32


SIGNING_KEY = _imza_anahtarini_yukle()


class UDPSender:
    """MAVLink mesajlarini ham UDP soketiyle gonderir (hedef portu bind etmez).

    Giden tum telemetri MAVLink 2 imzasiyla imzalanir: savunma acikken
    backend, imzasiz/sahte imzali GPS/telemetri paketlerini (GPS spoof,
    T0830) gercekten reddedebilsin diye. Saldirganin gercek anahtari
    bilmedigi icin kendi sahte paketlerini bu imzayla taklit edemez."""

    def __init__(self, host, port, sysid, compid):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.addr = (host, int(port))
        self.mav = mavlink2.MAVLink(self, srcSystem=sysid, srcComponent=compid)
        self.mav.signing.secret_key = SIGNING_KEY
        self.mav.signing.sign_outgoing = True
        self.mav.signing.link_id = 0
        self.mav.signing.timestamp = int(time.time() * 1e5) & 0xFFFFFFFFFFFF

    def write(self, data):
        self.sock.sendto(data, self.addr)


def acı_fark(hedef, mevcut):
    """İki açı (derece) arasındaki en kısa farkı [-180, 180] aralığında döndürür."""
    d = (hedef - mevcut + 180.0) % 360.0 - 180.0
    return d


def yatay_mesafe_m(lat1, lon1, lat2, lon2):
    dlat = (lat2 - lat1) * M_PER_DEG_LAT
    dlon = (lon2 - lon1) * M_PER_DEG_LAT * math.cos(math.radians(lat1))
    return math.hypot(dlat, dlon)


def yon_derece(lat1, lon1, lat2, lon2):
    dlat = (lat2 - lat1) * M_PER_DEG_LAT
    dlon = (lon2 - lon1) * M_PER_DEG_LAT * math.cos(math.radians(lat1))
    return math.degrees(math.atan2(dlon, dlat)) % 360.0


class DroneState:
    """Basit ama gerçekçi uçuş modeli: kalkış -> dairesel devriye -> RTL/LAND."""

    MAX_DONUS_HIZI = 45.0     # derece/sn — başlık ne kadar hızlı dönebilir
    DEVRIYE_HIZI = 12.0       # m/s
    RTL_HIZ = 10.0            # m/s
    INIS_HIZI = 3.5           # m/s (dikey)
    TIRMANMA_HIZI = 5.0       # m/s (dikey)

    def __init__(self, radius_m=120.0):
        self.home_lat = 39.925018
        self.home_lon = 32.836956
        self.radius_m = radius_m
        self.angle = 0.0          # devriye açısı (derece), 0..360 döngü

        self.armed = False
        self.mode = "AUTO"
        # Kalkışı doğrudan devriye çemberinin başlangıç noktasında yap (ev
        # noktasında değil): böylece tırmanma bitip devriyeye geçerken konum
        # bir anda radius_m kadar "ışınlanmaz" — backend'in GPS-sıçrama
        # dedektörünü yanlışlıkla tetiklememiş olur.
        self.lat = self.home_lat + (self.radius_m * math.cos(0.0)) / M_PER_DEG_LAT
        self.lon = self.home_lon + (self.radius_m * math.sin(0.0)) / (
            M_PER_DEG_LAT * math.cos(math.radians(self.home_lat))
        )
        self.alt = 0.0
        self.target_alt = 50.0
        self.heading = 0.0
        self.ground_speed = 0.0
        self.battery = 100.0
        self.t0 = time.time()
        self.boot_ms = 0

    # -- yardımcılar ---------------------------------------------------
    def _hedefe_dogru_don(self, hedef_heading, dt):
        fark = acı_fark(hedef_heading, self.heading)
        adim = max(-self.MAX_DONUS_HIZI * dt, min(self.MAX_DONUS_HIZI * dt, fark))
        self.heading = (self.heading + adim) % 360.0

    def _ilerle(self, mesafe_m):
        self.lat += (mesafe_m * math.cos(math.radians(self.heading))) / M_PER_DEG_LAT
        self.lon += (mesafe_m * math.sin(math.radians(self.heading))) / (
            M_PER_DEG_LAT * math.cos(math.radians(self.lat))
        )

    # -- ana döngü -------------------------------------------------------
    def step(self, dt):
        self.boot_ms = int((time.time() - self.t0) * 1000)
        if not self.armed:
            self.ground_speed = 0.0
            return

        if self.mode == "AUTO":
            if self.alt < self.target_alt - 0.1:
                # Önce tırman, devriyeye hedef irtifada başla.
                self.alt = min(self.target_alt, self.alt + self.TIRMANMA_HIZI * dt)
                self.ground_speed = 0.0
            else:
                # Ev noktası etrafında sabit yarıçapta dairesel devriye.
                acisal_hiz = math.degrees(self.DEVRIYE_HIZI / max(self.radius_m, 1.0))
                self.angle = (self.angle + acisal_hiz * dt) % 360.0
                hedef_lat = self.home_lat + (
                    self.radius_m * math.cos(math.radians(self.angle))
                ) / M_PER_DEG_LAT
                hedef_lon = self.home_lon + (
                    self.radius_m * math.sin(math.radians(self.angle))
                ) / (M_PER_DEG_LAT * math.cos(math.radians(self.home_lat)))
                hedef_heading = yon_derece(self.lat, self.lon, hedef_lat, hedef_lon)
                self._hedefe_dogru_don(hedef_heading, dt)
                self.ground_speed = self.DEVRIYE_HIZI
                self.lat, self.lon = hedef_lat, hedef_lon

        elif self.mode == "RTL":
            mesafe = yatay_mesafe_m(self.lat, self.lon, self.home_lat, self.home_lon)
            if mesafe > 3.0:
                # Önce yatayda eve dön.
                hedef_heading = yon_derece(self.lat, self.lon, self.home_lat, self.home_lon)
                self._hedefe_dogru_don(hedef_heading, dt)
                self.ground_speed = self.RTL_HIZ
                self._ilerle(min(mesafe, self.ground_speed * dt))
            else:
                # Eve varıldı, şimdi in.
                self.ground_speed = 0.0
                self.alt = max(0.0, self.alt - self.INIS_HIZI * dt)
                if self.alt <= 0.1:
                    self.armed = False

        elif self.mode == "LAND":
            # Bulunduğu yerde iner (yatay hareket yok).
            self.ground_speed = max(0.0, self.ground_speed - 3.0 * dt)
            self._ilerle(self.ground_speed * dt)
            self.alt = max(0.0, self.alt - self.INIS_HIZI * dt)
            if self.alt <= 0.1:
                self.armed = False

        self.battery = max(0.0, self.battery - 0.008 * dt)   # ~3.5 saat uçuş

    def gps_gurultulu(self):
        """Gerçek GPS alıcısına benzer, küçük (~<1 m) rastgele konum gürültüsü.
        Tespit eşiği (100 m) ile karşılaştırıldığında ihmal edilebilir; sadece
        iz çizgisini hafif kıvrımlı ve gerçekçi gösterir."""
        jit = 0.0000015  # ~0.15 m
        return self.lat + random.uniform(-jit, jit), self.lon + random.uniform(-jit, jit)


MODE_MAP = {
    mavlink2.MAV_CMD_NAV_LAND: "LAND",
    mavlink2.MAV_CMD_NAV_RETURN_TO_LAUNCH: "RTL",
}

# ArduCopter uçuş modu numaraları; HEARTBEAT içinde gönderilir
CUSTOM_MODE = {"AUTO": 3, "RTL": 6, "LAND": 9}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="127.0.0.1:14560")
    ap.add_argument("--in", dest="inp", default="127.0.0.1:14561")
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--radius", type=float, default=120.0,
                    help="devriye yarıçapı (metre)")
    ap.add_argument("--alt", type=float, default=50.0,
                    help="devriye irtifası (metre)")
    args = ap.parse_args()

    out_host, out_port = args.out.split(":")
    tx = UDPSender(out_host, out_port, SYSID, COMPID)
    rx = mavutil.mavlink_connection("udpin:" + args.inp, dialect="common")

    st = DroneState(radius_m=args.radius)
    st.target_alt = args.alt
    st.armed = True
    period = 1.0 / args.rate
    last = time.time()
    hb_last = 0.0
    hb_last2 = 0.0
    durum_last = 0.0

    print("=" * 56)
    print(" İHA MAVLink Simülatörü")
    print(f"  telemetri -> {args.out}   komut <- {args.inp}")
    print(f"  ev noktası: {st.home_lat:.6f}, {st.home_lon:.6f}")
    print(f"  devriye: yarıçap {args.radius:.0f} m, irtifa {args.alt:.0f} m")
    print("=" * 56)

    while True:
        now = time.time()
        dt = now - last
        last = now
        st.step(dt)

        msg = rx.recv_match(blocking=False)
        while msg is not None:
            if msg.get_type() == "COMMAND_LONG":
                cmd = msg.command
                if cmd == mavlink2.MAV_CMD_COMPONENT_ARM_DISARM:
                    st.armed = bool(msg.param1 >= 0.5)
                    print(f"[sim] ARM/DISARM -> armed={st.armed}")
                elif cmd == mavlink2.MAV_CMD_NAV_TAKEOFF:
                    st.armed = True
                    st.mode = "AUTO"
                    print("[sim] YENIDEN KALKIS -> mod=AUTO, armed=True")
                elif cmd in MODE_MAP:
                    st.mode = MODE_MAP[cmd]
                    print(f"[sim] komut -> mod={st.mode}")
            msg = rx.recv_match(blocking=False)

        if now - hb_last >= 1.0:
            tx.mav.heartbeat_send(
                mavlink2.MAV_TYPE_QUADROTOR,
                mavlink2.MAV_AUTOPILOT_ARDUPILOTMEGA,
                mavlink2.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
                | (mavlink2.MAV_MODE_FLAG_SAFETY_ARMED if st.armed else 0),
                CUSTOM_MODE.get(st.mode, 0),
                mavlink2.MAV_STATE_ACTIVE if st.armed else mavlink2.MAV_STATE_STANDBY,
            )
            hb_last = now

        g_lat, g_lon = st.gps_gurultulu()
        tx.mav.global_position_int_send(
            st.boot_ms,
            int(g_lat * 1e7), int(g_lon * 1e7),
            int(st.alt * 1000), int(st.alt * 1000),
            0, 0, 0,
            int(st.heading * 100),
        )

        if now - hb_last2 >= 1.0:
            tx.mav.sys_status_send(
                0, 0, 0, 200,
                int(10500 + 39 * st.battery), -1, int(st.battery),
                0, 0, 0, 0, 0, 0,
            )
            sats = 11 + round(2 * math.sin(now / 7.0)) + random.randint(-1, 1)
            tx.mav.gps_raw_int_send(
                int(st.boot_ms * 1000), 3,
                int(g_lat * 1e7), int(g_lon * 1e7), int(st.alt * 1000),
                65535, 65535, int(st.ground_speed * 100), int(st.heading * 100),
                max(6, sats),
            )
            hb_last2 = now

        if now - durum_last >= 2.0:
            print(f"[sim] mod={st.mode:<4} armed={str(st.armed):<5} "
                  f"irtifa={st.alt:5.1f}m hız={st.ground_speed:4.1f}m/s "
                  f"batarya=%{st.battery:4.1f}")
            durum_last = now

        time.sleep(period)


if __name__ == "__main__":
    main()
