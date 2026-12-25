# CAN FD Lab

STM32H753VIT6 kartları için Türkçe test paneli, ağ geçidi ve düğüm yazılımı. Simülasyon çevrimdışı çalışır. Gerçek kart bağlantısı için kart kimlikleri, seçilen arayüzün sürücüsü ve fiziksel hat doğrulaması gerekir.

## İlk deneme

1. ZIP’i aç. Paketteki **CAN-FD-Lab.html** dosyasını bilgisayarda Chrome veya Edge ile aç. Kaynak koddan çalışıyorsan `panel/index.html` de aynı arayüzü açar.
2. Üstte **Simülasyon**, ağda **40 / 40 aktif** yazdığını kontrol et. İlk sanal düğüm aynı zamanda ağ geçididir.
3. **FDCAN1 · TCAN1472** seç. Düğüm 05’i kaynak, 37’yi hedef yap. Düğüm kutularına tıklayarak da seçim yapabilirsin.
4. **5 Mbit/s**, **64 bayt**, **10.000 paket** ve **1000 µs** seç. **Testi başlat** düğmesine bas. Simülasyonda varsayılan koşullarda 10.000 geçerli RX ve sıfır kayıp beklenir. Hazırlık ve son durum yanıtları gönderim süresine eklenir.
5. **Ayrıntılar** ile sayaçları incele. **Geçmiş** üzerinden tek testi veya tüm sonuçları CSV olarak indir. Tarayıcı izin verirse son 100 sonuç yerel olarak saklanır.

Hata senaryosu için **Simülasyon** menüsünde her 10 paketten birini düşür. Aynı testte 9.000 geçerli RX ve 1.000 kayıp beklenir. Bir düğüme tıklayıp **Çevrimdışı yap** seçeneğini de deneyebilirsin. Beklenen bir düğüm yoksa yeni test başlayamaz. **Ağı sıfırla** simülasyonda bütün kartları yeniden başlatır ve yapay kaybı kaldırır.

## Komut akışı

```mermaid
sequenceDiagram
    participant P as Panel
    participant G as Ağ geçidi
    participant N as Tüm düğümler
    participant S as Kaynak
    participant D as Hedef
    P->>G: SCAN
    G->>N: Durum isteği
    N-->>G: Adres, UID, profil, sayaçlar
    G-->>P: CRC denetimli durum satırları
    P->>G: PREPARE (oturum, uçlar, hız, yük, adet, aralık)
    G->>N: PREPARE
    N-->>P: Geçit üzerinden READY
    Note over P,N: Tüm beklenen düğümler aynı hızda ve hazır olmalı
    P->>G: START
    G->>N: START
    loop Test
        P->>G: KEEP
        G->>N: KEEP
        S->>D: BRS açık test çerçeveleri
        N-->>P: Geçit üzerinden sayaçlar
    end
    S-->>P: Geçit üzerinden DONE
    P->>G: STOP
    G->>N: STOP
    N-->>P: Geçit üzerinden STOPPED ve son sayaçlar
```

- Panel, 1’den başlayan ardışık adresleri bekler. Beklenen kart sayısı 2–40 arasında seçilir. Her ağda bir geçit bulunur ve o kart da kaynak veya hedef olabilir. Tarama yalnızca protokolü çalıştıran, adresi atanmış kartları gösterir. Hatta sessiz kalan veya başka bir protokol kullanan cihazları keşfedemez.
- Nominal hız 500 kbit/s olarak sabit tutulur. Yönetim mesajlarında BRS kapalıdır. Veri fazı tüm ağa tek seferde uygulanır. Aynı anda bir kaynak gönderir. CAN yayın ortamında bütün kartlar çerçeveyi görebilir. Sadece oturumda seçilen hedef veriyi doğrulayıp sayar.
- Panel sekmesini ön planda tut. Düğümler 2,5 saniye boyunca geçerli devam komutu almazsa testi keser. Bağlantı kopması, adres çakışması veya eksik son yanıt durumunda sonuç doğrulanmış kabul edilmez. Fiziksel Bus-Off veya donanım hatası kartı beklemeye alabilir.
- Kaynak, 1–1.000.000 paket arasında gönderim yapabilir. Aralık 500 µs ile 1 s arasındadır. Desteklenen CAN FD veri boyları 1–8, 12, 16, 20, 24, 32, 48 ve 64 bayttır. Artan sayaç, sabit 0x55, sabit 0xAA ve tekrarlanabilir sözde rastgele desenler desteklenir.
- TX sayacı kuyruğa kabul edilen paketleri, RX sayacı hedefte doğrulanmış sıralı paketleri gösterir. CAN ACK bilgisi alıcı teyidi yerine kullanılmaz. Kayıp, duruş onaylarından sonra TX − RX olarak hesaplanır. Tekrar ve bozuk paketler ayrıca raporlanır. Otomatik CAN tekrarları hat üzerindeki bazı hataları gizleyebilir. TEC ve REC gözlenen tepe değerleridir.
- Yük hızı, kuyruğa alınan veri bitlerinin kaynak çalışma süresine oranıdır. Grafik uçların kendi süre ve sayaç örneklerinden hesaplanır. Bu değerler fiziksel bit hızı veya hat doluluk oranı değildir. Kaynak mikrosaniye sayacı yaklaşık 71,6 dakika sonra doyar ve yük hızı gösterimi durur.

