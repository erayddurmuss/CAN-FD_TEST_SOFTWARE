# STM32H753VIT6 ile periyodik CAN FD testi

İki kartta aynı kanal ve hız klasörünü kullan. **RX** gelen çerçeveleri denetler. **TX** çalışmaya başladıktan bir periyot sonra ilk çerçeveyi gönderir ve güç verildiği sürece teste devam eder. Arayüz, adres atama, UART ve PC komutu gerekmez. SPI1, SPI3 ve MCP2518FD kullanılmaz.

**Bütün kartlar farklı numarayla veri bassın istiyorsan** [40-kart](40-kart) (2 Mbit/s), [40-kart-5mbps](40-kart-5mbps) veya [40-kart-8mbps](40-kart-8mbps) klasörünü kullan. Aşağıdaki sürümde bir kart gönderir, diğerleri dinler.

## Hıza göre kaynak kodları

| Veri hızı | Gönderici | Alıcı | IAR çalışma alanı | Kanal |
| --- | --- | --- | --- | --- |
| [2 Mbit/s](2Mbps) | [tx_node](2Mbps/tx_node) | [rx_node](2Mbps/rx_node) | [Project.eww](2Mbps/EWARM/Project.eww) | FDCAN1, FDCAN2 |
| [5 Mbit/s](5Mbps) | [tx_node](5Mbps/tx_node) | [rx_node](5Mbps/rx_node) | [Project.eww](5Mbps/EWARM/Project.eww) | FDCAN1, FDCAN2 |
| [8 Mbit/s](8Mbps) | [tx_node](8Mbps/tx_node) | [rx_node](8Mbps/rx_node) | [Project.eww](8Mbps/EWARM/Project.eww) | FDCAN1 |

**Hız klasörleri** içindeki `tx_node` ve `rx_node` kendi `main.c`, `main.h`, `periodic.c` ve `periodic_config.h` dosyalarını kullanır. Hız ve rol hazır ayarlıdır. İlgili hızın `EWARM/Project.eww` dosyasını açıp TX veya RX projesini seç. Varsayılan kanal FDCAN1. FDCAN2 için 2 veya 5 Mbit/s altında iki tarafın da `PERIODIC_CHANNEL` ayarını 2 yap. Her hızın klasöründe doğrudan yüklenebilen HEX dosyaları da var.

**Projeyi derlemek için** deponun tamamını indir. ST sürücüleri, açılış kodu, kesme işleyicileri ve bağlayıcı dosyaları ortak. `main.c` ve `main.h` ilk CubeMX üretiminde zaten oluştu. Ana dizindeki `.ioc` IAR EWARM V8.50 hedeflidir. Bu sürüm için yeniden kod üretme.

## İlk deneme · 100 Hz, 8 Mbit/s, 64 bayt

1. İki kartta da fiziksel yönlendirmeyi **FDCAN1 → TCAN1472** konumuna getir. İlgili D-Sub konnektörlerinde CAN_H, CAN_L ve ortak referans bağlantılarını kontrol et. İlk denemeyi kısa kabloda yap. Yalnızca hattın iki ucunda 120 Ω sonlandırma kullan.
2. Önce alıcı karta [FDCAN1/8Mbps/RX.hex](hex/FDCAN1/8Mbps/RX.hex) dosyasını ST-LINK ve STM32CubeProgrammer ile yaz, doğrula ve çalıştır. Alıcı normal modda ACK verir. Tek başına sessiz bir analizör ACK vermez.
3. Gönderici karta [FDCAN1/8Mbps/TX.hex](hex/FDCAN1/8Mbps/TX.hex) dosyasını yaz, doğrula ve çalıştır. HEX dosyaları işlemcinin dahili Flash belleğinde `0x08000000` adresinden başlar. Yükleme o karttaki önceki uygulamanın yerini alır.
4. **500 kbit/s nominal**, **8 Mbit/s veri**, **CAN FD + BRS**, **11 bit standart ID `0x101`**, **DLC 15** bekle. Hedef aralık 10 ms, yükün 64 baytının her biri `0x55`. Sağlıklı bağlantıda saniyede yaklaşık 100 başarılı gönderim ve 100 doğrulanmış alım görmelisin.

Her iki kartta da aynı nominal hızı ve veri hızını kullan. Hattaki diğer etkin kontrolcüler de bu ayarlarla uyumlu olmalı. Her CAN kimliği için tek bir TX kullan. 40 karta aynı TX dosyasını yükleme. Aynı hattaki birden fazla RX aynı mesajı alabilir. Bu sürümde `0x101` bir mesaj kimliğidir ve alıcı adresi içermez.

## Hangi klasörü seçmeliyim?

