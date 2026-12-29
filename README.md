# CAN FD Lab 3.3

STM32H753VIT6 kartları için Türkçe test paneli, ağ geçidi ve düğüm yazılımı. Simülasyon çevrimdışı çalışır. N01 üzerinde UART4, N02–N40 üzerinde FDCAN komut alıcısı çalışır. Tüm kartlar test kaynağı veya hedefi olabilir. Hazır sürüm [adres planına](docs/adresler.csv) göre üç ayrı klasörde 40’ar adet Intel HEX içerir. Bir klasördeki dosyalar yalnızca kart numarası ve geçit bayrağında ayrılır. [Kartlara yükleme ve bağlantı](docs/ilk-kurulum.md) ile [yazılım doğrulama raporu](docs/dogrulama.md) ilk başvuru belgeleridir.

**İki kanal aynı testte**  `FDCAN1-2` klasöründeki dosyalarla tek komut FDCAN1 ve FDCAN2’yi birlikte çalıştırır. Hızları ayrı seçilir. Birinin kablosuz kalması veya Bus-Off durumu diğerini etkilemez. [Adımlar](docs/ilk-kurulum.md).

**Debian ve Pardus**  Chromium, USB izni ve yükleme komutları [Linux kılavuzunda](docs/linux.md).

**ST-LINK bağlantısı**  Panel, N01’e programlama konnektöründeki ST-LINK/V2 üzerinden bağlanabilir ve gerçek CAN çerçevelerini gösterir. [Bağlantı adımları](docs/board.md#n01-geçidinin-st-link-bağlantısı).

**Donanım uyarısı (yalnızca UART4)**  PC11 hem UART4 RX hem de SPI3 MISO işlevi için kullanılıyor. N01’e adaptör bağlamadan önce MCP2518FD’nin bu hattı sürmesini önle. [Bağlantı tablosunu](docs/board.md) kontrol et. Gerçek kart ve fiziksel hat sınaması yapılmadı.

Panel olmadan iki kart arasında sabit aralıklarla veri göndermek için [periyodik TX ve RX sürümünü](periodic/README.md) kullan. Gönderici ve alıcı kodları, IAR çalışma alanları ve hazır HEX dosyaları [2 Mbit/s](periodic/2Mbps), [5 Mbit/s](periodic/5Mbps) ve [8 Mbit/s](periodic/8Mbps) klasörlerinde. 40 kartın hepsi kendi numarasıyla bassın ve birbirini saysın istiyorsan [40-kart](periodic/40-kart) (2 Mbit/s), [40-kart-5mbps](periodic/40-kart-5mbps) veya [40-kart-8mbps](periodic/40-kart-8mbps) klasörünü kullan.

## Simülasyonda ilk deneme

1. ZIP’i aç. Paketteki **CAN-FD-Lab-v3.html** dosyasını bilgisayarda Chrome veya Edge ile aç. Kaynak koddan çalışıyorsan `panel/index.html` de aynı arayüzü açar.
2. Üstte **Simülasyon**, ağda **FDCAN1 40/40 · FDCAN2 40/40** yazdığını kontrol et. İlk sanal düğüm aynı zamanda ağ geçididir.
3. **Kanal** menüsünden **FDCAN1 + FDCAN2 · Birlikte** seç. Düğüm 05’i kaynak, 37’yi hedef yap. Düğüm kutularına tıklayarak da seçim yapabilirsin. **Rastgele düğüm çifti seç** o anda aktif iki farklı kartı seçer. Her test boyunca kaynak ve hedef sabit kalır.
4. İki kanal için de **5 Mbit/s**, ardından **64 bayt**, **Özel HEX**, **10.000 paket** ve **1000 µs** seç. İlk denemede hazır baytları kullanabilirsin. **Testi başlat** düğmesine bas. Simülasyonda varsayılan koşullarda her kanalda 10.000 geçerli RX ve sıfır kayıp beklenir. Hazırlık ve son durum yanıtları gönderim süresine eklenir.
5. Sayaçların sağındaki ayrıntı simgesine tıkla. **Test geçmişi** üzerinden tek testi veya tüm sonuçları CSV olarak indir. Tarayıcı izin verirse son 100 sonuç özel HEX içeriğiyle birlikte yerel olarak saklanır.

Hata senaryosu için **Simülasyon** menüsünde her 10 paketten birini düşür. Aynı testte 9.000 geçerli RX ve 1.000 kayıp beklenir. Bir düğüme tıklayıp **Çevrimdışı yap** seçeneğini de deneyebilirsin. Beklenen bir düğüm yoksa o kanalda yeni test başlayamaz. **Kablosu takılı olmayan kanal** seçeneği tek kanalın çalışmaya devam ettiğini gösterir. **Ağı sıfırla** simülasyonda bütün kartları yeniden başlatır ve yapay kaybı kaldırır.

## Ölçüm ekranı

- **Mesaj üreteci** bölümünde 8 bayt seçip `DE AD BE EF 01 23 45 67` yazabilirsin. Boşluksuz yazım ve `0x` öneki kabul edilir. Seçilen boyla uyuşmayan veya geçersiz HEX dizisi testi engeller. Zar simgesi tek bir rastgele yük üretir. Özel HEX her pakette aynı baytları gönderir. Her paket için farklı veri istiyorsan **Sözde rastgele** desenini seç.
- **Bit önizleme** ilk paketin veri alanını sekizer bayt gösterir. Zaman ekseni seçili veri hızından hesaplanır. Bit doldurma, başlık, CRC ve fiziksel gerilimler bu önizlemede yer almaz. **Paket akışı** kaynak ve hedefin durum raporlarından ayrı ayrı hesaplanır. Test sürerken son raporların zamanları farklı olabildiği için TX ile RX arasında geçici fark olabilir. Grafik, sayaç satırlarından veya üstteki düğmelerden seçilen kanalı gösterir.
- **Mesaj izleme** simülasyonda sanal CAN çerçevelerini gösterir. Satırı açarak tüm veriyi incele. CAN ID veya `N05` gibi düğüm adıyla ara. **Test verisi** ve **Kayıplar** filtreleri son testi kapsar. **Tüm mesajlar** önceki oturumları da içerebilir. Kaydırma veya duraklatma düğmesi görünümü dondurur. Test tamamlandığında ekran son kayıtları tutar. Oynat simgesi canlı takibe döner.
- Mesaj tablosu en yeni 5.000 çerçeveyi saklar. İzleme CSV’si filtreye uyan tampon içeriğini eskiden yeniye verir. Uzun testlerde bütün paketleri kapsamayabilir. **Sonucu indir** tüm testin son sayaçlarını verir. **Olay günlüğü** komut akışını ve uyarıları gösterir.
- ST-LINK bağlantısında tablo, N01’in hatta gördüğü gerçek CAN çerçevelerini N01’in zaman damgasıyla gösterir. UART4 bağlantısında panel yalnızca geçit protokolünün komut ve durum mesajlarını görür. Zaman damgaları PC tarafındadır. Ham CAN trafiği kaydı için ayrı bir dinleme arayüzü gerekir. Panel anahtarı veya fiziksel bağlantıyı değiştiremez.

## Komut akışı

```mermaid
sequenceDiagram
    participant P as Panel
    participant G as Ağ geçidi
    participant N as Tüm düğümler
    participant S as Kaynak
    participant D as Hedef
    P->>G: UART4 kimlik sorgusu
    G-->>P: Sorgu numarası, adres, profil, sürüm ve UID
    P->>G: SCAN
    G->>N: Durum isteği
    N-->>G: Adres, UID, profil, sayaçlar
    G-->>P: CRC denetimli durum satırları
    opt Özel HEX
        P->>G: PAYLOAD (en fazla 8 parça)
        G->>N: PAYLOAD
    end
    P->>G: PREPARE (oturum, uçlar, hız, yük, adet, aralık)
    G->>N: PREPARE
    N-->>P: Geçit üzerinden READY ve ayar CRC-32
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
- Nominal hız 500 kbit/s olarak sabit tutulur. Yönetim mesajlarında BRS kapalıdır. Veri fazı bir kanaldaki tüm kartlara tek seferde uygulanır. Her kanalda aynı anda bir kaynak gönderir. CAN yayın ortamında bütün kartlar çerçeveyi görebilir. Sadece oturumda seçilen hedef veriyi doğrulayıp sayar.
- Panel sekmesini ön planda tut. Düğümler 2,5 saniye boyunca geçerli devam komutu almazsa testi keser. Bağlantı kopması, adres çakışması veya eksik son yanıt durumunda sonuç doğrulanmış kabul edilmez. Fiziksel Bus-Off veya donanım hatası kartı beklemeye alabilir.
- Kaynak, 1–1.000.000 paket arasında gönderim yapabilir. Aralık 500 µs ile 1 s arasındadır. Desteklenen CAN FD veri boyları 1–8, 12, 16, 20, 24, 32, 48 ve 64 bayttır. Özel HEX, artan sayaç, sabit 0x55, sabit 0xAA ve oturum numarasına bağlı sözde rastgele desenler desteklenir. Özel HEX için geçitte ve tüm kartlarda bu sürümdeki komut yazılımı gerekir. CAN kimlikleri protokole ayrılmıştır.
- TX sayacı kuyruğa kabul edilen paketleri, RX sayacı hedefte doğrulanmış sıralı paketleri gösterir. CAN ACK bilgisi alıcı teyidi yerine kullanılmaz. Kayıp, duruş onaylarından sonra TX − RX olarak hesaplanır. Tekrar ve bozuk paketler ayrıca raporlanır. Otomatik CAN tekrarları hat üzerindeki bazı hataları gizleyebilir. TEC ve REC gözlenen tepe değerleridir.
- Yük hızı, kuyruğa alınan veri bitlerinin kaynak çalışma süresine oranıdır. Grafik uçların kendi süre ve sayaç örneklerinden hesaplanır. Bu değerler fiziksel bit hızı veya hat doluluk oranı değildir. Kaynak mikrosaniye sayacı yaklaşık 71,6 dakika sonra doyar ve yük hızı gösterimi durur.

## Gerçek karta geçiş

`EWARM/Project.eww` üzerinden aç. CubeMX proje dosyasında STB başlangıç seviyeleri yüksek tutulur. Seri bağlantı için PC10 ve PC11 geçitte çalışma anında AF8 olarak yapılandırılır. Adres atanan kartın saat geçişi ve FDCAN ayarları uygulama açılışında yapılır. `main.c` eklemeleri CubeMX kullanıcı alanlarındadır. Donanım yolunu değiştirirken karttaki fiziksel anahtarın konumunu da kontrol et.

| Profil | Simülasyon | STM32 tarafı |
| --- | --- | --- |
| FDCAN1 · TCAN1472 | 2 / 5 / 8 Mbit/s | HAL sürücüsü ve ilk zamanlama ayarları |
| FDCAN2 · TCAN3413 | 2 / 5 Mbit/s | HAL sürücüsü ve ilk zamanlama ayarları |
| SPI3 · MCP2518FD · TCAN1472 | 2 / 5 / 8 Mbit/s | SPI sürücüsü beklenecek |
| SPI1 · MCP2518FD · TCAN3413 | 2 / 5 Mbit/s | SPI sürücüsü beklenecek |

TCAN3413 yolu için 8 Mbit/s seçeneği parça ve hat doğrulamasına kadar kapalıdır. Sanal SPI profilleri yalnızca ortak komut mantığını çalıştırır. Simülatör fiziksel yayılımı, hataları, arbitrajı ve SPI gecikmelerini modellemez.

1. [Hazır adresli HEX dosyaları](docs/build.md) için UID girilmez. Kaynaktan derlemede `Core/Inc/bench_config.h` dosyasında adres 0 varsayılır. Bu ayar envanteri olmayan kartı sessiz tutar. IAR ile sabit adres kullanacaksan projeye `BENCH_FIXED_ADDRESS=17`, `BENCH_FIXED_ROUTE=1`, `BENCH_USE_INVENTORY=0` gibi tanımları ver. 1 adresi otomatik olarak geçittir.
2. N01’e [UART4 bağlantısını](docs/board.md) yaptıktan sonra **Seri porta bağlan** ile portu seç. Panelde profil geçitten okunur. **Adresler** ekranı adres, rol, durum CAN kimliği ve UID’yi gösterir. Beklenen kartların tümü doğrulandığında **UID listesini indir** komutu `tools/inventory.py` ile uyumlu özel envanteri üretir. Bu dosyayı herkese açık depoya yükleme.
3. Hızı, kaynak ve hedefi, periyodu ve veriyi panelden değiştirebilirsin. `FDCAN1-2` yazılımında kanal seçimi de paneldendir. Tek kanallı yazılımda kanal değiştirmek için her kartın yazılımı ve seçici konumu birlikte değiştirilir. Hattaki tüm kartlar aynı yazılım sürümünü kullanmalıdır. Seri bağlantı ve test ağı yalnızca güvenilir cihazlarla kullanılmalıdır.

## Kod ve kontroller

| Dosya | Görev |
| --- | --- |
| `Core/Src/bench.c` | Düğüm durumları, zamanlama, paket üretimi ve doğrulama |
| `Core/Src/bench_bridge.c` | Seri çerçeveleme, CRC, geçit ve yerel düğüm |
| `Core/Src/bench_board.c` | TIM2, FDCAN, saatler, STB ve kart sürücü bağlantıları |
| `Core/Src/bench_uart.c` | N01 için kesmeli UART4, tamponlar ve hata yönetimi |
| `Core/Src/bench_swd.c` | N01 için ST-LINK üzerinden okunan bellek kutusu ve CAN izleme |
| `panel/stlink.js` | WebUSB ile ST-LINK/V2 sürücüsü |
| `panel/controller.js` | Hazırlık ve duruş onayları, zaman aşımı, sonuç toplama |
| `panel/app.js` | Türkçe panel, Web Serial bağlantısı ve CSV |
| `panel/instrument.js` | HEX, bit grafiği, mesaj tamponu, filtreler ve çerçeve ayrıntıları |
| `tools/sim.c` | Aynı C kodunu 40 ayrı düğüm durumuyla çalıştıran sanal ağ |
| [Hat protokolü](docs/wire.md) | Kimlikler, komutlar, bayt yerleşimi ve hata kodları |

Proje kökünde C11, Node.js 20+ ve Python 3.10+ ile şu kontroller çalıştırılabilir.

```sh
tools/check.sh
node tests/test_matrix.js
python3 tools/bundle.py dist/CAN-FD-Lab-v3.html
python3 tests/test_panel.py
```

`tests/test_matrix.js` aynı sanal ağ üzerinde 40 × 39 yönlü çifti her açık FDCAN hızında üçer özel veri paketiyle dener. Toplam 7.800 oturumda hedefin sayaçlarını ve sanal hatta gözlenen baytları karşılaştırır. [Kart yazılımı testinde](docs/board.md#isteğe-bağlı-kart-kodu-testi) ARM GCC ile derlenen kod, taklit edilen çevrebirim kayıtlarıyla çalıştırılır. Bu kontroller 80 metrelik kablo ve 40 fiziksel kart için hız veya güvenilirlik garantisi vermez.

Tarayıcı testi Python Playwright ve Chromium kullanır. `tools/bundle.py` tek dosyalık paneli `dist/CAN-FD-Lab-v3.html` içine yazar. Hazır paneli kullanmak için geliştirici araçları gerekmez. C düğümü, geçit veya simülasyon değiştiğinde önce Zig 0.13.0 ile `tools/build_wasm.sh` çalıştır. Ardından testleri tekrarla ve tek dosyayı yeniden üret. Yazı tipi [Inter](panel/fonts/OFL.txt) SIL OFL 1.1 lisansıyla pakete dahildir.
