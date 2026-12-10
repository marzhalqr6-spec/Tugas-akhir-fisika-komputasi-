# PLTS Bandung Raya - komputasi kesesuaian lahan + bobot AHP

## Menjalankan di VS Code
1. Buka folder ini di VS Code, buka Terminal (Ctrl+`).
2. `pip install -r requirements.txt`
3. `python app.py`  (UI terbuka; Tkinter sudah bawaan Python di Windows/macOS. Di Linux: `sudo apt install python3-tk`)

## Isi
- `plts_core.py` : semua rumus (reklasifikasi 1-10, slope/aspek Horn, AHP power iteration, CI/CR, weighted sum, kelas, log langkah, ukur waktu + memori).
- `app.py`       : UI. Tab 1 nilai faktor lokasi, tab 2 DEM, tab 3 batas kelas, tab 4 PCM, tab 5 hasil, tab 6 grafik, tab 7 langkah perhitungan.
- `test_core.py` : tes otomatis, mencocokkan hasil dengan hitungan manual laporan (S = 8,482 / 3,541 / 5,244; kelas 9 / 3 / 5; konvergen iterasi ke-11).
Tombol "Ekspor" menyimpan Excel, PNG grafik, dan teks langkah perhitungan.

## Struk komputasi (RAM, iterasi, waktu)
`python benchmark_struk.py` menjalankan alur komputasi dalam skala berat (raster 5000x5000 piksel, 300.000 matriks PCM acak,
20.000 run pipeline) dan mencetak "struk": spesifikasi laptop, RAM sistem / proses Python / VS Code (MB dan %), jumlah iterasi AHP,
waktu, CPU, plus data hasil. Disimpan di `hasil_struk/` (txt, json, csv, png). Pakai `--ukuran 2000` bila RAM kecil.
Jalankan dari terminal VS Code supaya RAM VS Code ikut tercatat.
