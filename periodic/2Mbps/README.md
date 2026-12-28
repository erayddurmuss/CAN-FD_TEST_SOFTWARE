# STM32H753VIT6 · 2 Mbit/s · 100 Hz · 64 bayt

Gönderici her 10 ms'de bir standart `0x101` kimliğiyle 64 adet `0x55` gönderir. Nominal hız **500 kbit/s**, BRS ile veri hızı **2 Mbit/s**. Arayüz komutu gerekmez.

## Hazır HEX dosyaları

İki kartta aynı satırı ve o kanala karşılık gelen fiziksel FDCAN yönünü seç. Önce alıcıya RX yaz ve çalıştır. Sonra göndericiye TX yaz. Kart çalışmaya başlayınca gönderim otomatik başlar.

| Kanal | Alıcı | Gönderici |
| --- | --- | --- |
| FDCAN1 · TCAN1472 | [FDCAN1.hex](rx_node/FDCAN1.hex) | [FDCAN1.hex](tx_node/FDCAN1.hex) |
| FDCAN2 · TCAN3413 | [FDCAN2.hex](rx_node/FDCAN2.hex) | [FDCAN2.hex](tx_node/FDCAN2.hex) |

## Kaynak dosyaları

| İşlev | Gönderici | Alıcı |
| --- | --- | --- |
| Başlangıç ve ana döngü | [main.c](tx_node/main.c) | [main.c](rx_node/main.c) |
| Kart pinleri | [main.h](tx_node/main.h) | [main.h](rx_node/main.h) |
| Kanal, hız, frekans, veri boyu ve desen | [periodic_config.h](tx_node/periodic_config.h) | [periodic_config.h](rx_node/periodic_config.h) |
| Saatler ve CAN FD işlemleri | [periodic.c](tx_node/periodic.c) | [periodic.c](rx_node/periodic.c) |

## IAR ile derleme

1. Depoyu klasör yapısını koruyarak indir. `Core`, `Drivers` ve ana dizindeki `EWARM` dosyalarını iki proje ortak kullanır.
2. [EWARM/Project.eww](EWARM/Project.eww) dosyasını aç. TX ile RX ayrı projelerdir. Varsayılan kanal FDCAN1. FDCAN2 için hem TX hem RX tarafında `PERIODIC_CHANNEL` değerini 2 yap.
3. Frekansı değiştirmek için göndericide `PERIODIC_HZ` değerini düzenle. Veri boyunu değiştirmek için iki projenin de `PERIODIC_BYTES` değerini aynı yap.
4. İlgili projeyi seçip **Rebuild All** çalıştır. Çıktılar `EWARM/TX/Exe/TX.hex` ve `EWARM/RX/Exe/RX.hex` yollarına yazılır. Kaynak klasörlerindeki hazır HEX dosyaları sabit kalır.

İlk bağlantı, sayaçlar ve fiziksel sınırlar için [test rehberine](../README.md) bak. Hazır HEX dosyaları Arm GCC ile derlendi. IAR ve fiziksel kart üzerinde test yapılmadı.
