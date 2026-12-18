"""
Video İndirici - bağımsız Windows masaüstü penceresi.
Tarayıcı açmaz. HTML arayüzünü pywebview penceresinde gösterir.
"""
import ctypes
from pathlib import Path
import threading
import time
import urllib.request

from werkzeug.serving import make_server
import webview

import server as srv

HOST = "127.0.0.1"
GENISLIK, YUKSEKLIK = 900, 800
PENCERE_BASLIGI = "Video İndirici"

KLASOR_DIYALOGU = (
    webview.FileDialog.FOLDER if hasattr(webview, "FileDialog")
    else webview.FOLDER_DIALOG
)
window = None


def ikon_hazirla():
    """downloader.ico yoksa downloader.png'den üretir; yolu döndürür."""
    ico_path = srv.ikon_dosyasi_bul()
    if ico_path:
        return ico_path

    png_adaylari = [
        srv.BASE_DIR / "assets" / "downloader.png",
        Path(__file__).resolve().parent / "assets" / "downloader.png",
    ]
    png_path = next((p for p in png_adaylari if p.is_file()), None)
    if not png_path:
        return None

    try:
        from PIL import Image
        hedef_ico = png_path.with_suffix(".ico")
        img = Image.open(png_path).convert("RGBA")
        img.save(
            hedef_ico,
            format="ICO",
            sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
        )
        return hedef_ico
    except Exception:
        return None


def pencere_ikonu_ayarla(baslik: str, ico_yolu: Path | None):
    """Windows pencere başlığına ve görev çubuğuna ikonu uygular."""
    if not ico_yolu or not ico_yolu.is_file():
        return
    try:
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1

        hwnd = 0
        for _ in range(80):
            hwnd = user32.FindWindowW(None, baslik)
            if hwnd:
                break
            time.sleep(0.05)
        if not hwnd:
            return

        hicon_big = user32.LoadImageW(0, str(ico_yolu), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(0, str(ico_yolu), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
    except Exception:
        pass


class Api:
    """JavaScript'ten pywebview.api.klasor_sec() ile çağrılır."""

    def klasor_sec(self):
        sonuc = window.create_file_dialog(
            KLASOR_DIYALOGU, directory=srv.klasor
        )
        if sonuc:
            return srv.klasor_ayarla(sonuc[0])
        return None


def main():
    global window
    ico_yolu = ikon_hazirla()

    httpd = make_server(HOST, 0, srv.app, threaded=True)
    url = f"http://{HOST}:{httpd.server_port}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    for _ in range(50):
        try:
            urllib.request.urlopen(url, timeout=0.2).read(32)
            break
        except Exception:
            time.sleep(0.1)

    window = webview.create_window(
        title=PENCERE_BASLIGI,
        url=url,
        js_api=Api(),
        width=GENISLIK,
        height=YUKSEKLIK,
        resizable=False,
        background_color="#11151b",
    )

    threading.Thread(
        target=pencere_ikonu_ayarla,
        args=(PENCERE_BASLIGI, ico_yolu),
        daemon=True,
    ).start()

    try:
        webview.start()
    finally:
        srv.iptal.set()
        httpd.shutdown()


if __name__ == "__main__":
    main()