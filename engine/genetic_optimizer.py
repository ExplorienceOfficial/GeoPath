"""
GeoPath Engine — Genetik Algoritma Koridor Optimizasyonu
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Quantm-tarzi evrimsel optimizasyon:
  - Kromozom: Baslangic/bitis arasi kontrol noktalari (y, x)
  - Fitness: LCCA maliyet (dusuk = iyi) — yapi ceza YOKTUR
  - Secim: Tournament selection
  - Caprazlama: Uniform crossover
  - Mutasyon: Gauss perturbasyonu + koridor sinirlama
  - Elitizm: En iyi %5 korunur

Referanslar:
  Trimble Quantm Patent US7158878B2 — Corridor optimization
  De Jong (1975) — Genetic Algorithms
"""
import numpy as np
import math
from engine.lcca import calculate_cell_lcca
from engine.kgm_standards import ROAD_CLASSES


# ═══════════════════════════════════════════════════════════
# KROMOZOM: Kontrol noktasi dizisi
# ═══════════════════════════════════════════════════════════

def _init_chromosome(start, end, n_genes, corridor_mask, rng, raw_path=None):
    """
    Rastgele kromozom olustur.
    Eger raw_path verilmisse, onun etrafinda perturbasyonla basla (warm-start).
    """
    rows, cols = corridor_mask.shape
    genes = [start]

    if raw_path and len(raw_path) > 2:
        # Warm-start: ham yolun kontrol noktalari etrafinda
        indices = np.linspace(1, len(raw_path) - 2, n_genes).astype(int)
        for idx in indices:
            y, x = raw_path[idx]
            # Gauss perturbasyonu
            py = int(y + rng.normal(0, rows * 0.03))
            px = int(x + rng.normal(0, cols * 0.03))
            py = max(0, min(rows - 1, py))
            px = max(0, min(cols - 1, px))
            if corridor_mask[py, px]:
                genes.append((py, px))
            else:
                genes.append((y, x))
    else:
        # Tamamen rastgele (koridor icinde)
        for i in range(n_genes):
            t = (i + 1) / (n_genes + 1)
            base_y = int(start[0] + t * (end[0] - start[0]))
            base_x = int(start[1] + t * (end[1] - start[1]))
            for _ in range(20):
                py = int(base_y + rng.normal(0, rows * 0.05))
                px = int(base_x + rng.normal(0, cols * 0.05))
                py = max(0, min(rows - 1, py))
                px = max(0, min(cols - 1, px))
                if corridor_mask[py, px]:
                    genes.append((py, px))
                    break
            else:
                genes.append((max(0, min(rows-1, base_y)),
                              max(0, min(cols-1, base_x))))

    genes.append(end)
    return genes


# ═══════════════════════════════════════════════════════════
# INTERPOLASYON: Kontrol noktalarindan tam yol olustur
# ═══════════════════════════════════════════════════════════

def _interpolate_path(genes, corridor_mask, density=8):
    """Catmull-Rom spline ile kontrol noktalarindan tam yol olustur."""
    if len(genes) < 2:
        return list(genes)

    rows, cols = corridor_mask.shape
    pts = [genes[0]] + list(genes) + [genes[-1]]
    result = []

    for i in range(1, len(pts) - 2):
        p0 = np.array(pts[i-1], dtype=float)
        p1 = np.array(pts[i], dtype=float)
        p2 = np.array(pts[i+1], dtype=float)
        p3 = np.array(pts[i+2] if i+2 < len(pts) else pts[-1], dtype=float)

        for t_idx in range(density):
            t = t_idx / density
            t2, t3 = t*t, t*t*t
            pt = 0.5 * ((2*p1) + (-p0 + p2)*t +
                        (2*p0 - 5*p1 + 4*p2 - p3)*t2 +
                        (-p0 + 3*p1 - 3*p2 + p3)*t3)
            y = max(0, min(rows-1, int(round(pt[0]))))
            x = max(0, min(cols-1, int(round(pt[1]))))
            result.append((y, x))

    result.append(genes[-1])

    # Deduplicate
    clean = [result[0]]
    for i in range(1, len(result)):
        if result[i] != clean[-1]:
            clean.append(result[i])

    return clean


# ═══════════════════════════════════════════════════════════
# FITNESS: LCCA maliyeti (yapi ceza YOKTUR)
# ═══════════════════════════════════════════════════════════

