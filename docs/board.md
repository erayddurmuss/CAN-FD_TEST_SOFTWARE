# STM32H753VIT6 kart bağlantısı

Kartın saatleri ve CAN sürücüsü `Core/Src/bench_board.c`, geçidin seri sürücüsü `Core/Src/bench_uart.c` içindedir. Tekrar kod üretildiğinde IAR projesinde `bench.c`, `bench_bridge.c`, `bench_board.c` ve `bench_uart.c` dosyalarının bulunduğunu kontrol et. Saat ağacı değiştirilirse `setup_clock()` önkoşullarını da gözden geçir.

## N01 geçidinin ST-LINK bağlantısı

ST-LINK/V2, N01’in programlama konnektöründen panele bağlanabilir. UART4 ve SPI pinleri gerekmez.

| Programlama konnektörü | ST-LINK/V2 |
| --- | --- |
| 2 · SWCLK | SWCLK |
| 4 · SWDIO | SWDIO |
| 5 · NRST | NRST (bağlantı için şart değil) |
| GND | GND |
| Güç ucu | Yalnızca VTref/VAPP ölçüm girişi. Kart kendi beslemesiyle çalışırken klon ST-LINK’in 3,3 V veya 5 V çıkışını bağlama. |

1. ST-LINK ile N01’e bu sürümün N01.hex dosyasını yükle. Eski N01 yazılımı bu bağlantıyı desteklemez.
2. STM32CubeProgrammer, CubeIDE ve IAR’ı kapat. ST-LINK’i aynı anda tek program kullanabilir. Windows’ta ST’nin ST-LINK USB sürücüsü kurulu olmalı.
3. CAN-FD-Lab-v3.html dosyasını masaüstü Chrome veya Edge’de aç, ST-LINK ile bağlan düğmesine bas ve listeden ST-LINK’i seç.
4. Test boyunca ST-LINK’i N01’de takılı bırak ve sekmeyi ön planda tut.

Mesaj izleme tablosu bu bağlantıda N01’in hatta gördüğü gerçek CAN çerçevelerini gösterir. Hedefe ulaşma kanıtı Alınan RX sayacıdır. Hedef kart her paketin sırasını ve tüm baytlarını denetler. TX ile RX eşit ve kayıp 0 ise paketlerin tamamı doğru ulaşmıştır. Çok yoğun trafikte tablo bazı kayıtları atlayabilir ve sayısını gösterir. Sayaçlar bundan etkilenmez.

ST-LINK bağlandığında N01, UART4’ü kapatır ve PC10/PC11 pinlerini bırakır. UART4’e dönmek için N01’i yeniden başlat.

## N01 geçidinin UART4 bağlantısı

**PC10 ve PC11, kartta SPI3 ile ortaktır.** N01 geçidinin yazılımı bu iki ucu UART4 olarak kullanır. USB–UART adaptörünü bağlamadan önce SPI3 yolundaki MCP2518FD’yi ayır veya yonga seçiminin donanımda sürekli pasif olduğunu ve MISO çıkışının yüksek empedansta kaldığını doğrula. Aynı hattı iki çıkışın sürmesi donanıma zarar verebilir. PA15, CubeMX’te NSS girişidir. Yazılım bu ucu sürmez. Yalnızca SPI saatini kapatmak MCP2518FD’nin MISO çıkışını garanti altına almaz.

| N01 bağlantısı | MCU bacağı | 3,3 V USB–UART adaptörü |
| --- | --- | --- |
| PC10, SPI3_SCK yerine UART4_TX, AF8 | 78 | RX |
| PC11, SPI3_MISO yerine UART4_RX, AF8 | 79 | TX |
| GND | Kart toprağı | GND |

