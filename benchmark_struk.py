# -*- coding: utf-8 -*-
"""
benchmark_struk.py  -  "Struk belanja" komputasi PLTS Bandung Raya

Menjalankan alur komputasi di plts_core.py dalam skala berat, sambil mencatat:
  - spesifikasi laptop (CPU, RAM, OS, Python, NumPy)
  - RAM sistem (% terpakai), RAM proses Python (MB dan % dari total), RAM VS Code (jika terdeteksi)
  - waktu, jumlah iterasi AHP, jumlah piksel diproses, CPU per tahap
Hasilnya dicetak sebagai struk dan disimpan ke folder hasil_struk/ (txt, json, csv, png).

Cara pakai (di terminal VS Code):
    pip install -r requirements.txt
    python benchmark_struk.py                 # beban bawaan (agak berat)
    python benchmark_struk.py --ukuran 2000   # lebih ringan bila RAM kecil
    python benchmark_struk.py --ukuran 7000   # lebih berat (butuh RAM >= 16 GB)

Tips: buka VS Code dan jalankan dari terminal VS Code supaya RAM VS Code ikut tercatat.
"""
import argparse
import csv
import datetime
import gc
import json
import os
import platform
import subprocess
import sys
import threading
import time

import numpy as np

try:
    import psutil
except ImportError:
    sys.exit("Butuh paket psutil untuk mengukur RAM.  Jalankan:  pip install psutil")

import plts_core as core

LEBAR = 78
PIKSEL_M = 30.0  # resolusi DEM (m)


# ------------------------------------------------------------------ FORMAT ANGKA (gaya Indonesia)
def fm(x, d=2):
    """12345.678 -> 12.345,68"""
    s = f"{x:,.{d}f}"
    return s.replace(",", "#").replace(".", ",").replace("#", ".")


def mb(b):
    return b / 1024 ** 2


# ------------------------------------------------------------------ SPESIFIKASI MESIN
def nama_cpu():
    try:
        if sys.platform.startswith("win"):
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        if sys.platform == "darwin":
            return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for baris in f:
                if baris.lower().startswith("model name"):
                    return baris.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "tidak terdeteksi"


def spesifikasi():
    vm = psutil.virtual_memory()
    frek = None
    try:
        fr = psutil.cpu_freq()
        frek = fr.max or fr.current if fr else None
    except Exception:
        pass
    return dict(
        os=f"{platform.system()} {platform.release()} ({platform.machine()})",
        cpu=nama_cpu(),
        core_fisik=psutil.cpu_count(logical=False),
        core_logis=psutil.cpu_count(logical=True),
        frekuensi_mhz=frek,
        ram_total_gb=vm.total / 1024 ** 3,
        python=platform.python_version(),
        numpy=np.__version__,
    )


# ------------------------------------------------------------------ RAM VS CODE
def ram_vscode():
    """Jumlah RSS semua proses VS Code (nama proses diawali 'code') dan banyak prosesnya."""
    total, n = 0, 0
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            nm = (p.info["name"] or "").lower()
            if nm.startswith("code") and p.info["memory_info"]:
                total += p.info["memory_info"].rss
                n += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return total, n


# ------------------------------------------------------------------ PENCATAT (sampler latar belakang)
class Pencatat(threading.Thread):
    """Mencuplik RAM proses, RAM sistem, CPU sistem, RAM VS Code setiap `selang` detik."""

    def __init__(self, selang=0.05):
        super().__init__(daemon=True)
        self.selang = selang
        self.proc = psutil.Process()
        self.sampel = []          # (t, rss_byte, ram_sistem_persen, ram_sistem_byte, cpu_sistem_persen, vscode_byte)
        self._henti = threading.Event()
        self._vs = 0
        self._ke = 0
        self.t0 = time.perf_counter()

    def jepret(self, cpu=0.0):
        vm = psutil.virtual_memory()
        s = (time.perf_counter() - self.t0, self.proc.memory_info().rss, vm.percent, vm.total - vm.available,
             cpu, self._vs)
        self.sampel.append(s)
        return s

    def run(self):
        psutil.cpu_percent(None)
        while not self._henti.is_set():
            if self._ke % 10 == 0:               # proses VS Code dicek lebih jarang (mahal)
                try:
                    self._vs, _ = ram_vscode()
                except Exception:
                    pass
            self._ke += 1
            self.jepret(psutil.cpu_percent(None))
            self._henti.wait(self.selang)

    def berhenti(self):
        self._henti.set()
        self.join(timeout=2)

    def jendela(self, ta, tb):
        return [s for s in self.sampel if ta <= s[0] <= tb]


