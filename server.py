"""
Video İndirici - Flask + yt-dlp
Çalıştırma: python desktop.py   (masaüstü penceresi)
            python server.py    (tarayıcıda http://127.0.0.1:5000)
"""
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
import yt_dlp

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)

KALITE = {
    "En İyi": None,
    "2160p (4K)": 2160,
    "1440p": 1440,
    "1080p (Varsayılan)": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
}
VARSAYILAN_KALITE = "1080p (Varsayılan)"
CEREZLER = ("Yok", "chrome", "firefox", "edge", "brave", "opera")

S = {
    "calisiyor": False,
    "dosya": "Hazır",
    "bilgi": "Bir link yapıştırıp İndir'e bas",
    "oran": 0.0,
}
iptal = threading.Event()
state_lock = threading.Lock()
guncelleme_lock = threading.Lock()
_ytdlp_guncellendi = False

_indirilenler = Path.home() / "Downloads"
klasor = str(_indirilenler if _indirilenler.is_dir() else Path.home())

_akis = {"id": None, "fids": []}
son_hata = {"mesaj": ""}
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def ffmpeg_bul():
    """Önce proje içindeki bin/ffmpeg.exe, sonra sistem PATH'i kontrol eder."""
    adaylar = [
        BASE_DIR / "bin" / "ffmpeg.exe",
        BASE_DIR / "ffmpeg.exe",
        BASE_DIR / "bin" / "ffmpeg",
    ]
    for aday in adaylar:
        if aday.is_file():
            return str(aday)
    return shutil.which("ffmpeg")


def ikon_dosyasi_bul():
    """İkon yolunu döndürür."""
    for aday in (
        BASE_DIR / "assets" / "downloader.ico",
        Path(__file__).resolve().parent / "assets" / "downloader.ico",
    ):
        if aday.is_file():
            return aday
    return None


def _kok_dizin_bul():
    adaylar = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        adaylar.append(exe_dir / "_internal")
        if hasattr(sys, "_MEIPASS"):
            adaylar.append(Path(sys._MEIPASS))
        adaylar.append(exe_dir)
    adaylar.append(Path(__file__).resolve().parent)

    for d in adaylar:
        if (d / "index.html").is_file():
            return d
    return adaylar[0]


BASE_DIR = _kok_dizin_bul()
@app.get("/")
def index():
    html_yolu = BASE_DIR / "index.html"
    if not html_yolu.is_file():
        return f"index.html bulunamadi. Aranan BASE_DIR: {BASE_DIR}", 404
    resp = send_file(html_yolu, max_age=0)
    resp.headers["Cache-Control"] = "no-store"
    return resp
def guncelle_yt_dlp(zorla=False):
    """403 gibi durumlarda yt-dlp'yi arka planda konsol açmadan güncellemeyi dener."""
    global _ytdlp_guncellendi
    if getattr(sys, "frozen", False):
        return False
    with guncelleme_lock:
        if _ytdlp_guncellendi and not zorla:
            return True
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            res = subprocess.run(
                [sys.executable, "-m", "pip", "install", "-U", "--quiet", "yt-dlp"],
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=creationflags,
            )
            if res.returncode == 0:
                _ytdlp_guncellendi = True
                return True
        except Exception:
            pass
    return False

def durum(dosya=None, bilgi=None, oran=None):
    with state_lock:
        if dosya is not None:
            S["dosya"] = dosya
        if bilgi is not None:
            S["bilgi"] = bilgi
        if oran is not None:
            S["oran"] = oran


def klasor_ayarla(yol):
    global klasor
    if yol and os.path.isdir(yol):
        with state_lock:
            klasor = os.path.abspath(yol)
    return klasor


class Gunluk:
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        temiz = _ANSI.sub("", str(msg)).replace("ERROR:", "").strip()
        if temiz:
            son_hata["mesaj"] = temiz[:220]


def _akis_sirasi(info):
    vid, fid = info.get("id"), info.get("format_id")
    if _akis["id"] != vid:
        _akis["id"], _akis["fids"] = vid, []
    if fid not in _akis["fids"]:
        _akis["fids"].append(fid)
    n = max(len(info.get("requested_formats") or ()), len(_akis["fids"]), 1)
    return _akis["fids"].index(fid), n


