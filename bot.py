""""Klip al", "bunu kliple" gibi sözlerle (istenirse gülünce de) OBS tekrar arabelleğini kaydeden bot.

python gui.py              pencereli kullanım
python bot.py              penceresiz kullanım
python bot.py --test       klip almaz, duyduğu komut kelimelerini gösterir
python bot.py --mikrofonlar
python bot.py --dosya x.wav   16 kHz mono wav üzerinde dener, klip almaz
"""
import argparse
import configparser
import logging
import queue
import shutil
import sys
import threading
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

KLASOR = Path(__file__).resolve().parent
HIZ = 16000
BLOK = 4000            # 0,25 sn
PENCERE = 15600        # YAMNet'in beklediği uzunluk
GULME_SINIFLARI = [13, 15, 16, 17, 18]  # Laughter, Giggle, Snicker, Belly laugh, Chuckle

# "kliple" modelin sözlüğünde yok; "klip ile" aynı sese denk geliyor.
AL = ["al", "alın", "alsana", "alsanıza", "alalım"]
KOMUTLAR = ["bunu klip ile"] + [f"{bas}klip {al}" for al in AL for bas in ("", "bunu ", "chat ", "chat bunu ")]
# Benzer sesli cümleler. Bunlar olmazsa model onları da komuta benzetir.
BENZERLER = ["bunu kilit ile", "bunu ekip ile", "ekip", "kitap", "kalp", "birlikte", "yapalım", "kanal", "chat", "komik", "bunu", "klip", "ile", "al", "bunu al", "bunu bir", "[unk]"] + AL[1:]
CIFTLER = {("bunu", "klip"), ("chat", "klip")} | {("klip", al) for al in AL}


