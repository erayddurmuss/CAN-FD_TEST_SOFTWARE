# izle.sh, veri.sh ve ayar.sh bu dosyayı kullanır. Tek başına çalıştırılmaz.
KUTU=0x38000000 SAYI=215 ISTEK=0x38000310
YENI=0x3134504E ESKI=0x3034504E

programi_bul() {
  echo "Program aranıyor, biraz bekleyin..."
  P="$(find / -type f -name STM32_Programmer_CLI 2>/dev/null | head -1)"
  [ -n "$P" ] && return
  echo "Yükleme programı (STM32_Programmer_CLI) bulunamadı."
  exit 1
}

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

cevir() { local i; for ((i = 0; i < ${#s[@]}; ++i)); do s[i]=$((16#${s[i]})); done; }

# Sayaçlar ve ayarlar: nodes.h, NodeBox.
oku_kutu() { s=(); cek $KUTU $((4 * SAYI)); [ ${#s[@]} -eq $SAYI ] && cevir; }

# İki kanalın mesaj hafızası: 1 süzgeç kelimesi, sonra 64 paketlik alma
# kuyruğu. Her paket 2 başlık ve 16 veri kelimesidir.
tek_tek=
oku_hepsi() {
  s=(); k1=(); k2=()
  [ -z "$tek_tek" ] && cek $KUTU $((4 * SAYI)) 0x4000AC00 4624 0x4000C000 4624
  if [ ${#s[@]} -ne $SAYI ] || [ ${#k1[@]} -ne 1156 ] || [ ${#k2[@]} -ne 1156 ]; then
    s=(); k1=(); k2=()
    cek $KUTU $((4 * SAYI)); [ ${#s[@]} -eq $SAYI ] || return 1
    cek 0x4000AC00 4624; [ ${#k1[@]} -eq 1156 ] || return 1
    cek 0x4000C000 4624; [ ${#k2[@]} -eq 1156 ] || return 1
    tek_tek=1
  fi
  cevir
}

yaz() { [ -t 1 ] && printf '\033[H\033[2J'; echo "$1"; }

yuzde() { # $1 / $2, virgülden sonra iki basamak
  [ $2 -eq 0 ] && echo "%0,00" && return
  local y=$(((10000 * $1 + $2 / 2) / $2))
  printf '%%%d,%02d' $((y / 100)) $((y % 100))
}

ornek() { # Seg1 Seg2
  local y=$(((1000 * (1 + $1) + (1 + $1 + $2) / 2) / (1 + $1 + $2)))
  printf '%%%d,%d' $((y / 10)) $((y % 10))
}

# Okumayı bir öncekiyle eşleştirir. 0 dönerse s, e ve sure hazırdır.
e=() hatirla=
olc() { # $1: oku_kutu veya oku_hepsi
  if ! $1; then
    local hata=$(grep -i 'error' <<<"$cikti" | head -1) ne=${#s[@]}/${#k1[@]}/${#k2[@]}
    s=(); cek $KUTU 16
    e=()
    if [ $((16#${s[0]:-0})) -eq $((YENI)) ]; then
      yaz "KART OKUNDU AMA VERİLERİN TAMAMI ALINAMADI. Yeniden deniyorum...
Ayrıntı: $ne $hata"
    elif [ $((16#${s[0]:-0})) -eq $((ESKI)) ]; then
      yaz "Bu kartta eski 40-kart yazılımı var. yukle.sh ile yenisini yükleyin."
    else
      yaz "KART OKUNAMADI. Kartın gücüne ve ST-LINK'e bakın, açık kalan izlemeyi, Chrome'u ve debug'ı kapatın. Yeniden deniyorum...
Ayrıntı: $ne $hata"
    fi
    return 1
  fi
  if [ ${s[0]} -ne $((YENI)) ] || [ ${s[1]} -lt 1 ] || [ ${s[1]} -gt 40 ]; then
    if [ ${s[0]} -eq $((ESKI)) ]; then yaz "Bu kartta eski 40-kart yazılımı var. yukle.sh ile yenisini yükleyin."
    else yaz "Bu kartta 40-kart yazılımı yok. Önce yukle.sh ile yükleyin."; fi
    e=(); return 1
  fi
  ad=$(printf 'N%02d' ${s[1]})
  if [ ${s[4]} -eq 2 ] && [ ${s[100]} -eq 2 ]; then
    yaz "$ad: KART DURMUŞ, kristal hatası."
    e=(); return 1
  fi
  # Başka kart, yeniden başlama veya yeni ayar: saymaya baştan başla.
  if [ ${#e[@]} -eq 0 ] || [ ${e[1]} -ne ${s[1]} ] || [ ${s[2]} -lt ${e[2]} ] || [ ${e[200]} -ne ${s[200]} ]; then
    yaz "$ad bulundu, mesajlar sayılıyor..."
    e=("${s[@]}"); return 1
  fi
  sure=$((s[2] - e[2]))
  if [ $sure -eq 0 ]; then
    yaz "$ad: KART ÇALIŞMIYOR veya içinde başka bir yazılım var. Gücü kapatıp açın."
    return 1
  fi
}

ayarlar() { # hız, örnekleme noktası ve TDC
  local n=("${s[@]:202:4}") d=("${s[@]:206:4}") tdc=${s[210]} bit
  bit=$((d[0] * (1 + d[1] + d[2])))  # 12,5 ns'lik vuruş
  echo "HIZ: veri $((80 / bit)) Mbit/s, nominal $((80000 / (n[0] * (1 + n[1] + n[2])))) kbit/s"
  echo "VERİ FAZI   : örnekleme noktası $(ornek ${d[1]} ${d[2]})  (Prescaler ${d[0]}, Seg1 ${d[1]}, Seg2 ${d[2]}, SJW ${d[3]}, 1 bit = $((bit * 25 / 2)) ns)"
  echo "NOMİNAL FAZ : örnekleme noktası $(ornek ${n[1]} ${n[2]})  (Prescaler ${n[0]}, Seg1 ${n[1]}, Seg2 ${n[2]}, SJW ${n[3]})"
  echo "TDC         : offset $tdc = $((tdc * 25 / 2)) ns = bitin %$(((100 * tdc + bit / 2) / bit))'i"
}

gecikme() { # $1: kanal. Donanımın ölçtüğü TDCV, offset'i de içerir.
  local v=${s[210 + $1]}
  [ $v -gt ${s[210]} ] && echo "Çipin ölçülen gecikmesi: $(((v - s[210]) * 25 / 2)) ns"
}

toplam_kayip() { # $1: kanal
  local t=$((60 + 96 * ($1 - 1))) i n=0
  for ((i = 0; i < 40; ++i)); do n=$((n + s[t + i])); done
  echo $n
}
