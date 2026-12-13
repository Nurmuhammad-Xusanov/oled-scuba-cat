# OLED Scuba Cat 🐱🤿

ESP32-S3 Super Mini + 0.96" I2C OLED (SSD1306 128×64). Chapda scuba-mushuk
animatsiyasi, o'ngda NTP soat. / Scuba cat animation on the left, NTP clock on
the right.

![OLED scuba cat clock](debug/preview.gif)

---

## 🇺🇿 O'zbekcha

- **Chapda:** 52×52 mushuk animatsiyasi, ~20 FPS (`millis()`, `delay()` yo'q)
- **O'ngda:** katta `HH MM`, kichik `:SS`, pastda `%a %d %b` sanasi
- **Vaqt:** NTP (`pool.ntp.org`), UTC+5 (O'zbekiston)

### 1. Wi-Fi parolini qo'shish

Namunadan nusxa oling va **faqat shu ikki qatorni** o'zgartiring:

```bash
cp include/secrets.example.h include/secrets.h
```

```cpp
#define WIFI_SSID     "UY_WIFI_SSID"
#define WIFI_PASSWORD "UY_WIFI_PAROLI"
```

> `secrets.h` git'ga qo'shilmaydi — `.gitignore` da allaqachon bor.

### 2. Ulash (I2C)

| OLED | ESP32-S3 Super Mini |
|------|---------------------|
| VCC  | 3V3                 |
| GND  | GND                 |
| SDA  | GPIO **8**          |
| SCL  | GPIO **9**          |

Standart I2C manzil: `0x3C`. Boshqa manzil bo'lsa `src/main.cpp` dagi
`OLED_ADDR` ni o'zgartiring (odatda `0x3D`).

### 3. Build va yuklash

```bash
pio run                    # kompilyatsiya
pio run -t upload          # esptool bilan flash
pio device monitor         # Serial log (115200)
```

### 4. Simulyatsiya — Wokwi

**Wokwi** ESP32-S3 va SSD1306 OLED'ni to'liq simulyatsiya qiladi. WiFi
(`Wokwi-GUEST`), NTP va I2C hammasi ishlaydi — haqiqiy plata kerak emas.

1. VS Code'ga **Wokwi Simulator** extension'ini o'rnating.
2. `diagram.json` va `wokwi.toml` allaqachon tayyor.
3. Firmware'ni `wokwi` env bilan yig'ing:

   ```bash
   pio run -e wokwi
   ```

4. `diagram.json` ni oching → **F1** → *Wokwi: Start Simulator*.

`wokwi.toml` `.pio/build/wokwi/firmware.bin` ga ishora qiladi. `[env:wokwi]`
profilida WiFi build flag orqali beriladi, `secrets.h` tegilmaydi:

```ini
[env:wokwi]
extends = env:esp32-s3-devkitc-1
build_flags =
    ${env:esp32-s3-devkitc-1.build_flags}
    -DWIFI_SSID=\"Wokwi-GUEST\"
    -DWIFI_PASSWORD=\"\"
```

> Wokwi pinlari `diagram.json` da GPIO **8** (SDA) va GPIO **9** (SCL) —
> haqiqiy platadagi bilan bir xil.

### 5. GIF'ni qayta konvertatsiya (ixtiyoriy)

```bash
.venv/bin/python tools/gif_to_frames.py \
    --gif ~/Downloads/scuba-scuba-cat.gif \
    --out include/cat_frames.h --fps 20 --size 52 --method rembg
```

`--method rembg` AI matte (u2net) ishlatadi; `--method line` kontur-chiziq
fallback. Natija `include/cat_frames.h` — `cat_frames[]` + `TOTAL_FRAMES`.

**Nima uchun sharp:** matte va binar qaror **to'liq aniqlikda** (326×324)
qabul qilinadi, keyin tayyor 1-bit kadr BOX bilan 52×52 ga tushiriladi va
ko'pchilik ovozi (`--coverage`, default 0.45) bilan yakunlanadi. 52×52 da
threshold qilish xiralikning asosiy sababi edi.

**Loop:** GIF 27 kadr, lekin animatsiya 10 kadrlik sikl (kadr 12–21, 3.31 s).
`--loop auto` eng toza sikl oynasini topadi (closure error 3.97 vs oddiy qadam
34.84) va faqat shu oynani aylantiradi. Qo'lda: `--loop 12:10`
(start:uzunlik), o'chirish: `--loop off`.

**Smooth (blur'siz):** oraliq kadrlar **signed distance field** morph bilan
yasaladi: binar qaror full-res'da olinadi, SDF `(1-frac)*d_a + frac*d_b`
interpolyatsiya qilinadi va 0-darajada qayta binar qilinadi. Natijada bitta
qattiq chegara harakatlanadi — ikki chekka "ghost" bo'lib qo'shilmaydi
(blend'da 1253 lit, SDF'da 1023; qadam farqi 18–147 bit, sakrash yo'q).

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

Matte kesh to'liq aniqlikda saqlanadi, shuning uchun threshold sozlash rembg'ni
qayta ishga tushirmaydi. Loop 66 kadr × 364 B = 24,024 B.

---

## 🇬🇧 English

- **Left:** 52×52 cat sprite, ~20 FPS (`millis()` driven, no `delay()`)
- **Right:** big `HH MM`, small `:SS`, date `%a %d %b` at the bottom
- **Time:** NTP (`pool.ntp.org`), UTC+5

### 1. Wi-Fi credentials

Copy the example and edit **only these two lines**:

```bash
cp include/secrets.example.h include/secrets.h
```

```cpp
#define WIFI_SSID     "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
```

> `secrets.h` is git-ignored — never commit it.

### 2. Wiring (I2C)

| OLED | ESP32-S3 Super Mini |
|------|---------------------|
| VCC  | 3V3                 |
| GND  | GND                 |
| SDA  | GPIO **8**          |
| SCL  | GPIO **9**          |

Default address is `0x3C`. For `0x3D`, change `OLED_ADDR` in `src/main.cpp`.

### 3. Build and flash

```bash
pio run                    # compile
pio run -t upload          # flash with esptool
pio device monitor         # serial log (115200)
```

### 4. Simulation — Wokwi

Wokwi simulates the ESP32-S3 and the SSD1306 OLED, including WiFi
(`Wokwi-GUEST`) and NTP.

1. Install the **Wokwi Simulator** extension in VS Code.
2. `diagram.json` and `wokwi.toml` are already set up.
3. Build the firmware with the `wokwi` env:

   ```bash
   pio run -e wokwi
   ```

4. Open `diagram.json` → **F1** → *Wokwi: Start Simulator*.

`wokwi.toml` points at `.pio/build/wokwi/firmware.bin`. The `[env:wokwi]`
profile injects the virtual WiFi through build flags, so `secrets.h` is left
untouched.

### 5. Re-converting the GIF (optional)

```bash
.venv/bin/python tools/gif_to_frames.py \
    --gif ~/Downloads/scuba-scuba-cat.gif \
    --out include/cat_frames.h --fps 20 --size 52 --method rembg
```

`--method rembg` uses a u2net matte, `--method line` is a luminance edge
fallback. Output is `include/cat_frames.h` (`cat_frames[]` + `TOTAL_FRAMES`).

**Why it stays sharp:** the matte and the binary decision are made at full
resolution (326×324); only the finished 1-bit frame is BOX-downscaled to 52×52
and finalized with a majority vote (`--coverage`, default 0.45). Thresholding
at 52×52 was what made it blurry.

**Loop:** the GIF has 27 frames, but the animation is a 10-frame cycle (frames
12–21, 3.31 s). `--loop auto` finds the cleanest cycle (closure error 3.97 vs
typical step 34.84) and loops only that window. Manual: `--loop 12:10`
(start:length), disable: `--loop off`.

**Smoothing without blur:** in-between frames are generated with a **signed
distance field** morph. The binary decision is made at full resolution, the SDF
is interpolated as `(1-frac)*d_a + frac*d_b`, then re-thresholded at zero. One
hard boundary moves — two edges never fuse into a ghost (1253 lit pixels for a
linear blend vs 1023 for SDF; step delta 18–147 pixels, no jumps).

| flag | default | effect |
|------|---------|--------|
| `--detail-thr` | 130 | higher → more dark detail (goggles, tank) cut out |
| `--coverage` | 0.45 | higher → thinner line, lower → fuller silhouette |
| `--rim` | 2 | silhouette edge thickness (pixels) |
| `--zoom` | 1.0 | 1.1–1.25 → zoom in on the cat |
| `--mask-smooth` | 0 | >0 → steadier matte, slightly softer edge |
| `--smooth` | `sdf` | `sdf` = smooth and crisp; `blend` = ghosting; `off` = hold |
| `--loop` | `auto` | `auto` finds the cycle; `S:L` manual; `off` full clip |
| `--force` | — | rebuild the matte cache (`debug/matte_full.npz`) |

The matte is cached at full resolution, so changing thresholds never re-runs
rembg. The loop is 66 frames × 364 B = 24,024 B.

---

## Files

```
oled-scuba-cat/
├── platformio.ini        # board, lib_deps
├── diagram.json          # Wokwi schematic (S3 + SSD1306)
├── wokwi.toml
├── include/
│   ├── secrets.example.h # copy to secrets.h
│   └── cat_frames.h      # 66 frames, 1-bit PROGMEM (24 KB)
├── src/main.cpp          # clock + animation + WiFi/NTP state machine
├── tools/gif_to_frames.py
└── debug/                # preview (preview.png, preview.gif)
```

## Memory (build)

```
RAM:   15.1%  (49,552 / 327,680 bytes)
Flash: 78.1%  (1,024,132 / 1,310,720 bytes)
```

If flash ever gets tight, drop `--fps` to 15 or `--size` to 48.