def _evaluate_fitness(path, layers, road_class, cell_y, cell_x, aadt,
                      road_std, elevation, hydro, road_net):
    """
    Hard Constraint + Soft Objective Mimarisi (Constraint Dominance).
    Return: (violations_count, total_lcca_cost)
    Valid çözümler (0 violation) DAİMA invalid çözümleri ezer.
    Eğer ikisi de valid ise, LCCA maliyeti düşük olan kazanır.
    """
    if not path or len(path) < 3:
        return (float('inf'), float('inf'))

    rows = elevation.shape[0] if elevation is not None else 500
    cols = elevation.shape[1] if elevation is not None else 500
    total_cost = 0.0

    # Grade limit
    grade_limit = road_std["max_grade_mountain"] / 100.0
    grade_violations = 0

    for i in range(1, len(path)):
        y1, x1 = path[i-1]
        y2, x2 = path[i]

        if not (0 <= y2 < rows and 0 <= x2 < cols):
            return (float('inf'), float('inf'))

        dy, dx = y2 - y1, x2 - x1
        diag = (dy != 0 and dx != 0)
        hd = math.sqrt((dy * cell_y)**2 + (dx * cell_x)**2)

        grade = 0.0
        if elevation is not None and hd > 0:
            grade = abs(float(elevation[y2, x2]) - float(elevation[y1, x1])) / hd

        # HARD CONSTRAINT: Max Grade ihlali
        if grade > grade_limit:
            grade_violations += 1

        on_road = False
        if road_net is not None:
            ym = max(0, y2 - 1); yx = min(rows, y2 + 2)
            xm = max(0, x2 - 1); xx = min(cols, x2 + 2)
            if float(np.max(road_net[ym:yx, xm:xx])) > 0.15:
                on_road = True

        hs = float(hydro[y2, x2]) if hydro is not None else 0.0

        total_cost += calculate_cell_lcca(
            grade, on_road, diag, 0.1, hd,
            road_class=road_class, strategy_mode="brownfield",
            aadt=aadt, hydro_score=hs
        )

    return (grade_violations, total_cost)


# ═══════════════════════════════════════════════════════════
# GENETIK OPERATORLER
# ═══════════════════════════════════════════════════════════

def _tournament_select(population, fitnesses, k=3, rng=None):
    """Tournament selection — Constraint Dominance (tuple karsilastirmasi)."""
    indices = rng.choice(len(population), size=k, replace=False)
    # Tuple karsilastirmasi: once ihlal sayisi, sonra maliyet
    best_idx = min(indices, key=lambda i: fitnesses[i])
    return population[best_idx]


def _crossover(parent_a, parent_b, rng):
    """Uniform crossover — her gen icin rastgele ebeveyn sec."""
    if len(parent_a) != len(parent_b):
        # Farkli uzunluklar — tek-nokta crossover
        cut = rng.randint(1, min(len(parent_a), len(parent_b)) - 1)
        child = list(parent_a[:cut]) + list(parent_b[cut:])
        # Baslangic/bitis sabit
        child[0] = parent_a[0]
        child[-1] = parent_a[-1]
        return child

    n = len(parent_a)
    child = [parent_a[0]]  # Start sabit
    for i in range(1, n - 1):
        if rng.random() < 0.5:
            child.append(parent_a[i])
        else:
            child.append(parent_b[i])
    child.append(parent_a[-1])  # End sabit
    return child


def _mutate(genes, corridor_mask, mutation_rate, mutation_sigma, rng):
    """Gauss mutasyonu — genleri koridor icinde perturbe et."""
    rows, cols = corridor_mask.shape
    mutated = [genes[0]]  # Start sabit

    for i in range(1, len(genes) - 1):
        y, x = genes[i]
        if rng.random() < mutation_rate:
            ny = int(y + rng.normal(0, mutation_sigma))
            nx = int(x + rng.normal(0, mutation_sigma))
            ny = max(0, min(rows - 1, ny))
            nx = max(0, min(cols - 1, nx))
            if corridor_mask[ny, nx]:
                mutated.append((ny, nx))
            else:
                # Koridor disina cikti — orijinali koru
                mutated.append((y, x))
        else:
            mutated.append((y, x))

    mutated.append(genes[-1])  # End sabit
    return mutated


# ═══════════════════════════════════════════════════════════
# ANA GA DONGUSU
# ═══════════════════════════════════════════════════════════

