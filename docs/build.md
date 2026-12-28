# STM32H753VIT6 için adresli HEX dosyaları

Her kart için aynı profilden bir dosya seç. Dosya adı o kartın ağ adresidir. Bir hatta her adres yalnızca bir kez kullanılmalıdır. Dosyalar kullanıcıya ait gerçek UID içermez. Kart, çalışırken kendi 96 bitlik UID değerini mikrodenetleyiciden okur.

| Kart etiketi | İki kanal birlikte (önerilen) | Yalnız FDCAN1, TCAN1472 | Yalnız FDCAN2, TCAN3413 | Rol |
| --- | --- | --- | --- | --- |
| N01 | `FDCAN1-2/N01.hex` | `FDCAN1/N01.hex` | `FDCAN2/N01.hex` | PC geçidi ve test düğümü |
| N02–N40 | `FDCAN1-2/N02.hex` … `FDCAN1-2/N40.hex` | `FDCAN1/N02.hex` … `FDCAN1/N40.hex` | `FDCAN2/N02.hex` … `FDCAN2/N40.hex` | Test düğümleri |

Hattaki bütün kartlar aynı klasörden programlanmalıdır. Örneğin, yalnızca FDCAN2 ile çalışacak 17 numaralı kart için `FDCAN2/N17.hex` kullan. Debian ve Pardus için yükleme komutu [Linux kılavuzunda](linux.md). Profil değişikliğinde her kartın aynı numarasını diğer klasörden yükle ve fiziksel seçicileri buna göre ayarla. Hızı veya veri içeriğini değiştirmek için panel yeterlidir.

## Programlama öncesi

- [Kart bağlantısı](board.md) bölümündeki pinleri ve besleme koşullarını doğrula. Yazılım 20 MHz HSE kristali, LDO besleme ve dahili Flash başlangıcından doğrudan açılış varsayar. PC10 ve PC11 geçit kartında UART4 için kullanılır. SPI3 ile aynı pinleri paylaştığından harici denetleyicinin bu pinleri sürmediğini doğrula.
- HEX dosyaları Intel HEX biçimindedir. Adres bilgisi dosyanın içindedir. Başlangıç `0x08000000` olduğundan aynı konumdaki bir önyükleyici veya mevcut uygulamanın üstüne yazılır. Mevcut yazılım gerekiyorsa önce yedekle.
- ST-LINK ve STM32CubeProgrammer ile SWD üzerinden ilgili HEX dosyasını seç. Programlama sonrasında doğrulamayı etkinleştir. `manifest.csv` her dosyanın adresini, profilini, rolünü, Flash boyutunu ve dosya için SHA-256 özetini içerir.

## Kaynaktan yeniden üretme

Hazır HEX kullanırken derleme gerekmez. Derleme için Python 3.10+ ile GNU Arm Embedded GCC 14.2.1, binutils ve newlib-nano kullanıldı. Proje kökünde çalıştır. `arm-none-eabi-gcc` arama yolunda yoksa `--cc` ile tam yolunu ver. Her komut için boş bir çıktı klasörü seç.

```sh
python3 tools/build_firmware.py --output dist/firmware --elf
python3 tools/build_firmware.py --route 2 --address 17 --output dist/tek-kart
```

İlk komut `FDCAN1`, `FDCAN2` ve iki kanalı birlikte çalıştıran `FDCAN1-2` için 40’ar dosya üretir. İkinci komut yalnızca N17 için FDCAN2 örneğidir. `--elf` seçeneği emülasyonun kullandığı simge tablolarını ayrı ELF dosyalarında tutar. Bu araç kartlara bağlanmaz.

Derleme aracı IAR projesinden C kaynak listesini ve başlık yollarını okur. Cortex-M7 için donanımsal kayan nokta desteğini, ST'nin GCC açılış kodunu ve `tools/stm32h753vi.ld` betiğini kullanır. 2 MiB Flash ve 128 KiB DTCM düzeninde ana yığın için en az 8 KiB serbest alan bırakır. Sabit adresli derlemelerde `BENCH_USE_INVENTORY=0` uygulanır. Adres ve profil, sırasıyla `BENCH_FIXED_ADDRESS` ve `BENCH_FIXED_ROUTE` tanımlarından gelir. Derleme her dosyanın Intel HEX sağlama toplamlarını, başlangıç vektörlerini, SysTick ve UART4 kesme adreslerini ve Flash içindeki üç yapılandırma baytını kontrol eder.

## Donanım gerektirmeyen denetimler

Tüm dosyaları `--elf` ile üret. İki test için `unicorn==2.1.4` ve `pyelftools==0.32` Python paketleri, panel bağlantısı için ayrıca Node.js 20+ gerekir.

```sh
python3 tests/test_firmware_boot.py dist/firmware
python3 tests/test_firmware_link.py dist/firmware
python3 tests/test_firmware_link.py dist/firmware --full
python3 tests/test_stlink.py dist/firmware
python3 tests/test_both_channels.py dist/firmware
python3 tests/test_panel_hex.py dist/firmware
```

İlk denetim 120 HEX dosyasının her birini emülatörde sıfırlama vektöründen ilk ağ döngüsüne kadar çalıştırır. Programı HEX dosyasından yükler. ELF yalnızca simge adreslerini sağlar. FPU, vektör tablosu, RAM başlangıcı, saat kaydı, adres, FDCAN profili ve UART4 seçimi kontrol edilir. Her kartta adres, profil ve ağ geçidi bayrakları dışındaki Flash içeriğinin aynı olduğu doğrulanır.

İkinci denetim panelin `controller.js` kodunu iki ayrı emüle edilmiş N01 ve N02 kartıyla çalıştırır. PC komutları UART4 kesme işleyicisine bayt bayt verilir. İki işlemcinin FDCAN mesaj RAM alanları arasında çerçeveler aktarılır. Geçit sorgusu, tarama, özel HEX yükleme, oturum hazırlığı, başlatma, devam, durdurma ve sayaçlar sınanır. Her desteklenen hızda iki yön ayrı ayrı denenir. Her oturumda üç adet 64 baytlık paketin sıra numarası ve içeriği denetlenir.

`--full` seçeneğiyle her profil için 40 ayrı Cortex-M7 işlemcisinde ilgili HEX dosyaları başlatılır. Aynı emüle edilen ağda N01 → N40, N40 → N01 ve N17 → N32 yönleri açık olan her hızda denenir. Bu 15 oturumun her birinde 40 farklı adresin READY ve STOPPED yanıtları, üç paketin içeriği ve tüm kontrolcülerin veri fazı zamanlama kayıtlarının eşleşmesi kontrol edilir.

`test_both_channels.py` üç ve 40 işlemcide iki kanalı aynı testte çalıştırır, bir kanalın kablosunu çıkarır ve diğerinin kayıpsız sürdüğünü denetler. `test_panel_hex.py` hazır paneli Chromium’da açar ve düğmelerine basarak aynı HEX dosyalarını ST-LINK/V2 modeli üzerinden yönetir. Bu test `playwright` paketi ve Chromium ister.

Bu kontrollerde çevrebirim kayıtları taklit edilir. Saat kararlılığı, gerçek kesme gecikmeleri, kablo, CAN arbitrajı ve elektriksel ACK davranışı ancak kartlarla ölçülebilir.
