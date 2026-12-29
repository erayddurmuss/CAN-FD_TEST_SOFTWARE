# CAN FD Lab 3.3 • Kartlara yükleme ve PC bağlantısı

Bu sürüm STM32H753VIT6, 20 MHz HSE kristali, LDO besleme ve dahili Flash’tan doğrudan açılış için hazırlandı. Sabit adresli dosyalar ARM GCC ile derlendi ve emülatörde çalıştırıldı. Gerçek kart ve 80 metrelik hat doğrulaması bekliyor.

## 1. Klasörü ve adresi seç

Hattaki kartları N01’den N40’a kadar etiketle. Adresler kablodaki sıradan bağımsızdır. Karışıklığı önlemek için PC’ye yakın kartı N01 seçip diğerlerini fiziksel sırayla numaralandırabilirsin.

| Hattın tamamında kullanılacak klasör | Alıcı-verici | Veri hızı |
| --- | --- | --- |
| FDCAN1-2 (önerilen) | İkisi aynı anda, birbirinden bağımsız | FDCAN1: 2, 5, 8 · FDCAN2: 2, 5 Mbit/s |
| FDCAN1 | TCAN1472 | 2, 5, 8 Mbit/s |
| FDCAN2 | TCAN3413 | 2, 5 Mbit/s |

- N01 tek geçittir ve diğer kartlar gibi teste katılabilir. N02–N40 yalnızca CAN üzerinden komut alır. N01 için seçilen klasördeki `N01.hex`, N17 için `N17.hex` kullanılır. Her adres yalnızca bir karta yüklenir. Gerçek UID’yi yazılıma girmene gerek yok.
- Her klasörde 40 dosya vardır. Bütün kartlar aynı klasörden programlanmalı ve kartların fiziksel seçicileri ilgili FDCAN yönünde olmalı. FDCAN1 ve FDCAN2 klasörleri tek kanalla çalışır. Hız ve test parametrelerini panelden değiştirebilirsin.
- ST-LINK üzerinden SWD ile ilgili Intel HEX dosyasını programla ve yazılan veriyi doğrula. Dosya adresi 0x08000000’dan başlar. Mevcut uygulamanın veya bu adresteki önyükleyicinin üzerine yazar. Gerekli yedeği programlamadan önce al. CubeMX’te yeniden kod üretmek gerekmez.

## 1B. İki kanalı aynı testte kullan (önerilen)

Bütün kartlara FDCAN1-2 klasöründeki kendi numarasının dosyasını bir kez yükle. Kartların yazılımı aynıdır, yalnızca numaraları farklıdır. Testi başlattığında kaynak kart iki kanaldan birden gönderir, hedef kart iki kanalda da doğrular.

1. Karttaki iki seçiciyi de dahili FDCAN konumuna getir.
2. FDCAN1 konnektörlerini bir hatta, FDCAN2 konnektörlerini ayrı bir hatta bağla. İki konnektörü aynı CAN hattına bağlama. Her hattın iki ucunda 120 Ω olmalı.
3. Panelde Kanal olarak FDCAN1 + FDCAN2 · Birlikte seç. Her kanalın hızını ayrı seç. FDCAN2’de 8 Mbit/s kapalıdır.
4. Kaynağı, hedefi, veri boyutunu ve paket sayısını seçip testi başlat. Her kanalın TX, RX, kayıp ve Bus-off değerleri kendi satırındadır.

Kanallar birbirinden bağımsızdır. Bir kanalın kablosu takılı değilse veya o kanal Bus-Off durumuna düşerse yalnızca o kanal test dışında kalır, diğeri kayıpsız sürer. Sonuç Kısmen tamamlandı olarak görünür. Kabloyu takınca kartı yeniden başlatman gerekmez, Ağı tara yeterlidir. Tek kabloyla çalışırken Kanal menüsünden yalnızca o kanalı da seçebilirsin.

İki kanalın birlikte çalışması için N01’e ST-LINK ile bağlan. UART4 bağlantısı aynı anda tek kanalı taşır. Hattaki bütün kartlar bu sürümün FDCAN1-2 klasöründen programlanmalıdır. Eski sürümlerle veya tek kanallı dosyalarla karıştırma.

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
2. STM32CubeProgrammer, CubeIDE ve IAR’ı kapat. ST-LINK’i aynı anda tek program kullanabilir. Debian ve Pardus’ta USB izni gerekir, adımlar docs/linux.md dosyasındadır. Windows’ta ST’nin ST-LINK USB sürücüsü kurulu olmalı.
3. CAN-FD-Lab-v3.html dosyasını masaüstü Chromium, Chrome veya Edge’de aç, ST-LINK ile bağlan düğmesine bas ve listeden ST-LINK’i seç.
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

