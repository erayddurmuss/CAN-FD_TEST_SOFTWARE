# CAN FD Lab 3.2 • Yazılım doğrulama raporu

Tüm sonuçlar bilgisayarda alınmıştır. Fiziksel kart, gerçek seri adaptör, CAN kablosu veya IAR derleyicisi kullanılmadı. Çalıştırılan kod ve denetlenen davranışlar aşağıda ayrı ayrı belirtilmiştir.

| Katman | Kapsam | Sonuç |
| --- | --- | --- |
| Taşınabilir C düğümü | 75 veri boyu ve desen bileşimi, 200 eksik komut durumu, STOP öncesi ve sonrası gecikmiş komutlar | Geçti |
| Uzun C testi | 1.000.000 çerçeve, kasıtlı kayıp, veri bozulması, tekrar, yabancı oturum, zaman sayacı taşması | Bağımsız beklenen sayaçlarla eşleşti |
| C geçidi | CRC, parçalı ve fazla uzun satırlar, yerel duruş, geçit sorgusu, özel veri | Geçti |
| Bellek ve tanımsız davranış | Düğüm ve geçit testlerinde AddressSanitizer ve UndefinedBehaviorSanitizer | Hata bildirilmedi |
| Sanal CAN ve panel denetleyicisi | 40 × 39 yönlü çift, FDCAN1 için 3 ve FDCAN2 için 2 hız, her oturumda 3 paket | 7.800 / 7.800 oturum geçti |
| Seri aktarım modeli | 2–40 arası her ağ boyutu, her açık hız, 115200 8N1, gecikmeli ve toplu okuma, periyotlar 500 µs–1 s | 195 / 195 oturum geçti |
| Kart çevrebirimleri | UART4, kuyruk taşması, hatalı seri veri, saat, FDCAN TX onayı, RX FIFO, Bus-Off, STB | 26 / 26 test geçti |
| Yükleme dosyaları | Üç yazılım türü × 40 adres, Intel HEX satırları, ilk vektörler, UART4 kesmesi, RAM, profil ve rol seçimi | 120 / 120 dosya emülatörde ilk ağ döngüsüne ulaştı |
| Gerçek HEX ile iki sanal işlemci | N01 ↔ N02, 5 kanal ve hız bileşimi, her oturumda 3 × 64 bayt | 10 / 10 oturum geçti |
| Gerçek HEX ile 40 sanal işlemci | N01 → N40, N40 → N01, N17 → N32, her açık hızda bütün kartların READY ve STOPPED yanıtı, hız kayıtları ve yük doğrulaması | 15 / 15 oturum geçti |
| ST-LINK, gerçek HEX ile sanal işlemciler | Panelin WebUSB sürücüsü, ST-LINK/V2 komut modeli, 2 ve 40 kart, tüm hızlar, 2 Mbit/s N01 → N03 ardından en yüksek hızda N03 → N05, geçici SWD hataları, eski J17 yazılımı, kart sıfırlanması | 16 / 16 oturum geçti |
| İki konnektör arasında kablo taşıma | `FDCAN1-2` dosyalarıyla 3 sanal kart, açık konnektörde Bus-Off, test sırasında kablo çıkması, kart yeniden açılması | Geçti |
| Chromium | Panel, Web Serial yerine bayt akışı, yanlış sorgu yanıtı, kopma, adres listesi, CSV, bozuk HEX, Bus-Off ve geçit kapalıyken tarama | Geçti |

## Bulgular

- Geçerli durum satırlarını yollayan fakat güncel sorguya yanıt vermeyen seri aygıta CAN komutu gönderilmedi. Sorgu bağlantının iki yönünü ve protokol uyumunu kontrol eder. Güvenlik amaçlı kimlik doğrulama sağlamaz.
- Özel yük değiştirilip seri satırın CRC değeri yeniden hesaplandığında kartların bildirdiği ayar CRC-32 değeri panelin beklediği değerden farklı çıktı. Başlatma engellendi.
- Gecikmiş komutlar için düğüm son dört kabul edilen ve dört iptal edilen oturumu RAM’de tutar. Bu sınırlı geçmiş güç kesildiğinde sıfırlanır.
- 7.800 oturumdaki tüm yön çiftleri işlevsel C/WebAssembly ağında sınandı. Cortex-M7 emülasyonunda temsilî yönler çalıştırıldı. Bu iki test farklı kapsamdadır.
- TX kuyruğa almayı, RX seçilen hedefin doğruladığı sıralı paketleri sayar. Seri modda tüm ham CAN trafiği PC’ye aktarılmaz. Test sonucu ile osiloskop ölçümü farklı bilgileri verir.

## Sınırlar

ST-LINK testi gerçek bir programlayıcı, USB sürücüsü veya SWD sinyali kullanmaz. Komutlar OpenOCD ve pystlink kaynaklarıyla karşılaştırıldı. İlk gerçek bağlantı kartla doğrulanmalıdır.

Emülatörde çevrebirim bayrakları ve başarılı aktarım onayları modellenir. Gerçek bit zamanlaması, kablo yansımaları, arbitraj, toprak farkı, parazit, giriş ve çıkışların paylaşımı, kesme gecikmesi ve transceiver davranışı kapsam dışıdır. Tüm testlerin geçmesi sahada hatasız çalışma garantisi vermez.

Kaynak projede tekrar çalıştırma adımları için [derleme kılavuzu](build.md) ve [kart kılavuzu](board.md) kullanılabilir. Dağıtımdaki manifest.csv dosyası her HEX dosyasının SHA-256 özetini içerir.
