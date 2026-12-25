# STM32H753VIT6 kart bağlantısı

Kartın saatleri, CAN sürücüsü ve seri geçit kancaları `Core/Src/bench_board.c` içinde bulunur. Mevcut CubeMX dosyası korunur. `main.c` içindeki çağrılar `USER CODE` alanlarındadır. Tekrar kod üretildiğinde IAR projesinde `bench.c`, `bench_bridge.c` ve `bench_board.c` dosyalarının hâlâ bulunduğunu kontrol et. Saat ağacı değiştirilirse `setup_clock()` önkoşullarını da gözden geçir.

## İlk devreye alma

- Envanter yoksa veya UID eşleşmezse açılış adresi 0’dır. FDCAN başlatılmaz. GPIO hazırlığının sonunda iki STB çıkışı da yüksek tutulur. Mevcut CubeMX kodu GPIO hazırlığı sırasında kısa süreliğine düşük seviye yazdığı için hat bağlanmadan önce STB seviyelerini ve açılış davranışını kartta ölç.
- Her kartta aynı yazılım kullanılabilir. İlk denemede C-SPY üzerinden `bench_board_config.route` ve `bench_board_config.gateway` alanlarını ayarla. En son `bench_board_config.address` alanına hatta benzersiz bir 1–40 adresi yaz. Tek kartta `gateway=1`, diğerlerinde `gateway=0` kullan. Geçit de bu adreslerden birini alır.
- Elle girilen alanlar RAM’dedir. Envanter kullanmadığında sıfırlama sonrası adresi yeniden vermek gerekir. Panel atanan adresleri ve UID’leri durum mesajlarından öğrenir. İki kartın aynı adresi kullanması fiziksel hatta çakışma yaratabilir.
- `bench_board_state` değeri `BOARD_ACTIVE` olunca kart ikinci kez yapılandırılmaz. `BOARD_BAD_CONFIG`, `BOARD_CLOCK_ERROR`, `BOARD_PORT_ERROR` ve `BOARD_BUS_OFF` durumlarında hatayı giderdikten sonra kartı sıfırla. Bu durumlarda panel komutu tek başına kartı başlatmaz. Hattan kopan düğüm kendi arızasını gönderemeyebilir.

| route | Kontrolcü | Alıcı-verici | STB | Durum |
| --- | --- | --- | --- | --- |
| 1 | FDCAN1, PD0 RX ve PD1 TX | TCAN1472 | PB9 | 2, 5, 8 Mbit/s |
| 2 | FDCAN2, PB12 RX ve PB13 TX | TCAN3413 | PA3 | 2 ve 5 Mbit/s |
| 3 | SPI3 üzerinden MCP2518FD | TCAN1472 | PB9 | Haricî sürücü gerekli |
| 4 | SPI1 üzerinden MCP2518FD | TCAN3413 | PA3 | Haricî sürücü gerekli |

Bütün kartların fiziksel seçicisi aynı rotaya ayarlanmalı. Panelde rota seçmek fiziksel anahtarı değiştirmez. STB yüksek seviyesi bekleme için varsayılmıştır. Gerçek bağlantıyı şemayla karşılaştır.

## Açılışta otomatik adresleme

Kartların UID listesini bir kez hazırlayarak hepsine aynı derlenmiş yazılımı yükleyebilirsin. Envanter yazılıma salt okunur olarak gömülür. Her kart açılışta yalnızca kendi UID kaydını uygular. Listeyi veya rotayı değiştirirsen ortak yazılımı yeniden derleyip kartlara yükle. Hız, paket boyutu ve kaynak/hedef seçimi için bu işlem gerekmez.

1. Proje kökünde UTF-8 biçiminde, virgülle ayrılmış `inventory.csv` oluştur. İlk satıra `id,uid,route,gateway` yaz. Sonraki her satır bir karttır.
2. `id` değerlerini 1’den başlayarak boşluk bırakmadan dağıt. En fazla 40 kart kullanılabilir. Tüm satırlarda aynı `route` değerini (1 veya 2) kullan. Tek bir kart için `gateway` değerini 1, diğerlerinde 0 yap.
3. `uid` sütununa panelde gösterilen 24 onaltılık haneyi gir. Sekizli grupların arasındaki tek boşluk kabul edilir. Bu değer, `HAL_GetUIDw0()`, `HAL_GetUIDw1()`, `HAL_GetUIDw2()` sırasıyla okunan sözcüklerin her birinin düşük baytı önce yazılarak birleştirilmesidir. Örneğin ilk sözcük `0x12345678` ise UID’nin ilk sekiz hanesi `78563412` olur. C-SPY ile doğrudan `0x1FF1E800` başlangıç adresinden 12 baytı artan adres sırasıyla okuyabilirsin.
4. Proje kökünde `python3 tools/inventory.py inventory.csv` çalıştır. Hatalı listeyi araç reddeder ve varsa eski `Core/Inc/bench_inventory.inc` dosyasını korur. Başarı bildirimini görmeden yeni listenin uygulandığını varsayma.
5. IAR derleyici tanımlarına `BENCH_USE_INVENTORY=1` ekleyerek envanter dosyasını zorunlu kıl ve temiz derleme yap. `__has_include` destekleyen derleyiciler dosyayı otomatik algılar. Yalnızca debugger üzerinden atama için `BENCH_USE_INVENTORY=0` kullanabilirsin.

