#!/bin/bash
# ST-LINK'in takılı olduğu karta gelen paketleri bayt bayt gösterir.
# Her ID'nin en son paketi, satırda 16 bayt. Karta bir şey yazmaz.
#   bash veri.sh      bütün kartlardan gelenler
#   bash veri.sh 2    yalnızca N02'den gelenler
yalniz=${1:-0}
case $yalniz in *[!0-9]*) echo "Kart numarası 1 ile 40 arasında olmalı."; exit 1 ;; esac
yalniz=$((10#$yalniz))
echo "Program aranıyor, biraz bekleyin..."
P="$(find / -type f -name STM32_Programmer_CLI 2>/dev/null | head -1)"
[ -z "$P" ] && echo "Yükleme programı (STM32_Programmer_CLI) bulunamadı." && exit 1
boylar=(0 1 2 3 4 5 6 7 8 12 16 20 24 32 48 64)

# Çıktıdaki "0xADRES : SAYI SAYI ..." parçalarını toplar. Renk kodları ve
# satır başındaki başka yazılar atlanır.
cek() { # adres boy [adres boy ...]
  local istek=() adres sayilar
  while [ $# -gt 0 ]; do istek+=(-r32 $1 $2); shift 2; done
  cikti=$("$P" -c port=SWD mode=HOTPLUG "${istek[@]}" </dev/null 2>&1 | tr -d '\r' | sed 's/\x1b\[[0-9;]*[A-Za-z]//g')
  while read -r adres sayilar; do
    case ${adres^^} in
      0X38*) s+=($sayilar) ;;
      0X4000[AB]*) k1+=($sayilar) ;;
      0X4000[CD]*) k2+=($sayilar) ;;
    esac
  done < <(grep -oE '0x[0-9A-Fa-f]{8} *: *[0-9A-Fa-f]{8}( +[0-9A-Fa-f]{8})*' <<<"$cikti" | tr ':' ' ')
}

# Sayaçlar (nodes.h) ve iki kanalın mesaj hafızası: 1 süzgeç kelimesi, sonra
# 64 paketlik alma kuyruğu. Her paket 2 başlık ve 16 veri kelimesidir.
ayri=
oku() { # 1: kart okunamadı, 2: sayaçlar okundu, paketler okunamadı
  s=(); k1=(); k2=()
  [ -z "$ayri" ] && cek 0x38000000 784 0x4000AC00 4624 0x4000C000 4624
  if [ ${#s[@]} -ne 196 ] || [ ${#k1[@]} -ne 1156 ] || [ ${#k2[@]} -ne 1156 ]; then
    # Hepsi birden olmadıysa izle.sh gibi tek tek iste.
    s=(); k1=(); k2=()
    cek 0x38000000 784
    [ ${#s[@]} -eq 196 ] || return 1
    cek 0x4000AC00 4624
    [ ${#k1[@]} -eq 1156 ] || return 2
    cek 0x4000C000 4624
    [ ${#k2[@]} -eq 1156 ] || return 2
    ayri=1
  fi
  local i
  for i in {0..195}; do s[i]=$((16#${s[i]})); done
}

ayrinti() { # programın kendi hata satırı ve okunan sayılar
  echo "Ayrıntı: ${#s[@]}/${#k1[@]}/${#k2[@]} $(grep -i 'error' <<<"$cikti" | head -1)"
}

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
    printf 'ID 0x%03X (N%02d)  %d bayt  %s  toplam %d\n' $((0x100 + n)) $n $j "$durum" ${s[t + n - 1]}
    paket ${son[n]} $j
  done
  [ $say -eq 0 ] && echo "Veri gelmiyor."
}

yaz() { [ -t 1 ] && printf '\033[H\033[2J'; echo "$1"; }

e=()
for ((tur = 0; ${TUR:-0} == 0 || tur <= ${TUR:-0}; ++tur)); do
  [ $tur -gt 0 ] && sleep 1
  oku; sonuc=$?
  if [ $sonuc -eq 1 ]; then
    yaz "KART OKUNAMADI. Kartın gücüne ve ST-LINK'e bakın, açık kalan izlemeyi, Chrome'u ve debug'ı kapatın. Yeniden deniyorum...
$(ayrinti)"
    e=(); continue
  elif [ $sonuc -eq 2 ]; then
    yaz "KART OKUNDU AMA PAKETLERİN BULUNDUĞU HAFIZA OKUNAMADI. Yeniden deniyorum...
$(ayrinti)"
    e=(); continue
  fi
  if [ ${s[0]} -ne $((0x3034504E)) ] || [ ${s[1]} -lt 1 ] || [ ${s[1]} -gt 40 ]; then
    yaz "Bu kartta 40-kart yazılımı yok. Önce yukle.sh ile yükleyin."
    e=(); continue
  fi
  ad=$(printf 'N%02d' ${s[1]})
  if [ ${#e[@]} -eq 0 ] || [ ${e[1]} -ne ${s[1]} ] || [ ${s[2]} -lt ${e[2]} ]; then
    yaz "$ad bulundu, paketler okunuyor..."
    e=("${s[@]}"); continue
  fi
  sure=$((s[2] - e[2]))
  if [ $sure -eq 0 ]; then
    yaz "$ad: KART ÇALIŞMIYOR veya içinde başka bir yazılım var. Gücü kapatıp açın."
    continue
  fi
  yaz "$(echo; echo "========== $ad KARTINA GELEN VERİLER =========="; kanal 2; kanal 1)"
  e=("${s[@]}")
done