class Algilayici:
    """Ses bloklarını alır; klip alınması gereken anda sebebini döndürür."""

    def __init__(self, ayar, gulme=True, model=None):
        from ai_edge_litert.interpreter import Interpreter
        import vosk

        self.gulme_acik = gulme and ayar.getboolean("gulunce_klip_al")
        self.esik = ayar.getfloat("gulme_esigi")
        self.bekleme = ayar.getfloat("gulme_sonrasi_bekleme")
        self.ara = ayar.getfloat("klipler_arasi_sure")
        self.komut_guven = ayar.getfloat("komut_guveni")

        self.yamnet = Interpreter(model_path=str(KLASOR / "modeller" / "yamnet.tflite"), num_threads=1)
        self.yamnet.allocate_tensors()
        self.giris = self.yamnet.get_input_details()[0]["index"]
        self.cikis = self.yamnet.get_output_details()[0]["index"]

        import json
        self.json = json
        vosk.SetLogLevel(-1)
        self.model = model or vosk.Model(str(KLASOR / "modeller" / "vosk-model-small-tr-0.3"))
        self.vosk = vosk.KaldiRecognizer(self.model, HIZ, json.dumps(KOMUTLAR + BENZERLER, ensure_ascii=False))
        self.vosk.SetWords(True)

        self.tampon = np.zeros(PENCERE, dtype=np.float32)
        self.son_skorlar = deque(maxlen=4)
        self.zaman = 0.0
        self.skor = 0.0
        self.gulme_klibi_zamani = None
        self.guluyor = False
        self.son_komut = -1e9
        self.cumledeki_komut = 0
        self.onceki_ara = 0
        self.duyulan = ""
        self.son_klip = -1e9

    def _gulme_skoru(self):
        self.yamnet.set_tensor(self.giris, self.tampon)
        self.yamnet.invoke()
        return float(self.yamnet.get_tensor(self.cikis)[0][GULME_SINIFLARI].max())

    def _komut_var(self, pcm):
        """Cümlenin bitmesini beklemez; komut konuşma sürerken de yakalanır."""
        if self.vosk.AcceptWaveform(pcm.tobytes()):
            sonuc = self.json.loads(self.vosk.Result())
            self.duyulan = " ".join(f"{k['word']}({k['conf']:.2f})" for k in sonuc.get("result", []))
            yeni = self.komut_say(sonuc) > self.cumledeki_komut
            self.cumledeki_komut = self.onceki_ara = 0
            return yeni
        # Ara sonuç oynak olduğu için iki blok üst üste aynı şeyi duymak gerekir.
        kelimeler = self.json.loads(self.vosk.PartialResult()).get("partial", "").split()
        ara = self._cift_say(kelimeler)
        kesin = min(ara, self.onceki_ara)
        self.onceki_ara = ara
        if kesin > self.cumledeki_komut:
            self.cumledeki_komut = kesin
            return True
        return False

    @staticmethod
    def _cift_say(kelimeler):
        sayi = i = 0
        while i < len(kelimeler) - 1:
            if (kelimeler[i], kelimeler[i + 1]) in CIFTLER:
                sayi += 1
                i += 1 if kelimeler[i] == "klip" else 2   # "bunu klip al" tek komuttur
            i += 1
        return sayi

    def komut_say(self, sonuc):
        kelimeler = [k["word"] if k["conf"] >= (self.komut_guven if k["word"] == "klip" else 0.45) else "?"
                     for k in sonuc.get("result", [])]
        return self._cift_say(kelimeler)

    def isle(self, pcm):
        self.zaman += len(pcm) / HIZ
        self.tampon = np.concatenate([self.tampon, pcm.astype(np.float32) / 32768])[-PENCERE:]
        self.skor = self._gulme_skoru() if self.gulme_acik else 0.0
        self.son_skorlar.append(self.skor)

        # Aynı komutu üst üste söyleyince neredeyse aynı klip birkaç kez alınmasın.
        if self._komut_var(pcm):
            if self.zaman - self.son_komut >= 5:
                self.son_komut = self.zaman
                return self._klip("sesli komut")
            print("Komut duyuldu, az önceki klip bunu da kapsıyor.")

        gulme = sum(s >= self.esik for s in self.son_skorlar) >= 2
        if gulme and not self.guluyor and self.gulme_klibi_zamani is None:
            kalan = self.ara - (self.zaman - self.son_klip)
            if kalan > 0:
                print(f"Gülme algılandı ama yeni klip için {kalan:.0f} sn daha var.")
        if gulme and self.gulme_klibi_zamani is None and self.zaman - self.son_klip >= self.ara:
            self.gulme_klibi_zamani = self.zaman + self.bekleme
            print(f"Gülme algılandı ({max(self.son_skorlar):.2f}), {self.bekleme:g} sn sonra klip alınacak.")
        self.guluyor = gulme
        if self.gulme_klibi_zamani is not None and self.zaman >= self.gulme_klibi_zamani:
            return self._klip("gülme")
        return None

    def _klip(self, sebep):
        self.gulme_klibi_zamani = None
        if sebep == "gülme":
            self.son_klip = self.zaman
        else:   # komut uzun bekletmesin; 5 sn, aynı gülmeye ikinci klibi önler
            self.son_klip = max(self.son_klip, self.zaman - self.ara + 5)
        return sebep


class Obs:
    """Her işlemde yeniden bağlanır; OBS kapanıp açılsa da bot çalışmaya devam eder."""

    def __init__(self, ayar):
        self.ayar = dict(host=ayar["adres"], port=ayar.getint("port"), password=ayar["sifre"], timeout=3)

    def _baglan(self):
        import obsws_python
        return obsws_python.ReqClient(**self.ayar)

    def durum(self):
        """(hazır mı, açıklama) döndürür."""
        try:
            with self._baglan() as c:
                if c.get_replay_buffer_status().output_active:
                    return True, "OBS bağlı, tekrar arabelleği çalışıyor."
                return False, "OBS bağlı ama tekrar arabelleği kapalı. OBS'te Tekrar Arabelleğini Başlat'a bas."
        except Exception as e:
            return False, self._hata(e)

    @staticmethod
    def _hata(e):
        if getattr(e, "code", None) == 604:
            return "OBS bağlı ama tekrar arabelleği etkin değil. OBS > Ayarlar > Çıkış'tan etkinleştir."
        if isinstance(e, (ConnectionRefusedError, TimeoutError)):
            return "OBS'e ulaşılamadı. OBS açık mı, WebSocket sunucusu etkin mi?"
        if "lost" in str(e) or "authentication" in str(e).lower() or "password" in str(e).lower():
            return "OBS bağlantıyı reddetti, büyük ihtimalle şifre yanlış."
        return f"OBS hatası: {e or type(e).__name__}"

    def kaydet(self):
        """Klibi kaydeder, dosya yolunu döndürür; olmazsa None."""
        try:
            with self._baglan() as c:
                if not c.get_replay_buffer_status().output_active:
                    print("KLİP ALINAMADI: OBS'te tekrar arabelleği kapalı.")
                    return None
                onceki = c.get_last_replay_buffer_replay().saved_replay_path
                c.save_replay_buffer()
                for _ in range(20):
                    time.sleep(0.25)
                    yol = c.get_last_replay_buffer_replay().saved_replay_path
                    if yol and yol != onceki:
                        print(f"KLİP KAYDEDİLDİ: {yol}")
                        return yol
                print("Kaydet komutu gönderildi ama OBS yeni dosyayı bildirmedi. Kayıt klasörünü kontrol et.")
        except Exception as e:
            print(f"KLİP ALINAMADI. {self._hata(e)}")
        return None


