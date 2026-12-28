# İki konnektörle periyodik CAN FD testi

Aynı hızda iki konnektörü sırayla test etmek için kart başına bir kez yazılım yükle. TX kartı iki ayrı hatta da her 10 ms'de bir mesaj gönderir. RX kartı iki hattı aynı anda dinler ve normal modda ACK verir. Kablo değiştirirken yeniden programlama gerekmez. İki port arasında mesaj aktarımı yapılmaz.

| Veri hızı | Önce alıcıya yükle | Sonra göndericiye yükle |
| --- | --- | --- |
| 2 Mbit/s | [RX.hex](hex/dual/2Mbps/RX.hex) | [TX.hex](hex/dual/2Mbps/TX.hex) |
| 5 Mbit/s | [RX.hex](hex/dual/5Mbps/RX.hex) | [TX.hex](hex/dual/5Mbps/TX.hex) |

İki tarafta aynı satırı kullan. Her iki portta nominal hız 500 kbit/s, veri hızı seçtiğin satırdaki değer, standart ID `0x101`, FD + BRS, 100 Hz ve 64 bayt `0x55`. [Dosya özetlerinde](hex/manifest.csv) kanal maskesi 3 iki portun da açık olduğunu gösterir. TCAN3413 profilindeki 5 Mbit/s sınırı nedeniyle 8 Mbit/s için [tek kanallı FDCAN1 sürümünü](../8Mbps) kullan.

## Bağlantı ve kontrol

1. İki kartta da kontrolcü seçicilerini dahili FDCAN konumuna getir. FDCAN1, PD0/PD1 ile TCAN1472'yi ve PB9 ile STB'yi kullanır. FDCAN2, PB12/PB13 ile TCAN3413'ü ve PA3 ile STB'yi kullanır. SPI ve UART gerekmez.
2. Önce iki kartın FDCAN1 konnektörlerini kısa bir kabloyla bağla. CAN_H, CAN_L, ortak referans ve hattın iki ucunda 120 Ω sonlandırmayı kontrol et. RX'i ardından TX'i çalıştır.
3. İlk testi bitirince beslemeyi kesip kabloyu iki kartın FDCAN2 konnektörlerine geçir. Güç ve CAN aynı kablodaysa enerjiliyken bağlantı değiştirme. Kartları tekrar aç. Aynı yazılımla ikinci testi yap.
4. İki port eşzamanlı çalışır. İki çıkışı aynı CAN hattına bağlama. Kullanmadığın konnektörü başka bir aktif ağa takılı bırakma. Bir hatta aynı kimlikle birden çok TX çalıştırma.

## Hata davranışı

İki denetleyici aynı saat ve TIM2 sayacını kullanır. Mesaj RAM alanları 0 ve 1280 sözcük ofsetinden başlar. Bekleyen TX isteği, periyot takibi, STB ve hata durumları her port için ayrıdır. RX her turda port başına en fazla dört çerçeve işler.

- Boş portta ACK gelmeyebilir. Otomatik tekrar kapalıdır. İptal edilen gönderimden sonra bir sonraki periyotta yeni çerçeve denenir. ACK kaybı tek başına Bus-Off anlamına gelmez.
- Bus-Off veya 100 ms boyunca sonuçlanmayan TX isteğinde yalnızca ilgili portun STB pini yükselir. Bir saniye sonra yazılım o portu uyandırır. En az 1 ms sonra gerekiyorsa INIT bitini temizler. Denetleyici hattın boşta kalma koşulunu sağlayıp Bus-Off'tan çıkınca periyodik çalışma yeniden başlar. Hat sorunu sürerse toparlanma gecikebilir. Ortak saat veya besleme arızası iki portu da etkileyebilir.
- Hata ayıklayıcıdan `periodic_stats[0]` ile FDCAN1'i, `periodic_stats[1]` ile FDCAN2'yi izle. İlgili TX tarafında `tx_confirmed`, RX tarafında `rx_ok` saniyede yaklaşık 100 artmalı. `tx_failed`, `tx_skipped`, `bus_offs`, `timeouts` ve `recoveries` birikimli sayaçlardır. Durum kodları 0 açılış, 1 aktif, 2 saat hatası, 3 çevrebirim hatası, 4 Bus-Off, 5 TX zaman aşımı, 6 toparlanma anlamına gelir.

## Kaynaktan derleme

Depoyu tümüyle indir. [Ana program](../../Core/Src/main.c) ve ST sürücüleri ortaktır. Bu hedef `PERIODIC_FDCAN=1` ile [çift kanal kodunu](periodic.c) derler. CubeMX'te tekrar kod üretme.

- **STM32CubeIDE** içinde mevcut Makefile projesi olarak `periodic/dual` dizinini seç. GNU Make ve `arm-none-eabi-gcc` derleme ortamında erişilebilir olmalı. [periodic_config.h](periodic_config.h) içinde `PERIODIC_ROLE` için `PERIODIC_RX` veya `PERIODIC_TX`, `PERIODIC_MBPS` için 2 veya 5 seç. Varsayılan TX ve 5 Mbit/s. Build ile `Dual_H753.elf` ve `Dual_H753.hex` üretilir. Aynı çıktı adı tekrar kullanılır. Sonraki derlemeden önce ilk dosyayı sakla. Bu dizin bir GNU Make projesidir. Hazır CubeIDE debug yapılandırması içermez.
- **IAR** için [EWARM/Project.eww](EWARM/Project.eww) dosyasını açıp aynı başlıktaki ayarlarla derle.
- **Arm GCC** ile dizin kökünden `make -C periodic/dual` çalıştır. Dört hazır profili ve testleri üretmek için aşağıdaki komutları yeni bir çıktı diziniyle kullan. Python betiği profil değerlerini komut satırından alır. Emülasyon için Unicorn 2.1.4 ve pyelftools 0.32 gerekir.

```sh
python3 tools/build_periodic.py --dual --elf --output dist/dual-test
python3 tests/test_dual.py dist/dual-test
```

Arm GCC ile derleme ve Cortex-M7 emülasyonunda iki yönde ACK kaybı, Bus-Off ve TX zaman aşımı sınandı. Testte ACK ve denetleyici durum bitleri modellenir. Gerçek transceiver, 80 m kablo, IAR ve CubeIDE arayüzünde doğrulama yapılmadı.