## Gerçek karta geçiş

`EWARM/Project.eww` üzerinden aç. Mevcut CubeMX pin dosyası korunmuştur. Adres atanan kartın saat geçişi ve FDCAN ayarları uygulama açılışında yapılır. `main.c` eklemeleri CubeMX kullanıcı alanlarındadır. Donanım yolunu değiştirirken karttaki fiziksel anahtarın konumunu da kontrol et.

| Profil | Simülasyon | STM32 tarafı |
| --- | --- | --- |
| FDCAN1 · TCAN1472 | 2 / 5 / 8 Mbit/s | HAL sürücüsü ve ilk zamanlama ayarları |
| FDCAN2 · TCAN3413 | 2 / 5 Mbit/s | HAL sürücüsü ve ilk zamanlama ayarları |
| SPI3 · MCP2518FD · TCAN1472 | 2 / 5 / 8 Mbit/s | SPI sürücüsü beklenecek |
| SPI1 · MCP2518FD · TCAN3413 | 2 / 5 Mbit/s | SPI sürücüsü beklenecek |

TCAN3413 yolu için 8 Mbit/s seçeneği parça ve hat doğrulamasına kadar kapalıdır. Sanal SPI profilleri yalnızca ortak komut mantığını çalıştırır. Simülatör fiziksel yayılımı, hataları, arbitrajı ve SPI gecikmelerini modellemez.

1. [Kart bağlantısı ve UID tablosu](docs/board.md) ile her karta benzersiz adres ve tek ağ geçidi belirle. Ortak derleme bu tabloyu içerir. Kaynak, hedef, hız, yük boyu veya aralık değiştiğinde yeniden derleme gerekmez. Eşleşmeyen kart kendiliğinden gönderim yapmaz.
2. PC arayüzü belirlendiğinde geçitte `bench_board_serial_poll` ve `bench_board_serial_write` işlevlerini gerçek UART veya USB sürücüsüne bağla. Tarayıcı `Web Serial` üzerinden 115200 8N1 kullanır. Güvenli tarayıcı bağlamı ve kullanıcı izni gerekir. Mevcut kod seri port pinlerini kendiliğinden yapılandırmaz.
3. Önce iki kartla kısa hatta dene. 40 karta ve 80 metreye geçmeden saat, TDC, topoloji, besleme ve sonlandırmaları ölç. Protokol güvenilen, ayrılmış bir test hattı içindir. CRC iletim hatalarını yakalar, komut gönderenin kimliğini doğrulamaz.

## Kod ve kontroller

| Dosya | Görev |
| --- | --- |
| `Core/Src/bench.c` | Düğüm durumları, zamanlama, paket üretimi ve doğrulama |
| `Core/Src/bench_bridge.c` | Seri çerçeveleme, CRC, geçit ve yerel düğüm |
| `Core/Src/bench_board.c` | TIM2, FDCAN, saatler, STB ve kart sürücü bağlantıları |
| `panel/controller.js` | Hazırlık ve duruş onayları, zaman aşımı, sonuç toplama |
| `panel/app.js` | Türkçe panel, Web Serial bağlantısı ve CSV |
| `tools/sim.c` | Aynı C kodunu 40 ayrı düğüm durumuyla çalıştıran sanal ağ |
| [Hat protokolü](docs/wire.md) | Kimlikler, komutlar, bayt yerleşimi ve hata kodları |

Proje kökünde C11, Node.js 20+ ve Python 3.10+ ile şu kontroller çalıştırılabilir.

```sh
tools/check.sh
python3 tools/bundle.py
python3 tests/test_panel.py
```

Tarayıcı testi Python Playwright ve Chromium kullanır. `tools/bundle.py` tek dosyalık paneli `dist/CAN-FD-Lab.html` içine yazar. Hazır paneli kullanmak için geliştirici araçları gerekmez. C düğümü, geçit veya simülasyon değiştiğinde önce Zig 0.13.0 ile `tools/build_wasm.sh` çalıştır. Ardından testleri tekrarla ve tek dosyayı yeniden üret. Yazı tipi [Inter](panel/fonts/OFL.txt) SIL OFL 1.1 lisansıyla pakete dahildir.