def mikrofonlar():
    import sounddevice as sd
    # MME, 16 kHz'e çevirmeyi Windows'a yaptırır; diğer sürücüler bunu reddedebiliyor.
    mme = next(i for i, h in enumerate(sd.query_hostapis()) if h["name"] == "MME")
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
            if d["hostapi"] == mme and d["max_input_channels"] > 0]


def mikrofon_bul(ad):
    liste = mikrofonlar()
    for i, isim in liste:
        if ad.lower() in isim.lower():
            return i, isim
    raise RuntimeError(f"'{ad}' adlı mikrofon yok. Bulunanlar: " + ", ".join(n for _, n in liste))


def mikrofon_bloklari(ad, dur):
    import sounddevice as sd
    while not dur.is_set():
        try:
            no, isim = mikrofon_bul(ad)
            kuyruk = queue.Queue()
            with sd.InputStream(device=no, samplerate=HIZ, channels=1, dtype="int16", blocksize=BLOK,
                                callback=lambda veri, *_: kuyruk.put(veri[:, 0].copy())):
                print(f"Dinleniyor: {isim}")
                while not dur.is_set():
                    yield kuyruk.get(timeout=5)
        except (queue.Empty, sd.PortAudioError, RuntimeError) as e:
            print(f"Mikrofon sorunu: {e or 'ses gelmiyor'}. 5 sn sonra tekrar denenecek.")
            dur.wait(5)
            sd._terminate()   # takılıp çıkarılan mikrofonu görmek için aygıt listesini yenile
            sd._initialize()


def masaustu_bloklari(dur, hoparlor=None):
    """Hoparlöre/kulaklığa giden sesi verir. Windows'ta varsayılan çıkış değişirse onu izler."""
    import soundcard
    while not dur.is_set():
        try:
            h = hoparlor or soundcard.default_speaker()
            kaynak = soundcard.get_microphone(h.id, include_loopback=True)
            with kaynak.recorder(samplerate=HIZ, channels=1, blocksize=BLOK) as k:
                print(f"Masaüstü sesi dinleniyor: {h.name}")
                sayi = 0
                while not dur.is_set():
                    ses = k.record(numframes=BLOK)[:, 0]
                    yield (np.clip(ses, -1, 1) * 32767).astype(np.int16)
                    sayi += 1
                    if sayi % 20 == 0 and not hoparlor and soundcard.default_speaker().id != h.id:
                        break
        except Exception as e:   # soundcard, aygıt kopunca düz RuntimeError verebiliyor
            print(f"Masaüstü sesi alınamadı: {e or type(e).__name__}. 5 sn sonra tekrar denenecek.")
            dur.wait(5)


def dosya_bloklari(yol):
    with wave.open(yol) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (HIZ, 1, 2):
            sys.exit("Dosya 16 kHz, mono, 16 bit wav olmalı.")
        ses = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    ses = np.concatenate([ses, np.zeros(HIZ * 8, dtype=np.int16)])
    for i in range(0, len(ses) - BLOK + 1, BLOK):
        yield ses[i:i + BLOK]


