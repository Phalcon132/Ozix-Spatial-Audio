# Kullanım

Ozix, PipeWire üzerinde sanal bir 7.1 çıkışı oluşturur ve kulaklığa stereo ses gönderir. Ana paket BlackShark V3 X USB bağlantılarını tanır.

## Başlangıç

Python 3.11 veya üzeri, PySide6, bir C derleyicisi ve README’de listelenen PipeWire araçları gerekir.

```sh
python3 -B build.py
python3 -B run.py
```

**Başlat** düğmesine basıp masaüstü ses çıkışında **Ozix Spatial Audio** seçilir. Ses ayarlarından uygulamalar ayrı ayrı da yönlendirilebilir. İlk kullanımda rahat bir dinleme seviyesi seçilmelidir.

## Dil ve görünüm

Ana pencere Qt ile çizilir. Sürgüler, anahtarlar, profil seçimi ve ses düzeyleri kaydırma gerektirmeyen tek bir görünümde yer alır. Başlat ve Durdur aynı düğmeyi paylaşır.

Sağ üstteki Türkçe / English seçimi pencereyi ve tepsi menüsünü anında değiştirir. Tercih, EQ profillerinden ayrı olarak `interface.json` dosyasına kaydedilir. Dil değiştirmek ses motorunu yeniden başlatmaz. Müzik ölçüm düğmesi kaldırılmıştır. Oyun tanılaması **Gelişmiş** altında açılır.

## Ekolayzır

Kayıtlı profil seçimi ve **Düzleştir** işlemi ayarları uygular ve kaydeder. Elle değiştirilen sürgüler için **Uygula ve kaydet** düğmesi kullanılır. **Ayarı kaydet**, pencerenin mevcut değerlerini yeni bir profil olarak saklar.

Otomatik seviye payı, yükseltilen EQ bantları için ön kazancı azaltır. **Çıkış seviyesi** ek zayıflatma sağlar. **Merkez düzeltmesi**, yalnız merkez kanala ek 4 dB uygular. İki kanallı bir kaynakta merkez girişi boşsa bu ayar etkisizdir. **Düzleştir**, merkez tercihini ve çıkış seviyesini korur.

## Tepsi ve kurulum

```sh
python3 -B install.py
```

Kurulum mevcut hesaba yapılır. Masaüstü başlatıcısı ve oturum açılış girdisi eklenir. Pencerenin çarpısı ve küçültme düğmesi uygulamayı tepsiye gizler. Tamamen kapatmak için tepsi menüsünden **Çıkış** seçilir.

Kişisel EQ profilleri `~/.config/blackshark-spatial/settings-v4.json` içinde tutulur. Yeni kurulumdan önce çalışan Ozix örneği tepsi menüsünden kapatılmalıdır.

## Ses düzeyleri

Fiziksel BlackShark ve sanal Ozix ses düzeyleri ayrı etki gösterir. Kulaklığın PCM değeri de duyulan sesi etkileyebilir. Ozix sistem sesini, varsayılan aygıtı veya PCM değerini kendiliğinden değiştirmez. Başka EQ veya uzamsal ses uygulamaları aynı yolda etkinse işleme üst üste binebilir.
