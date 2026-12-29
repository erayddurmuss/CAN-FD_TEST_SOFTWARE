# 40 kart · herkes basar, herkes dinler · 2, 5 ve 8 Mbit/s

Arayüz gerekmez. Her kart açılır açılmaz **FDCAN1 ve FDCAN2'den aynı anda** kendi numarasıyla veri basar ve diğer 39 kartı ayrı ayrı sayar. Bir kanaldaki arıza diğerini durdurmaz.

| Özellik | Değer |
| --- | --- |
| Mesaj numarası | N01 = `0x101`, N02 = `0x102`, … N10 = `0x10A`, … N40 = `0x128` |
| Sıklık | Her kart, her kanalda **50 Hz** (20 ms'de bir) |
| Paket | 64 bayt: ilk 4 bayt sıra numarası, kalan 60 bayt `0x55` |
| Nominal faz | 500 kbit/s, örnekleme noktası %80 |

| Paket | Veri fazı | 1 bit | İlk örnekleme noktası | İlk TDC offset | 40 kartla hat doluluğu |
| --- | --- | --- | --- | --- | --- |
| `40-kart` (bu klasör) | 2 Mbit/s | 500 ns | %80 | 30 = 375 ns | Yaklaşık %68 |
| [`40-kart-5mbps`](../40-kart-5mbps) | 5 Mbit/s | 200 ns | %75 | 11 = 137,5 ns | Yaklaşık %34 |
| [`40-kart-8mbps`](../40-kart-8mbps) | 8 Mbit/s | 125 ns | %80 | 7 = 87,5 ns | Yaklaşık %26 |

Üç klasördeki betikler aynıdır, yalnızca HEX dosyaları farklıdır. **Hattaki bütün kartlarda aynı hızın dosyası olmalı.** Farklı hızdaki kartlar birbirinin paketini bozar.

## Yükleme

```sh
bash yukle.sh
```

İstediğin hızın klasöründe çalıştır. Betik N01'den başlar. ST-LINK'i karta tak, Enter'a bas, **TAMAM** yazınca sıradaki karta geç. Başka bir kart için numarasını yaz. Aynı numarayı iki karta yükleme.

## İzleme

```sh
bash izle.sh
```

ST-LINK hangi karttaysa o kartın hızını, örnekleme noktasını, TDC'sini, hangi kartlardan veri aldığını, toplam frame sayısını ve kaybı gösterir. Betik açıkken ST-LINK başka karta takılabilir. Karta bir şey yazmaz.

- **alan kart var** en az bir kartın mesajı onayladığını gösterir. Hepsinin aldığını görmek için kartlara tek tek bak.
- **Çipin ölçülen gecikmesi**, gönderilen bitin CAN çipinden geri dönme süresidir. İşlemci ölçer, TDC bununla çalışır.
- **Hat sağlığı** bağlı kartın kendi sayaçlarıdır. **Hat hatası**, bozulan paket sayısıdır. CAN bunları yeniden gönderir, bu yüzden kayıp 0 iken de artabilir. Artıyorsa hat sınırdadır.
- **Atlanan**, önceki paket hâlâ gidemediği için basılamayan paketlerdir. Son hata nominal / veri fazı sırasıyla yazılır.
- **Bus-off** olan kanal 100 ms arayla kendiliğinden yeniden dener.
- **50'DEN AZ GELEN** kartlar için ST-LINK'i o karta takıp Bus-off, atlanan ve açık kalma süresine bak. Süre hep küçük kalıyorsa kart yeniden başlıyordur.
- Kayıp, gönderenin sıra numarasındaki atlamalardan hesaplanır. Kablosu bir süre çıkarılan kart, o sırada kaçırdıklarını kayıp olarak gösterir.

## Örnekleme noktasını ve TDC'yi değiştirme

Kartlara yeniden yükleme yapmak gerekmez. ST-LINK'in takılı olduğu kart ayarı alır ve hattaki bütün kartlara nominal hızda iletir.

```sh
bash ayar.sh          # şimdiki ayar ve bu hızdaki seçenekler
bash ayar.sh 70       # örnekleme noktası %70, TDC ona göre
bash ayar.sh 70 60    # örnekleme noktası %70, TDC bitin %60'ı
bash ayar.sh dene     # seçenekleri sırayla 15'er saniye dener, tablo yazar
bash ayar.sh 0        # ilk ayara dön
```

Ayar değişince bütün kartların sayaçları sıfırlanır. Sonradan açılan kart yeni ayarı en geç iki saniyede alır. Bütün kartların gücü kesilirse ilk ayar döner. Tablo yalnızca ST-LINK'in takılı olduğu kartın gördüğünü ölçer. Hattın iki ucundaki kartlarda ayrı ayrı dene.

Bir bit 2 Mbit/s'de 20, 5 Mbit/s'de 16, 8 Mbit/s'de 10 parçaya bölünür. Yazılan yüzde en yakın parçaya yuvarlanır.

## Gelen baytları görme

```sh
bash veri.sh
bash veri.sh 2
```

İlk komut, ST-LINK'in takılı olduğu karta gelen her ID'nin **en son paketini** 16 sütunlu matris olarak yazar. İkincisi yalnızca N02'den geleni gösterir. İlk 4 bayt sıra numarasıdır (küçük bayt önce) ve her pakette artar, kalanı `55`. Baytlar kartın CAN alma kuyruğundan (son 64 paket) okunur, ekran her paketi değil okuma anındaki en yeniyi gösterir.

`izle.sh`, `veri.sh` ve `ayar.sh` yanlarındaki `ortak.sh` ile çalışır, klasörü bölme. Sayaçlar `0x38000000` adresindedir, düzeni [nodes.h](nodes.h) içinde. Panel yazılımıyla (`FDCAN1-2`) aynı hatta karıştırma.

## Derleme ve doğrulama

```sh
python3 tools/build_nodes.py --output dist/40-kart --elf --export
python3 tests/test_periodic_nodes.py dist/40-kart
```

`--export` üç klasörü yeniler ve zip dosyalarını hazırlar. 5 ve 8 Mbit/s klasörlerindeki betikleri elle değiştirme, buradakiler kopyalanır. Test, her hızda 40 HEX dosyasını iki ortak hatta birlikte çalıştırır, ayarı çalışırken değiştirir ve betikleri dener. Kabloyu, sinyal kalitesini ve gerçek kartı sınamaz.
