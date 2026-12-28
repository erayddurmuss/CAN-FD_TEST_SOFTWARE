# CAN FD Lab 3.2 • Kartlara yükleme ve PC bağlantısı

Bu sürüm STM32H753VIT6, 20 MHz HSE kristali, LDO besleme ve dahili Flash’tan doğrudan açılış için hazırlandı. Sabit adresli dosyalar ARM GCC ile derlendi ve emülatörde çalıştırıldı. Gerçek kart ve 80 metrelik hat doğrulaması bekliyor.

## 1. Klasörü ve adresi seç

Hattaki kartları N01’den N40’a kadar etiketle. Adresler kablodaki sıradan bağımsızdır. Karışıklığı önlemek için PC’ye yakın kartı N01 seçip diğerlerini fiziksel sırayla numaralandırabilirsin.

| Hattın tamamında kullanılacak klasör | Alıcı-verici | Veri hızı |
| --- | --- | --- |
| FDCAN1-2 | İkisi sırayla, panelden seçilir | FDCAN1: 2, 5, 8 · FDCAN2: 2, 5 Mbit/s |
| FDCAN1 | TCAN1472 | 2, 5, 8 Mbit/s |
| FDCAN2 | TCAN3413 | 2, 5 Mbit/s |

- N01 tek geçittir ve diğer kartlar gibi teste katılabilir. N02–N40 yalnızca CAN üzerinden komut alır. N01 için seçilen klasördeki `N01.hex`, N17 için `N17.hex` kullanılır. Her adres yalnızca bir karta yüklenir. Gerçek UID’yi yazılıma girmene gerek yok.
- Profil başına 40 dosya vardır. Bütün kartlar aynı klasörden programlanmalı ve kartların fiziksel seçicileri ilgili FDCAN yönünde olmalı. FDCAN1 ve FDCAN2 arasında geçmek için kartlara diğer klasördeki aynı numaralı HEX yüklenir. Hız ve test parametrelerini panelden değiştirebilirsin.
- ST-LINK üzerinden SWD ile ilgili Intel HEX dosyasını programla ve yazılan veriyi doğrula. Dosya adresi 0x08000000’dan başlar. Mevcut uygulamanın veya bu adresteki önyükleyicinin üzerine yazar. Gerekli yedeği programlamadan önce al. CubeMX’te yeniden kod üretmek gerekmez.

## 1B. Tek yazılımla iki konnektörü sırayla test et (önerilen)

Aynı kartlarda önce FDCAN1’i, sonra FDCAN2’yi denemek için bütün kartlara FDCAN1-2 klasöründeki kendi numarasının dosyasını bir kez yükle. Kartlar iki konnektörü de dinler, panel aynı anda birini kullanır.

1. Karttaki iki seçiciyi de dahili FDCAN konumuna getir.
2. Kabloyu bütün kartlarda FDCAN1 konnektörüne tak. Panelde FDCAN1 · TCAN1472 seç ve testi yap.
3. Kabloyu bütün kartlarda FDCAN2 konnektörüne geçir. Kart beslemesi aynı kablodan geliyorsa enerjiyi önce kes.
4. Panelde Donanım profili olarak FDCAN2 · TCAN3413 seç. Panel kartları bu konnektörde arar. Eksik kart varsa birkaç saniyede bir yeniden arar.

Yeniden yükleme gerekmez. Kablo test sırasında çıkarsa o test başarısız sayılır. İki konnektörü aynı CAN hattına bağlama. FDCAN2’de 8 Mbit/s kapalıdır. Hattaki bütün kartlar FDCAN1-2 klasöründen programlanmalıdır, tek kanallı dosyalarla karıştırma.

## 2A. N01’i ST-LINK/V2 ile bağla (önerilen)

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

## 2B. UART4 ile bağlanma (ST-LINK kullanmıyorsan)

**PC11, MCP2518FD’nin MISO çıkışıyla ortaktır.** Adaptör TX hattını bağlamadan önce haricî denetleyiciyi fiziksel olarak ayır veya CS’nin sıfırlama sırasında da pasif olduğunu ve MISO’nun yüksek empedansta kaldığını doğrula. SPI3 yazılımda devre dışıdır. Bu işlem tek başına iki çıkışın aynı hattı sürmesini önlemez.

| N01 | 3,3 V lojik seviyeli USB–UART adaptörü |
| --- | --- |
| PC10 · UART4 TX · eski SPI3 SCK | RX |
| PC11 · UART4 RX · eski SPI3 MISO | TX |
| GND | GND |

Adaptörün besleme ucunu bağlama. TTL 3,3 V kullan. 5 V veya RS-232 seviyesi uygulama. Port 115200 bit/s, 8N1 ve akış kontrolü kapalı çalışır. SPI3 ile UART4 aynı anda kullanılamaz.

## 3. Paneli kullan

1. `CAN-FD-Lab-v3.html` dosyasını masaüstü Chrome veya Edge’de aç. Başlangıçtaki **Simülasyon** sanal ağı gösterir. Bu ekrandaki 40 düğüm fiziksel bağlantı kanıtı sayılmaz.
2. **ST-LINK ile bağlan** düğmesiyle ST-LINK’i veya **Seri porta bağlan** düğmesiyle adaptörün portunu seç. N01 yanıt verdiğinde üstte **Geçit N01**, altta bağlantı türü görünür. Profil karttan okunur. Tarayıcı güvenli bağlam ve port izni ister.
3. **Geçit N01** menüsünden beklenen kart sayısını ayarla. N01 ve N02 ile çalışırken 2, tüm kartlarda 40 seç. **Ağı tara** ardından **Adresler** ile adres, UID ve profilleri kontrol et. Herhangi bir adres eksikse başlatma engellenir. Hazır ağdan UID listesini CSV olarak indirebilirsin.
4. Kaynak ve hedefi elle seç veya rastgele çift seçtir. **Özel HEX** ile kendi verini gir. Örneğin 8 bayt seçip `DE AD BE EF 01 23 45 67` gir. Tek çerçeve için paket sayısını 1 yap. Testte aynı anda bir kaynak ve bir hedef kullanılır. Tüm kartlar aynı veri hızına geçirilir.
5. **Testi başlat** komutundan sonra panel tüm kartların aynı ayarı aldığını denetler. Sekmeyi ön planda tut. Sonuçların doğrulanması için tüm son durum yanıtları beklenir. **Sonucu indir** ile raporu kaydet.

## 4. Sorun durumunda

- **Geçit bulunamadı** uyarısında seçilen portu, N01 yazılımını, GND ve çapraz RX/TX bağlantısını kontrol et. PC11 paylaşımını kontrol etmeden adaptör takma.
- Eksik düğümde adres, dosya klasörü, seçici ve güç durumunu kontrol et. İki kart aynı adresteyse biri sessiz kalabilir. Her adresi tek tek doğru programlamak gerekir.
- Seri bağlantı koparsa panel sonucu doğrulanamadı olarak işaretler. Devam komutu gelmeyen hazır veya çalışan kartların yazılımı 2,5 saniyede oturumu keser. Protokol hatası giderildikten sonra **Ağı sıfırla** kullanılabilir. UART donanım hatası veya Bus-Off için arızayı giderip ilgili kartı yeniden başlat.
- Uygulama yalnızca ayrılmış test hattında kullanılmalıdır. İlk donanım denemesinde kısa hatta N01 ve N02 ile düşük hızdan başla. 40 kart, 80 metre ve üst hızlar için elektriksel uygunluk ayrıca ölçülmelidir.