1. `CAN-FD-Lab-v3.html` dosyasını masaüstü Chromium, Chrome veya Edge’de aç. Başlangıçtaki **Simülasyon** sanal ağı gösterir. Bu ekrandaki 40 düğüm fiziksel bağlantı kanıtı sayılmaz.
2. **ST-LINK ile bağlan** düğmesiyle ST-LINK’i veya **Seri porta bağlan** düğmesiyle adaptörün portunu seç. N01 yanıt verdiğinde üstte **Geçit N01**, altta bağlantı türü görünür. Profil karttan okunur. Tarayıcı güvenli bağlam ve port izni ister.
3. **Geçit N01** menüsünden beklenen kart sayısını ayarla. N01 ve N02 ile çalışırken 2, tüm kartlarda 40 seç. **Ağı tara** ardından **Adresler** ile adres, UID ve profilleri kontrol et. Bir kanalda herhangi bir adres eksikse o kanal başlatılmaz. Hazır ağdan UID listesini CSV olarak indirebilirsin.
4. Kaynak ve hedefi elle seç veya rastgele çift seçtir. **Özel HEX** ile kendi verini gir. Örneğin 8 bayt seçip `DE AD BE EF 01 23 45 67` gir. Tek çerçeve için paket sayısını 1 yap. Testte aynı anda bir kaynak ve bir hedef kullanılır. Bir kanaldaki tüm kartlar o kanalın veri hızına geçirilir.
5. **Testi başlat** komutundan sonra panel tüm kartların aynı ayarı aldığını denetler. Sekmeyi ön planda tut. Sonuçların doğrulanması için tüm son durum yanıtları beklenir. **Sonucu indir** ile raporu kaydet.

## 4. Sorun durumunda

- **Geçit bulunamadı** uyarısında seçilen portu, N01 yazılımını, GND ve çapraz RX/TX bağlantısını kontrol et. PC11 paylaşımını kontrol etmeden adaptör takma.
- ST-LINK bağlanmıyorsa panel nedeni yazar. Kart beslemesini, SWCLK, SWDIO ve GND bağlantılarını, N01 yazılımını ve açık kalan ST programlarını kontrol et. Debian ve Pardus’ta erişim reddedilirse docs/linux.md dosyasındaki izin adımını uygula.
- N01 bir kanalda yalnız kalırsa sarı şerit hangi parçaya bakılacağını yazar: N01 gönderemiyor, kimse duymuyor veya cevap dönmüyor. Kartların gücünü kesmeden ST-LINK’i sessiz karta takıp ST-LINK ile bağlan düğmesine basarsan panel o kartın kristalini ve CAN durumunu yazar. ST-LINK N01’deyken Hat testi düğmesi N01’in CAN uçlarını doğrudan ölçer ve nedeni ile bir tanı kodu yazar. Bu işlemler karttaki yazılımı değiştirmez.
- Eksik düğümde adres, dosya klasörü, seçici ve güç durumunu kontrol et. İki kart aynı adresteyse biri sessiz kalabilir. Her adresi tek tek doğru programlamak gerekir.
- Seri bağlantı koparsa panel sonucu doğrulanamadı olarak işaretler. Devam komutu gelmeyen hazır veya çalışan kartların yazılımı 2,5 saniyede oturumu keser. Protokol hatası giderildikten sonra **Ağı sıfırla** kullanılabilir. Bus-Off için hattı düzeltip Ağı tara seçeneğini kullan, FDCAN1-2 yazılımı kendiliğinden toparlanır. UART donanım hatasında veya tek kanallı yazılımda Bus-Off sonrasında ilgili kartı yeniden başlat.
- Uygulama yalnızca ayrılmış test hattında kullanılmalıdır. İlk donanım denemesinde kısa hatta N01 ve N02 ile düşük hızdan başla. 40 kart, 80 metre ve üst hızlar için elektriksel uygunluk ayrıca ölçülmelidir.
