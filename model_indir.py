"""Eksik modelleri resmi kaynaklarından indirir ve sağlama toplamını doğrular."""
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

MODELLER = Path(__file__).resolve().parent / "modeller"
YAMNET = ("https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite",
          "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf")
VOSK = ("https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip",
        "8c8d07cec1bce31add14967c16891c84152cdf76d391e33c08278119b9ea96e5")


def indir(adres, ozet):
    print(f"İndiriliyor: {adres}")
    with urllib.request.urlopen(adres, timeout=60) as r:
        veri = r.read()
    if hashlib.sha256(veri).hexdigest() != ozet:
        raise SystemExit("İnen dosya beklenenden farklı, kurulum durduruldu.")
    return veri


MODELLER.mkdir(exist_ok=True)
if not (MODELLER / "yamnet.tflite").exists():
    (MODELLER / "yamnet.tflite").write_bytes(indir(*YAMNET))
if not (MODELLER / "vosk-model-small-tr-0.3" / "final.mdl").exists():
    zipfile.ZipFile(io.BytesIO(indir(*VOSK))).extractall(MODELLER)
print("Modeller hazır.")
