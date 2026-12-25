# Klip Botu

Yayındayken **"klip al"** ya da **"bunu kliple"** dediğinde OBS'in tekrar arabelleğini kaydeden Windows botu. İstersen gülünce de klip alır.

Ses bilgisayarında işlenir, hiçbir yere gönderilmez.

## Kurulum

1. [Python 3.12](https://www.python.org/downloads/) kur (3.13 ve 3.14 de olur).
2. Bu repoyu indir: **Code → Download ZIP**, sonra zip'i klasöre çıkar.
3. `BASLAT.bat`'a çift tıkla. İlk açılışta gerekli paketleri ve yaklaşık 40 MB'lık ses modellerini indirir.

## OBS ayarları (OBS 28 ve üstü)

1. **Araçlar → WebSocket Sunucu Ayarları**: sunucuyu etkinleştir, şifreyi kopyala.
2. **Ayarlar → Çıkış**: tekrar arabelleğini etkinleştir, süreyi 45-60 saniye yap.
3. Ana ekranda **Tekrar Arabelleğini Başlat**'a bas.

Klip Botu ilk açılışta ayarları gösterir: şifreyi yapıştır, mikrofonunu seç, **Bitti**'ye bas. Sonra ortadaki büyük düğmeyle dinlemeyi başlat. **Şimdi klip al** bağlantıyı denemeye yarar.

Listede bir klibe tıklayınca oynar, sağındaki klasör simgesi dosyanın yerini açar.

## Klip aldıran sözler

"klip al", "chat klip al", "bunu klip al", "bunu kliple", "klip alın", "klip alsana", "klip alalım". Cümle içinde geçmesi yeterli. 5 saniye içinde tekrarlanan komutlar tek klip sayılır.

## Bilinmesi gerekenler

- **Masaüstü sesini de dinle** açıksa Discord'daki arkadaşının söylediği komut da klip aldırır. Videolar, oyunlar ve sesli bağış mesajları da aldırabilir. Gülme yalnızca mikrofondan sayılır.
- Klip sesi yayına da gidebilir. İstemiyorsan ayarlardan kapat.
- OBS şifresi yalnızca bilgisayarındaki `ayarlar.ini` dosyasında, düz metin olarak durur. Bu dosyayı paylaşma; `.gitignore` sayesinde repoya girmez.
- Yanlışlıkla klip alıyorsa `ayarlar.ini` içindeki `komut_guveni` ve `gulme_esigi` değerlerini yükselt.
- `TEST.bat` klip almadan botun ne duyduğunu gösterir.

## Kullanılan modeller

- Komutlar: [Vosk Türkçe küçük model](https://alphacephei.com/vosk/models)
- Gülme: [YAMNet](https://developers.google.com/edge/mediapipe/solutions/audio/audio_classifier) (Google)
