#!/bin/bash
# Periyodik yazılımın sayaçlarını ST-LINK ile okur. Karta bir şey yazmaz.
echo "Program aranıyor, biraz bekleyin..."
P="$(find / -type f -name STM32_Programmer_CLI 2>/dev/null | head -1)"
if [ -z "$P" ]; then echo "SONUÇ: Yükleme programı bulunamadı."; exit 1; fi
oku() {
  s=($("$P" -c port=SWD mode=HOTPLUG -r32 0x20000208 72 </dev/null 2>&1 |
    grep -iE '0x200002[0-4]8 *:' | sed 's/.*://' | grep -oE '[0-9A-Fa-f]{8}'))
  [ ${#s[@]} -eq 18 ] || return 1
  for i in {0..17}; do s[$i]=$((16#${s[$i]})); done
}
ilk=()
for k in 1 2 3 4 5; do
  if ! oku; then
    echo "SONUÇ: Kart okunamadı. Kartın gücünü ve ST-LINK'i kontrol edin, Chrome ile CubeIDE'yi kapatın."
    exit 1
  fi
  uc=$((s[15] - 0x5400))
  if [ ${s[0]} -gt 5 ] || { [ ${s[0]} -ne 2 ] && { [ $uc -lt 1 ] || [ $uc -gt 4 ]; }; }; then
    echo "SONUÇ: Bu kartta yeni periyodik yazılım yok. Yeni HEX dosyasını yükleyin."; exit 1
  fi
  [ ${#ilk[@]} -eq 0 ] && ilk=("${s[@]}")
  if [ ${s[1]} -gt 0 ]; then echo "$k) Gönderilen: ${s[1]}   Karşı kartın aldığı: ${s[2]}   Bus-off: ${s[14]}"
  else echo "$k) Alınan mesaj: ${s[6]}"; fi
  sleep 1
done
echo
case $uc in
1) echo "ÇİP TESTİ: CAN çipi çalışıyor." ;;
2) echo "ÇİP TESTİ: Hat sürekli dolu görünüyor. Kısa devre veya hattı tutan başka bir kart olabilir." ;;
3) echo "ÇİP TESTİ: CAN çipi CEVAP VERMİYOR. Çipin beslemesini ve seçiciyi kontrol edin." ;;
4) echo "ÇİP TESTİ: CAN çipi çalışıyor ama hat geç boşalıyor. 120 ohm dirençleri kontrol edin." ;;
esac
[ ${s[17]} -eq 1 ] && echo "Not: Bu kartta STB ters bağlı, yazılım buna uydu."
if [ ${s[0]} -eq 2 ]; then echo "SONUÇ: Kart durmuş, kristal hatası."
elif [ ${s[0]} -eq 3 ]; then echo "SONUÇ: Kart durmuş, donanım hatası."
elif [ ${s[1]} -gt 0 ] || [ ${s[14]} -gt 0 ]; then
  if [ ${s[2]} -gt ${ilk[2]} ]; then echo "SONUÇ: GÖNDERİCİ KART VERİ BASIYOR, KARŞI KART ALIYOR."
  elif [ ${s[14]} -gt ${ilk[14]} ]; then echo "SONUÇ: Gönderici kart deniyor ama her seferinde Bus-off oluyor."
  else echo "SONUÇ: Gönderici kart veri basmaya çalışıyor ama karşı kart ALMIYOR."; fi
elif [ ${s[6]} -gt ${ilk[6]} ]; then echo "SONUÇ: ALICI KART VERİYİ ALIYOR, HABERLEŞME ÇALIŞIYOR."
elif [ ${s[11]} -gt 0 ]; then echo "SONUÇ: Alıcı kart bir şey duyuyor ama sinyal bozuk."
else echo "SONUÇ: Alıcı kart hiçbir şey duymuyor."; fi
echo "Kod: ${s[*]}"