# ------------------------------------------------------------------ BEBAN KERJA
def beban_pipeline(ulang):
    """hitung() penuh (reklasifikasi + AHP + weighted sum 3 lokasi) diulang `ulang` kali."""
    total_iter = 0
    res = None
    for _ in range(ulang):
        res = core.hitung(core.LOKASI_DEFAULT, core.BATAS_DEFAULT, core.PCM_DEFAULT, bulat=True)
        total_iter += res["ahp"]["iterasi"]
    a = res["ahp"]
    info = dict(
        iterasi_per_ahp=a["iterasi"], total_iterasi_ahp=total_iter, lambda_maks=a["lam"], CI=a["CI"], CR=a["CR"],
        bobot={n: float(v) for n, v in zip(core.KRITERIA, res["bobot"])},
        hasil_lokasi=[dict(nama=h["lokasi"]["nama"], S=h["S"], kelas=h["kelas"], ket=h["ket"]) for h in res["hasil"]],
        waktu_1x_ms=res["waktu_ms"], memori_python_1x_kb=res["memori_kb"],
    )
    return ulang, "run hitung()", info


def beban_monte_carlo(N, sigma=0.25, tol=1e-10, maks=200, seed=42):
    """N matriks PCM yang diganggu acak, bobot AHP dicari serentak dengan metode pangkat."""
    rng = np.random.default_rng(seed)
    A0 = core.lengkapi_resiprokal(core.PCM_DEFAULT)
    n = A0.shape[0]
    iu = np.triu_indices(n, 1)
    atas = np.clip(A0[iu] * np.exp(rng.normal(0, sigma, (N, len(iu[0])))), 1 / 9, 9)
    A = np.ones((N, n, n))
    A[:, iu[0], iu[1]] = atas
    A[:, iu[1], iu[0]] = 1.0 / atas
    del atas
    w = np.full((N, n), 1.0 / n)
    iterasi = np.full(N, maks, dtype=np.int32)
    aktif = np.ones(N, bool)
    for it in range(1, maks + 1):
        wn = (A @ w[:, :, None])[:, :, 0]
        wn /= wn.sum(axis=1, keepdims=True)
        d = np.abs(wn - w).max(axis=1)
        w = wn
        baru = aktif & (d < tol)
        iterasi[baru] = it
        aktif &= ~baru
        if not aktif.any():
            break
    Aw = (A @ w[:, :, None])[:, :, 0]
    lam = (Aw / w).mean(axis=1)
    CI = (lam - n) / (n - 1)
    CR = CI / core.RI_TABEL[n]
    info = dict(
        N=N, sigma=sigma, iterasi_rata2=float(iterasi.mean()), iterasi_min=int(iterasi.min()),
        iterasi_maks=int(iterasi.max()), total_iterasi_ahp=int(iterasi.sum()),
        CR_rata2=float(CR.mean()), persen_konsisten=float((CR < 0.1).mean() * 100),
        bobot_rata2={nm: float(v) for nm, v in zip(core.KRITERIA, w.mean(axis=0))},
        bobot_std={nm: float(v) for nm, v in zip(core.KRITERIA, w.std(axis=0))},
    )
    return N, "matriks PCM", info