| Kanal | Alıcı-verici | RX / TX | STB | Hazır veri hızları |
| --- | --- | --- | --- | --- |
| FDCAN1 | TCAN1472 | PD0 / PD1 | PB9 | [2 Mbit/s](hex/FDCAN1/2Mbps), [5 Mbit/s](hex/FDCAN1/5Mbps), [8 Mbit/s](hex/FDCAN1/8Mbps) |
| FDCAN2 | TCAN3413 | PB12 / PB13 | PA3 | [2 Mbit/s](hex/FDCAN2/2Mbps), [5 Mbit/s](hex/FDCAN2/5Mbps) |

Beş klasörün her birinde bir TX ve bir RX bulunur. Tüm hazır sürümler 100 Hz ve 64 bayttır. [manifest.csv](hex/manifest.csv) her dosyanın parametrelerini ve SHA-256 özetini içerir. STB yüksek seviyede bekleme kabul edilir. Yazılım yalnızca seçilen alıcı-vericiyi açar. TCAN3413 için 8 Mbit/s seçeneği kapalıdır.

## Ortak IAR projesinde frekansı ve bayt sayısını değiştirme

Tüm hızları aynı kaynak üzerinden yönetmek istersen IAR Embedded Workbench for Arm ile **[periodic/EWARM/Project.eww](EWARM/Project.eww)** dosyasını aç. [periodic_config.h](periodic_config.h) içindeki aşağıdaki değerleri düzenle. CubeMX'te değişiklik ve yeniden kod üretimi gerekmez.

| Ayar | Varsayılan | İşlev |
| --- | --- | --- |
| `PERIODIC_ROLE` | `PERIODIC_TX` | Gönderici için `PERIODIC_TX`, alıcı için `PERIODIC_RX` |
| `PERIODIC_CHANNEL` | `1` | Karttaki FDCAN kanalı, 1 veya 2 |
| `PERIODIC_MBPS` | `8` | Veri fazı hızı, yukarıdaki tabloya göre |
| `PERIODIC_HZ` | `100` | Saniyedeki çerçeve sayısı, 1–1000. Sadece TX zamanlamasını belirler |
| `PERIODIC_BYTES` | `64` | 1–8, 12, 16, 20, 24, 32, 48 veya 64 bayt |
| `PERIODIC_ID` | `0x101` | Standart CAN kimliği, `0x000`–`0x7FF` |
| `PERIODIC_PATTERN` | `0x55` | Her baytta tekrarlanan değer, `0x00`–`0xFF` |

Örneğin 5 Mbit/s hızında her 4 ms'de 32 bayt için `PERIODIC_MBPS` değerini 5, `PERIODIC_HZ` değerini 250, `PERIODIC_BYTES` değerini 32 yap. Önce RX rolüyle **Rebuild All** çalıştır. Ardından TX rolüyle tekrarla. IAR her iki rolde de aynı `periodic/EWARM/Periodic_H753/Exe/Periodic_H753.hex` yoluna yazar. İlk dosyayı ikinci derlemeden önce farklı adla sakla. Yalnızca frekansı değiştirirsen TX'i yeniden derlemen yeterli.

## Zamanlama ve saatler

