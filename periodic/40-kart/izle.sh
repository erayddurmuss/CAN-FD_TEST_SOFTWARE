#!/bin/bash
# ST-LINK'in takılı olduğu kartın hangi kartlardan veri aldığını gösterir.
# Karta bir şey yazmaz. "bash izle.sh 5" beş ölçümden sonra durur.
. "$(dirname "$0")/ortak.sh"
programi_bul

liste() { # numaraları N01-N05 N07 biçiminde yazar
  local ilk= son= n metin=
  for n in "$@" 99; do
    if [ -n "$son" ] && [ $n -eq $((son + 1)) ]; then son=$n; continue; fi
    if [ -n "$son" ]; then
      metin+=$(printf ' N%02d' $ilk)
      [ $son -gt $ilk ] && metin+=$(printf -- '-N%02d' $son)
    fi
    ilk=$n; son=$n
  done
  echo "${metin# }"
}

hatalar=(yok dolgu biçim onay-yok bit-1 bit-0 CRC yok)

kanal() { # $1: 1 veya 2
  local t=$((4 + 96 * ($1 - 1))) ben=${s[1]} n hiz fark satir=0 metin
  local gelen=() susan=() yok=() cift=() yavas=
  local dogru=$((t + 16)) kayip=$((t + 56))
  for n in {1..40}; do
    fark=$((s[dogru + n - 1] - e[dogru + n - 1]))
    if [ $n -eq $ben ]; then [ ${s[dogru + n - 1]} -gt 0 ] && cift+=($n); continue; fi
    if [ $fark -gt 0 ]; then
      gelen+=($n); hiz=$(((fark * 1000 + sure / 2) / sure))
      [ $hiz -gt 75 ] && cift+=($n)
      [ $hiz -lt 45 ] && yavas+=$(printf ' N%02d (%d/sn)' $n $hiz)
    elif [ ${s[dogru + n - 1]} -gt 0 ]; then susan+=($n)
    else yok+=($n); fi
  done
  echo "----- FDCAN$1 -----"
  case ${s[t + 13]} in
    21505) metin="CAN çipi çalışıyor." ;;
    21506) metin="Hat sürekli dolu görünüyor: kısa devre veya hattı tutan bir kart." ;;
    21507) metin="CAN çipi CEVAP VERMİYOR: çipin beslemesine ve seçiciye bakın." ;;
    21508) metin="CAN çipi çalışıyor ama hat geç boşalıyor: 120 ohm dirençlere bakın." ;;
    *) metin="CAN çipi denenemedi." ;;
  esac
  [ ${s[t + 15]} -eq 1 ] && metin+=" (STB ters bağlı, yazılım uydu.)"
  echo "$metin"
  hiz=$((((s[t + 2] - e[t + 2]) * 1000 + sure / 2) / sure))
  if [ ${s[t]} -eq 3 ]; then echo "Gönderme: DURDU, donanım hatası."
  elif [ ${s[t]} -eq 2 ]; then echo "Gönderme: DURDU, kristal hatası."
  elif [ $hiz -gt 0 ]; then echo "Gönderme: saniyede $hiz mesaj basıyor, alan kart var. Toplam bastığı: ${s[t + 2]}"
  elif [ ${s[t]} -eq 4 ] || [ ${s[t + 12]} -gt ${e[t + 12]} ]; then echo "Gönderme: Bus-off oluyor, yeniden deniyor."
  else echo "Gönderme: basmaya çalışıyor, alan kart YOK."; fi
  gecikme $1
  # Bu kartın kendi hataları. Artı işaretli sayı, son ölçümden beri olandır.
  echo "Hat sağlığı: Bus-off ${s[t + 12]} (+$((s[t + 12] - e[t + 12]))), atlanan ${s[t + 4]} (+$((s[t + 4] - e[t + 4]))), TEC ${s[t + 8]}, REC ${s[t + 9]}, hat hatası ${s[212 + $1]} (+$((s[212 + $1] - e[212 + $1]))), son hata ${hatalar[s[t + 10] & 7]} / ${hatalar[s[t + 11] & 7]}"
  if [ ${#gelen[@]} -eq 0 ]; then echo "VERİ GELEN KART YOK."
    [ ${s[212 + $1]} -gt ${e[212 + $1]} ] && echo "Hattan bozuk paket geliyor. Bütün kartlara aynı hızın dosyası yüklendi mi?"
  else
    echo "VERİ GELEN KARTLAR (${#gelen[@]}): $(liste "${gelen[@]}")"
    n=$(toplam_kayip $1)
    echo "TOPLAM GELEN FRAME: ${s[t + 5]}   TOPLAM KAYIP: $n ($(yuzde $n $((s[t + 5] + n))))"
    for n in "${gelen[@]}"; do
      fark=$((s[dogru + n - 1] - e[dogru + n - 1]))
      printf '  N%02d 0x%03X %3d/sn toplam %-9d kayıp %-6d' $n $((0x100 + n)) $(((fark * 1000 + sure / 2) / sure)) ${s[dogru + n - 1]} ${s[kayip + n - 1]}
      satir=$((satir + 1)); [ $((satir % 2)) -eq 0 ] && echo
    done
    [ $((satir % 2)) -ne 0 ] && echo
  fi
  [ -n "$yavas" ] && echo "50'DEN AZ GELEN:$yavas"
  [ ${#susan[@]} -gt 0 ] && echo "ÖNCE GELDİ, ŞİMDİ GELMİYOR: $(liste "${susan[@]}")"
  [ ${#gelen[@]} -gt 0 ] && [ ${#yok[@]} -gt 0 ] && echo "Hiç gelmeyen: $(liste "${yok[@]}") (takılı değilse normal)"
  [ ${#cift[@]} -gt 0 ] && echo "DİKKAT: Aynı numara iki kartta olabilir: $(liste "${cift[@]}")"
  [ $((s[t + 6] + s[t + 7])) -gt 0 ] && echo "Bozuk mesaj: ${s[t + 6]}, taşma: ${s[t + 7]}"
}

for ((tur = 0; ${1:-0} == 0 || tur <= ${1:-0}; ++tur)); do
  [ $tur -gt 0 ] && sleep 1
  olc oku_kutu || continue
  metin=$(echo "===== $ad KARTINA BAĞLISINIZ (gönderdiği ID: $(printf '0x%03X' $((0x100 + s[1])))) ====="
    echo "Kart $((s[2] / 1000)) saniyedir açık, sayaçlar $(((s[2] - s[200]) / 1000)) saniyedir sayıyor."
    ayarlar
    kanal 2; kanal 1
    echo
    echo "ST-LINK'i başka karta takarsanız o kart görünür. Durdurmak için Ctrl+C.")
  yaz "$metin"
  e=("${s[@]}")
done