class Raster:
    """Raster sintetis n x n (30 m/piksel) mirip data Bandung Raya; diisi bertahap oleh tiap tahap."""

    def __init__(self, n, seed=1):
        self.n = n
        self.rng = np.random.default_rng(seed)
        self.bobot = core.bulatkan_bobot(core.ahp_power(core.lengkapi_resiprokal(core.PCM_DEFAULT))["w"])


def r_bangun(R):
    n, rng = R.n, R.rng
    x = np.linspace(0, 1, n)
    y = np.linspace(0, 1, n)
    z = (1300.0 + 600.0 * np.sin(2 * np.pi * 3 * x)[None, :] * np.cos(2 * np.pi * 2 * y)[:, None]
         + 400.0 * np.sin(2 * np.pi * 7 * y)[:, None]
         + 250.0 * np.sin(2 * np.pi * 25 * x)[None, :] * np.sin(2 * np.pi * 20 * y)[:, None])
    z += rng.normal(0, 3.0, (n, n))
    R.z = np.clip(z, 106, 2605)
    del z
    R.ghi = (1500 + 250 * np.sin(2 * np.pi * 2 * x)[None, :] + rng.normal(0, 30, (n, n))).astype(np.float32)
    R.suhu = (28.5 - 0.0065 * (R.z - 700) + rng.normal(0, 0.4, (n, n))).astype(np.float32)
    p = np.array([0.04, 0.12, 0.10, 0.14, 0.14, 0.14, 0.08, 0.20, 0.02, 0.02])
    R.lulc = rng.choice(10, size=(n, n), p=p).astype(np.int8)
    return n * n, "piksel dibangkitkan", dict(ukuran=f"{n} x {n}", luas_km2=n * n * PIKSEL_M ** 2 / 1e6)


def r_horn(R):
    z = R.z
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * PIKSEL_M)
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * PIKSEL_M)
    R.slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    th = np.degrees(np.arctan2(dzdy, -dzdx))
    asp = np.where(th <= 90.0, 90.0 - th, 450.0 - th)
    asp = np.where(asp >= 360.0, asp - 360.0, asp)
    R.aspek = np.where((dzdx == 0) & (dzdy == 0), -1.0, asp)
    R.slope = np.where((dzdx == 0) & (dzdy == 0), 0.0, R.slope)
    m = (R.n - 2) ** 2
    return m, "jendela Horn 3x3", dict(slope_rata2=float(R.slope.mean()), slope_maks=float(R.slope.max()))


def _kelas(x, batas):
    return np.clip(np.digitize(x, np.asarray(batas, float)[1:-1]) + 1, 1, 10).astype(np.int8)


def r_reklas(R):
    sl = (slice(1, -1), slice(1, -1))
    B = core.BATAS_DEFAULT
    R.skor = {}
    R.skor["GHI"] = _kelas(R.ghi[sl], B["GHI"])
    R.skor["Suhu"] = (11 - _kelas(R.suhu[sl], B["Suhu"])).astype(np.int8)
    R.skor["Slope"] = (11 - _kelas(R.slope, B["Slope"])).astype(np.int8)
    R.skor["Elevasi"] = (11 - _kelas(R.z[sl], B["Elevasi"])).astype(np.int8)
    tepi = [t[0] for t in core.ASPEK_TABEL] + [core.ASPEK_TABEL[-1][1]]
    lut_aspek = np.array([10] + [t[3] for t in core.ASPEK_TABEL] + [10], dtype=np.int8)
    R.skor["Aspek"] = lut_aspek[np.digitize(R.aspek, tepi)]
    nama = list(core.LULC_SKOR)
    lut_lulc = np.array([core.LULC_SKOR[k] or 0 for k in nama], dtype=np.int8)   # 0 = NoData
    R.skor["Lahan"] = lut_lulc[R.lulc[sl]]
    m = (R.n - 2) ** 2
    return m * 6, "piksel x faktor", dict(faktor=core.KRITERIA)


