# Panduan Windows — rcaptcha

Panduan lengkap untuk pengguna Windows yang ingin menjalankan
`rcaptcha` lewat ZIP yang sudah berisi `rcaptcha.exe`. Ditulis
khusus untuk QA non-technical: cukup ikuti langkah-langkahnya.

---

## Daftar isi

1. Cara mengunduh & memasang
2. Setup pertama kali (sekali saja, butuh internet)
3. Inisialisasi project klien
4. Menjalankan deteksi captcha
5. Menjalankan skenario test YAML
6. Melihat audit log
7. Mode adapter (2Captcha / CapMonster)
8. Troubleshooting

---

## 1. Cara mengunduh & memasang

1. Buka halaman release:
   `https://github.com/Pyuuu-dev/rcaptcha/releases`
2. Unduh file `rcaptcha-<versi>-windows.zip` (sekitar 120 MB).
3. Klik kanan ZIP -> **Extract All...** -> pilih folder mana saja
   (misal `C:\Users\Anda\Documents\rcaptcha`).
4. Buka folder hasil ekstrak. Anda akan lihat:

   ```
   rcaptcha\
     BACA-DULU.txt
     rcaptcha.exe
     1-Setup.bat
     2-Inisialisasi-Project.bat
     3-Validasi-Config.bat
     4-Deteksi-Captcha.bat
     5-Jalankan-Test.bat
     6-Lihat-Audit.bat
     scenarios\
     docs\
   ```

5. Buka `BACA-DULU.txt` untuk quick reference.

> **Catatan:** rcaptcha tidak butuh hak admin. Anda bisa extract
> ke `Documents\` atau `Desktop\` tanpa masalah.

---

## 2. Setup pertama kali

Sekali saja per komputer, butuh internet ~215 MB.

**Klik dua kali file `1-Setup.bat`.**

Yang akan terjadi:

```
===============================================
 rcaptcha - Setup Awal
===============================================

Akan mendownload komponen yang dibutuhkan:
  - Chromium browser   (~180 MB)
  - Tesseract OCR      (~48 MB)
  - Indonesian data    (~8 MB)

Total: ~215 MB. Butuh koneksi internet aktif.
```

Tunggu 3-5 menit. Saat selesai, akan muncul `[OK] Setup berhasil`.

Komponen disimpan di `%LOCALAPPDATA%\rcaptcha\`. Tidak perlu re-run
ini di komputer yang sama, kecuali Anda menjalankan
`rcaptcha.exe setup --force` untuk install ulang.

---

## 3. Inisialisasi project klien

Untuk setiap klien atau project, buat satu folder kerja yang berisi
file config-nya sendiri.

### Langkah 1: buat folder kerja

Buat folder baru di mana saja, contoh:
`C:\Users\Anda\Documents\qa-acme`

### Langkah 2: copy folder rcaptcha ke folder kerja

> Lebih simple lagi: extract ZIP rcaptcha langsung di folder kerja
> Anda. Folder `rcaptcha\` dan file project-nya bisa berdampingan.

### Langkah 3: jalankan inisialisasi

Klik dua kali `2-Inisialisasi-Project.bat`. Akan muncul:

```
Masukkan nama klien (contoh: acme-staging): _
```

Ketik nama klien (huruf kecil, pakai dash, tanpa spasi). Tekan
Enter. File `rcaptcha.client.yml` akan dibuat.

### Langkah 4: edit config

Buka `rcaptcha.client.yml` dengan Notepad. Isi defaultnya:

```yaml
client: "acme-staging"
mode: "staging"

allowed_domains:
  - "localhost"
  - "127.0.0.1"
  - "*.acme-staging.local"
```

Edit `allowed_domains` supaya sesuai domain yang akan di-test.
Wildcard `*` boleh dipakai. Contoh:

```yaml
allowed_domains:
  - "staging.acme.com"
  - "*.staging.acme.com"