def run_genetic_optimization(raw_path, corridor_mask, layers, road_class,
                             cell_size_y, cell_size_x, aadt=5000,
                             pop_size=80, n_generations=150,
                             n_genes=15, elite_ratio=0.05,
                             mutation_rate=0.3, crossover_rate=0.8,
                             progress_cb=None, seed=42):
    """
    Genetik algoritma ile koridor optimizasyonu.

    Args:
        raw_path: A* ham yolu [(y,x), ...]
        corridor_mask: Koridor boolean maskesi
        layers: CBS katmanlari
        road_class: Yol sinifi
        pop_size: Populasyon buyuklugu
        n_generations: Nesil sayisi
        n_genes: Kontrol noktasi sayisi (kromozom uzunlugu)
        elite_ratio: Elitizm orani
        mutation_rate: Mutasyon olasiligi (gen basina)
        crossover_rate: Caprazlama olasiligi (birey basina)

    Returns: {
        best_path, best_cost, generations_run, convergence_history,
        population_diversity, candidates_evaluated
    }
    """
    if not raw_path or len(raw_path) < 5:
        return {"best_path": list(raw_path), "best_cost": float('inf'),
                "generations_run": 0, "convergence_history": [],
                "population_diversity": 0, "candidates_evaluated": 0}

    rng = np.random.RandomState(seed)
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    start = raw_path[0]
    end = raw_path[-1]

    elevation = layers.get("elevation")
    hydro = layers.get("hydrology")
    road_net = layers.get("road_network")

    n_elite = max(2, int(pop_size * elite_ratio))

    # Adaptif mutasyon sigma (koridor boyutuna gore)
    rows, cols = corridor_mask.shape
    base_sigma = max(rows, cols) * 0.04

    # ── 1. Populasyon Baslatma (warm-start) ──
    population = []
    for p in range(pop_size):
        if p == 0:
            # Ilk birey: ham yolun kendisi
            chrom = _init_chromosome(start, end, n_genes, corridor_mask, rng, raw_path)
        elif p < pop_size // 4:
            # %25: ham yol etrafinda kucuk perturbasyonlar (exploitation)
            chrom = _init_chromosome(start, end, n_genes, corridor_mask, rng, raw_path)
        else:
            # %75: rastgele (exploration)
            chrom = _init_chromosome(start, end, n_genes, corridor_mask, rng, None)
        population.append(chrom)

    # ── 2. Evrim Dongusu ──
    convergence = []
    best_ever_fitness = (float('inf'), float('inf'))
    best_ever_path = list(raw_path)
    stagnation = 0
    total_evaluated = 0

    for gen in range(n_generations):
        # Fitness degerlendirmesi
        fitnesses = []
        paths = []
        for chrom in population:
            path = _interpolate_path(chrom, corridor_mask, density=6)
            fit_val = _evaluate_fitness(path, layers, road_class,
                                        cell_size_y, cell_size_x, aadt,
                                        std, elevation, hydro, road_net)
            fitnesses.append(fit_val)
            paths.append(path)
            total_evaluated += 1

        # En iyi birey (Constraint Dominance tuple comparison)
        gen_best_idx = min(range(len(fitnesses)), key=lambda i: fitnesses[i])
        gen_best_fitness = fitnesses[gen_best_idx]

        if gen_best_fitness < best_ever_fitness:
            best_ever_fitness = gen_best_fitness
            best_ever_path = paths[gen_best_idx]
            stagnation = 0
        else:
            stagnation += 1

        convergence.append(round(float(gen_best_fitness[1]), 2))

        # Ilerleme raporu
        if gen % 25 == 0 or gen == n_generations - 1:
            valid_count = sum(1 for f in fitnesses if f[0] == 0)
            if progress_cb:
                progress_cb(f"GA nesil {gen+1}/{n_generations}: "
                            f"en iyi=V:{gen_best_fitness[0]} C:{gen_best_fitness[1]:.1f} M TL, "
                            f"gecerli={valid_count}/{pop_size}")
            print(f"[GA] Gen {gen+1}: best=(V:{gen_best_fitness[0]}, C:{gen_best_fitness[1]:.1f}), "
                  f"valid={valid_count}/{pop_size}, stag={stagnation}")

        # Erken durma — 30 nesil iyilesme yoksa
        if stagnation >= 30:
            print(f"[GA] Erken durma: {stagnation} nesil iyilesme yok")
            break

        # ── Yeni nesil oluştur ──
        # Sırala (tuple'a gore otomatik siralama)
        sorted_indices = sorted(range(len(fitnesses)), key=lambda i: fitnesses[i])
        new_population = []

        # Elitizm — en iyi bireyleri koru
        for i in range(n_elite):
            new_population.append(population[sorted_indices[i]])

        # Caprazlama + Mutasyon
        while len(new_population) < pop_size:
            if rng.random() < crossover_rate:
                p1 = _tournament_select(population, fitnesses, k=3, rng=rng)
                p2 = _tournament_select(population, fitnesses, k=3, rng=rng)
                child = _crossover(p1, p2, rng)
            else:
                child = _tournament_select(population, fitnesses, k=3, rng=rng)
                child = list(child)

            # Adaptif mutasyon — stagnation arttikca sigma buyur
            sigma = base_sigma * (1.0 + stagnation * 0.1)
            child = _mutate(child, corridor_mask, mutation_rate, sigma, rng)
            new_population.append(child)

        population = new_population

    # ── 3. Populasyon cesitliligi (son nesil) ──
    if len(population) > 1:
        centers = [np.mean([(g[0], g[1]) for g in chrom[1:-1]], axis=0)
                   for chrom in population[:20]]
        diversity = float(np.std(centers)) if centers else 0
    else:
        diversity = 0

    print(f"[GA] Tamamlandi: {gen+1} nesil, {total_evaluated} degerlendirme, "
          f"en iyi=(V:{best_ever_fitness[0]}, C:{best_ever_fitness[1]:.1f})")

    return {
        "best_path": best_ever_path,
        "best_cost": round(float(best_ever_fitness[1]), 2),
        "best_violations": best_ever_fitness[0],
        "generations_run": gen + 1,
        "convergence_history": convergence[-50:],  # Son 50 veri noktasi
        "population_diversity": round(diversity, 2),
        "candidates_evaluated": total_evaluated,
    }
