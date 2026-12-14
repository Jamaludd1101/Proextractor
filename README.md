# Pro Extractor 📦

**Pro Extractor** 
Software ekstrak file sederhana tapi powerfull

---

## ✨ Fitur Utama

* **Integrasi Menu Klik Kanan Windows:**
  * **Buka dengan Pro Extractor:** Membuka berkas arsip langsung ke dalam antarmuka utama.
  * **Ekstrak di sini:** Ekstraksi instan di lokasi file berada disertai progress bar.
  * **Ekstrak ke folder...:** Dialog interaktif untuk memilih folder tujuan, folder favorit, dan mengelola daftar file.
  * **Ekstrak & Hapus Opsional:** Pilihan otomatis menghapus arsip ke Recycle Bin atau secara Permanen setelah sukses diekstrak.
* **Fitur Anti-Jendela Ganda (Single-Instance):** Memblok beberapa file sekaligus tidak akan membuka banyak jendela aplikasi berulang.
* **Manajemen Berkas:** Fitur Tambah / Hapus berkas pada daftar antarmuka sebelum diekstrak.
* **Multi-Format:** Mendukung format `.zip`, `.rar`, `.7z`, `.tar`, `.gz`, `.bz2`, `.xz`, dan `.tgz`.

---

## 🛠️ Prasyarat & Instalasi

### 1. Kebutuhan Sistem
* Windows 10 / 11
* Python 3.9 atau yang lebih baru

### 2. Instalasi Dependensi
Clone repository ini dan pasang library yang dibutuhkan:

```bash
git clone https://github.com
cd ProExtractor
pip install -r requirements.txt
```

### 3. Menjalankan Aplikasi (Mode Pengembangan)
Jalankan perintah berikut dari direktori utama proyek:

```bash
python main.py
```

---

## 📦 Build ke `.exe` & Installer

### 1. Build Aplikasi dengan PyInstaller
Pastikan **PyInstaller** sudah terpasang (`pip install pyinstaller`), lalu jalankan perintah berikut untuk mengompilasi aplikasi beserta folder dependensi `bin` (`7z.exe`, `7z.dll`, `UnRAR.exe`):

```bash
pyinstaller --noconfirm --onedir --windowed --name "ProExtractor" --add-data "bin;bin" main.py
```
Hasil kompilasi akan tersimpan di dalam folder `dist\ProExtractor\`.

### 2. Membuat Installer dengan Inno Setup
1. Buka file konfigurasi script Inno Setup (`.iss`) menggunakan **Inno Setup Compiler**.
2. Pastikan direktori sumber pada bagian `[Files]` sudah mengarah ke folder `dist\ProExtractor\`.
3. Tekan **Ctrl + F9** (atau klik **Build > Compile**) untuk menghasilkan file `ProExtractor_Setup.exe` di dalam folder `Output\`.