```

> **Penting:** rcaptcha akan menolak URL yang tidak ada di
> `allowed_domains`. Ini safety net supaya tools tidak bisa
> dipakai di luar scope kontrak.

Simpan file dengan Ctrl+S.

### Langkah 5: validasi

Klik dua kali `3-Validasi-Config.bat`. Kalau valid, muncul tabel
hijau "Config OK".

---

## 4. Menjalankan deteksi captcha

Klik dua kali `4-Deteksi-Captcha.bat`. Masukkan URL halaman yang
mau dicek.

Output contoh:

```
Detected captchas on https://staging.acme.com/login
Type   Selector    Confidence  Metadata
math   #captcha    0.95        {"expression": "7 + 8"}
```

rcaptcha akan membuka Chromium headless di latar belakang,
menganalisis halaman, lalu menutup browser.

---

## 5. Menjalankan skenario test YAML

### Cara 1: drag-and-drop (paling mudah)

1. Buka File Explorer ke folder yang berisi file scenario `.yml`.
2. Drag file scenario tersebut, **jatuhkan di atas icon
   `5-Jalankan-Test.bat`**.
3. rcaptcha akan eksekusi sambil menampilkan progress.

### Cara 2: prompt path

1. Klik dua kali `5-Jalankan-Test.bat`.
2. Saat ditanya, ketik path file scenario.

### Output

- Tabel ringkasan langkah-langkah skenario
- Folder `reports\` berisi:
  - `junit.xml` — bisa dibaca oleh Jenkins/GitLab/GitHub Actions
  - `hasil.json` — JSON ringkas untuk laporan internal

### Contoh skenario

Folder `scenarios\` berisi `puskesmas_smoke.yml`. Drag file ini ke
`5-Jalankan-Test.bat` untuk lihat contoh real.

### Format scenario YAML

```yaml
name: "Login flow"
target: "https://staging.acme.com/login"
timeout_ms: 30000

steps:
  - action: goto
    url: "{{ target }}"
    wait_until: "domcontentloaded"

  - action: detect_captcha
    expect_types: [math]

  - action: fill
    selector: "#email"
    value: "qa@acme.com"

  - action: fill
    selector: "#password"
    value: "TestPass123!"

  - action: solve_captcha

  - action: click
    selector: "button[type=submit]"

  - action: assert_url
    contains: "/dashboard"
```

Action yang didukung: `goto`, `fill`, `click`, `wait_for_selector`,
`wait_ms`, `detect_captcha`, `solve_captcha`, `assert_url`,
`assert_selector`, `screenshot`.

Templating: `{{ target }}` dan `{{ env.NAMA_VAR }}` dari
environment variable Windows.

---

## 6. Melihat audit log

Setiap kali rcaptcha mendeteksi atau menyolve captcha, dia menulis
satu baris ke `rcaptcha-audit.jsonl` di folder kerja Anda.

Klik dua kali `6-Lihat-Audit.bat` untuk lihat ringkasan.

Output ringkasan menampilkan:
- Total event berdasarkan jenis (`detect`, `solve`)
- Total event berdasarkan tipe captcha
- Total event per klien
- Hitungan success vs failure

20 entri terakhir ditampilkan di bawahnya dalam bentuk tabel.

### Filter manual

Buka Command Prompt di folder kerja, jalankan:

```cmd
rcaptcha.exe audit tail --since 1h --client acme-staging
rcaptcha.exe audit tail --event solve --limit 100
rcaptcha.exe audit summary --since 7d
```

---

## 7. Mode adapter (2Captcha / CapMonster)

Untuk skenario E2E yang harus melewati reCAPTCHA / hCaptcha
production dengan izin klien, ganti `mode` di
`rcaptcha.client.yml`:

```yaml
client: "acme-prod-smoke"
mode: "adapter"

allowed_domains:
  - "acme.com"

adapter:
  provider: "2captcha"          # atau "capmonster"
  api_key_env: "TWOCAPTCHA_API_KEY"
  timeout_seconds: 120
