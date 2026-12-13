# OLED Scuba Cat 🐱🤿

ESP32-S3 Super Mini + 0.96" I2C OLED (SSD1306 128×64) uchun soat + animatsiya.

- **Chapda:** 52×52 scuba-mushuk animatsiyasi, ~20 FPS (`millis()`, `delay()` yo'q)
- **O'ngda:** katta `HH MM`, kichik `:SS`, pastda `%a %d %b` sanasi
- **Vaqt:** NTP (`pool.ntp.org`), UTC+5 (O'zbekiston)

![animatsiya](debug/loop_preview.gif)

---

## 1. Wi-Fi parolini qo'shish

Namunadan nusxa oling va **faqat shu ikki qatorni** o'zgartiring:

```bash
cp include/secrets.example.h include/secrets.h
```

```cpp
#define WIFI_SSID     "UY_WIFI_SSID"
#define WIFI_PASSWORD "UY_WIFI_PAROLI"
```

> `secrets.h` git'ga qo'shilmaydi — `.gitignore` da allaqachon bor.

## 2. Ulash (I2C)

| OLED | ESP32-S3 Super Mini |
|------|---------------------|
| VCC  | 3V3                 |
| GND  | GND                 |
| SDA  | GPIO **8**          |
| SCL  | GPIO **9**          |

Standart I2C manzil: `0x3C`. Boshqa manzil bo'lsa `src/main.cpp` dagi
`OLED_ADDR` ni o'zgartiring (odatda `0x3D`).

## 3. Build va yuklash

```bash
pio run                    # kompilyatsiya
pio run -t upload          # esptool bilan flash
pio device monitor         # Serial log (115200)
```

## 3b. Simulyatsiya — Wokwi (qurilmadan oldin sinash)

**Wokwi** — ESP32-S3 va SSD1306 OLED'ni to'liq simulyatsiya qiladi. WiFi
(`Wokwi-GUEST`), NTP va I2C hammasi ishlaydi. Ya'ni haqiqiy platani sotib
olmasdan animatsiya + soatni ko'rasiz.

### A) Wokwi VS Code extension (tavsiya etiladi)

1. VS Code'ga **Wokwi Simulator** extension'ini o'rnating.
2. Loyihada `diagram.json` va `wokwi.toml` allaqachon tayyor.
3. Simulyatsiya uchun firmware'ni shu env bilan yig'ing:

   ```bash
   pio run -e wokwi
   ```

4. VS Code'da `diagram.json` ni oching → **F1** → *Wokwi: Start Simulator*.

`wokwi.toml` allaqachon `.pio/build/wokwi/firmware.bin` ga ishora qiladi, shuning
uchun `-e wokwi` bilan yig'ish kifoya.

### B) Wokwi web (wokwi.com)

1. [wokwi.com/projects/new/esp32-s3](https://wokwi.com/projects/new/esp32-s3) oching.
2. `diagram.json` mazmunini shu loyihaga nusxalang.
3. `src/main.cpp`, `include/secrets.h`, `include/cat_frames.h` ni qo'shing.
4. `libraries.txt` yarating:

   ```
   Adafruit GFX Library
   Adafruit SSD1306
   ```

5. **F1** → *Upload Firmware and Start Simulation* yoki to'g'ridan-to'g'ri
   kodni kompilyatsiya qilib ishga tushiring.

### Simulyatsiyada WiFi

Wokwi virtual WiFi SSID = **`Wokwi-GUEST`**, parol bo'sh. `[env:wokwi]`
profili buni build flag orqali avtomatik beradi — haqiqiy `secrets.h` esa
tegilmaydi:

```ini
[env:wokwi]
extends = env:esp32-s3-devkitc-1
build_flags =
    ${env:esp32-s3-devkitc-1.build_flags}
    -DWIFI_SSID=\"Wokwi-GUEST\"
    -DWIFI_PASSWORD=\"\"
```

NTP internet gateway orqali ishlaydi (Public Gateway bepul, sekinroq).

> **Eslatma:** Wokwi'dagi pinlar `diagram.json` da GPIO **8** (SDA) va
> GPIO **9** (SCL) ga ulangan — haqiqiy platadagi bilan bir xil. Simulyatsiya
> faqat mantiqni tekshiradi; quvvat va real I2C manzilni qurilmada tasdiqlang.

## 4. GIF'ni qayta konvertatsiya (ixtiyoriy)

```bash
.venv/bin/python tools/gif_to_frames.py \
    --gif ~/Downloads/scuba-scuba-cat.gif \
    --out include/cat_frames.h --fps 20 --size 52 --method rembg
```

`--method rembg` AI matte (u2net) ishlatadi; `--method line` kontur-chiziq
fallback. Natija `include/cat_frames.h` — `cat_frames[]` + `TOTAL_FRAMES`.

**Nima uchun sharp:** matte va binar qaror **to'liq aniqlikda** (326×324)
qabul qilinadi, keyin tayyor 1-bit kadr BOX bilan 52×52 ga tushiriladi va
ko'pchilik ovozi (`--coverage`, default 0.45) bilan yakunlanadi. Eskisi kabi
52×52 da threshold qilinmaydi — shu xiralikning asosiy sababi edi.

**Loop:** GIF 27 kadr, lekin animatsiya 10 kadrlik sikl (kadr 12–21, 3.31 s).
Butun 27 kadrni aylantirish sikl o'rtasida kesib loop qilardi. `--loop auto`
eng toza sikl oynasini topadi (closure error 3.97 vs oddiy qadam 34.84) va
faqat shu oynani aylantiradi. Qo'lda: `--loop 12:10` (start:uzunlik),
o'chirish: `--loop off`.

**Smooth (blur'siz):** 10 manba kadr 20 FPS da 6.6 kadrga cho'ziladi. Oraliq
kadrlar **signed distance field** morph bilan yasaladi: binar qaror full-res'da
olinadi, SDF `(1-frac)*d_a + frac*d_b` interpolyatsiya qilinadi va 0-darajada
qayta binar qilinadi. Natijada bitta qattiq chegara harakatlanadi — ikki chekka
"ghost" bo'lib qo'shilmaydi (blend'da 1253 lit, SDF'da 1023; qadam farqi
18–147 bit, sakrash yo'q).

Sozlash tugmalari:

| flag | default | ta'siri |
|------|---------|---------|
| `--detail-thr` | 130 | yuqoriroq → ko'zoynak/dubulg'a qorasi ko'proq kesiladi |
| `--coverage` | 0.45 | yuqoriroq → ingichka chiziq, pastroq → to'liqroq siluet |
| `--rim` | 2 | siluet chegarasining qalinligi (piksel) |
| `--zoom` | 1.0 | 1.1–1.25 → mushukni yaqinlashtirish |
| `--mask-smooth` | 0 | >0 → matte titrashi kamayadi, kontur biroz yumshaydi |
| `--smooth` | `sdf` | `sdf` = silliq va qirra qattiq; `blend` = ghost; `off` = hold |
| `--loop` | `auto` | `auto` sikl topadi; `S:L` qo'lda; `off` butun klip |
| `--force` | — | matte keshini (`debug/matte_full.npz`) qayta hisoblash |

Matte kesh endi **to'liq aniqlikda** saqlanadi, shuning uchun threshold
sozlash rembg'ni qayta ishga tushirmaydi. Loop 66 kadr × 364 B = 24,024 B
(avvalgi 63,336 B o'rniga) — flash tejaldi.

---

## Fayl tuzilishi

```
oled-scuba-cat/
├── platformio.ini        # board, lib_deps
├── diagram.json          # Wokwi sxemasi (S3 + SSD1306)
├── wokwi.toml
├── include/
│   ├── secrets.example.h # <-- nusxa olib secrets.h qiling
│   └── cat_frames.h      # 66 kadr, PROGMEM 1-bit (24 KB)
├── src/main.cpp          # soat + animatsiya + Wi-Fi/NTP FSM
├── tools/gif_to_frames.py
└── debug/                # preview (loop_preview.gif, frames_preview.png)
```

## Xotira (build natijasi)

```
RAM:   15.1%  (49,552 / 327,680 bytes)
Flash: 78.1%  (1,024,132 / 1,310,720 bytes)
```

Flash 78% — qulay. Agar joy kerak bo'lsa, `--fps 15` yoki `--size 48` bilan
kadrlarni kamaytiring.