def r_weighted(R):
    S = np.zeros_like(R.slope)
    for w, nm in zip(R.bobot, core.KRITERIA):
        S += w * R.skor[nm]
    kelas = np.clip(np.floor((S - 1) / 0.9) + 1, 1, 10).astype(np.int8)
    nodata = R.skor["Lahan"] == 0
    kelas[nodata] = 0
    R.S, R.kelas, R.nodata = S, kelas, nodata
    cnt = np.bincount(kelas.ravel(), minlength=11)
    km2 = PIKSEL_M ** 2 / 1e6
    dist = [dict(kelas=k, ket=core.KELAS_KET[k - 1], piksel=int(cnt[k]), luas_km2=float(cnt[k] * km2),
                 persen=float(cnt[k] / kelas.size * 100)) for k in range(1, 11)]
    info = dict(nodata_piksel=int(cnt[0]), nodata_persen=float(cnt[0] / kelas.size * 100), distribusi=dist,
                S_rata2=float(S[~nodata].mean()))
    return int(kelas.size), "piksel dihitung S", info


def r_validasi(R, jumlah=100):
    """Cocokkan hasil vektor dengan fungsi satu-satu di plts_core (bukti hasilnya benar)."""
    rng = np.random.default_rng(7)
    nama = list(core.LULC_SKOR)
    cocok = 0
    lompat = 0
    for _ in range(jumlah):
        i, j = rng.integers(1, R.n - 1, 2)          # posisi di raster penuh
        if core.LULC_SKOR[nama[R.lulc[i, j]]] is None:
            lompat += 1
            continue
        h = core.slope_aspek_horn(R.z[i - 1:i + 2, j - 1:j + 2], PIKSEL_M, PIKSEL_M)
        lok = dict(nama="v", elevasi=float(R.z[i, j]), slope=h["slope"], aspek=h["aspek"], ghi=float(R.ghi[i, j]),
                   suhu=float(R.suhu[i, j]), lulc=nama[R.lulc[i, j]])
        det = core.reklasifikasi(lok, core.BATAS_DEFAULT)
        S = core.weighted_sum([det[k]["skor"] for k in core.KRITERIA], R.bobot)
        k_core = core.kelas_kesesuaian(S)
        if k_core == R.kelas[i - 1, j - 1] and abs(h["slope"] - R.slope[i - 1, j - 1]) < 1e-6:
            cocok += 1
    return jumlah - lompat, "piksel diuji silang", dict(cocok=cocok, diuji=jumlah - lompat)


# ------------------------------------------------------------------ STRUK
def garis(ch="-"):
    return ch * LEBAR


def tengah(t):
    return t.center(LEBAR)