UID listesi ve üretilen dosya yerel kalmalı. Envanterle derlenmiş ikili dosya da tüm kart UID’lerini içerir. Eşleşmeyen kart hattı sessiz tutar ve debugger üzerinden ilk devreye almaya izin verir.

## FDCAN zamanlaması

Mevcut HSI açılışından, adres atanınca 20 MHz HSE ve PLL1 ile 200 MHz SYSCLK/HCLK, 100 MHz APB ve 50 MHz SPI çekirdek saati üretilir. PLL2Q, FDCAN için 80 MHz sağlar. Kayıt değerleri HAL ile kontrol edilir. TIM2 yalnızca yazılım zamanlaması için 1 MHz serbest sayar. Her iki CAN çevrebirimi için ayrı 1280 sözcüklük alan ayrılır. 48 RX ve 8 TX girişi toplam 1008 sözcük kullanır.

| Faz | Prescaler | Seg1 | Seg2 | SJW | TDC ofseti |
| --- | --- | --- | --- | --- | --- |
| Nominal 500 kbit/s | 1 | 127 | 32 | 16 | — |
| Veri 2 Mbit/s | 1 | 31 | 8 | 8 | 32 |
| Veri 5 Mbit/s | 1 | 12 | 3 | 3 | 13 |
| Veri 8 Mbit/s | 1 | 7 | 2 | 2 | 8 |

Komut ve durum çerçeveleri CAN FD biçiminde, BRS kapalı gönderilir. Test verisinde BRS açıktır. Geçit komutların CAN gönderim sonucunu en fazla 20 ms bekler. Veri ve durum çerçeveleri sıraya alınır. Otomatik tekrar açıktır. Bir veri çerçevesi 100 ms beklerse veya RX FIFO taşarsa kart testi kesip beklemeye geçer. `tx` sayacı kuyruğa kabul edilen çerçeveleri, `rx` hedefte doğrulanan çerçeveleri gösterir. Geçidin kaynak olması hâlinde yönetim mesajları gönderim zamanlamasına ek gecikme katabilir.

## Fiziksel katmana bırakılan işler

- Projede PC bağlantısının UART/USB pinleri belirlenmemiştir. Geçitte `bench_board_serial_poll()` içinde RX kuyruğundan alınan baytları ana döngüde `bench_board_feed(bytes, len)` ile aktar. `bench_board_serial_write(bytes, len)` içinde baytları geri dönmeden TX kuyruğuna kopyala. Kesmede doğrudan protokol çağırma. Bu zayıf fonksiyonlar varsayılan olarak işlem yapmaz. Seri bağlantıyı saat geçişinden sonra aç. 115200 8N1 hızında 40 kartın düzenli durum trafiği yaklaşık 8320 bayt/s tutar. Komut sonrası yoğunluk için tampon ayır ve taşmayı izle.
- `bench_board_open_external()` gelecek MCP2518FD sürücüsünün girişidir. Varsayılanı denemeyi reddeder. Yollar 3 ve 4 için osilatörü ve CS hatlarını doğrula. CubeMX şu anda PA4 ve PA15 hatlarını NSS girişleri olarak tanımlıyor. Mevcut 4 bit SPI çerçevesi ve 25 MHz seri saat ayarı da sürücü eklenirken değiştirilmeli.
- 80 metre hat ve 40 kart üzerinde zamanlama garantisi yoktur. Önce kısa hatta iki kartla 2 Mbit/s ve 64 bayt dene. Osiloskopta bit süreleri, STB ve TDC değerleri ile iki uçtaki sonlandırmayı doğrulayarak mesafeyi, kart sayısını ve hızı ayrı ayrı artır.

## İsteğe bağlı kart kodu testi

`tests/board_emulation.py` Cortex-M7 için derlenmiş denetim ELF’ini Unicorn altında çalıştırır. Test, saat hazır bayraklarını ve FDCAN kayıtlarını bellekte taklit eder. Fiziksel veri yolu, ACK üreten bir alıcı, kesin zamanlama veya IAR’ın kod üretimi bu testin kapsamı dışındadır.

Bulut ortamında envanter eklenmemiş temiz denetim derlemesini kullan. Python ortamında `unicorn==2.1.4` ve `pyelftools==0.32` gerekir. Proje kökünde şu komutları çalıştır. İkinci komutta ilk komutun bildirdiği ELF yolunu kullan.

```sh
python3 /workspace/.stm32/check-h753.py
python3 tests/board_emulation.py /path/to/check.elf
```

Test simge tablosu korunmuş ARM GCC denetim derlemesini bekler. Hız değişimlerinde geciken INIT yanıtını, aynı hızda RX içeriğinin korunmasını, TX onayını, zaman sayacı taşmasını, 64 bayt özel veriyi, hatalı adresi, FIFO taşmasını ve Bus-Off durumunu sınar. FDCAN hız değişirken sürücü INIT yanıtına 4 ms ek süre verir. Komut için TXBTO onayı beklenir. Son veri çerçevesi dâhil, TXBTO görülmeden TX isteğinin kaybolması başarı sayılmaz.

IAR projesinin `EWARM/stm32h753xx_flash.icf` dosyasında CSTACK alanı 1024 bayttır. Testin raporladığı tepe değer yalnızca emülasyonda çalıştırılan GCC yollarındaki bellek yazılarını kapsar. Gerçek seri sürücüyü eklediğinde C-SPY ile kesmeler ve seri çağrı zinciri dâhil en yüksek yığın kullanımını kontrol et. Büyük haberleşme tamponlarını yığına koyma.
