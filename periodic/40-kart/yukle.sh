#!/bin/bash
# Kartlara sırayla N01.hex ... N40.hex yükler.
cd "$(dirname "$0")" || exit 1
klasor=$(basename "$PWD")
echo "YÜKLENECEK PAKET: $klasor. Hattaki bütün kartlara aynı paket yüklenmeli."
echo "Program aranıyor, biraz bekleyin..."
P="$(find / -type f -name STM32_Programmer_CLI 2>/dev/null | head -1)"
[ -z "$P" ] && echo "Yükleme programı (STM32_Programmer_CLI) bulunamadı." && exit 1
sira=1
while :; do
  ad=$(printf 'N%02d' $sira)
  echo
  echo "ST-LINK'i $ad olacak karta takın, Enter'a basın."
  read -r -p "(Başka kart için numarasını, çıkmak için q yazın): " cevap || exit 0
  case $cevap in
    '') ;;
    q|Q) exit 0 ;;
    *[!0-9]*|????*) echo "1 ile 40 arasında bir sayı yazın."; continue ;;
    *) n=$((10#$cevap))
       if [ $n -lt 1 ] || [ $n -gt 40 ]; then echo "1 ile 40 arasında bir sayı yazın."; continue; fi
       sira=$n; ad=$(printf 'N%02d' $n) ;;
  esac
  echo "$ad yükleniyor ($klasor)..."
  if cikti=$("$P" -c port=SWD -w "$ad.hex" -v -rst </dev/null 2>&1) && grep -qi 'verified successfully' <<<"$cikti"; then
    echo "TAMAM: $ad yüklendi."
    [ $sira -eq 40 ] && echo "40 kart bitti." && exit 0
    sira=$((sira + 1))
  else
    echo "OLMADI: $ad yüklenemedi. Kartın gücünü ve ST-LINK'i kontrol edip yeniden deneyin."
    grep -i 'error' <<<"$cikti" | head -2
  fi
done
