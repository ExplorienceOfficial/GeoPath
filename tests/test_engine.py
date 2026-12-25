"""
GeoPath Engine — Automated Test Suite (pytest)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Temel birim testleri ve entegrasyon testleri.
Çalıştırma: python -m pytest tests/ -v
"""

import numpy as np
import pytest


class TestTerrainGeneration:
    """engine/terrain.py testleri"""

    def test_generate_layers(self):
        from engine.terrain import generate_layers
        layers = generate_layers(50, 50, seed=42)
        assert isinstance(layers, dict)
        assert "slope" in layers
        assert "seismic" in layers
        assert layers["slope"].shape == (50, 50)
        assert 0 <= layers["slope"].max() <= 1

    def test_different_seeds_different_results(self):
        from engine.terrain import generate_layers
        l1 = generate_layers(30, 30, seed=1)
        l2 = generate_layers(30, 30, seed=2)
        assert not np.array_equal(l1["slope"], l2["slope"])


class TestPathfinding:
    """engine/pathfinder.py testleri"""

    def test_build_cost_grid(self):
        from engine.pathfinder import build_cost_grid
        layers = {
            "slope": np.random.rand(50, 50),
            "seismic": np.random.rand(50, 50),
            "soil": np.random.rand(50, 50),
            "hydrology": np.random.rand(50, 50),
            "vegetation": np.random.rand(50, 50),
            "settlement": np.random.rand(50, 50),
        }
        weights = {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10}
        grid = build_cost_grid(layers, weights)
        assert grid.shape == (50, 50)
        assert grid.min() >= 0

    def test_find_path(self):
        from engine.pathfinder import find_path, build_cost_grid
        layers = {k: np.random.rand(30, 30) * 0.3 for k in ["slope", "seismic", "soil", "hydrology", "vegetation", "settlement"]}
        layers["elevation"] = np.random.rand(30, 30) * 100
        weights = {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10}
        grid = build_cost_grid(layers, weights)
        path = find_path(grid, (0, 0), (29, 29))
        assert path is not None
        assert len(path) > 2
        assert path[0] == (0, 0)
        assert path[-1] == (29, 29)


class TestAnalyzer:
    """engine/analyzer.py testleri"""

    def test_analyze_route(self):
        from engine.analyzer import analyze_route
        layers = {
            "slope": np.random.rand(30, 30),
            "seismic": np.random.rand(30, 30),
            "soil": np.random.rand(30, 30),
            "hydrology": np.random.rand(30, 30),
            "vegetation": np.random.rand(30, 30),
            "settlement": np.random.rand(30, 30),
            "elevation": np.random.rand(30, 30) * 500 + 500,
        }
        weights = {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10}
        path = [(i, i) for i in range(20)]
        bounds = [[39.0, 32.0], [39.5, 32.5]]
        result = analyze_route(path, layers, weights, bounds, 30)
        assert result is not None
        assert "distance_km" in result
        assert "risk_score" in result
        assert result["distance_km"] > 0


class TestConstruction:
    """engine/construction.py testleri"""

    def test_estimate_construction_time(self):
        from engine.construction import estimate_construction_time
        route = {"distance_km": 15.5, "risk_score": 45, "max_slope_pct": 12}
        result = estimate_construction_time(route, {})
        assert "total_months" in result
        assert "phases" in result
        assert result["total_months"] > 0
        assert len(result["phases"]) > 0

    def test_suggest_drilling(self):
        from engine.construction import suggest_drilling_points
        route = {
            "coords": [(39.0 + i * 0.01, 32.0 + i * 0.01) for i in range(50)],
            "distance_km": 10,
        }
        layers = {"soil": np.random.rand(50, 50) * 0.8 + 0.2}
        points = suggest_drilling_points(route, layers, [[39.0, 32.0], [39.5, 32.5]], 50)
        assert isinstance(points, list)


class TestEIA:
    """engine/eia.py testleri"""

    def test_generate_eia(self):
        from engine.eia import generate_eia_report
        route = {
            "coords": [(39.1 + i*0.005, 32.1 + i*0.005) for i in range(30)],
            "distance_km": 8.0,
        }
        layers = {
            "vegetation": np.random.rand(50, 50),
            "hydrology": np.random.rand(50, 50),
            "settlement": np.random.rand(50, 50),
        }
        result = generate_eia_report(route, layers, [[39.0, 32.0], [39.5, 32.5]], 50)
        assert result["status"] == "ok"
        assert "impacts" in result
        assert "ced_class" in result


class TestLandslide:
    """engine/real_data/landslide.py testleri"""

    def test_calculate_landslide(self):
        from engine.real_data.landslide import calculate_landslide_risk, landslide_report_text
        layers = {
            "slope": np.random.rand(50, 50),
            "soil": np.random.rand(50, 50),
            "hydrology": np.random.rand(50, 50),
            "seismic": np.random.rand(50, 50),
        }
        result = calculate_landslide_risk(layers)
        assert "grid" in result
        assert "stats" in result
        assert result["grid"].shape == (50, 50)

        report = landslide_report_text(result["stats"])
        assert "level" in report
        assert "emoji" in report


class TestCache:
    """engine/cache.py testleri"""

    def test_cache_cycle(self, tmp_path, monkeypatch):
        monkeypatch.setattr("engine.cache.CACHE_DIR", str(tmp_path / "c"))
        from engine.cache import set_cache, get_cache, clear_cache
        bounds = [[39.0, 32.0], [39.5, 32.5]]
        set_cache("test", bounds, {"data": "hello"})
        result = get_cache("test", bounds)
        assert result is not None
        assert result["data"] == "hello"
        clear_cache()
        assert get_cache("test", bounds) is None


class TestSeasonal:
    """engine/real_data/seasonal.py testleri"""

    def test_detect_season(self):
        from engine.real_data.seasonal import detect_current_season
        season = detect_current_season()
        assert season in ("winter", "spring", "summer", "autumn")

    def test_apply_modifiers(self):
        from engine.real_data.seasonal import apply_seasonal_modifiers
        layers = {
            "slope": np.ones((10, 10)) * 0.5,
            "soil": np.ones((10, 10)) * 0.5,
        }
        modified = apply_seasonal_modifiers(layers, "summer")
        assert modified["slope"].shape == (10, 10)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