def hook(d):
    if iptal.is_set():
        raise yt_dlp.utils.DownloadCancelled("İptal edildi")
    info = d.get("info_dict") or {}
    sira, n_akis = _akis_sirasi(info)

    if d["status"] == "downloading":
        ad = re.sub(r"\.f[\w-]+$", "", Path(d.get("filename", "")).stem)
        ad = ad or "İndiriliyor"
        idx, n = info.get("playlist_index"), info.get("n_entries")
        if idx and n and n > 1:
            ad = f"[{idx}/{n}] {ad}"
        ad = ad if len(ad) <= 48 else ad[:45] + "..."
        top = d.get("total_bytes") or d.get("total_bytes_estimate")
        inen = d.get("downloaded_bytes") or 0
        parcalar = []
        if top:
            parcalar.append(f"{inen / 1048576:.1f} / {top / 1048576:.1f} MB")
        if d.get("speed"):
            parcalar.append(f"{d['speed'] / 1048576:.1f} MB/s")
        if d.get("eta") is not None:
            parcalar.append(f"Kalan: {int(d['eta'])} sn")
        kesir = (inen / top) if top else 0
        durum(
            ad,
            "  •  ".join(parcalar) or "İndiriliyor...",
            min(1.0, (sira + kesir) / n_akis),
        )
    elif d["status"] == "finished" and sira + 1 >= n_akis:
        durum(bilgi="İşleniyor (ses ve video birleştiriliyor)...", oran=1.0)


def ayarlar(fmt, kalite, playlist, cerez, hedef_klasor, ffmpeg_yolu):
    sablon = (
        "%(playlist_title|)s/%(playlist_index&{:03d} - |)s%(title).100B [%(id)s].%(ext)s"
        if playlist else "%(title).100B [%(id)s].%(ext)s"
    )
    opts = {
        "outtmpl": str(Path(hedef_klasor) / sablon),
        "noplaylist": not playlist,
        "ignoreerrors": True,
        "retries": 6,
        "fragment_retries": 6,
        "socket_timeout": 20,
        "progress_hooks": [hook],
        "logger": Gunluk(),
        "quiet": True,
        "no_warnings": True,
        "windowsfilenames": True,
        "remote_components": ["ejs:github"],
    }
    if ffmpeg_yolu:
        opts["ffmpeg_location"] = ffmpeg_yolu
    if cerez != "Yok":
        opts["cookiesfrombrowser"] = (cerez,)

    if fmt == "MP3":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            },
            {"key": "FFmpegMetadata"},
        ]
        opts["postprocessor_args"] = {
            "extractaudio": [
                "-ar", "44100", "-ac", "2",
                "-id3v2_version", "3", "-write_id3v1", "1",
            ],
            "metadata": ["-id3v2_version", "3", "-write_id3v1", "1"],
        }
    else:
        h = KALITE.get(kalite, 1080)
        if not ffmpeg_yolu:
            f = f"[height<={h}]" if h else ""
            opts["format"] = f"b{f}[ext=mp4]/b{f}/b"
        else:
            opts["format"] = (
                "bv*+ba/b" if h is None
                else f"bv*[height<={h}]+ba/b[height<={h}]/b"
            )
            opts["merge_output_format"] = "mp4"
            opts["format_sort"] = [
                "res", "vcodec:h264", "acodec:aac", "ext:mp4:m4a"
            ]
    return opts


def _tek_link_indir(link, opts):
    son_hata["mesaj"] = ""
    with yt_dlp.YoutubeDL(opts) as ydl:
        kod = ydl.download([link])
    return kod == 0 and not son_hata["mesaj"]