Adaptörün besleme çıkışını bağlama. 5 V lojik veya RS-232 seviyeleri kullanma. Pin numaraları LQFP100 kılıfındaki MCU bacaklarını gösterir. Konnektör bağlantılarını kart şemasından kontrol et. [ST pin tablosu](https://github.com/STMicroelectronics/STM32_open_pin_data/blob/master/mcu/STM32H753VITx.xml) ve [AF seçimleri](https://github.com/STMicroelectronics/STM32_open_pin_data/blob/master/mcu/IP/GPIO-STM32H747_gpio_v1_0_Modes.xml) bu modelde bu iki işlevi doğrular.

CubeMX SPI3 pin tanımları projede saklıdır. Dahili FDCAN sürümlerinde SPI1 ve SPI3 başlatma çağrıları `USER CODE` alanında atlanır. Geçitte saatler kurulduktan sonra UART4 açılır. N02–N40 kartlarında UART4 etkinleştirilmez. CubeMX’te ikinci bir UART4 sürücüsü veya kesme işleyicisi üretme.

- Seri ayarı **115200 bit/s, 8N1**, akış kontrolü kapalı. UART4 için 100 MHz APB1 ve BRR=868 kullanılır. Panelin ilk kimlik sorgusuna geçit doğrudan yanıt verir. Bu işlem PC bağlantısını kontrol eder. CAN iletişiminin ayrıca doğrulanması gerekir.
- 40 kartın normal durum trafiği yaklaşık 8.320 bayt/s tutar. 8N1 kapasitesi yön başına 11.520 bayt/s’dir. UART4 kesmesi baytları 1.024 baytlık RX ve 8.192 baytlık TX kuyruklarıyla taşır. Ana döngü her geçişte en fazla bir komut işler. Tamponda eksik durum satırı gönderilmez. Son hata için 128 bayt ayrılır.
- Panel UART4 üzerinden ilk kez sorgu gönderene kadar boş hattaki gürültü yok sayılır. Bundan sonra `bench_uart_error` ilk hatayı donanım sıfırlamasına kadar tutar. Alt dört bit UART’ın PE, FE, NE ve ORE bayraklarıdır. 0x10 RX taşması, 0x20 TX taşması ve 0x40 açılış zaman aşımıdır. Hata halinde geçit CAN çıkışını beklemeye alır ve yeni komut işlemez. Hâlâ gönderim yapabiliyorsa hata durumunu PC’ye iletir. Diğer kartlarda devam komutu kesildiğinde 2,5 saniyelik koruma devreye girer.

## İlk devreye alma

- Sabit adresli yazılımlarda N01 geçittir. N02–N40 kartları kendi numarasına ve aynı FDCAN yoluna ait yazılımı alır. Bir kart yazılımını iki karta yüklemek aynı adreste çakışmaya yol açabilir.
- Sabit adres 0 ise hiçbir UID eşleşmediğinde iki FDCAN denetleyicisi de durur. Aygıt yazılımı iki STB çıkışını HSE açılmadan önce yüksek seviyeye getirir. Sıfırlama sırasında GPIO çıkışları etkinleşene kadar hat seviyesini karttaki bağlantılar belirler.
- Her kartta aynı yazılım kullanılabilir. İlk denemede C-SPY üzerinden `bench_board_config.route` ve `bench_board_config.gateway` alanlarını ayarla. En son `bench_board_config.address` alanına hatta benzersiz bir 1–40 adresi yaz. Tek kartta `gateway=1`, diğerlerinde `gateway=0` kullan. Geçit de bu adreslerden birini alır.
- Elle girilen alanlar RAM’dedir. Sabit adres veya envanter kullanmadığında sıfırlama sonrası adresi yeniden vermek gerekir. Panel atanan adresleri ve UID’leri durum mesajlarından öğrenir. İki kartın aynı adresi kullanması fiziksel hatta çakışma yaratabilir.
- `bench_board_state` değeri `BOARD_ACTIVE` olunca kart ikinci kez yapılandırılmaz. `BOARD_BAD_CONFIG`, `BOARD_CLOCK_ERROR`, `BOARD_PORT_ERROR` ve `BOARD_BUS_OFF` durumlarında hatayı giderdikten sonra kartı sıfırla. Bu durumlarda panel komutu tek başına kartı başlatmaz. `FDCAN1-2` yazılımı CAN hatalarında bu durumlara geçmez, ilgili kanalı kendisi yeniden başlatır. Hattan kopan düğüm kendi arızasını gönderemeyebilir.

| route | Kontrolcü | Alıcı-verici | STB | Durum |
| --- | --- | --- | --- | --- |
| 1 | FDCAN1, PD0 RX ve PD1 TX | TCAN1472 | PB9 | 2, 5, 8 Mbit/s |
| 2 | FDCAN2, PB12 RX ve PB13 TX | TCAN3413 | PA3 | 2 ve 5 Mbit/s |
| 3 | SPI3 üzerinden MCP2518FD | TCAN1472 | PB9 | Haricî sürücü gerekli |
| 4 | SPI1 üzerinden MCP2518FD | TCAN3413 | PA3 | Haricî sürücü gerekli |

`FDCAN1-2` dosyaları route 0 ile derlenir ve 1 ile 2’yi birlikte çalıştırır. Bütün kartların fiziksel seçicisi kullanılan rotaya ayarlanmalı. Panelde rota seçmek fiziksel anahtarı değiştirmez. STB yüksek seviyesi bekleme için varsayılmıştır. Gerçek bağlantıyı şemayla karşılaştır.

## Açılışta otomatik adresleme

Sabit adresli yazılım kullanan kartlarda bu adımı atla. Envanter kullanırsan `BENCH_FIXED_ADDRESS=0` olmalı. Kartların UID listesini bir kez hazırlayarak hepsine aynı derlenmiş yazılımı yükleyebilirsin. Envanter yazılıma salt okunur olarak gömülür. Her kart açılışta yalnızca kendi UID kaydını uygular. Listeyi veya rotayı değiştirirsen ortak yazılımı yeniden derleyip kartlara yükle. Hız, paket boyutu ve kaynak/hedef seçimi için bu işlem gerekmez.

1. Proje kökünde UTF-8 biçiminde, virgülle ayrılmış `inventory.csv` oluştur. İlk satıra `id,uid,route,gateway` yaz. Sonraki her satır bir karttır.
2. `id` değerlerini 1’den başlayarak boşluk bırakmadan dağıt. En fazla 40 kart kullanılabilir. Tüm satırlarda aynı `route` değerini (1, 2 veya iki kanal için 0) kullan. Tek bir kart için `gateway` değerini 1, diğerlerinde 0 yap.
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

Komut ve durum çerçeveleri CAN FD biçiminde, BRS kapalı gönderilir. Test verisinde BRS açıktır. Geçit komutların CAN gönderim sonucunu en fazla 20 ms bekler. `FDCAN1-2` yazılımında bu bekleme diğer kanalı durdurmaz. Veri ve durum çerçeveleri sıraya alınır. Otomatik tekrar açıktır. Bir veri çerçevesi 100 ms beklerse veya RX FIFO taşarsa kart testi kesip beklemeye geçer. `tx` sayacı kuyruğa kabul edilen çerçeveleri, `rx` hedefte doğrulanan çerçeveleri gösterir. Geçidin kaynak olması hâlinde yönetim mesajları gönderim zamanlamasına ek gecikme katabilir.

## Fiziksel katmana bırakılan işler

- `bench_board_open_external()` gelecek MCP2518FD sürücüsünün girişidir. Varsayılanı denemeyi reddeder. Yollar 3 ve 4 için osilatörü ve CS hatlarını doğrula. CubeMX şu anda PA4 ve PA15 hatlarını NSS girişleri olarak tanımlıyor. Mevcut 4 bit SPI çerçevesi ve 25 MHz seri saat ayarı da sürücü eklenirken değiştirilmeli.
- 80 metre hat ve 40 kart üzerinde zamanlama garantisi yoktur. Önce kısa hatta iki kartla 2 Mbit/s ve 64 bayt dene. Osiloskopta bit süreleri, STB ve TDC değerleri ile iki uçtaki sonlandırmayı doğrulayarak mesafeyi, kart sayısını ve hızı ayrı ayrı artır.

## İsteğe bağlı kart kodu testi

`tests/board_emulation.py` Cortex-M7 için derlenmiş denetim ELF’ini Unicorn altında çalıştırır. Test, saat hazır bayraklarını, UART4 ve FDCAN kayıtlarını bellekte taklit eder. Fiziksel veri yolu, ACK üreten bir alıcı, kesin zamanlama veya IAR’ın kod üretimi bu testin kapsamı dışındadır.

Bulut ortamında envanter eklenmemiş temiz denetim derlemesini kullan. Python ortamında `unicorn==2.1.4` ve `pyelftools==0.32` gerekir. Proje kökünde şu komutları çalıştır. İkinci komutta ilk komutun bildirdiği ELF yolunu kullan.

ST-LINK sürücüsü, sabit adresli HEX dosyalarına karşı `python3 tests/test_stlink.py dist/firmware` ile sınanır.

```sh
python3 /workspace/.stm32/check-h753.py
python3 tests/board_emulation.py /path/to/check.elf
```

Test simge tablosu korunmuş ARM GCC denetim derlemesini bekler. UART4 kesme vektörü, pinler, parçalı kimlik sorgusu, CRC, geçitten FDCAN2’ye komut aktarımı, kuyruk sınırları, hata bayrakları, 32 bit sayaç taşması ve STB açılış sırası kontrol edilir. Hız değişimlerinde geciken INIT yanıtını, aynı hızda RX içeriğinin korunmasını, TX onayını, zaman sayacı taşmasını, 64 bayt özel veriyi, hatalı adresi, FIFO taşmasını ve Bus-Off durumunu sınar. FDCAN hız değişirken sürücü INIT yanıtına 4 ms ek süre verir. Komut için TXBTO onayı beklenir. Son veri çerçevesi dâhil, TXBTO görülmeden TX isteğinin kaybolması başarı sayılmaz.

IAR projesinin `EWARM/stm32h753xx_flash.icf` dosyasında CSTACK alanı UART4 kesmeleri için pay bırakacak şekilde 8192 bayta çıkarıldı. Testin raporladığı tepe değer yalnızca emülasyonda çalıştırılan GCC yollarındaki bellek yazılarını kapsar. Kart üzerinde C-SPY ile kesmeler ve seri çağrı zinciri dâhil en yüksek yığın kullanımını kontrol et. Büyük haberleşme tamponlarını yığına koyma.
