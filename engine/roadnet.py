"""
GeoPath Engine — Mevcut Yol Ağı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OpenStreetMap yollarını ortak düğümlerinden (kavşak) bağlı bir grafa dönüştürür. Yol bulucu
mevcut yolu bu graf üzerinde izler; alt/üst geçitte üst üste binen ya da yan yana giden ama
bağlantısı olmayan yollar arasında geçiş yoktur.
"""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree

SPACING = 30.0

# Mevcut yolun proje standardına getirilmesi için yeni yol işinin ne kadarı gerekir?
_SIGNAL = [0.10, 0.15, 0.20, 0.28, 0.30, 0.50, 0.65, 0.80, 1.00]
_SHARE = [0.75, 0.70, 0.55, 0.40, 0.35, 0.22, 0.15, 0.12, 0.10]


def upgrade_share(signal):
    """0–1: toprak yolda büyük bölümü, devlet yolunda küçük bir payı yeniden yapılır."""
    return np.interp(signal, _SIGNAL, _SHARE)


class RoadGraph:
    def __init__(self, roads, utm):
        roads = [r for r in roads if len(r["coords"]) > 1]
        self.xy, self.signal, self.tree = np.zeros((0, 2)), np.zeros(0), None
        self.adj = coo_matrix((0, 0)).tocsr()
        if not roads:
            return
        n = np.array([len(r["coords"]) for r in roads])
        ll = np.concatenate([np.asarray(r["coords"], float) for r in roads])
        # Ortak düğümler OSM'de aynı koordinatı taşır: kavşak bağlantısı buradan gelir.
        uniq, node = np.unique(np.round(ll * 1e7).astype(np.int64), axis=0, return_inverse=True)
        node = node.ravel()
        base = np.zeros((len(uniq), 2))
        base[node] = utm.to_xy(ll)
        way = np.repeat(np.arange(len(roads)), n)
        sig = np.array([r["signal"] for r in roads], float)
        nsig = np.zeros(len(uniq))
        np.maximum.at(nsig, node, sig[way])
        m = way[1:] == way[:-1]
        a, b, ws = node[:-1][m], node[1:][m], sig[way[1:][m]]
        ok = a != b
        a, b, ws = a[ok], b[ok], ws[ok]
        L = np.hypot(*(base[a] - base[b]).T)
        k = np.maximum(1, np.ceil(L / SPACING)).astype(int)       # uzun parçaya ara düğüm
        e = np.repeat(np.arange(len(a)), k - 1)
        q = np.arange(len(e)) - np.repeat(np.cumsum(k - 1) - (k - 1), k - 1) + 1
        mid = base[a[e]] + (base[b[e]] - base[a[e]]) * (q / k[e])[:, None]
        N, at = len(uniq), np.cumsum(k - 1) - (k - 1)
        # Her parça a → ara düğümler → b biçiminde zincirlenir
        s = np.repeat(np.arange(len(a)), k)
        p = np.arange(len(s)) - np.repeat(np.cumsum(k) - k, k)
        u = np.where(p == 0, a[s], N + at[s] + p - 1)
        v = np.where(p == k[s] - 1, b[s], N + at[s] + p)
        self.xy = np.vstack([base, mid])
        self.signal = np.concatenate([nsig, ws[e]])
        self.tree = cKDTree(self.xy)
        lo, hi, w = np.minimum(u, v), np.maximum(u, v), np.maximum(L[s] / k[s], 0.01)
        _, first = np.unique(lo * len(self.xy) + hi, return_index=True)    # yinelenen parça bir kez
        self.adj = coo_matrix((w[first], (lo[first], hi[first])), shape=(len(self.xy),) * 2).tocsr()

    def distance(self, xy):
        """Noktaların en yakın yola uzaklığı (m) ve o yolun sınıf değeri."""
        if self.tree is None:
            return np.full(len(xy), np.inf), np.zeros(len(xy))
        d, i = self.tree.query(xy)
        return d, self.signal[i]
