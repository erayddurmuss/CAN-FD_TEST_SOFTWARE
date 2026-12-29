# 40 kart · herkes basar, herkes dinler

Arayüz gerekmez. Her kart açılır açılmaz **FDCAN1 ve FDCAN2'den aynı anda** kendi numarasıyla veri basar ve diğer 39 kartı ayrı ayrı sayar. Bir kanaldaki arıza diğerini durdurmaz.

| Özellik | Değer |
| --- | --- |
| Mesaj numarası | N01 = `0x101`, N02 = `0x102`, … N10 = `0x10A`, … N40 = `0x128` |
| Sıklık | Her kart, her kanalda **50 Hz** (20 ms'de bir) |
| Paket | 64 bayt: ilk 4 bayt sıra numarası, kalan 60 bayt `0x55` |
| Hız | 500 kbit/s nominal, 2 Mbit/s veri, CAN FD + BRS |
| 40 kartla hat doluluğu | Yaklaşık %68 |

## Yükleme

Her karta kendi numarasının dosyası yüklenir. Aynı numarayı iki karta yükleme. Linux'ta:

```sh
bash yukle.sh
```

Betik N01'den başlar. ST-LINK'i karta takıp Enter'a bas, sonra sıradaki karta geç. Başka bir kart için numarasını yaz.

## İzleme

```sh
bash izle.sh
```

ST-LINK hangi karttaysa o kartın hangi kartlardan veri aldığını, saniyedeki mesaj sayısını, toplam frame sayısını ve kaybı gösterir. Toplamlar kart açıldığından beri sayılır. Betik açıkken ST-LINK başka karta takılabilir. Karta bir şey yazmaz.

- **alan kart var** en az bir kartın mesajı onayladığını gösterir. Hepsinin aldığını görmek için kartlara tek tek bak.
- **ÇİP** satırı açılıştaki kısa darbe testinin sonucudur. **Bus-off** olan kanal 100 ms arayla kendiliğinden yeniden dener.
- **Hat sağlığı** bağlı kartın kendi sayaçlarıdır. **Atlanan**, önceki paket hâlâ gidemediği için basılamayan paketlerdir. Son hata nominal / veri fazı sırasıyla yazılır.
- **50'DEN AZ GELEN** kartlar için ST-LINK'i o karta takıp Bus-off, atlanan ve açık kalma süresine bak. Süre hep küçük kalıyorsa kart yeniden başlıyordur.
- Kayıp, gönderenin sıra numarasındaki atlamalardan hesaplanır. Kablosu bir süre çıkarılan kart, o sırada kaçırdıklarını kayıp olarak gösterir.

## Gelen baytları görme

```sh
bash veri.sh
bash veri.sh 2
```

İlk komut, ST-LINK'in takılı olduğu karta gelen her ID'nin **en son paketini** 16 sütunlu matris olarak yazar. İkincisi yalnızca N02'den geleni gösterir. İlk 4 bayt sıra numarasıdır (küçük bayt önce) ve her pakette artar, kalanı `55`. Baytlar kartın CAN alma kuyruğundan (son 64 paket) okunur, ekran her paketi değil okuma anındaki en yeniyi gösterir.

Sayaçlar `0x38000000` adresindedir, düzeni [nodes.h](nodes.h) içinde. Hattaki bütün kartlarda bu yazılım olmalı. Panel yazılımıyla (`FDCAN1-2`) aynı hatta karıştırma.

## Derleme ve doğrulama

```sh
python3 tools/build_nodes.py --output dist/40-kart --elf
python3 tests/test_periodic_nodes.py dist/40-kart
```

Test 40 HEX dosyasını iki ortak hatta birlikte çalıştırır ve betikleri dener. Kabloyu, sinyal kalitesini ve gerçek kartı sınamaz.
