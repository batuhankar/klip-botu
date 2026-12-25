"""Klip botunun penceresi."""
import ctypes
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import winreg
import winsound
from pathlib import Path

import numpy as np

import bot

GECMIS = bot.KLASOR / "klipler.jsonl"
GUNLUK = bot.KLASOR / "gunluk.txt"
VARSAYILAN = "Windows varsayılanı"
AYLAR = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()

KOYU = dict(zemin="#1c1c1e", kart="#2c2c2e", ustunde="#3a3a3c", cizgi="#3a3a3c", yazi="#ffffff",
            soluk="#98989d", mavi="#0a84ff", yesil="#30d158", kirmizi="#ff6961", kapali="#48484a")
ACIK = dict(zemin="#f5f5f7", kart="#ffffff", ustunde="#ececf0", cizgi="#e5e5ea", yazi="#1d1d1f",
            soluk="#6e6e73", mavi="#007aff", yesil="#34c759", kirmizi="#c9252d", kapali="#d1d1d6")


class Gunluk:
    """print çıktılarını pencereye taşır (pythonw'de konsol yoktur)."""

    def __init__(self, kuyruk):
        self.kuyruk = kuyruk

    def write(self, metin):
        if metin.strip():
            with GUNLUK.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}  {metin.rstrip()}\n")
            self.kuyruk.put(("log", metin.rstrip()))

    def flush(self):
        pass


def ayar_yaz(degerler):
    """Yalnızca verilen satırları değiştirir, dosyadaki açıklamalar kalır."""
    yol = bot.KLASOR / "ayarlar.ini"
    metin = yol.read_text(encoding="utf-8-sig")
    for ad, deger in degerler.items():
        satir = f"{ad} = {deger}"
        metin, sayi = re.subn(rf"(?m)^{ad}\s*=.*$", lambda _: satir, metin)
        if not sayi:   # eski ayar dosyasında olmayan yeni ayar
            metin = metin.rstrip() + f"\n{satir}\n"
    yol.write_text(metin, encoding="utf-8")


def koyu_tema():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def yuvarlak(g, y, r, renk, zemin, top=None):
    """Kenarları yumuşak, köşeleri yuvarlak dikdörtgen. Tk'nin kendi çizimi tırtıklı kalıyor.

    top=(x, yarıçap): üstüne beyaz daire ekler (anahtar düğmesi)."""
    X, Y = np.meshgrid(np.arange(g) + .5, np.arange(y) + .5)
    ust, alt = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) for c in (renk, zemin))
    dx = np.maximum(np.abs(X - g / 2) - (g / 2 - r), 0)
    dy = np.maximum(np.abs(Y - y / 2) - (y / 2 - r), 0)
    a = np.clip(r - np.hypot(dx, dy) + .5, 0, 1)[..., None]
    piksel = ust * a + alt * (1 - a)
    if top:
        a = np.clip(top[1] - np.hypot(X - top[0], Y - y / 2) + .5, 0, 1)[..., None]
        piksel = 255 * a + piksel * (1 - a)
    piksel = piksel.round().astype(np.uint8)
    return tk.PhotoImage(data=b"P6 %d %d 255 " % (g, y) + piksel.tobytes(), format="ppm")


def zaman_yaz(zaman):
    gun, saat = zaman.split(" ")
    if gun == time.strftime("%Y-%m-%d"):
        return f"Bugün {saat[:5]}"
    _, ay, g = gun.split("-")
    return f"{int(g)} {AYLAR[int(ay) - 1]} {saat[:5]}"


