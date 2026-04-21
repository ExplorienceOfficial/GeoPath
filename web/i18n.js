/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — i18n (Çoklu Dil Desteği)
   ═══════════════════════════════════════════════════════════════════ */

const LANG = {
    tr: {
        app_title: 'GeoPath PRO',
        analyze: 'Analiz Et',
        clear: 'Temizle',
        start_point: 'Başlangıç noktası ara...',
        end_point: 'Varış noktası ara...',
        risk_panel: 'Risk Analizi',
        tech_panel: 'Teknik Veriler',
        cost_panel: 'Maliyet Raporu',
        xai_panel: 'Açıklanabilir AI',
        construction_panel: 'İnşaat Süresi',
        eia_panel: 'ÇED Raporu',
        landslide_panel: 'Heyelan Riski',
        structures_panel: 'Yapı Tespiti',
        compare_panel: 'Rota Karşılaştır',
        projects_panel: 'Projeler',
        sources_panel: 'Veri Kaynakları',
        critical_panel: 'Kritik Noktalar',
        profile_balanced: 'Dengeli',
        profile_economic: 'Ekonomik',
        profile_safest: 'En Güvenli',
        profile_shortest: 'En Kısa',
        export_pdf: 'PDF Olarak İndir',
        save_project: 'Projeyi Kaydet',
        load_project: 'Proje Yükle',
        no_data: 'Analiz bekleniyor',
        analysis_complete: 'Analiz tamamlandı!',
        season_auto: 'Otomatik',
        season_spring: 'İlkbahar',
        season_summer: 'Yaz',
        season_autumn: 'Sonbahar',
        season_winter: 'Kış',
    },
    en: {
        app_title: 'GeoPath PRO',
        analyze: 'Analyze',
        clear: 'Clear',
        start_point: 'Search start point...',
        end_point: 'Search end point...',
        risk_panel: 'Risk Analysis',
        tech_panel: 'Technical Data',
        cost_panel: 'Cost Report',
        xai_panel: 'Explainable AI',
        construction_panel: 'Construction Timeline',
        eia_panel: 'EIA Report',
        landslide_panel: 'Landslide Risk',
        structures_panel: 'Structure Detection',
        compare_panel: 'Compare Routes',
        projects_panel: 'Projects',
        sources_panel: 'Data Sources',
        critical_panel: 'Critical Points',
        profile_balanced: 'Balanced',
        profile_economic: 'Economic',
        profile_safest: 'Safest',
        profile_shortest: 'Shortest',
        export_pdf: 'Download as PDF',
        save_project: 'Save Project',
        load_project: 'Load Project',
        no_data: 'Waiting for analysis',
        analysis_complete: 'Analysis complete!',
        season_auto: 'Auto',
        season_spring: 'Spring',
        season_summer: 'Summer',
        season_autumn: 'Autumn',
        season_winter: 'Winter',
    }
};

let currentLang = localStorage.getItem('geopath_lang') || 'tr';

function t(key) {
    return (LANG[currentLang] && LANG[currentLang][key]) || (LANG.tr[key]) || key;
}

function setLanguage(lang) {
    currentLang = lang;
    localStorage.setItem('geopath_lang', lang);
    // DOM elemanlarını güncelle
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.dataset.i18n;
        if (el.tagName === 'INPUT') {
            el.placeholder = t(key);
        } else {
            el.textContent = t(key);
        }
    });
    // Dil butonu güncelle (settings panel)
    const langFlag = document.getElementById('lang-flag');
    if (langFlag) langFlag.textContent = lang === 'tr' ? 'EN' : 'TR';
    const langSub = document.getElementById('lang-sub-label');
    if (langSub) langSub.textContent = lang === 'tr' ? 'Türkçe → English' : 'English → Türkçe';
}

function toggleLanguage() {
    setLanguage(currentLang === 'tr' ? 'en' : 'tr');
}