def buat_struk(meta, spek, awal, tahap, ring, data):
    L = []
    L.append(garis("="))
    L.append(tengah("STRUK KOMPUTASI"))
    L.append(tengah("PLTS Bandung Raya - Kesesuaian Lahan + AHP"))
    L.append(garis("="))
    L.append(f"Tanggal / waktu : {meta['waktu']}")
    L.append(f"Beban           : raster {meta['ukuran']} x {meta['ukuran']} piksel, {fm(meta['mc'], 0)} matriks PCM acak,"
             f" {fm(meta['ulang'], 0)} run pipeline")
    L.append(garis())
    L.append("SPESIFIKASI LAPTOP")
    L.append(f"  Sistem operasi : {spek['os']}")
    L.append(f"  Prosesor       : {spek['cpu']}")
    fr = f", maks {fm(spek['frekuensi_mhz'], 0)} MHz" if spek["frekuensi_mhz"] else ""
    L.append(f"  Core           : {spek['core_fisik']} fisik / {spek['core_logis']} logis{fr}")
    L.append(f"  RAM total      : {fm(spek['ram_total_gb'], 2)} GB")
    L.append(f"  Python / NumPy : {spek['python']} / {spek['numpy']}")
    L.append(garis())
    L.append("KONDISI AWAL (sebelum program dijalankan)")
    L.append(f"  RAM sistem terpakai : {fm(awal['ram_sistem_gb'], 2)} GB ({fm(awal['ram_sistem_persen'], 1)} %)")
    if awal["vscode_proses"]:
        L.append(f"  RAM VS Code         : {fm(mb(awal['vscode_byte']), 0)} MB ({awal['vscode_proses']} proses)"
                 f" = {fm(awal['vscode_byte'] / spek['ram_total_gb'] / 1024 ** 3 * 100, 2)} % dari RAM total")
    else:
        L.append("  RAM VS Code         : tidak terdeteksi (VS Code tidak berjalan)")
    L.append(f"  RAM proses Python   : {fm(mb(awal['rss_byte']), 1)} MB")
    L.append(garis())
    L.append("RINCIAN (tiap baris = satu tahap)")
    L.append(f"{'No':<3}{'Tahap':<30}{'Jumlah':>12}{'Waktu(s)':>10}{'RAM puncak':>12}{'%RAM':>7}{'CPU%':>7}")
    L.append(f"{'':<3}{'':<30}{'':>12}{'':>10}{'proses(MB)':>12}{'total':>7}{'':>7}")
    L.append(garis("-"))
    for k, t in enumerate(tahap, 1):
        L.append(f"{k:<3}{t['nama']:<30}{fm(t['jumlah'], 0):>12}{fm(t['waktu_s'], 2):>10}"
                 f"{fm(mb(t['rss_puncak']), 0):>12}{fm(t['rss_puncak'] / (spek['ram_total_gb'] * 1024 ** 3) * 100, 1):>7}"
                 f"{fm(t['cpu_persen'], 0):>7}")
        L.append(f"{'':<3}{'  satuan: ' + t['satuan']:<30}")
    L.append(garis("-"))
    L.append("TOTAL")
    L.append(f"  Waktu komputasi total        : {fm(ring['waktu_total_s'], 2)} detik")
    L.append(f"  Iterasi AHP (metode pangkat) : {fm(ring['iterasi_ahp_total'], 0)} iterasi"
             f"  (1 run = {data['pipeline']['iterasi_per_ahp']} iterasi sampai konvergen)")
    L.append(f"  Piksel diproses              : {fm(ring['piksel'], 0)} piksel ({fm(ring['luas_km2'], 0)} km2)")
    L.append(f"  RAM proses Python, puncak    : {fm(mb(ring['rss_puncak']), 1)} MB"
             f" = {fm(ring['rss_puncak_persen'], 2)} % dari RAM total")
    L.append(f"  RAM sistem, puncak           : {fm(ring['sistem_puncak_persen'], 1)} %"
             f"  (awal {fm(awal['ram_sistem_persen'], 1)} %, naik {fm(ring['sistem_puncak_persen'] - awal['ram_sistem_persen'], 1)} poin)")
    if ring["vscode_puncak"]:
        L.append(f"  RAM VS Code, puncak          : {fm(mb(ring['vscode_puncak']), 0)} MB"
                 f" = {fm(ring['vscode_puncak'] / (spek['ram_total_gb'] * 1024 ** 3) * 100, 2)} % dari RAM total")
    else:
        L.append("  RAM VS Code                  : tidak terdeteksi")
    L.append(f"  Beban CPU sistem             : rata-rata {fm(ring['cpu_rata'], 0)} %, puncak {fm(ring['cpu_puncak'], 0)} %")
    L.append(f"  Pemakaian memori x waktu     : {fm(ring['mb_detik'], 0)} MB.detik (RAM proses diintegralkan terhadap waktu)")
    L.append(garis())
    L.append("DATA HASIL (bukti program berjalan benar)")
    p = data["pipeline"]
    L.append(f"  AHP kasus studi : konvergen iterasi ke-{p['iterasi_per_ahp']}, lambda maks = {fm(p['lambda_maks'], 3)},"
             f" CI = {fm(p['CI'], 4)}, CR = {fm(p['CR'], 4)} ({'konsisten' if p['CR'] < 0.1 else 'TIDAK konsisten'})")
    L.append("  Bobot           : " + ", ".join(f"{k} {fm(v, 3)}" for k, v in p["bobot"].items()))
    L.append("  Lokasi A/B/C    : " + "; ".join(f"{h['nama']}: S={fm(h['S'], 3)} kelas {h['kelas']}" for h in p["hasil_lokasi"]))
    L.append(f"  1 run hitung()  : {fm(p['waktu_1x_ms'], 2)} ms, memori Python puncak {fm(p['memori_python_1x_kb'], 1)} KB (tracemalloc)")
    m = data["monte_carlo"]
    L.append(f"  Monte Carlo PCM : {fm(m['N'], 0)} matriks, iterasi rata-rata {fm(m['iterasi_rata2'], 1)}"
             f" (min {m['iterasi_min']}, maks {m['iterasi_maks']}), CR rata-rata {fm(m['CR_rata2'], 4)},"
             f" {fm(m['persen_konsisten'], 1)} % konsisten")
    L.append("  Bobot rata-rata : " + ", ".join(f"{k} {fm(v, 3)}" for k, v in m["bobot_rata2"].items()))
    v = data["validasi"]
    L.append(f"  Uji silang      : {v['cocok']} dari {v['diuji']} piksel acak sama persis dengan plts_core (fungsi satu-satu)")
    w = data["weighted"]
    L.append(f"  Peta kelas      : NoData (badan air/tambak) {fm(w['nodata_persen'], 1)} % ; S rata-rata {fm(w['S_rata2'], 3)}")
    L.append(f"    {'Kelas':<6}{'Keterangan':<26}{'Piksel':>14}{'Luas (km2)':>14}{'%':>8}")
    for d in w["distribusi"]:
        L.append(f"    {d['kelas']:<6}{d['ket']:<26}{fm(d['piksel'], 0):>14}{fm(d['luas_km2'], 1):>14}{fm(d['persen'], 2):>8}")
    L.append(garis())
    L.append("KALIMAT SIAP PAKAI UNTUK LAPORAN")
    kal = (f"Komputasi dijalankan di VS Code pada laptop {spek['cpu']} ({spek['core_fisik']} core fisik, "
           f"{spek['core_logis']} thread, RAM {fm(spek['ram_total_gb'], 1)} GB, {spek['os']}) dengan Python "
           f"{spek['python']} dan NumPy {spek['numpy']}. Untuk raster {meta['ukuran']} x {meta['ukuran']} piksel "
           f"({fm(ring['piksel'], 0)} piksel) dan {fm(meta['mc'], 0)} matriks PCM, total waktu komputasi "
           f"{fm(ring['waktu_total_s'], 1)} detik dengan {fm(ring['iterasi_ahp_total'], 0)} iterasi AHP (kasus studi "
           f"konvergen pada iterasi ke-{p['iterasi_per_ahp']}). RAM proses Python mencapai puncak "
           f"{fm(mb(ring['rss_puncak']), 0)} MB ({fm(ring['rss_puncak_persen'], 1)} % dari RAM total) dan RAM sistem "
           f"naik dari {fm(awal['ram_sistem_persen'], 1)} % menjadi {fm(ring['sistem_puncak_persen'], 1)} %"
           + (f"; RAM VS Code {fm(mb(ring['vscode_puncak']), 0)} MB." if ring["vscode_puncak"] else "."))
    import textwrap
    L.extend(textwrap.wrap(kal, LEBAR - 2, initial_indent="  ", subsequent_indent="  "))
    L.append(garis("="))
    L.append(tengah("TERIMA KASIH - SEMOGA RAM-NYA SELAMAT"))
    L.append(garis("="))
    return "\n".join(L)


