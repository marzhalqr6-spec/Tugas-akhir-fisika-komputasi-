import numpy as np
from plts_core import *
r = hitung(LOKASI_DEFAULT, BATAS_DEFAULT, PCM_DEFAULT, bulat=True)
a = r["ahp"]
assert a["iterasi"] == 11, a["iterasi"]
assert abs(a["lam"] - 6.056) < 5e-4 and abs(a["CI"] - 0.0112) < 5e-5
assert np.allclose(np.round(r["bobot"], 3), [0.396, 0.154, 0.154, 0.087, 0.055, 0.154])
S = [round(h["S"], 3) for h in r["hasil"]]; K = [h["kelas"] for h in r["hasil"]]
assert S == [8.482, 3.541, 5.244] and K == [9, 3, 5], (S, K)
d = slope_aspek_horn(DEM_DEFAULT, 30, 30)
assert abs(d["slope"] - 11.98) < 0.01 and abs(d["aspek"] - 226.6) < 0.05, d
print("TES LULUS", S, K, round(a["CR"], 4))
print(buat_log(r)[:1500])
