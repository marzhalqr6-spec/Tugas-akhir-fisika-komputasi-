# -*- coding: utf-8 -*-
"""
app.py - Antarmuka (UI) kesesuaian lahan PLTS Bandung Raya
Jalankan:  python app.py
Isi variabel di tab Input, tekan HITUNG; bobot AHP, reklasifikasi, S, kelas, grafik,
dan langkah perhitungan muncul otomatis. Hasil bisa diekspor ke Excel + PNG.
"""
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import plts_core as core

FONT = ("Segoe UI", 10)
KOLOM = [("nama", "Lokasi"), ("elevasi", "Elevasi (m)"), ("slope", "Slope (°)"), ("aspek", "Aspek (°)"),
         ("ghi", "GHI (kWh/m²/th)"), ("suhu", "Suhu (°C)"), ("lulc", "Tutupan lahan")]


def angka(s, nama="nilai"):
    try:
        return float(str(s).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{nama} harus berupa angka (isi: '{s}')")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PLTS Bandung Raya - Komputasi Kesesuaian Lahan & Bobot AHP")
        self.geometry("1180x760")
        self.res = None
        style = ttk.Style(self)
        style.configure("TLabel", font=FONT); style.configure("TButton", font=FONT)
        style.configure("Treeview", font=FONT, rowheight=24); style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self._tab_lokasi(); self._tab_dem(); self._tab_batas(); self._tab_pcm()
        self._tab_hasil(); self._tab_grafik(); self._tab_log()
        bar = ttk.Frame(self); bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="HITUNG", command=self.hitung).pack(side="left")
        ttk.Button(bar, text="Ekspor Excel + PNG", command=self.ekspor).pack(side="left", padx=6)
        ttk.Button(bar, text="Reset ke contoh", command=self.reset).pack(side="left")
        self.bulat = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Bobot dibulatkan 3 desimal (seperti laporan)", variable=self.bulat).pack(side="left", padx=12)
        self.status = tk.StringVar(value="Isi variabel lalu tekan HITUNG.")
        ttk.Label(bar, textvariable=self.status).pack(side="right")
        self.hitung()

    # ------------------------------------------------------------ TAB INPUT LOKASI
    def _tab_lokasi(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="1. Nilai faktor")
        ttk.Label(f, text="Masukkan nilai mentah keenam faktor tiap lokasi (desimal boleh pakai koma atau titik).").pack(anchor="w")
        self.frm_lok = ttk.Frame(f); self.frm_lok.pack(anchor="w", pady=8)
        self.rows = []
        bt = ttk.Frame(f); bt.pack(anchor="w")
        ttk.Button(bt, text="+ Tambah lokasi", command=lambda: self.tambah_lokasi()).pack(side="left")
        ttk.Button(bt, text="- Hapus lokasi terakhir", command=self.hapus_lokasi).pack(side="left", padx=6)
        self._render_header()
        for l in core.LOKASI_DEFAULT: self.tambah_lokasi(l)

    def _render_header(self):
        for j, (_, t) in enumerate(KOLOM):
            ttk.Label(self.frm_lok, text=t, font=("Segoe UI", 10, "bold")).grid(row=0, column=j, padx=4, pady=2)

    def tambah_lokasi(self, d=None):
        d = d or dict(nama=chr(ord("A") + len(self.rows)), elevasi=800, slope=10.0, aspek=180.0, ghi=1600, suhu=25.0, lulc="Perkebunan")
        r = len(self.rows) + 1; w = {}
        for j, (key, _) in enumerate(KOLOM):
            if key == "lulc":
                v = tk.StringVar(value=d[key]); ttk.Combobox(self.frm_lok, textvariable=v, values=list(core.LULC_SKOR), state="readonly", width=24).grid(row=r, column=j, padx=4, pady=2)
            else:
                v = tk.StringVar(value=str(d[key]).replace(".", ",") if key != "nama" else d[key]); ttk.Entry(self.frm_lok, textvariable=v, width=10 if key != "nama" else 8).grid(row=r, column=j, padx=4, pady=2)
            w[key] = v
        self.rows.append(w)

    def hapus_lokasi(self):
        if len(self.rows) > 1:
            for wd in self.frm_lok.grid_slaves(row=len(self.rows)): wd.destroy()
            self.rows.pop()

    def baca_lokasi(self):
        out = []
        for w in self.rows:
            out.append(dict(nama=w["nama"].get(), elevasi=angka(w["elevasi"].get(), "Elevasi"), slope=angka(w["slope"].get(), "Slope"),
                            aspek=angka(w["aspek"].get(), "Aspek"), ghi=angka(w["ghi"].get(), "GHI"), suhu=angka(w["suhu"].get(), "Suhu"),
                            lulc=w["lulc"].get()))
        return out

    # ------------------------------------------------------------ TAB DEM
    def _tab_dem(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="2. Slope & aspek dari DEM")
        ttk.Label(f, text="Elevasi jendela 3×3 (m), huruf a–i dari kiri atas ke kanan bawah. Metode beda hingga Horn.").pack(anchor="w")
        g = ttk.Frame(f); g.pack(anchor="w", pady=8)
        self.dem = []
        for i in range(3):
            row = []
            for j in range(3):
                v = tk.StringVar(value=str(core.DEM_DEFAULT[i][j])); ttk.Entry(g, textvariable=v, width=8, justify="center").grid(row=i, column=j, padx=3, pady=3); row.append(v)
            self.dem.append(row)
        h = ttk.Frame(f); h.pack(anchor="w")
        ttk.Label(h, text="Ukuran sel (m):").pack(side="left"); self.dx = tk.StringVar(value="30"); ttk.Entry(h, textvariable=self.dx, width=6).pack(side="left", padx=4)
        ttk.Button(h, text="Hitung slope & aspek", command=self.hitung_dem).pack(side="left", padx=8)
        ttk.Label(h, text="Kirim ke lokasi:").pack(side="left", padx=(12, 2))
        self.kirim = tk.StringVar(value="C"); ttk.Entry(h, textvariable=self.kirim, width=6).pack(side="left")
        ttk.Button(h, text="Isi ke tabel", command=self.kirim_dem).pack(side="left", padx=6)
        self.out_dem = tk.Text(f, height=12, font=("Consolas", 10)); self.out_dem.pack(fill="x", pady=10)
        self.dem_hasil = None; self.hitung_dem()

    def hitung_dem(self):
        try:
            z = [[angka(v.get(), "Elevasi DEM") for v in r] for r in self.dem]; dx = angka(self.dx.get(), "Ukuran sel")
        except ValueError as e:
            messagebox.showerror("Input salah", str(e)); return
        d = core.slope_aspek_horn(z, dx, dx); self.dem_hasil = d
        t = (f"dz/dx = ((c+2f+i) - (a+2d+g)) / (8Δx) = {d['dzdx']:.5f}\n"
             f"dz/dy = ((g+2h+i) - (a+2b+c)) / (8Δy) = {d['dzdy']:.5f}\n"
             f"slope = arctan( sqrt(dz/dx² + dz/dy²) ) = {d['slope']:.2f} derajat\n"
             f"θ = atan2(dz/dy, -dz/dx) = {d['atan2']:.2f} derajat\n"
             f"aspek (kompas) = {d['aspek']:.1f} derajat")
        self.out_dem.delete("1.0", "end"); self.out_dem.insert("end", t)

    def kirim_dem(self):
        if not self.dem_hasil: return
        for w in self.rows:
            if w["nama"].get() == self.kirim.get().strip():
                w["slope"].set(f"{self.dem_hasil['slope']:.2f}".replace(".", ",")); w["aspek"].set(f"{self.dem_hasil['aspek']:.1f}".replace(".", ","))
                self.status.set(f"Slope & aspek dikirim ke lokasi {self.kirim.get()}."); return
        messagebox.showinfo("Tidak ditemukan", "Nama lokasi tidak ada di tabel.")

    # ------------------------------------------------------------ TAB BATAS KELAS
    def _tab_batas(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="3. Batas kelas")
        ttk.Label(f, text="Batas 10 kelas b0..b10 dari legenda peta (GHI & elevasi benefit/cost sesuai kolom Tipe).").pack(anchor="w")
        g = ttk.Frame(f); g.pack(anchor="w", pady=8)
        self.batas = {}
        for r, nm in enumerate(core.BATAS_DEFAULT):
            ttk.Label(g, text=f"{nm} ({core.TIPE[nm]})", width=16).grid(row=r, column=0, sticky="w", pady=3)
            vs = []
            for j, b in enumerate(core.BATAS_DEFAULT[nm]):
                v = tk.StringVar(value=str(b).replace(".", ",")); ttk.Entry(g, textvariable=v, width=9).grid(row=r, column=j + 1, padx=2); vs.append(v)
            self.batas[nm] = vs

    def baca_batas(self):
        out = {}
        for nm, vs in self.batas.items():
            b = [angka(v.get(), f"Batas {nm}") for v in vs]
            if any(b[i] >= b[i + 1] for i in range(len(b) - 1)):
                raise ValueError(f"Batas kelas {nm} harus naik berurutan (b0 < b1 < ... < b10).")
            out[nm] = b
        return out

    # ------------------------------------------------------------ TAB PCM
    def _tab_pcm(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="4. PCM AHP")
        ttk.Label(f, text="Isi segitiga atas dengan skala Saaty (1-9, boleh pecahan seperti 1/3). Segitiga bawah otomatis kebalikannya.").pack(anchor="w")
        g = ttk.Frame(f); g.pack(anchor="w", pady=8)
        n = len(core.KRITERIA); self.pcm = [[None] * n for _ in range(n)]
        for j, nm in enumerate(core.KRITERIA): ttk.Label(g, text=nm, font=("Segoe UI", 10, "bold")).grid(row=0, column=j + 1, padx=4)
        for i, nm in enumerate(core.KRITERIA):
            ttk.Label(g, text=nm, font=("Segoe UI", 10, "bold")).grid(row=i + 1, column=0, padx=4, sticky="e")
            for j in range(n):
                v = tk.StringVar()
                if j > i: e = ttk.Entry(g, textvariable=v, width=8, justify="center"); v.set(self._pecahan(core.PCM_DEFAULT[i][j]))
                elif j == i: e = ttk.Entry(g, textvariable=v, width=8, justify="center", state="disabled"); v.set("1")
                else: e = ttk.Entry(g, textvariable=v, width=8, justify="center", state="readonly")
                e.grid(row=i + 1, column=j + 1, padx=2, pady=2); self.pcm[i][j] = v
                if j > i: v.trace_add("write", lambda *_a: self._sinkron_pcm())
        self._sinkron_pcm()

    @staticmethod
    def _pecahan(x):
        return str(int(x)) if float(x).is_integer() else str(x).replace(".", ",")

    @staticmethod
    def _nilai(s):
        s = s.strip().replace(",", ".")
        if "/" in s:
            a, b = s.split("/"); return float(a) / float(b)
        return float(s)

    def _sinkron_pcm(self):
        n = len(core.KRITERIA)
        for i in range(n):
            for j in range(i + 1, n):
                try: v = self._nilai(self.pcm[i][j].get()); r = 1 / v
                except (ValueError, ZeroDivisionError): continue
                self.pcm[j][i].set(f"{r:.3f}".replace(".", ","))

    def baca_pcm(self):
        n = len(core.KRITERIA); A = np.ones((n, n))
        for i in range(n):
            for j in range(i + 1, n):
                try: A[i, j] = self._nilai(self.pcm[i][j].get())
                except (ValueError, ZeroDivisionError): raise ValueError(f"PCM baris {core.KRITERIA[i]} kolom {core.KRITERIA[j]} tidak valid.")
                if not (1 / 9 - 1e-9 <= A[i, j] <= 9 + 1e-9): raise ValueError("Nilai PCM harus di antara 1/9 dan 9 (skala Saaty).")
        return core.lengkapi_resiprokal(A)

    # ------------------------------------------------------------ TAB HASIL
    def _tab_hasil(self):
        f = ttk.Frame(self.nb, padding=10); self.nb.add(f, text="5. Hasil")
        ttk.Label(f, text="Bobot AHP", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.tv_w = ttk.Treeview(f, columns=("k", "w", "p", "l"), show="headings", height=6)
        for c, t, wd in (("k", "Kriteria", 140), ("w", "Bobot", 100), ("p", "Persen", 100), ("l", "λ tiap faktor", 120)): self.tv_w.heading(c, text=t); self.tv_w.column(c, width=wd, anchor="center")
        self.tv_w.pack(anchor="w"); self.lbl_cr = ttk.Label(f, text=""); self.lbl_cr.pack(anchor="w", pady=4)
        ttk.Label(f, text="Skor reklasifikasi, skor akhir S, dan kelas kesesuaian", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(10, 0))
        cols = ("lok", *core.KRITERIA, "S", "kelas", "ket")
        self.tv_s = ttk.Treeview(f, columns=cols, show="headings", height=8)
        for c in cols: self.tv_s.heading(c, text=c if c not in ("lok", "ket") else ("Lokasi" if c == "lok" else "Keterangan")); self.tv_s.column(c, width=70 if c not in ("ket",) else 190, anchor="center")
        self.tv_s.pack(fill="x")

    # ------------------------------------------------------------ TAB GRAFIK & LOG
    def _tab_grafik(self):
        f = ttk.Frame(self.nb, padding=4); self.nb.add(f, text="6. Grafik")
        self.fig = Figure(figsize=(11, 4.6), dpi=100); self.cv = FigureCanvasTkAgg(self.fig, master=f); self.cv.get_tk_widget().pack(fill="both", expand=True)

    def _tab_log(self):
        f = ttk.Frame(self.nb, padding=4); self.nb.add(f, text="7. Langkah perhitungan")
        self.txt = tk.Text(f, font=("Consolas", 10), wrap="none"); sb = ttk.Scrollbar(f, command=self.txt.yview); self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); self.txt.pack(fill="both", expand=True)

    # ------------------------------------------------------------ HITUNG
    def hitung(self):
        try:
            res = core.hitung(self.baca_lokasi(), self.baca_batas(), self.baca_pcm(), bulat=self.bulat.get())
        except ValueError as e:
            messagebox.showerror("Input belum benar", str(e)); return
        self.res = res; a = res["ahp"]
        for t in (self.tv_w, self.tv_s): t.delete(*t.get_children())
        for i, nm in enumerate(core.KRITERIA):
            self.tv_w.insert("", "end", values=(nm, f"{res['bobot'][i]:.3f}", f"{res['bobot'][i]*100:.1f} %", f"{a['lam_i'][i]:.3f}"))
        self.lbl_cr.config(text=f"λmaks = {a['lam']:.3f}   CI = {a['CI']:.4f}   CR = {a['CR']:.4f}   → " + ("KONSISTEN" if a["konsisten"] else "TIDAK KONSISTEN (perbaiki PCM)") + f"   | iterasi konvergen: {a['iterasi']}",
                           foreground="#1a7f37" if a["konsisten"] else "#c62828")
        for h in res["hasil"]:
            self.tv_s.insert("", "end", values=(h["lokasi"]["nama"], *h["skor"], "-" if h["S"] is None else f"{h['S']:.3f}", h["kelas"] or "-", h["ket"]))
        self.txt.delete("1.0", "end"); self.txt.insert("end", core.buat_log(res))
        self.gambar(self.fig, res); self.cv.draw()
        self.status.set(f"Selesai. Waktu {res['waktu_ms']:.2f} ms, memori puncak {res['memori_kb']:.1f} KB.")

    @staticmethod
    def gambar(fig, res):
        fig.clear(); a = res["ahp"]
        ax = fig.add_subplot(1, 3, 1); ax.bar(core.KRITERIA, res["bobot"] * 100, color="#2b6cb0")
        for i, v in enumerate(res["bobot"] * 100): ax.text(i, v + 0.5, f"{v:.1f}%", ha="center", fontsize=8)
        ax.set_title("Bobot AHP"); ax.set_ylabel("%"); ax.tick_params(axis="x", labelrotation=45)
        ax = fig.add_subplot(1, 3, 2)
        for i, nm in enumerate(core.KRITERIA): ax.plot(range(len(a["hist"])), a["hist"][:, i], marker="o", ms=3, label=nm)
        ax.set_title(f"Konvergensi (iterasi {a['iterasi']})"); ax.set_xlabel("iterasi"); ax.legend(fontsize=7)
        ax = fig.add_subplot(1, 3, 3); ok = [h for h in res["hasil"] if h["S"] is not None]
        ax.bar([h["lokasi"]["nama"] for h in ok], [h["S"] for h in ok], color="#dd6b20")
        for i, h in enumerate(ok): ax.text(i, h["S"] + 0.1, f"S={h['S']:.2f}\nkelas {h['kelas']}", ha="center", fontsize=8)
        ax.set_ylim(0, 10.5); ax.set_title("Skor kesesuaian S")
        fig.tight_layout()

    # ------------------------------------------------------------ EKSPOR
    def ekspor(self):
        if not self.res: return
        folder = filedialog.askdirectory(title="Pilih folder untuk menyimpan hasil")
        if not folder: return
        try:
            from openpyxl import Workbook
            res = self.res; a = res["ahp"]; wb = Workbook()
            ws = wb.active; ws.title = "Bobot AHP"; ws.append(["Kriteria", "Bobot", "Persen", "lambda_i"])
            for i, nm in enumerate(core.KRITERIA): ws.append([nm, float(res["bobot"][i]), float(res["bobot"][i] * 100), float(a["lam_i"][i])])
            ws.append([]); ws.append(["lambda_maks", a["lam"]]); ws.append(["CI", a["CI"]]); ws.append(["RI", a["RI"]]); ws.append(["CR", a["CR"]])
            ws = wb.create_sheet("PCM"); ws.append([""] + core.KRITERIA)
            for i, nm in enumerate(core.KRITERIA): ws.append([nm] + [float(x) for x in res["A"][i]])
            ws = wb.create_sheet("Iterasi"); ws.append(["iterasi"] + core.KRITERIA)
            for m, v in enumerate(a["hist"]): ws.append([m] + [float(x) for x in v])
            ws = wb.create_sheet("Skor lokasi"); ws.append(["Lokasi", *core.KRITERIA, "S", "Kelas", "Keterangan"])
            for h in res["hasil"]: ws.append([h["lokasi"]["nama"], *h["skor"], h["S"], h["kelas"], h["ket"]])
            ws = wb.create_sheet("Nilai input"); ws.append([t for _, t in KOLOM])
            for h in res["hasil"]: ws.append([h["lokasi"][k] for k, _ in KOLOM])
            ws = wb.create_sheet("Langkah")
            for line in core.buat_log(res).split("\n"): ws.append([line])
            wb.save(os.path.join(folder, "hasil_plts_bandung_raya.xlsx"))
            fig = Figure(figsize=(12, 4.6), dpi=200); self.gambar(fig, res); fig.savefig(os.path.join(folder, "grafik_plts_bandung_raya.png"))
            with open(os.path.join(folder, "langkah_perhitungan.txt"), "w", encoding="utf-8") as fh: fh.write(core.buat_log(res))
        except Exception as e:
            messagebox.showerror("Gagal ekspor", str(e)); return
        messagebox.showinfo("Tersimpan", f"hasil_plts_bandung_raya.xlsx, grafik_plts_bandung_raya.png, dan langkah_perhitungan.txt tersimpan di:\n{folder}")

    def reset(self):
        self.destroy(); App().mainloop()


if __name__ == "__main__":
    App().mainloop()