class Pencere:
    GEN, YUK = 380, 620

    def __init__(self, kok):
        self.kok = kok
        self.kuyruk = queue.Queue()
        GUNLUK.write_text("", encoding="utf-8")
        sys.stdout = sys.stderr = Gunluk(self.kuyruk)
        self.dur = None
        self.is_parcasi = None
        self.kayit_kilidi = threading.Lock()
        self.cfg = bot.ayar_oku()
        self.klipler = []
        self.obs_son = (True, "OBS kontrol ediliyor")
        self.uyari_no = None

        self.koyu = koyu_tema()
        self.r = KOYU if self.koyu else ACIK
        self.olcek = kok.winfo_fpixels("1i") / 96
        kok.title("Klip Botu")
        kok.configure(bg=self.r["zemin"])
        kok.geometry(f"{self.px(self.GEN)}x{self.px(self.YUK)}")
        kok.resizable(False, False)
        self._baslik_cubugu()
        self._ana_kur()
        self._ayar_kur()
        self._gecmisi_yukle()

        kok.protocol("WM_DELETE_WINDOW", self._kapat)
        kok.after(100, self._kuyrugu_isle)
        threading.Thread(target=self._obs_izle, daemon=True).start()
        if self.cfg["obs"]["sifre"]:
            self._goster(self.ana)
            self._baslat()
        else:
            self._ayar_ac()

    # ---- çizim yardımcıları ----
    def px(self, n):
        return round(n * self.olcek)

    def yazi(self, boy, kalin=False):
        return ("Segoe UI Semibold" if kalin else "Segoe UI", -self.px(boy))

    def simge(self, boy):
        return ("Segoe MDL2 Assets", -self.px(boy))

    def _baslik_cubugu(self):
        self.kok.update_idletasks()
        pencere = ctypes.windll.user32.GetParent(self.kok.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(pencere, 20, ctypes.byref(ctypes.c_int(self.koyu)), 4)

    def _tuval(self, ata, g, y, zemin="zemin", **k):
        return tk.Canvas(ata, width=self.px(g), height=self.px(y), bg=self.r[zemin], highlightthickness=0, bd=0, **k)

    def _tiklanir(self, w, is_):
        """Fareyle ve klavyeyle (Tab, boşluk, Enter) çalışan öğe."""
        w.configure(cursor="hand2", takefocus=1, highlightthickness=self.px(1),
                    highlightbackground=w["bg"], highlightcolor=self.r["mavi"])
        for olay in ("<Button-1>", "<Return>", "<space>"):
            w.bind(olay, lambda e: is_())
        return w

    def _baglanti(self, ata, metin, is_):
        return self._tiklanir(tk.Label(ata, text=metin, font=self.yazi(14), fg=self.r["mavi"], bg=self.r["zemin"]), is_)

    def _goster(self, ekran):
        for e in (self.ana, self.ayarlar):
            e.place_forget()
        ekran.place(relwidth=1, relheight=1)

    # ---- ana ekran ----
    def _ana_kur(self):
        r, px = self.r, self.px
        self.ana = tk.Frame(self.kok, bg=r["zemin"])
        disli = tk.Label(self.ana, text="\ue713", font=self.simge(17), fg=r["soluk"], bg=r["zemin"])
        self._tiklanir(disli, self._ayar_ac).place(relx=1, x=-px(20), y=px(16), anchor="ne")

        self.d_resim = {ad: yuvarlak(px(112), px(112), px(56), r[renk], r["zemin"])
                        for ad, renk in (("acik", "mavi"), ("kapali", "kapali"))}
        self.dugme = self._tuval(self.ana, 116, 116)
        self.d_zemin = self.dugme.create_image(px(58), px(58))
        self.d_simge = self.dugme.create_text(px(58), px(58), text="\ue720", font=self.simge(42))
        self._tiklanir(self.dugme, self._baslat_durdur).pack(pady=(px(48), 0))

        self.baslik = tk.Label(self.ana, font=self.yazi(22, True), fg=r["yazi"], bg=r["zemin"])
        self.baslik.pack(pady=(px(18), 0))
        self.durum = tk.Label(self.ana, font=self.yazi(13), fg=r["soluk"], bg=r["zemin"], wraplength=px(300),
                              height=2, anchor="n", justify="center")
        self.durum.pack(pady=(px(4), px(14)))

        ust = tk.Frame(self.ana, bg=r["zemin"])
        ust.pack(fill="x", padx=px(24), pady=(0, px(8)))
        tk.Label(ust, text="Klipler", font=self.yazi(17, True), fg=r["yazi"], bg=r["zemin"]).pack(side="left")
        self.simdi = self._baglanti(ust, "Şimdi klip al", lambda: self._arkada(self._klip_al, "düğme"))
        self.simdi.pack(side="right")

        self.liste = self._tuval(self.ana, self.GEN - 40, 260, yscrollincrement=1)
        self.liste.pack(padx=px(20), pady=(0, px(20)), fill="both", expand=True)
        self.liste.bind("<MouseWheel>", lambda e: self._kaydir(-e.delta // 2))
        self.liste.bind("<Motion>", self._ustunde)
        self.liste.bind("<Leave>", lambda e: self.liste.itemconfigure("isik", state="hidden"))
        self.liste.bind("<Button-1>", self._liste_tik)
        self.liste.bind("<Configure>", lambda e: self._listeyi_ciz())
        self._dugmeyi_ciz()

    def _dugmeyi_ciz(self):
        acik = self.dur is not None
        self.dugme.itemconfigure(self.d_zemin, image=self.d_resim["acik" if acik else "kapali"])
        self.dugme.itemconfigure(self.d_simge, fill="#ffffff" if acik or self.koyu else self.r["yazi"])
        self.baslik.configure(text="Dinliyor" if acik else "Kapalı")
        self._durumu_yaz()

    def _durumu_yaz(self):
        if self.uyari_no:
            return
        hazir, metin = self.obs_son
        if hazir:
            metin = "“Klip al” veya “bunu kliple” de" if self.dur else "Başlatmak için dokun"
        self.durum.configure(text=metin, fg=self.r["soluk" if hazir else "kirmizi"])

    def _bildir(self, metin, hata=False):
        if self.uyari_no:
            self.kok.after_cancel(self.uyari_no)
        self.durum.configure(text=metin, fg=self.r["kirmizi" if hata else "yesil"])
        self.uyari_no = self.kok.after(6000 if hata else 2500, self._bildirim_bitti)

    def _bildirim_bitti(self):
        self.uyari_no = None
        self._durumu_yaz()

    # ---- klip listesi ----
    SATIR = 58

    def _listeyi_ciz(self):
        t, r, px = self.liste, self.r, self.px
        g, y, satir = t.winfo_width(), t.winfo_height(), px(self.SATIR)
        if g < 10:
            return
        t.delete("all")
        if not self.klipler:
            t.create_text(g // 2, y // 2 - px(10), text="Henüz klip yok", font=self.yazi(14), fill=r["soluk"])
            t.configure(scrollregion=(0, 0, g, y))
            return
        boy = satir * len(self.klipler)
        self.l_resim = yuvarlak(g, boy, px(12), r["kart"], r["zemin"])
        self.i_resim = yuvarlak(g - px(8), satir - px(8), px(8), r["ustunde"], r["kart"])
        t.create_image(0, 0, image=self.l_resim, anchor="nw")
        t.create_image(px(4), 0, image=self.i_resim, anchor="nw", tags="isik", state="hidden")
        for i, k in enumerate(self.klipler):
            ust = i * satir
            if i:
                t.create_line(px(16), ust, g - px(16), ust, fill=r["cizgi"])
            t.create_text(px(16), ust + px(20), text=zaman_yaz(k["zaman"]), font=self.yazi(14, True), fill=r["yazi"], anchor="w")
            ad = Path(k["yol"]).name
            ad = ad if len(ad) <= 36 else ad[:20] + "…" + ad[-15:]
            t.create_text(px(16), ust + px(40), text=ad, font=self.yazi(12), fill=r["soluk"], anchor="w")
            t.create_text(g - px(26), ust + satir // 2, text="\ue838", font=self.simge(16), fill=r["soluk"])
        t.configure(scrollregion=(0, 0, g, max(boy, y)))

    def _kaydir(self, miktar):
        self.liste.yview_scroll(int(miktar), "units")

    def _satir(self, e):
        i = int(self.liste.canvasy(e.y) // self.px(self.SATIR))
        return i if 0 <= i < len(self.klipler) else None

    def _ustunde(self, e):
        i = self._satir(e)
        self.liste.configure(cursor="" if i is None else "hand2")
        self.liste.itemconfigure("isik", state="hidden" if i is None else "normal")
        if i is not None:
            self.liste.coords("isik", self.px(4), i * self.px(self.SATIR) + self.px(4))

    def _liste_tik(self, e):
        i = self._satir(e)
        if i is None:
            return
        yol = Path(self.klipler[i]["yol"])
        if not yol.exists():
            self._bildir("Dosya bulunamadı, silinmiş ya da taşınmış.", hata=True)
        elif e.x > self.liste.winfo_width() - self.px(52):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(yol)}"')
        else:
            os.startfile(yol)

    def _gecmisi_yukle(self):
        if GECMIS.exists():
            for satir in GECMIS.read_text(encoding="utf-8").splitlines():
                try:
                    k = json.loads(satir)
                    zaman_yaz(k["zaman"]), k["yol"]
                    self.klipler.insert(0, k)
                except (ValueError, KeyError, IndexError, TypeError):
                    continue
        del self.klipler[100:]

    # ---- ayarlar ekranı ----
    def _ayar_kur(self):
        r, px, obs, ayar = self.r, self.px, self.cfg["obs"], self.cfg["bot"]
        self.ayarlar = tk.Frame(self.kok, bg=r["zemin"])
        self.sifre, self.adres, self.port, self.mikrofon = (tk.StringVar() for _ in range(4))
        self.ses, self.gulme, self.masaustu = (tk.BooleanVar() for _ in range(3))

        ust = tk.Frame(self.ayarlar, bg=r["zemin"])
        ust.pack(fill="x", padx=px(24), pady=(px(20), px(18)))
        tk.Label(ust, text="Ayarlar", font=self.yazi(22, True), fg=r["yazi"], bg=r["zemin"]).pack(side="left")
        self._baglanti(ust, "Bitti", self._ayar_bitti).pack(side="right")

        self.k_resim = {}
        k = self._kart("OBS", 3)
        self.sifre_giris = self._giris(k, 0, "Şifre", self.sifre, gizli=True)
        self._giris(k, 1, "Adres", self.adres)
        self._giris(k, 2, "Port", self.port)
        k = self._kart("Ses", 4)
        self._etiket(k, 0, "Mikrofon")
        self.m_yazi = tk.Label(k, font=self.yazi(14), fg=r["soluk"], bg=r["kart"], anchor="e")
        self._tiklanir(self.m_yazi, self._mikrofon_sec)
        k.create_window(px(self.GEN - 40 - 16), px(24), window=self.m_yazi, anchor="e")
        self._anahtar(k, 1, "Masaüstü sesini de dinle", self.masaustu)
        self._anahtar(k, 2, "Klip alınca ses çal", self.ses)
        self._anahtar(k, 3, "Gülünce de klip al", self.gulme)
        self.ayar_uyari = tk.Label(self.ayarlar, font=self.yazi(13), fg=r["soluk"], bg=r["zemin"], wraplength=px(320),
                                   justify="left")
        self.ayar_uyari.pack(anchor="w", padx=px(28))

    def _kart(self, baslik, satir):
        r, px = self.r, self.px
        tk.Label(self.ayarlar, text=baslik, font=self.yazi(13), fg=r["soluk"], bg=r["zemin"]).pack(anchor="w", padx=px(34))
        g, y = self.GEN - 40, 48 * satir
        t = self._tuval(self.ayarlar, g, y)
        t.pack(pady=(px(4), px(20)))
        self.k_resim[baslik] = yuvarlak(px(g), px(y), px(12), r["kart"], r["zemin"])
        t.create_image(0, 0, image=self.k_resim[baslik], anchor="nw")
        for i in range(1, satir):
            t.create_line(px(16), px(48 * i), px(g), px(48 * i), fill=r["cizgi"])
        return t

    def _etiket(self, kart, satir, metin):
        kart.create_text(self.px(16), self.px(48 * satir + 24), text=metin, font=self.yazi(14), fill=self.r["yazi"], anchor="w")

    def _giris(self, kart, satir, metin, deger, gizli=False):
        r, px = self.r, self.px
        self._etiket(kart, satir, metin)
        g = tk.Entry(kart, textvariable=deger, font=self.yazi(14), fg=r["yazi"], bg=r["kart"], relief="flat", bd=0,
                     justify="right", insertbackground=r["yazi"], selectbackground=r["mavi"], show="•" if gizli else "")
        g.bind("<Return>", lambda e: self._ayar_bitti())
        sag = self.GEN - 40 - 16
        if gizli:
            goz = tk.Label(kart, text="\ue7b3", font=self.simge(15), fg=r["soluk"], bg=r["kart"])
            self._tiklanir(goz, lambda: g.configure(show="" if g["show"] else "•"))
            kart.create_window(px(sag), px(48 * satir + 24), window=goz, anchor="e")
            sag -= 28
        kart.create_window(px(sag), px(48 * satir + 24), window=g, anchor="e", width=px(sag - 80))
        return g

    def _anahtar(self, kart, satir, metin, deger):
        r, px = self.r, self.px
        self._etiket(kart, satir, metin)
        t = self._tuval(kart, 46, 28, "kart")
        t.resimler = [yuvarlak(px(42), px(24), px(12), r[c], r["kart"], top=(px(x), px(10)))
                      for c, x in (("kapali", 12), ("yesil", 30))]
        resim = t.create_image(px(23), px(14))

        def ciz(*_):
            t.itemconfigure(resim, image=t.resimler[int(deger.get())])

        deger.trace_add("write", ciz)
        ciz()
        self._tiklanir(t, lambda: deger.set(not deger.get()))
        kart.create_window(px(self.GEN - 40 - 14), px(48 * satir + 24), window=t, anchor="e")

    def _mikrofon_yaz(self, ad):
        self.mikrofon.set(ad)
        self.m_yazi.configure(text=(ad if len(ad) <= 26 else ad[:25] + "…") + "  ›")

    def _mikrofon_sec(self):
        try:
            adlar = [ad for _, ad in bot.mikrofonlar()][1:]   # ilki Windows'un varsayılan yönlendiricisi
        except Exception as e:
            adlar = []
            print(f"Mikrofonlar listelenemedi: {e}")
        m = tk.Menu(self.kok, tearoff=0, font=self.yazi(13), bg=self.r["kart"], fg=self.r["yazi"],
                    activebackground=self.r["mavi"], activeforeground="#ffffff", bd=0)
        for ad in [VARSAYILAN] + adlar:
            m.add_command(label=ad, command=lambda a=ad: self._mikrofon_yaz(a))
        m.tk_popup(self.m_yazi.winfo_rootx(), self.m_yazi.winfo_rooty() + self.m_yazi.winfo_height())

    def _ayar_ac(self):
        obs, ayar = self.cfg["obs"], self.cfg["bot"]
        self.sifre.set(obs["sifre"])
        self.adres.set(obs["adres"])
        self.port.set(obs["port"])
        self._mikrofon_yaz(ayar["mikrofon"] or VARSAYILAN)
        self.ses.set(ayar.getboolean("klip_sesi", fallback=True))
        self.masaustu.set(ayar.getboolean("masaustu_dinle", fallback=False))
        self.gulme.set(ayar.getboolean("gulunce_klip_al"))
        self.sifre_giris.configure(show="•")
        self.ayar_uyari.configure(text="Şifre OBS'te: Araçlar, WebSocket Sunucu Ayarları.", fg=self.r["soluk"])
        self._goster(self.ayarlar)

    def _ayar_bitti(self):
        if not self.port.get().strip().isdigit():
            self.ayar_uyari.configure(text="Port sayı olmalı. OBS'teki varsayılan 4455.", fg=self.r["kirmizi"])
            return
        eski = {b: dict(self.cfg[b]) for b in ("obs", "bot")}
        mikrofon = self.mikrofon.get()
        ayar_yaz({"sifre": self.sifre.get().strip(), "adres": self.adres.get().strip() or "localhost",
                  "port": self.port.get().strip(), "mikrofon": "" if mikrofon == VARSAYILAN else mikrofon,
                  "klip_sesi": int(self.ses.get()), "gulunce_klip_al": int(self.gulme.get()),
                  "masaustu_dinle": int(self.masaustu.get())})
        self.cfg = bot.ayar_oku()
        self._goster(self.ana)
        self.kok.focus_set()
        if eski["obs"] != dict(self.cfg["obs"]):
            self._arkada(self._obs_bak)
        if self.dur and eski["bot"] != dict(self.cfg["bot"]):   # yeni mikrofon ve algılama ayarları için
            self._durdur()
            self._baslat()

    # ---- arka plan işleri (arayüze yalnızca kuyrukla dokunur) ----
    def _arkada(self, is_, *arg):
        threading.Thread(target=is_, args=arg, daemon=True).start()

    def _klip_al(self, sebep):
        with self.kayit_kilidi:
            yol = bot.Obs(self.cfg["obs"]).kaydet()
        if yol:
            self.kuyruk.put(("klip", {"zaman": time.strftime("%Y-%m-%d %H:%M:%S"), "yol": yol, "sebep": sebep}))

    def _dinle(self, cfg, dur):
        try:
            bot.dinle(cfg, dur, self._klip_al)
        except Exception as e:
            print(f"Bot durdu: {e or type(e).__name__}")
        self.kuyruk.put(("bitti", dur))

    def _obs_bak(self):
        self.kuyruk.put(("obs", bot.Obs(self.cfg["obs"]).durum()))

    def _obs_izle(self):
        while True:
            self._obs_bak()
            time.sleep(10)

    # ---- akış ----
    def _kuyrugu_isle(self):
        while not self.kuyruk.empty():
            tur, veri = self.kuyruk.get()
            if tur == "log" and veri.startswith(("KLİP ALINAMADI", "Kaydet komutu", "Mikrofon", "Masaüstü sesi alınamadı",
                                                    "Masaüstü sesi dinlenemiyor", "Bot durdu")):
                self._bildir(veri.replace("KLİP ALINAMADI", "Klip alınamadı"), hata=True)
            elif tur == "obs":
                self.obs_son = veri
                self._durumu_yaz()
            elif tur == "klip":
                with GECMIS.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(veri, ensure_ascii=False) + "\n")
                self.klipler.insert(0, veri)
                del self.klipler[100:]
                self._listeyi_ciz()
                self.liste.yview_moveto(0)
                self._bildir("Klip kaydedildi")
                if self.cfg["bot"].getboolean("klip_sesi", fallback=True):
                    winsound.PlaySound(str(bot.KLASOR / "klip.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC)
            elif tur == "bitti" and veri is self.dur:
                self.dur = None
                self._dugmeyi_ciz()
        self.kok.after(100, self._kuyrugu_isle)

    def _baslat_durdur(self):
        if self.dur:
            self._durdur()
        else:
            self._baslat()

    def _baslat(self):
        self.dur = threading.Event()
        self.is_parcasi = threading.Thread(target=self._dinle, args=(self.cfg, self.dur), daemon=True)
        self.is_parcasi.start()
        self._dugmeyi_ciz()

    def _durdur(self):
        self.dur.set()
        self.dur = None
        self.is_parcasi.join(timeout=2)
        self._dugmeyi_ciz()

    def _kapat(self):
        if self.dur:
            self.dur.set()
        self.kok.destroy()


def main():
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    kok = tk.Tk()
    # İki pencere aynı anda dinlerse her klip iki kez alınır.
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW(None, False, "KlipBotuPenceresi")
    if ctypes.get_last_error() == 183:
        from tkinter import messagebox
        kok.withdraw()
        messagebox.showinfo("Klip Botu", "Klip Botu zaten açık.")
        return
    Pencere(kok)
    kok.mainloop()


if __name__ == "__main__":
    main()
