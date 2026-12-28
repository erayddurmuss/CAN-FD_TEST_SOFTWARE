# Debian ve Pardus’ta kurulum

ST-LINK/V2 için sürücü gerekmez. Tarayıcı ve USB izni yeterlidir. Komutları repo klasöründe, terminalde çalıştır.

## 1. Bir kez kur

```sh
sudo apt install chromium openocd
sudo cp linux/70-stlink.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb
```

Sonra ST-LINK’i USB’den çıkarıp yeniden tak. Chromium açıksa kapatıp yeniden aç. **Firefox ST-LINK bağlantısını desteklemez.** Chromium’u depodan (apt) kur. Flatpak ve Snap sürümleri USB aygıtına erişemeyebilir.

ST-LINK’in göründüğünü `lsusb | grep 0483` ile kontrol et. ST-LINK/V2 için `0483:3748` yazmalıdır.

## 2. Kartlara yazılım yükle

ST-LINK’i sırayla her karta tak ve o kartın numarasını yaz. Örnek N01 içindir. Bu işlem karttaki mevcut yazılımın üzerine yazar.

```sh
openocd -f interface/stlink.cfg -f target/stm32h7x.cfg -c "program FDCAN1-2/N01.hex verify reset exit"
```

`Verified OK` görünmelidir. STM32CubeProgrammer’ın Linux sürümü de kullanılabilir.

## 3. Panele bağlan

1. ST-LINK’i N01’e tak. OpenOCD ve STM32CubeProgrammer kapalı olmalı.
2. `CAN-FD-Lab-v3.html` dosyasını Chromium ile aç.
3. **ST-LINK ile bağlan** düğmesine bas ve listeden ST-LINK’i seç.

| Belirti | Çözüm |
| --- | --- |
| Listede ST-LINK yok | Kabloyu ve `lsusb` çıktısını kontrol et |
| Erişim reddedildi | 1. adımdaki izin dosyasını kopyala, ST-LINK’i çıkarıp tak |
| ST-LINK başka programda | OpenOCD, CubeProgrammer, CubeIDE veya panelin açık olduğu diğer sekmeyi kapat |
| Kart yanıt vermiyor | Kart beslemesini, SWCLK, SWDIO ve GND uçlarını, N01’de bu sürümün yazılımı olduğunu kontrol et |