[NUCLEO-H723ZG örneklerinden](https://github.com/erayddurmuss/CANFD_TEST_TOOL_REAL/tree/60a870e72f0c441de54ff7fb51bf3a06c9df2ab7/point_to_point/NUCLEO-H723ZG) standart kimlik, veri deseni, BRS, bit zamanlamaları ve TX gecikme telafisi alındı. H753 kartının 20 MHz kristali ve LDO beslemesi kullanılır. Referanstaki harici saat bypass modu ve USART3 raporlaması kullanılmaz.

`.ioc` içinde FDCAN için 50 MHz görünmesi normal. Bu hedefte `PERIODIC_FDCAN=1` derleme tanımı [periodic_clock_init()](periodic.c) işlevini seçer. HSE 20 MHz / 4 × 80 ile PLL1 VCO 400 MHz olur. PLL1P / 2 işlemciye 200 MHz, PLL1Q / 5 FDCAN'a 80 MHz sağlar. APB1 100 MHz ve TIM2 sayacı 1 MHz çalışır. FDCAN saati başlangıçta 80 MHz olarak doğrulanmadan transceiver etkinleştirilmez.

| Faz | Prescaler | Seg1 | Seg2 | SJW | TX TDCO |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nominal 500 kbit/s | 8 | 15 | 4 | 4 | — |
| Veri 2 Mbit/s | 2 | 15 | 4 | 4 | 30 |
| Veri 5 Mbit/s | 1 | 11 | 4 | 4 | 11 |
| Veri 8 Mbit/s | 1 | 7 | 2 | 2 | 7 |

TIM2 sayacı ana döngüde okunur. TX kesirli süreleri biriktirir. Gecikme olursa kaçırdığı periyotları sayar ve bir kerede en fazla bir çerçeve gönderir. Otomatik tekrar kapalıdır. Gerçek hatta gönderim anı işlemci gecikmesi, tahkim ve hat doluluğuna bağlıdır.

## Sonucu kontrol etme

IAR ile derlenen projeyi C-SPY'da çalıştırıp **Live Watch** penceresinde `periodic_stats` değişkenini izle. Hazır HEX ile yalnızca veri akışını izlemek için haricî CAN FD analizörü de kullanılabilir.

- `state` için 0 başlangıç, 1 aktif, 2 saat hatası, 3 çevrebirim hatası, 4 Bus-Off, 5 bekleyen gönderimde 100 ms zaman aşımı anlamına gelir. Bus-Off veya zaman aşımında alıcı-verici uyanık kalır, kart 100 ms sonra kendiliğinden yeniden dener. Kartı sıfırlamak gerekmez. Yalnızca saat ve çevrebirim hatasında iki STB beklemeye alınır.
- `tx_enqueued` kuyruğa girenleri, `tx_confirmed` denetleyicinin başarılı bildirdiği gönderimleri, `tx_failed` hataları, `tx_skipped` atlanan periyotları sayar. ACK tek başına istenen alıcının içeriği doğruladığını göstermez.
- `rx_total` alınan çerçeveleri, `rx_ok` başlığı ve tüm baytları doğru olanları sayar. `rx_header_error`, `rx_payload_error` ve `rx_overrun` hata sayaçlarıdır. Donanım filtresi yalnızca seçilen standart ID'yi kabul eder. Sabit desen sıra numarası taşımadığı için alıcı tek başına paket kaybını ölçemez.
- `bus_offs` Bus-Off sayısıdır. `pins`, açılışta gönderme ucuna verilen 8 kısa darbenin sonucudur (her biri en çok 5 µs): `0x5401` sağlam, `0x5402` alıcı ucu boşta bile 0, `0x5403` çip cevap vermiyor (besleme, seçici veya TX bağlantısı), `0x5404` hat geç bırakıyor (sonlandırma). `release_us` hattın bırakma süresi, `stb_level` çipi uyandıran STB seviyesidir.
- Linux'ta [izle.sh](../linux/izle.sh) bu sayaçları ST-LINK ve STM32CubeProgrammer ile okuyup sonucu yazar. Karta bir şey yazmaz. Adres hazır HEX dosyalarına göredir (`0x20000208`), IAR ile derlenen dosyada değişebilir.
- Açılıştaki darbeler hatta da çıkar. Çalışan bir hatta kart açılırsa o anki bir mesaj bozulabilir.
- `tec` ve `rec` CAN hata sayaçlarını, `lec` ve `dlec` son gözlenen nominal ve veri fazı hata kodlarını gösterir.

## Komut satırından derleme ve doğrulama

Aşağıdaki komutlar ortak projeyi derler. Hıza özel klasörlerdeki yerel düzenlemeleri derlemek için ilgili IAR çalışma alanını kullan.

Projenin kökünde Python 3 ve Arm GNU Toolchain 14.2 ile çalıştır. `arm-none-eabi-gcc` PATH'te olmalı veya `--cc` ile yolu verilmeli. Her derleme için yeni veya boş bir çıktı klasörü kullan. Python betiği başlıktaki varsayılanların üzerine komut satırı ayarlarını yazar. Parametresiz derleme 10 standart HEX üretir. Aşağıdaki ikinci komut 250 Hz ve 32 baytlık özel bir TX/RX çifti üretir.

```sh
python3 tools/build_periodic.py --output dist/periodic --elf
python3 tools/build_periodic.py --channel 1 --mbps 5 --hz 250 --bytes 32 --output dist/ozel --elf
```

Eşleşen çiftleri sınamak için Python ortamında `unicorn==2.1.4` ve `pyelftools==0.32` gerekir. Emülatör Flash içeriğini HEX'ten, sembol adreslerini aynı derlemenin ELF dosyalarından alır.

```sh
python3 tests/test_periodic_firmware.py dist/periodic
python3 tests/test_periodic_firmware.py dist/ozel
cc -std=c11 -O2 -Iperiodic tests/test_periodic_schedule.c -o dist/test_schedule
./dist/test_schedule
```

Emülasyon açılışı, kayıtları, TX/RX mesaj RAM'ini, zamanlayıcı taşmasını, veri bozulmasını ve hata yollarını kontrol eder. Donanımın saat kararlılığını, fiziksel ACK'yi, kabloyu ve sinyal bütünlüğünü ölçmez. IAR derlemesi ve kart üzerinde doğrulama yapılmadı. 80 metrelik 40 kartlı ağda özellikle 5 ve 8 Mbit/s için başarı garantisi yoktur.

## Örnek klasörlerin tutarlılığı

`python3 tools/export_periodic.py` ortak kaynaklarla hız klasörlerinin eşleştiğini kontrol eder. `python3 tests/test_periodic_folders.py` çalışma alanlarını, TX/RX kaynak yollarını, hazır ayarları ve HEX özetlerini doğrular. Ortak kod güncellenirse önce `periodic/hex` altındaki yayın dosyalarını yeniden derleyip doğrula. `python3 tools/export_periodic.py --write` altı projenin örnek dosyalarını yeniler ve bu klasörlerdeki yerel kod düzenlemelerinin üzerine yazar.
