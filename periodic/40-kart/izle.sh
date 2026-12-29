#!/bin/bash
# ST-LINK'in takılı olduğu kartın hangi kartlardan veri aldığını gösterir.
# Karta bir şey yazmaz. "bash izle.sh 5" beş ölçümden sonra durur.
echo "Program aranıyor, biraz bekleyin..."
P="$(find / -type f -name STM32_Programmer_CLI 2>/dev/null | head -1)"
[ -z "$P" ] && echo "Yükleme programı (STM32_Programmer_CLI) bulunamadı." && exit 1

oku() { # 196 sayı: bkz. nodes.h, NodeBox
  s=($("$P" -c port=SWD mode=HOTPLUG -r32 0x38000000 784 </dev/null 2>&1 |
    grep -iE '0x38000[0-3][0-9a-f]0 *:' | sed 's/.*://' | grep -oE '[0-9A-Fa-f]{8}'))
  [ ${#s[@]} -eq 196 ] || return 1
  local i
  for i in {0..195}; do s[i]=$((16#${s[i]})); done
}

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
  # Bu kartın kendi hataları. Artı işaretli sayı, son ölçümden beri olandır.
  echo "Hat sağlığı: Bus-off ${s[t + 12]} (+$((s[t + 12] - e[t + 12]))), atlanan ${s[t + 4]} (+$((s[t + 4] - e[t + 4]))), TEC ${s[t + 8]}, REC ${s[t + 9]}, son hata ${hatalar[s[t + 10] & 7]} / ${hatalar[s[t + 11] & 7]}"
  if [ ${#gelen[@]} -eq 0 ]; then echo "VERİ GELEN KART YOK."
  else
    echo "VERİ GELEN KARTLAR (${#gelen[@]}): $(liste "${gelen[@]}")"
    echo "TOPLAM GELEN FRAME: ${s[t + 5]}"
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

yaz() { [ -t 1 ] && printf '\033[H\033[2J'; echo "$1"; }

e=()
for ((tur = 0; ${1:-0} == 0 || tur <= ${1:-0}; ++tur)); do
  [ $tur -gt 0 ] && sleep 1
  if ! oku; then
    yaz "KART OKUNAMADI. Kartın gücüne ve ST-LINK'e bakın, Chrome ile CubeIDE'yi kapatın. Yeniden deniyorum..."
    e=(); continue
  fi
  if [ ${s[0]} -ne $((0x3034504E)) ] || [ ${s[1]} -lt 1 ] || [ ${s[1]} -gt 40 ]; then
    yaz "Bu kartta 40-kart yazılımı yok. Önce yukle.sh ile yükleyin."
    e=(); continue
  fi
  ad=$(printf 'N%02d' ${s[1]})
  if [ ${s[4]} -eq 2 ] && [ ${s[100]} -eq 2 ]; then
    yaz "$ad: KART DURMUŞ, kristal hatası."
    e=(); continue
  fi
  if [ ${#e[@]} -eq 0 ] || [ ${e[1]} -ne ${s[1]} ] || [ ${s[2]} -lt ${e[2]} ]; then
    yaz "$ad bulundu, mesajlar sayılıyor..."
    e=("${s[@]}"); continue
  fi
  sure=$((s[2] - e[2]))
  if [ $sure -eq 0 ]; then
    yaz "$ad: KART ÇALIŞMIYOR veya içinde başka bir yazılım var. Gücü kapatıp açın."
    continue
  fi
  metin=$(echo "===== $ad KARTINA BAĞLISINIZ (gönderdiği ID: $(printf '0x%03X' $((0x100 + s[1])))) ====="
    echo "Kart $((s[2] / 1000)) saniyedir açık."
    kanal 2; kanal 1
    echo
    echo "ST-LINK'i başka karta takarsanız o kart görünür. Durdurmak için Ctrl+C.")
  yaz "$metin"
  e=("${s[@]}")
done
