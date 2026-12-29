#!/bin/bash
# Veri fazının örnekleme noktasını ve TDC'yi kartlar çalışırken değiştirir.
# ST-LINK'in takılı olduğu kart yeni ayarı hattaki bütün kartlara iletir.
#   bash ayar.sh          şimdiki ayar ve seçenekler
#   bash ayar.sh 70       örnekleme noktası %70, TDC ona göre
#   bash ayar.sh 70 60    örnekleme noktası %70, TDC bitin %60'ı
#   bash ayar.sh 0        ilk ayar
#   bash ayar.sh dene     bütün seçenekleri sırayla dener, tablo yazar
# Her değişiklik bütün kartlarda sayaçları sıfırlar. Güç kesilince ilk ayar döner.
. "$(dirname "$0")/ortak.sh"

sayi() { case $1 in ''|*[!0-9]*|????*) return 1 ;; esac; }
if [ -n "$1" ] && [ "$1" != dene ]; then
  if ! sayi "$1" || { [ $((10#$1)) -ne 0 ] && { [ $((10#$1)) -lt 50 ] || [ $((10#$1)) -gt 95 ]; }; }; then
    echo "Örnekleme noktası 50 ile 95 arasında olmalı. İlk ayar için 0 yazın."; exit 1
  fi
  if [ -n "$2" ] && { ! sayi "$2" || [ $((10#$2)) -lt 20 ] || [ $((10#$2)) -gt 150 ]; }; then
    echo "TDC, bitin yüzdesi olarak 20 ile 150 arasında olmalı."; exit 1
  fi
fi
programi_bul

bir_oku() { # okuyana kadar birkaç kez dene
  local i
  for i in 1 2 3; do
    e=()
    olc oku_kutu >/dev/null
    [ ${#e[@]} -eq $SAYI ] && return
    sleep 1
  done
  olc oku_kutu
  [ ${#e[@]} -eq $SAYI ]
}

degistir() { # örnekleme TDC
  bir_oku || return 1
  local once=${s[197]} i
  "$P" -c port=SWD mode=HOTPLUG -w32 $ISTEK $(printf '0x%08X' $((0xA5000000 | $1 << 8 | $2))) </dev/null >/dev/null 2>&1
  for i in 1 2 3; do
    sleep 1
    bir_oku && [ ${s[197]} -ne $once ] && return
  done
  echo "AYAR DEĞİŞMEDİ. ST-LINK'e bakıp yeniden deneyin."
  return 1
}

secenekler() { # bu hızda bir bitin bölünebildiği örnekleme noktaları
  case $1 in 2) echo 60 65 70 75 80 85 90 ;; 5) echo 63 69 75 81 88 ;; 8) echo 60 70 80 90 ;; esac
}

if [ -z "$1" ]; then
  bir_oku || exit 1
  echo; echo "$ad kartındaki ayar:"; ayarlar
  echo; echo "Bu hızda denenebilecek örnekleme noktaları: $(secenekler ${s[201]})"
  echo "Değiştirmek için örnek: bash ayar.sh 70"
  echo "Hepsini sırayla denemek için: bash ayar.sh dene"
elif [ "$1" = dene ]; then
  bir_oku || exit 1
  liste=$(secenekler ${s[201]})
  echo "Her seçenek ${SURE:-15} saniye ölçülecek. Kablolara ve kartlara dokunmayın."
  echo
  echo "Kanal    Örnekleme  TDC  Gelen frame  Kayıp  Hat hatası"
  iyi=() en=0 az=0
  for p in $liste; do
    degistir $p 0 || exit 1
    a=("${s[@]}")
    sleep ${SURE:-15}
    bir_oku || exit 1
    if [ ${s[1]} -ne ${a[1]} ] || [ ${s[200]} -ne ${a[200]} ]; then echo "Kart değişti veya yeniden başladı, deneme durdu."; exit 1; fi
    puan=0 gelen=0
    for c in 2 1; do
      t=$((4 + 96 * (c - 1)))
      f=$((s[t + 5] - a[t + 5])); h=$((s[212 + c] - a[212 + c]))
      son=("${s[@]}"); k=$(toplam_kayip $c); s=("${a[@]}"); k=$((k - $(toplam_kayip $c))); s=("${son[@]}")
      [ $f -eq 0 ] && [ $h -eq 0 ] && continue
      printf 'FDCAN%d   %-8s   %-3d  %-11d  %-5d  %d\n' $c "$(ornek ${s[207]} ${s[208]})" ${s[210]} $f $k $h
      puan=$((puan + 1000 * k + h)); gelen=$((gelen + f))
    done
    if [ $gelen -eq 0 ]; then echo "                 $(ornek ${s[207]} ${s[208]}) ile veri gelmedi"; continue; fi
    # En çok frame, eşitse en az hata. Yüzde beşten az fark eşit sayılır.
    if [ $((100 * gelen)) -gt $((105 * en)) ] || { [ $((105 * gelen)) -ge $((100 * en)) ] && [ $puan -lt $az ]; }; then
      iyi=($p); en=$gelen; az=$puan
    elif [ $((105 * gelen)) -ge $((100 * en)) ] && [ $puan -eq $az ]; then iyi+=($p); fi
  done
  degistir 0 0 || exit 1
  echo
  if [ ${#iyi[@]} -gt 0 ]; then
    [ ${#iyi[@]} -gt 1 ] && echo "Eşit sonuç verenler: ${iyi[*]/#/%}. Ortadakini öneriyorum, iki yana da payı var."
    p=${iyi[(${#iyi[@]} - 1) / 2]}
    echo "EN İYİ SONUÇ: %$p. Kullanmak için: bash ayar.sh $p"
  else echo "Hiçbir ayarda veri gelmedi."; fi
  echo "Kartlar şimdi ilk ayara döndü."
else
  degistir $((10#$1)) $((10#${2:-0})) || exit 1
  echo; echo "TAMAM. $ad yeni ayarı aldı ve hattaki kartlara iletiyor. Sayaçlar sıfırlandı."
  ayarlar
fi