def indir(linkler, opts, hedef_klasor):
    basarisiz = 0
    try:
        for link in linkler:
            if iptal.is_set():
                break
            try:
                ok = _tek_link_indir(link, opts)
                if not ok and ("403" in son_hata["mesaj"] or "Forbidden" in son_hata["mesaj"]):
                    durum(bilgi="403 algılandı, yt-dlp güncellenip tekrar deneniyor...", oran=0.1)
                    if guncelle_yt_dlp(zorla=True):
                        ok = _tek_link_indir(link, opts)
                if not ok:
                    basarisiz += 1
            except yt_dlp.utils.DownloadCancelled:
                break
            except Exception as exc:
                basarisiz += 1
                son_hata["mesaj"] = str(exc)[:220]

        if iptal.is_set():
            durum("İptal edildi", "İndirme durduruldu.", 0.0)
        elif basarisiz == 0:
            durum("Tamamlandı ✓", f"Kaydedildi: {hedef_klasor}", 1.0)
        elif basarisiz < len(linkler):
            durum(
                "Kısmen tamamlandı",
                son_hata["mesaj"] or f"{basarisiz} bağlantı indirilemedi.",
                0.0,
            )
        else:
            durum(
                "İndirme başarısız",
                son_hata["mesaj"] or "Video indirilemedi veya ses birleştirilemedi.",
                0.0,
            )
    finally:
        with state_lock:
            S["calisiyor"] = False


@app.before_request
def sadece_yerel():
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        return jsonify(error="Erişim reddedildi."), 403



@app.get("/downloader.ico")
def favicon():
    ico_path = ikon_dosyasi_bul()
    if ico_path:
        return send_file(ico_path)
    return "", 204


@app.get("/assets/<path:filename>")
def assets(filename):
    return send_from_directory(BASE_DIR / "assets", filename)


@app.get("/api/durum")
def api_durum():
    with state_lock:
        snapshot = dict(S)
        snapshot["klasor"] = klasor
    return jsonify(snapshot)


@app.post("/api/baslat")
def api_baslat():
    data = request.get_json(silent=True) or {}
    linkler = [
        x for x in re.split(r"[\s,]+", str(data.get("link", "")).strip()) if x
    ]
    if not linkler:
        return jsonify(ok=False, error="Bağlantı girilmedi."), 400
    if not all(re.match(r"https?://", x, re.I) for x in linkler):
        return jsonify(ok=False, error="Geçerli bir http(s) bağlantısı girin."), 400

    fmt = data.get("format", "MP4")
    if fmt not in ("MP4", "MP3"):
        fmt = "MP4"
    kalite = data.get("kalite", VARSAYILAN_KALITE)
    playlist = bool(data.get("playlist", True))
    cerez = data.get("cerez", "Yok")
    if cerez not in CEREZLER:
        cerez = "Yok"

    ffmpeg_yolu = ffmpeg_bul()
    if fmt == "MP3" and not ffmpeg_yolu:
        return jsonify(
            ok=False,
            error="MP3 için FFmpeg bulunamadı (bin/ffmpeg.exe veya PATH gerekli).",
        ), 400

    with state_lock:
        hedef_klasor = klasor
    opts = ayarlar(fmt, kalite, playlist, cerez, hedef_klasor, ffmpeg_yolu)

    with state_lock:
        if S["calisiyor"]:
            return jsonify(ok=False, error="Bir indirme zaten sürüyor."), 409
        S.update(
            calisiyor=True,
            dosya="Başlıyor...",
            bilgi=(
                "Bağlantı kuruluyor..."
                if ffmpeg_yolu
                else "Uyarı: FFmpeg yok, bazı videolarda ses gelmeyebilir."
            ),
            oran=0.0,
        )
        iptal.clear()
        _akis.update(id=None, fids=[])
        son_hata["mesaj"] = ""

    threading.Thread(
        target=indir, args=(linkler, opts, hedef_klasor), daemon=True
    ).start()
    return jsonify(ok=True)


@app.post("/api/iptal")
def api_iptal():
    with state_lock:
        calisiyor = S["calisiyor"]
    if calisiyor:
        iptal.set()
        durum(bilgi="İptal ediliyor...")
    return jsonify(ok=True)


@app.post("/api/klasor")
def api_klasor():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        secilen = filedialog.askdirectory(initialdir=klasor)
        root.destroy()
        klasor_ayarla(secilen)
    except Exception as exc:
        return jsonify(klasor=klasor, error=str(exc)), 500
    return jsonify(klasor=klasor)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, threaded=True)