def gambar(path, sampel, tahap, spek):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return False
    t = [s[0] for s in sampel]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    a1.plot(t, [s[2] for s in sampel], label="RAM sistem (%)", color="#c0392b")
    a1.plot(t, [s[1] / (spek["ram_total_gb"] * 1024 ** 3) * 100 for s in sampel], label="RAM proses Python (% dari total)",
            color="#2980b9")
    a1.set_ylabel("% RAM")
    a1.legend(loc="upper left")
    a1.grid(alpha=.3)
    a2.plot(t, [s[4] for s in sampel], color="#27ae60", label="CPU sistem (%)")
    a2.set_ylabel("% CPU")
    a2.set_xlabel("Waktu (detik)")
    a2.legend(loc="upper left")
    a2.grid(alpha=.3)
    warna = ["#f6e58d", "#dff9fb", "#ffbe76", "#c7ecee", "#badc58", "#f9ca24"]
    for k, td in enumerate(tahap):
        for a in (a1, a2):
            a.axvspan(td["t_awal"], td["t_akhir"], color=warna[k % len(warna)], alpha=.35)
        a1.text((td["t_awal"] + td["t_akhir"]) / 2, a1.get_ylim()[1] * .97, str(k + 1), ha="center", va="top", fontsize=9)
    a1.set_title("Pemakaian RAM dan CPU selama komputasi (nomor = tahap di struk)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return True


# ------------------------------------------------------------------ UTAMA
def main():
    ap = argparse.ArgumentParser(description="Struk komputasi PLTS Bandung Raya")
    ap.add_argument("--ukuran", type=int, default=5000, help="sisi raster (piksel), bawaan 5000 = 25 juta piksel")
    ap.add_argument("--mc", type=int, default=300000, help="jumlah matriks PCM acak (Monte Carlo AHP)")
    ap.add_argument("--ulang", type=int, default=20000, help="berapa kali hitung() penuh diulang")
    ap.add_argument("--keluar", default="hasil_struk", help="folder keluaran")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    # batasi ukuran raster bila RAM yang tersedia tidak cukup (perkiraan ~130 byte per piksel)
    tersedia = psutil.virtual_memory().available
    maks_n = int((0.6 * tersedia / 130) ** 0.5)
    if args.ukuran > maks_n:
        print(f"[peringatan] RAM tersedia {fm(tersedia / 1024 ** 3, 1)} GB tidak cukup untuk {args.ukuran} x {args.ukuran};"
              f" ukuran diturunkan menjadi {maks_n}.")
        args.ukuran = maks_n

    os.makedirs(args.keluar, exist_ok=True)
    cap = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    spek = spesifikasi()
    gc.collect()
    time.sleep(0.5)
    vm = psutil.virtual_memory()
    vs_b, vs_n = ram_vscode()
    proc = psutil.Process()
    awal = dict(ram_sistem_gb=(vm.total - vm.available) / 1024 ** 3, ram_sistem_persen=vm.percent,
                vscode_byte=vs_b, vscode_proses=vs_n, rss_byte=proc.memory_info().rss)

    print("Menjalankan komputasi, mohon tunggu ... (jangan tutup VS Code)\n")
    pc = Pencatat()
    pc.start()
    R = Raster(args.ukuran)
    data = {}
    tahap = []

    daftar = [
        ("Pipeline hitung() berulang", lambda: beban_pipeline(args.ulang), "pipeline"),
        ("Monte Carlo AHP (PCM acak)", lambda: beban_monte_carlo(args.mc), "monte_carlo"),
        ("Bangun raster DEM/GHI/Suhu/LULC", lambda: r_bangun(R), "raster"),
        ("Slope & aspek Horn (raster)", lambda: r_horn(R), "horn"),
        ("Reklasifikasi 1-10 (6 faktor)", lambda: r_reklas(R), "reklas"),
        ("Weighted sum + kelas", lambda: r_weighted(R), "weighted"),
        ("Uji silang vs plts_core", lambda: r_validasi(R), "validasi"),
    ]
    for nama, fn, kunci in daftar:
        gc.collect()
        c0, t0 = proc.cpu_times(), time.perf_counter()
        pc.jepret()
        jumlah, satuan, info = fn()
        t1, c1 = time.perf_counter(), proc.cpu_times()
        pc.jepret()
        ta, tb = t0 - pc.t0, t1 - pc.t0
        w = pc.jendela(ta, tb)
        waktu = t1 - t0
        cpu_s = (c1.user - c0.user) + (c1.system - c0.system)
        tahap.append(dict(nama=nama, jumlah=jumlah, satuan=satuan, waktu_s=waktu, rss_puncak=max(s[1] for s in w),
                          sistem_puncak_persen=max(s[2] for s in w),
                          cpu_persen=cpu_s / waktu / spek["core_logis"] * 100, t_awal=ta, t_akhir=tb))
        data[kunci] = info
        print(f"  [{len(tahap)}/{len(daftar)}] {nama:<34} {fm(waktu, 2):>9} s   RAM proses puncak {fm(mb(tahap[-1]['rss_puncak']), 0)} MB")
    time.sleep(0.3)
    pc.jepret()
    pc.berhenti()

    # ringkasan total
    s = pc.sampel
    waktu_total = sum(t["waktu_s"] for t in tahap)
    mb_detik = sum(mb(s[k][1]) * (s[k + 1][0] - s[k][0]) for k in range(len(s) - 1))
    puncak_resmi = max(x[1] for x in s)
    try:
        mi = psutil.Process().memory_info()
        puncak_resmi = max(puncak_resmi, getattr(mi, "peak_wset", 0))     # Windows: puncak sebenarnya
    except Exception:
        pass
    try:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        puncak_resmi = max(puncak_resmi, r * (1 if sys.platform == "darwin" else 1024))
    except Exception:
        pass
    total_b = spek["ram_total_gb"] * 1024 ** 3
    ring = dict(
        waktu_total_s=waktu_total,
        iterasi_ahp_total=data["pipeline"]["total_iterasi_ahp"] + data["monte_carlo"]["total_iterasi_ahp"],
        piksel=args.ukuran ** 2, luas_km2=args.ukuran ** 2 * PIKSEL_M ** 2 / 1e6,
        rss_puncak=puncak_resmi, rss_puncak_persen=puncak_resmi / total_b * 100,
        sistem_puncak_persen=max(x[2] for x in s), vscode_puncak=max(x[5] for x in s),
        cpu_rata=float(np.mean([x[4] for x in s if x[4] > 0] or [0])), cpu_puncak=max(x[4] for x in s),
        mb_detik=mb_detik,
    )
    meta = dict(waktu=datetime.datetime.now().strftime("%d-%m-%Y %H:%M:%S"), ukuran=args.ukuran, mc=args.mc, ulang=args.ulang)
    teks = buat_struk(meta, spek, awal, tahap, ring, data)
    print("\n" + teks)

    dasar = os.path.join(args.keluar, f"struk_{cap}")
    with open(dasar + ".txt", "w", encoding="utf-8") as f:
        f.write(teks + "\n")
    with open(dasar + ".json", "w", encoding="utf-8") as f:
        json.dump(dict(meta=meta, spesifikasi=spek, awal=awal, tahap=tahap, ringkasan=ring, data=data), f,
                  indent=2, ensure_ascii=False, default=float)
    with open(dasar + "_sampel.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["detik", "ram_proses_mb", "ram_sistem_persen", "ram_sistem_mb", "cpu_sistem_persen", "ram_vscode_mb"])
        for x in s:
            wr.writerow([f"{x[0]:.3f}", f"{mb(x[1]):.1f}", x[2], f"{mb(x[3]):.0f}", x[4], f"{mb(x[5]):.0f}"])
    ada = gambar(dasar + "_grafik.png", s, tahap, spek)
    print(f"\nTersimpan di folder '{args.keluar}': {os.path.basename(dasar)}.txt / .json / _sampel.csv"
          + (" / _grafik.png" if ada else ""))


if __name__ == "__main__":
    main()
