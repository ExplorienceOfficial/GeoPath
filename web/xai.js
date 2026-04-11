/* ═══════════════════════════════════════════════════════════════════════
   GeoPath PRO — Açıklanabilir AI (XAI) Panel Renderer
   ═══════════════════════════════════════════════════════════════════════
   AI'ın her kararını, verisini ve önerisini premium bir arayüzle sunar.
   ═══════════════════════════════════════════════════════════════════════ */

function renderXAIPanel(result) {
    const body = document.getElementById('xai-body');
    if (!body) return;

    const xai = result.xai;
    if (!xai || !xai.summary) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">psychology</span><p>XAI verisi bulunamadı</p></div>';
        return;
    }

    let html = '';

    // ═══ 1. AI ÖZET — "Neden bu rota?" ═══
    html += `
        <div class="xai-summary-card">
            <div class="xai-summary-header">
                <span class="material-icons-round xai-brain-icon">psychology</span>
                <div>
                    <h4>AI Karar Özeti</h4>
                    <span class="xai-risk-badge xai-risk-${xai.risk_level === 'Çok Yüksek' || xai.risk_level === 'Yüksek' ? 'high' : xai.risk_level === 'Orta' ? 'mid' : 'low'}">
                        ${xai.risk_emoji || '🟢'} ${xai.risk_level || 'Bilinmiyor'}
                    </span>
                </div>
            </div>
            <div class="xai-summary-text">${_formatMarkdown(xai.summary)}</div>
        </div>
    `;

    // ═══ 2. VERİ GÜVENİLİRLİK ═══
    if (xai.confidence) {
        const conf = xai.confidence;
        const confClass = conf.level === 'high' ? 'xai-conf-high' : conf.level === 'medium' ? 'xai-conf-mid' : 'xai-conf-low';
        const confIcon = conf.level === 'high' ? 'verified' : conf.level === 'medium' ? 'gpp_maybe' : 'gpp_bad';

        html += `
            <div class="xai-section">
                <div class="xai-section-head" data-xai-toggle="xai-confidence-content">
                    <span class="material-icons-round">verified_user</span>
                    <span>Veri Güvenilirlik Raporu</span>
                    <span class="xai-conf-badge ${confClass}">${conf.percentage}%</span>
                    <span class="material-icons-round xai-chevron">expand_more</span>
                </div>
                <div class="xai-section-body xai-collapsed" id="xai-confidence-content">
                    <div class="xai-conf-meter">
                        <div class="xai-conf-bar">
                            <div class="xai-conf-fill ${confClass}" style="width:${conf.percentage}%"></div>
                        </div>
                        <div class="xai-conf-label">
                            <span class="material-icons-round ${confClass}">${confIcon}</span>
                            <span>${conf.text}</span>
                        </div>
                    </div>
        `;

        if (conf.sources && conf.sources.length > 0) {
            html += '<div class="xai-sources-grid">';
            conf.sources.forEach(src => {
                const relClass = src.reliability_class === 'high' ? 'xai-rel-high' :
                                 src.reliability_class === 'low' ? 'xai-rel-low' : 'xai-rel-off';
                const relIcon = src.reliability_class === 'high' ? '✅' :
                                src.reliability_class === 'low' ? '⚠️' : '❌';
                html += `
                    <div class="xai-source-card ${relClass}">
                        <div class="xai-source-head">
                            <span class="xai-source-icon">${relIcon}</span>
                            <strong>${src.name}</strong>
                        </div>
                        <div class="xai-source-detail">${src.detail}</div>
                        <div class="xai-source-origin">${src.source}</div>
                    </div>
                `;
            });
            html += '</div>';
        }

        html += '</div></div>';
    }

    // ═══ 3. KATMAN ETKİ ANALİZİ ═══
    if (xai.factors && xai.factors.length > 0) {
        html += `
            <div class="xai-section">
                <div class="xai-section-head" data-xai-toggle="xai-factors-content">
                    <span class="material-icons-round">analytics</span>
                    <span>Katman Etki Analizi</span>
                    <span class="xai-factor-count">${xai.factors.length} katman</span>
                    <span class="material-icons-round xai-chevron">expand_more</span>
                </div>
                <div class="xai-section-body xai-collapsed" id="xai-factors-content">
        `;

        xai.factors.forEach(f => {
            const barColor = _getFactorColor(f.key);
            html += `
                <div class="xai-factor-card">
                    <div class="xai-factor-head">
                        <span class="xai-factor-emoji">${f.emoji}</span>
                        <div class="xai-factor-info">
                            <strong>${f.name}</strong>
                            <span class="xai-factor-meta">Ağırlık: %${f.weight} · Etki: %${f.influence_pct}</span>
                        </div>
                        <div class="xai-factor-score-wrap">
                            <span class="xai-factor-score">${f.score}</span>
                            <span class="xai-factor-level xai-lvl-${f.level === 'Çok Yüksek' || f.level === 'Yüksek' ? 'high' : f.level === 'Orta' ? 'mid' : 'low'}">${f.level}</span>
                        </div>
                    </div>
                    <div class="xai-factor-bar-wrap">
                        <div class="xai-factor-bar">
                            <div class="xai-factor-bar-fill" style="width:${Math.min(f.score, 100)}%;background:${barColor}"></div>
                        </div>
                    </div>
                    <div class="xai-factor-comment">${f.comment}</div>
                    <div class="xai-factor-source">
                        <span class="material-icons-round" style="font-size:11px">database</span>
                        Kaynak: ${f.data_source}
                    </div>
                </div>
            `;
        });

        html += '</div></div>';
    }

    // ═══ 4. AI KARAR AĞACI — Adım adım süreç ═══
    if (xai.decisions && xai.decisions.length > 0) {
        html += `
            <div class="xai-section">
                <div class="xai-section-head" data-xai-toggle="xai-decisions-content">
                    <span class="material-icons-round">account_tree</span>
                    <span>AI Karar Süreci</span>
                    <span class="xai-factor-count">${xai.decisions.length} adım</span>
                    <span class="material-icons-round xai-chevron">expand_more</span>
                </div>
                <div class="xai-section-body xai-collapsed" id="xai-decisions-content">
                    <div class="xai-timeline">
        `;

        xai.decisions.forEach((d, i) => {
            const typeClass = d.type === 'danger' ? 'xai-tl-danger' :
                              d.type === 'warning' ? 'xai-tl-warning' :
                              d.type === 'success' ? 'xai-tl-success' : 'xai-tl-info';
            html += `
                <div class="xai-tl-item ${typeClass}">
                    <div class="xai-tl-dot">
                        <span class="material-icons-round">${d.icon || 'circle'}</span>
                    </div>
                    <div class="xai-tl-content">
                        <div class="xai-tl-step">Adım ${d.step}</div>
                        <h5 class="xai-tl-title">${d.title}</h5>
                        <p class="xai-tl-desc">${d.description}</p>
                        <div class="xai-tl-reason">
                            <span class="material-icons-round">lightbulb</span>
                            <span>${d.reasoning}</span>
                        </div>
                    </div>
                </div>
            `;
        });

        html += '</div></div></div>';
    }

    // ═══ 5. MALİYET GEREKÇESİ ═══
    if (xai.cost_reasoning && xai.cost_reasoning.length > 0) {
        html += `
            <div class="xai-section">
                <div class="xai-section-head" data-xai-toggle="xai-cost-content">
                    <span class="material-icons-round">account_balance_wallet</span>
                    <span>Maliyet Gerekçesi</span>
                    <span class="material-icons-round xai-chevron">expand_more</span>
                </div>
                <div class="xai-section-body xai-collapsed" id="xai-cost-content">
        `;

        xai.cost_reasoning.forEach(cr => {
            html += `
                <div class="xai-cost-card">
                    <div class="xai-cost-head">
                        <span class="material-icons-round">${cr.icon || 'info'}</span>
                        <strong>${cr.title}</strong>
                    </div>
                    <div class="xai-cost-text">${_formatMarkdown(cr.text)}</div>
                </div>
            `;
        });

        html += '</div></div>';
    }

    // ═══ 6. İYİLEŞTİRME ÖNERİLERİ ═══
    if (xai.suggestions && xai.suggestions.length > 0) {
        html += `
            <div class="xai-section">
                <div class="xai-section-head" data-xai-toggle="xai-suggest-content">
                    <span class="material-icons-round">tips_and_updates</span>
                    <span>AI Öneriler</span>
                    <span class="xai-factor-count">${xai.suggestions.length} öneri</span>
                    <span class="material-icons-round xai-chevron">expand_more</span>
                </div>
                <div class="xai-section-body xai-collapsed" id="xai-suggest-content">
        `;

        xai.suggestions.forEach(s => {
            const prioClass = s.priority === 'high' ? 'xai-sug-high' :
                              s.priority === 'medium' ? 'xai-sug-mid' : 'xai-sug-low';
            const prioLabel = s.priority === 'high' ? 'Önemli' :
                              s.priority === 'medium' ? 'Orta' : 'Düşük';
            html += `
                <div class="xai-suggest-card ${prioClass}">
                    <div class="xai-suggest-head">
                        <span class="material-icons-round">${s.icon || 'lightbulb'}</span>
                        <strong>${s.title}</strong>
                        <span class="xai-sug-prio">${prioLabel}</span>
                    </div>
                    <div class="xai-suggest-text">${s.text}</div>
                </div>
            `;
        });

        html += '</div></div>';
    }

    // ═══ FOOTER ═══
    html += `
        <div class="xai-footer">
            <span class="material-icons-round">auto_awesome</span>
            <span>Bu rapor, GeoPath Açıklanabilir AI motoru tarafından otomatik olarak üretilmiştir.</span>
        </div>
    `;

    body.innerHTML = html;

    // ── Accordion toggle event listeners ──
    body.querySelectorAll('[data-xai-toggle]').forEach(head => {
        head.addEventListener('click', () => {
            const targetId = head.dataset.xaiToggle;
            const target = document.getElementById(targetId);
            if (!target) return;

            const isCollapsed = target.classList.contains('xai-collapsed');
            // Close all sections first
            body.querySelectorAll('.xai-section-body').forEach(sb => sb.classList.add('xai-collapsed'));
            body.querySelectorAll('.xai-chevron').forEach(ch => ch.style.transform = 'rotate(0deg)');

            if (isCollapsed) {
                target.classList.remove('xai-collapsed');
                head.querySelector('.xai-chevron').style.transform = 'rotate(180deg)';
            }
        });
    });

    // Auto-expand first section
    const firstToggle = body.querySelector('[data-xai-toggle]');
    if (firstToggle) firstToggle.click();
}


// ── Helpers ──
function _formatMarkdown(text) {
    if (!text) return '';
    return text
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\n\n/g, '</p><p>')
        .replace(/\n/g, '<br>');
}

function _getFactorColor(key) {
    const colors = {
        slope: '#f87171',
        seismic: '#a78bfa',
        soil: '#fbbf24',
        hydrology: '#60a5fa',
        vegetation: '#34d399',
        settlement: '#94a3b8'
    };
    return colors[key] || '#888';
}
