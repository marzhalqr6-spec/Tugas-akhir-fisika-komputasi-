# -*- coding: utf-8 -*-
"""
plts_core.py  -  Inti komputasi: kesesuaian lahan PLTS Bandung Raya (tahap fisika kebumian)
Semua perhitungan ada di sini sebagai fungsi murni (tanpa tampilan), supaya bisa dites
dan dipakai ulang oleh app.py (UI) maupun skrip lain.

Alur:  nilai mentah -> reklasifikasi 1-10 -> bobot AHP (PCM + vektor eigen) -> weighted sum -> kelas
"""
import time
import tracemalloc
import numpy as np

# ------------------------------------------------------------------ DATA BAWAAN
KRITERIA = ["GHI", "Suhu", "Slope", "Aspek", "Elevasi", "Lahan"]   # urutan baris/kolom PCM

BATAS_DEFAULT = {   # b0..b10, dibaca dari legenda peta ArcMap
    "GHI":     [1181.58, 1421.63, 1470.18, 1516.03, 1561.88, 1607.73, 1656.28, 1707.52, 1756.07, 1804.62, 1869.35],
    "Suhu":    [18.02, 21.26, 22.55, 23.62, 24.68, 25.74, 26.86, 27.98, 28.94, 30.22, 32.30],
    "Slope":   [0.00, 3.69, 7.96, 11.93, 16.20, 20.46, 24.72, 29.27, 34.67, 42.06, 72.46],
    "Elevasi": [106, 391, 585, 759, 923, 1108, 1310, 1506, 1703, 1950, 2605],
}
TIPE = {"GHI": "benefit", "Suhu": "cost", "Slope": "cost", "Elevasi": "cost"}   # cost: skor = 11 - kelas

ASPEK_TABEL = [   # (batas bawah, batas atas, nama, skor)  - belahan bumi selatan: utara terbaik
    (22.5, 67.5, "Timur laut", 8), (67.5, 112.5, "Timur", 6), (112.5, 157.5, "Tenggara", 3),
    (157.5, 202.5, "Selatan", 1), (202.5, 247.5, "Barat daya", 3), (247.5, 292.5, "Barat", 6),
    (292.5, 337.5, "Barat laut", 8),
]
LULC_SKOR = {   # None = dikeluarkan dari analisis (NoData)
    "Lahan Terbuka/Tambang": 10, "Semak Belukar": 9, "Pertanian Lahan Kering": 7,
    "Lahan Terbangun": 5, "Perkebunan": 5, "Sawah": 3, "Hutan Tanaman Khusus": 3,
    "Hutan Hujan/Alami": 1, "Badan Air": None, "Lahan Basah/Tambak": None,
}
PCM_DEFAULT = [   # skala Saaty, urutan: GHI, Suhu, Slope, Aspek, Elevasi, Lahan
    [1, 3, 3, 4, 5, 3],
    [1/3, 1, 1, 2, 3, 1],
    [1/3, 1, 1, 2, 3, 1],
    [1/4, 1/2, 1/2, 1, 2, 1/2],
    [1/5, 1/3, 1/3, 1/2, 1, 1/3],
    [1/3, 1, 1, 2, 3, 1],
]
RI_TABEL = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}
KELAS_KET = ["Sangat tidak sesuai", "Tidak sesuai", "Cenderung tidak sesuai", "Kurang sesuai", "Agak sesuai",
             "Cukup sesuai", "Sesuai", "Cenderung sangat sesuai", "Sangat sesuai", "Amat sangat sesuai"]
LOKASI_DEFAULT = [
    dict(nama="A", elevasi=700, slope=2.0, aspek=10.0, ghi=1750, suhu=24.0, lulc="Semak Belukar"),
    dict(nama="B", elevasi=1800, slope=30.0, aspek=190.0, ghi=1500, suhu=20.0, lulc="Hutan Hujan/Alami"),
    dict(nama="C", elevasi=812, slope=11.98, aspek=226.6, ghi=1600, suhu=26.0, lulc="Perkebunan"),
]
DEM_DEFAULT = [[812, 815, 820], [808, 812, 818], [803, 806, 812]]


# ------------------------------------------------------------------ 1. REKLASIFIKASI
def nomor_kelas(x, batas):
    """k = j bila b[j-1] <= x < b[j], j = 1..10 (nilai di luar rentang dijepit ke kelas 1 / 10)."""
    k = int(np.digitize(x, np.asarray(batas, float)[1:-1])) + 1
    return min(max(k, 1), 10)

def skor_numerik(x, batas, tipe):
    k = nomor_kelas(x, batas)
    return k if tipe == "benefit" else 11 - k

def skor_aspek(derajat):
    """Skor arah lereng. Datar (-1) dan utara = 10."""
    if derajat < 0 or derajat >= 337.5 or derajat < 22.5:
        return 10, ("Datar" if derajat < 0 else "Utara")
    for lo, hi, nama, s in ASPEK_TABEL:
        if lo <= derajat < hi:
            return s, nama

