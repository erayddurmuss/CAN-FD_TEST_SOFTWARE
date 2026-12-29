# 40 kart · 8 Mbit/s

Her kart FDCAN1 ve FDCAN2'den aynı anda, kendi numarasıyla (N01 = `0x101` … N40 = `0x128`) saniyede 50 paket basar ve diğer kartları sayar. Hattaki **bütün kartlara bu klasörden** yükle.

| Komut | Ne yapar |
| --- | --- |
| `bash yukle.sh` | Kartlara sırayla yükler. Kartı tak, Enter'a bas, **TAMAM** yazınca sıradakine geç |
| `bash izle.sh` | **Kart listesi:** hangi karttan kaç paket geldi, toplam ve kayıp, örnekleme noktası, TDC |
| `bash veri.sh` | **Baytlar:** her karttan gelen son paketin 64 baytı. `bash veri.sh 2` yalnızca N02'yi gösterir |
| `bash ayar.sh dene` | Örnekleme noktalarını sırayla dener ve en iyisini önerir. `bash ayar.sh 70` elle değiştirir, `bash ayar.sh 0` geri alır |

Aynı anda yalnızca bir komut ST-LINK'i kullanabilir. Açık olanı Ctrl+C ile durdur. `ortak.sh` diğerlerinin parçasıdır, silme.

Bu klasörü `tools/build_nodes.py --export` üretir. Kaynak kod ve ayrıntılar: [40-kart](../40-kart).
