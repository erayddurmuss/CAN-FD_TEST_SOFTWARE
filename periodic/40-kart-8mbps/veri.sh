#!/bin/bash
# ST-LINK'in takılı olduğu karta gelen paketleri bayt bayt gösterir.
# Her ID'nin en son paketi, satırda 16 bayt. Karta bir şey yazmaz.
#   bash veri.sh      bütün kartlardan gelenler
#   bash veri.sh 2    yalnızca N02'den gelenler
. "$(dirname "$0")/ortak.sh"
yalniz=${1:-0}
case $yalniz in *[!0-9]*) echo "Kart numarası 1 ile 40 arasında olmalı."; exit 1 ;; esac
yalniz=$((10#$yalniz))
programi_bul
boylar=(0 1 2 3 4 5 6 7 8 12 16 20 24 32 48 64)

paket() { # $1: kuyruktaki ilk kelimenin yeri, $2: bayt sayısı
  local b w satir=
  echo "         0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15"
  for ((b = 0; b < $2; ++b)); do
    [ $((b % 16)) -eq 0 ] && satir+=$(printf '  %3d :' $b)
    w=${k[$1 + 2 + b / 4]}
    satir+=" ${w:6 - 2 * (b % 4):2}"
    [ $((b % 16)) -eq 15 ] && satir+=$'\n'
  done
  echo "${satir%$'\n'}"
}

kanal() { # $1: 1 veya 2
  local t=$((4 + 96 * ($1 - 1) + 16)) j n fark durum say=0
  local -a son=()
  if [ $1 -eq 1 ]; then k=("${k1[@]}"); else k=("${k2[@]}"); fi
  # Her kartın sıra numarası en büyük olan paketi en yenisidir.
  for ((j = 1; j < 1153; j += 18)); do
    n=$((((16#${k[j]} >> 18) & 0x7FF) - 0x100))
    [ $(((16#${k[j + 1]} >> 16) & 15)) -eq 0 ] || [ $n -lt 1 ] || [ $n -gt 40 ] && continue
    if [ -z "${son[n]}" ] || [ $((16#${k[j + 2]})) -gt $((16#${k[son[n] + 2]})) ]; then son[n]=$j; fi
  done
  echo "---------- FDCAN$1 ----------"
  n=$(toplam_kayip $1)
  [ ${s[t - 11]} -gt 0 ] && echo "TOPLAM GELEN FRAME: ${s[t - 11]}   TOPLAM KAYIP: $n ($(yuzde $n $((s[t - 11] + n))))"
  for n in {1..40}; do
    [ $yalniz -ne 0 ] && [ $yalniz -ne $n ] && continue
    [ ${s[t + n - 1]} -eq 0 ] && continue
    say=$((say + 1))
    fark=$((s[t + n - 1] - e[t + n - 1]))
    if [ $fark -gt 0 ]; then durum="saniyede $(((fark * 1000 + sure / 2) / sure)) paket"
    else durum="ŞU AN GELMİYOR, son paketi"; fi
    if [ -z "${son[n]}" ]; then
      printf 'ID 0x%03X (N%02d)  %s bu okumada yakalanamadı\n' $((0x100 + n)) $n "$durum"
      continue
    fi
    j=${boylar[(16#${k[son[n] + 1]} >> 16) & 15]}
    printf 'ID 0x%03X (N%02d)  %d bayt  %s  toplam %d  kayıp %d\n' $((0x100 + n)) $n $j "$durum" ${s[t + n - 1]} ${s[t + 39 + n]}
    paket ${son[n]} $j
  done
  [ $say -eq 0 ] && echo "Veri gelmiyor."
}

for ((tur = 0; ${TUR:-0} == 0 || tur <= ${TUR:-0}; ++tur)); do
  [ $tur -gt 0 ] && sleep 1
  olc oku_hepsi || continue
  yaz "$(echo; echo "========== $ad KARTINA GELEN VERİLER =========="; ayarlar; kanal 2; kanal 1)"
  e=("${s[@]}")
done