def tiklayinca_donmayi_kapat():
    """Hızlı Düzenleme açıkken pencereye tıklamak programı Enter'a kadar dondurur."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.GetStdHandle.restype = wintypes.HANDLE
    k.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    giris = k.GetStdHandle(wintypes.DWORD(-10))
    mod = wintypes.DWORD()
    if k.GetConsoleMode(giris, ctypes.byref(mod)):
        k.SetConsoleMode(giris, (mod.value & ~0x40) | 0x80)   # QUICK_EDIT kapalı, EXTENDED_FLAGS açık


def ayar_oku():
    yol = KLASOR / "ayarlar.ini"
    if not yol.exists():
        shutil.copyfile(KLASOR / "ayarlar.ornek.ini", yol)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(yol, encoding="utf-8-sig")
    return cfg


def dinle(cfg, dur, klip_al):
    """Mikrofonu (açıksa masaüstünü de) dinler, komut duyunca klip_al(sebep) çağırır. dur set edilince biter."""
    kilit = threading.Lock()
    son = {"kaynak": None, "an": -1e9}

    def isle(algilayici, bloklar, kaynak):
        for blok in bloklar:
            sebep = algilayici.isle(blok)
            if not sebep:
                continue
            with kilit:   # aynı sesi iki kaynak da duyarsa tek klip yeter
                tekrar = son["kaynak"] not in (None, kaynak) and time.monotonic() - son["an"] < 5
                if not tekrar:
                    son.update(kaynak=kaynak, an=time.monotonic())
            if tekrar:
                print("Komut duyuldu, az önceki klip bunu da kapsıyor.")
                continue
            if kaynak == "masaüstü":
                sebep += " (masaüstü)"
            print(f"Klip alınıyor ({sebep})")
            klip_al(sebep)

    def masaustu():
        try:
            isle(ikinci, masaustu_bloklari(dur), "masaüstü")
        except Exception as e:
            print(f"Masaüstü sesi dinlenemiyor: {e or type(e).__name__}")

    ilk = Algilayici(cfg["bot"])
    if cfg["bot"].getboolean("masaustu_dinle", fallback=False):
        # Gülme yalnızca mikrofondan sayılır; oyun ve videolardaki gülmeler klip aldırmasın.
        ikinci = Algilayici(cfg["bot"], gulme=False, model=ilk.model)
        threading.Thread(target=masaustu, daemon=True).start()
    isle(ilk, mikrofon_bloklari(cfg["bot"]["mikrofon"], dur), "mikrofon")


def main():
    tiklayinca_donmayi_kapat()
    for akis in (sys.stdout, sys.stderr):
        akis.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    p = argparse.ArgumentParser()
    p.add_argument("--test", action="store_true")
    p.add_argument("--mikrofonlar", action="store_true")
    p.add_argument("--dosya")
    a = p.parse_args()

    if a.mikrofonlar:
        for _, isim in mikrofonlar():
            print(isim)
        return

    cfg = ayar_oku()
    dur = threading.Event()
    if not (a.test or a.dosya):
        obs = Obs(cfg["obs"])
        print(obs.durum()[1])
        dinle(cfg, dur, lambda sebep: obs.kaydet())
        return

    algilayici = Algilayici(cfg["bot"])
    en_yuksek = 0.0
    bloklar = dosya_bloklari(a.dosya) if a.dosya else mikrofon_bloklari(cfg["bot"]["mikrofon"], dur)
    for sayi, blok in enumerate(bloklar, 1):
        sebep = algilayici.isle(blok)
        en_yuksek = max(en_yuksek, algilayici.skor)
        if algilayici.duyulan:
            print(f"{algilayici.zaman:6.1f} sn  duyulan: {algilayici.duyulan}")
            algilayici.duyulan = ""
        if algilayici.gulme_acik and sayi % 4 == 0:
            print(f"{algilayici.zaman:6.1f} sn  gülme {en_yuksek:.2f} {'#' * int(en_yuksek * 30)}")
            en_yuksek = 0.0
        if sebep:
            print(f">>> KLİP ALINIRDI ({sebep})")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