```

API key disimpan di environment variable Windows, **bukan di
file config**:

```cmd
setx TWOCAPTCHA_API_KEY "kunci-api-dari-klien"
```

Tutup dan buka ulang Command Prompt setelah `setx`. Cek koneksi:

```cmd
rcaptcha.exe adapter ping
```

Output sehat:
```
Adapter ping — 2captcha
provider     2captcha
balance_usd  9.99
```

Kemudian jalankan scenario seperti biasa via
`5-Jalankan-Test.bat`. Untuk vendor captcha, rcaptcha akan
mengirim challenge ke 2Captcha/CapMonster, menunggu solusi,
lalu inject ke halaman. Math/OCR/slider tetap diselesaikan
secara lokal.

> Dompet 2Captcha/CapMonster dipegang klien. rcaptcha hanya
> klien API. Anda dan klien yang bertanggung jawab atas
> pemakaian saldo dan ketentuan layanan vendor.

---

## 8. Troubleshooting

### "Windows protected your PC"

Saat klik kanan `rcaptcha.exe` -> Run, Windows SmartScreen akan
muncul karena `.exe` belum di-sign secara komersial.

Solusi: klik **More info** -> **Run anyway**.

Ini terjadi sekali. Setelah itu Windows ingat keputusan Anda.

### Antivirus mendelete `rcaptcha.exe`

False positive yang umum untuk aplikasi PyInstaller. Whitelist
folder `rcaptcha\` di antivirus Anda (Defender, McAfee, dll.).

### Setup gagal dengan "network down" / "timeout"

Cek koneksi internet, lalu jalankan ulang `1-Setup.bat`. rcaptcha
akan retry otomatis 3x untuk setiap unduhan. Kalau tetap gagal,
coba jalankan dari jaringan yang lebih stabil.

### "Tesseract installer failed"

Beberapa AV memblokir Inno Setup installer. Workaround:

1. Unduh manual dari `https://github.com/UB-Mannheim/tesseract/releases`
2. Install ke `%LOCALAPPDATA%\rcaptcha\tesseract\`
3. Jalankan ulang `1-Setup.bat` (akan skip Tesseract karena sudah ada)

### "DomainNotAllowedError"

Domain target tidak ada di `allowed_domains`. Edit
`rcaptcha.client.yml`, tambahkan domain tersebut, simpan,
jalankan ulang.

### OCR membaca teks salah

Tesseract kesulitan dengan captcha bertekstur tinggi atau
font-aneh. Pilihan:

- Edit metadata detector untuk pakai mode `digits_only` (perlu
  custom registry — lihat `docs\integration.md`).
- Pakai mode adapter dan delegate ke 2Captcha/CapMonster.

### Slider drag tidak akurat

Atur parameter `x_correction` saat membuat custom registry.
Default `-6` pixel ke kiri.

### CMD menampilkan kotak-kotak (mojibake)

Pastikan font Console pakai `Consolas` atau `Cascadia Mono`.
Klik kanan title bar Command Prompt -> Properties -> Font.

---

## Update ke versi baru

1. Unduh ZIP versi baru.
2. Extract ke folder kosong.
3. Pindahkan `rcaptcha.client.yml`, `rcaptcha-audit.jsonl`, dan
   folder `scenarios\` Anda dari instalasi lama ke folder baru.
4. Folder `%LOCALAPPDATA%\rcaptcha\` (Chromium + Tesseract)
   tidak perlu diubah — rcaptcha versi baru akan tetap pakai itu.

Kalau dependency utama (Chromium / Tesseract version) berubah,
rcaptcha akan minta `setup --force` saat dijalankan.

---

## Dukungan

- Repo: `https://github.com/Pyuuu-dev/rcaptcha`
- Issue tracker: `https://github.com/Pyuuu-dev/rcaptcha/issues`
- Dokumentasi developer (English): `docs\integration.md`