def skor_lulc(nama):
    return LULC_SKOR[nama]          # None -> dikeluarkan

def reklasifikasi(lok, batas):
    """Skor 1-10 keenam faktor untuk satu lokasi (+ nomor kelas & keterangan untuk log)."""
    detail = {}
    for nm, key in (("GHI", "ghi"), ("Suhu", "suhu"), ("Slope", "slope"), ("Elevasi", "elevasi")):
        k = nomor_kelas(lok[key], batas[nm])
        detail[nm] = dict(nilai=lok[key], kelas=k, skor=(k if TIPE[nm] == "benefit" else 11 - k),
                          lo=batas[nm][k - 1], hi=batas[nm][k])
    s, arah = skor_aspek(lok["aspek"])
    detail["Aspek"] = dict(nilai=lok["aspek"], arah=arah, skor=s)
    detail["Lahan"] = dict(nilai=lok["lulc"], skor=skor_lulc(lok["lulc"]))
    return detail


# ------------------------------------------------------------------ 2. SLOPE & ASPEK DARI DEM (Horn)
def slope_aspek_horn(z, dx=30.0, dy=30.0):
    """Beda hingga Horn pada jendela 3x3 (a b c / d e f / g h i), konvensi aspek ArcGIS."""
    z = np.asarray(z, float)
    a, b, c = z[0]; d, e, f = z[1]; g, h, i = z[2]
    dzdx = ((c + 2*f + i) - (a + 2*d + g)) / (8*dx)
    dzdy = ((g + 2*h + i) - (a + 2*b + c)) / (8*dy)
    slope = float(np.degrees(np.arctan(np.hypot(dzdx, dzdy))))
    if dzdx == 0 and dzdy == 0:
        return dict(dzdx=dzdx, dzdy=dzdy, slope=0.0, atan2=0.0, aspek=-1.0)
    th = float(np.degrees(np.arctan2(dzdy, -dzdx)))
    aspek = 90.0 - th if th <= 90.0 else 360.0 - th + 90.0
    return dict(dzdx=float(dzdx), dzdy=float(dzdy), slope=slope, atan2=th, aspek=aspek % 360 if aspek >= 360 else aspek)


# ------------------------------------------------------------------ 3. AHP (PCM -> vektor eigen)
def lengkapi_resiprokal(A):
    """Isi segitiga bawah dengan kebalikan segitiga atas: a_ji = 1 / a_ij."""
    A = np.array(A, float)
    n = A.shape[0]
    for i in range(n):
        A[i, i] = 1.0
        for j in range(i + 1, n):
            A[j, i] = 1.0 / A[i, j]
    return A

def ahp_power(A, tol=1e-10, maks_iter=200):
    """Vektor eigen utama dengan metode pangkat: w(m+1) = A w(m) / sum(A w(m))."""
    A = np.asarray(A, float)
    n = A.shape[0]
    w = np.ones(n) / n
    hist = [w.copy()]
    for it in range(1, maks_iter + 1):
        wn = A @ w
        wn = wn / wn.sum()
        d = np.abs(wn - w).max()
        w = wn
        hist.append(w.copy())
        if d < tol:
            break
    Aw = A @ w
    lam_i = Aw / w
    lam = float(lam_i.mean())
    CI = (lam - n) / (n - 1)
    RI = RI_TABEL.get(n, 1.49)
    CR = CI / RI if RI > 0 else 0.0
    return dict(w=w, hist=np.array(hist), iterasi=it, Aw=Aw, lam_i=lam_i, lam=lam, CI=CI, RI=RI, CR=CR,
                konsisten=CR < 0.1)

def bulatkan_bobot(w, desimal=3):
    """Pembulatan 3 desimal; selisih terhadap 1 dibebankan ke bobot terbesar (seperti di laporan)."""
    r = np.round(w, desimal)
    r[np.argmax(w)] += round(1.0 - r.sum(), desimal)
    return r


# ------------------------------------------------------------------ 4. WEIGHTED SUM
def weighted_sum(skor, bobot):
    return float(sum(b * s for b, s in zip(bobot, skor)))

def kelas_kesesuaian(S, jumlah=10):
    delta = (10 - 1) / jumlah
    return int(min(np.floor((S - 1) / delta) + 1, jumlah))


# ------------------------------------------------------------------ 5. PIPELINE LENGKAP
def hitung(lokasi, batas, A, bulat=True):
    """Jalankan seluruh alur dan ukur waktu + memori komputasi."""
    tracemalloc.start()
    t0 = time.perf_counter()
    A = lengkapi_resiprokal(A)
    ahp = ahp_power(A)
    w = bulatkan_bobot(ahp["w"]) if bulat else ahp["w"]
    hasil = []
    for lok in lokasi:
        det = reklasifikasi(lok, batas)
        skor = [det[k]["skor"] for k in KRITERIA]
        if any(s is None for s in skor):
            hasil.append(dict(lokasi=lok, detail=det, skor=skor, S=None, kelas=None, ket="Dikeluarkan (badan air / lahan basah)"))
            continue
        S = weighted_sum(skor, w)
        k = kelas_kesesuaian(S)
        hasil.append(dict(lokasi=lok, detail=det, skor=skor, S=S, kelas=k, ket=KELAS_KET[k - 1]))
    waktu = time.perf_counter() - t0
    _, puncak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(A=A, ahp=ahp, bobot=w, bobot_mentah=ahp["w"], bulat=bulat, hasil=hasil,
                waktu_ms=waktu * 1000, memori_kb=puncak / 1024)


# ------------------------------------------------------------------ 6. LOG LANGKAH (rumus + substitusi angka)
def _f(x, d=3):
    return f"{x:.{d}f}".replace(".", ",")

def buat_log(res):
    ahp, w = res["ahp"], res["bobot"]
    L = []
    L.append("=== 1. BOBOT AHP (PCM -> vektor eigen, metode pangkat) ===")
    L.append("Rumus : w(m+1) = A w(m) / sum( A w(m) ),  w(0) = 1/n")
    L.append(f"Konvergen pada iterasi ke-{ahp['iterasi']}")
    L.append("")
    L.append("Pemeriksaan tiap faktor:  (Aw)_i = sum_j a_ij w_j ;  lambda_i = (Aw)_i / w_i ;  w_i = (Aw)_i / sum(Aw)")
    for i, nm in enumerate(KRITERIA):
        suku = " + ".join(f"{_f(res['A'][i, j], 3)}({_f(ahp['w'][j], 4)})" for j in range(len(KRITERIA)))
        L.append(f"  {nm:8s}: (Aw) = {suku} = {_f(ahp['Aw'][i], 4)}")
        L.append(f"            lambda = {_f(ahp['Aw'][i], 4)} / {_f(ahp['w'][i], 4)} = {_f(ahp['lam_i'][i], 3)}"
                 f" ;  w = {_f(ahp['Aw'][i], 4)} / {_f(ahp['Aw'].sum(), 3)} = {_f(ahp['w'][i], 4)}  ->  {_f(ahp['w'][i]*100, 1)} %")
    L.append("")
    L.append(f"lambda_maks = rata-rata lambda_i = {_f(ahp['lam'], 3)}")
    L.append(f"CI = (lambda_maks - n)/(n - 1) = ({_f(ahp['lam'], 3)} - {len(KRITERIA)})/{len(KRITERIA)-1} = {_f(ahp['CI'], 4)}")
    L.append(f"CR = CI / RI = {_f(ahp['CI'], 4)} / {_f(ahp['RI'], 2)} = {_f(ahp['CR'], 4)}  ->  "
             + ("konsisten (CR < 0,1)" if ahp["konsisten"] else "TIDAK konsisten (CR >= 0,1), perbaiki PCM"))
    if res["bulat"]:
        L.append("Bobot dibulatkan 3 desimal (selisih ke bobot terbesar): " +
                 ", ".join(f"{n}={_f(v, 3)}" for n, v in zip(KRITERIA, w)))
    L.append("")
    L.append("=== 2. REKLASIFIKASI 1-10 DAN WEIGHTED SUM ===")
    L.append("Kelas k: b[j-1] <= x < b[j] ;  benefit: R = k ;  cost: R = 11 - k ;  S = sum(w_i R_i) ;  kelas = floor((S-1)/0,9) + 1")
    for h in res["hasil"]:
        lok, det = h["lokasi"], h["detail"]
        L.append("")
        L.append(f"Lokasi {lok['nama']}")
        for nm in ("GHI", "Suhu", "Slope", "Elevasi"):
            d = det[nm]
            rumus = f"R = k = {d['skor']}" if TIPE[nm] == "benefit" else f"R = 11 - {d['kelas']} = {d['skor']}"
            L.append(f"  {nm:8s}: x = {_f(d['nilai'], 2)} ; {_f(d['lo'], 2)} <= x < {_f(d['hi'], 2)} -> k = {d['kelas']} ; {rumus}")
        L.append(f"  Aspek   : {_f(det['Aspek']['nilai'], 1)} derajat, arah {det['Aspek']['arah']} -> R = {det['Aspek']['skor']}")
        L.append(f"  Lahan   : {det['Lahan']['nilai']} -> R = {det['Lahan']['skor']}")
        if h["S"] is None:
            L.append("  Dikeluarkan dari analisis.")
            continue
        suku = " + ".join(f"{_f(b, 3)}({s})" for b, s in zip(w, h["skor"]))
        prod = [b * s for b, s in zip(w, h["skor"])]
        L.append(f"  S = {suku}")
        L.append(f"    = {' + '.join(_f(p, 3) for p in prod)} = {_f(h['S'], 3)}")
        L.append(f"  k = floor(({_f(h['S'], 3)} - 1)/0,9) + 1 = floor({_f((h['S']-1)/0.9, 3)}) + 1 = {h['kelas']}  ({h['ket']})")
    L.append("")
    L.append(f"Waktu komputasi {_f(res['waktu_ms'], 2)} ms ; memori puncak {_f(res['memori_kb'], 1)} KB")
    return "\n".join(L)
