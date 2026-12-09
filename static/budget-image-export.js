/* Budget image export: presentation, rendering, capture and disposal stay together. */
(() => {
'use strict';

// --- HTML escape helper (XSS prevention) ---
function esc(str) {
    const d = document.createElement('div');
    d.textContent = str;
    return d.innerHTML;
}

const EXPORT_COLORS = [
    '#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6',
    '#ec4899', '#14b8a6', '#f97316', '#6366f1', '#84cc16',
    '#06b6d4', '#e11d48'
];

function formatCurrency(amount) {
    return new Intl.NumberFormat('da-DK', {
        style: 'decimal', minimumFractionDigits: 0, maximumFractionDigits: 0
    }).format(Math.round(amount)) + ' kr';
}

// Own the complete export transaction. Reject on failure; callers only manage UI state.
async function download(level) {
    if (level !== 'summary' && level !== 'detailed') {
        throw new Error('Ukendt eksportniveau');
    }
    let exportDiv;
    let chart;
    let url;
    try {
        const response = await fetch('/budget/api/export-data');
        if (!response.ok) throw new Error('Kunne ikke hente data');
        const data = await response.json();
        exportDiv = buildExportDiv(data, level);
        document.body.appendChild(exportDiv);
        chart = renderExportChart(exportDiv, data.category_totals);

        // Fixed off-screen coordinates would also displace the SVG capture clone.
        exportDiv.style.position = '';
        exportDiv.style.left = '';
        exportDiv.style.top = '';
        const blob = await htmlToImage.toBlob(exportDiv, {
            backgroundColor: exportDiv.style.backgroundColor,
            pixelRatio: 2,
        });
        if (!blob) throw new Error('Kunne ikke danne billede');
        url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        const now = new Date();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        const prefix = level === 'summary' ? 'budget-oversigt' : 'budget-detaljer';
        link.href = url;
        link.download = `${prefix}-${now.getFullYear()}-${month}.png`;
        link.click();
    } finally {
        chart?.destroy();
        exportDiv?.remove();
        // Allow the browser to consume the URL before releasing it, even if click fails.
        if (url) setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
}

function summaryCard(label, amount, color, cardBg, borderColor) {
    return `<div style="flex:1;background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:12px;text-align:center;">
        <div style="font-size:12px;color:${color};margin-bottom:4px;">${esc(label)}</div>
        <div style="font-size:16px;font-weight:700;">${formatCurrency(amount)}</div>
    </div>`;
}

function buildExportDiv(data, level) {
    const isDark = document.documentElement.classList.contains('dark');
    const div = document.createElement('div');
    div.style.cssText = 'position:fixed;left:-9999px;top:0;width:400px;padding:24px;font-family:system-ui,-apple-system,sans-serif;';
    div.style.backgroundColor = isDark ? '#111827' : '#ffffff';
    div.style.color = isDark ? '#f9fafb' : '#111827';

    const textMuted = isDark ? '#9ca3af' : '#6b7280';
    const cardBg = isDark ? '#1f2937' : '#f9fafb';
    const borderColor = isDark ? '#374151' : '#e5e7eb';

    let html = '';

    // Header
    html += `<div style="text-align:center;margin-bottom:20px;">
        <div style="font-size:20px;font-weight:700;">Budget oversigt</div>
        <div style="font-size:14px;color:${textMuted};">${esc(data.date_label)}</div>
    </div>`;

    // Summary cards
    html += `<div style="display:flex;gap:8px;margin-bottom:16px;">`;
    html += summaryCard('Indkomst', data.total_income, '#10b981', cardBg, borderColor);
    html += summaryCard('Udgifter', data.total_expenses, '#ef4444', cardBg, borderColor);
    html += `</div>`;

    // Remaining
    const remainColor = data.remaining >= 0 ? '#10b981' : '#ef4444';
    html += `<div style="background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:16px;text-align:center;margin-bottom:16px;">
        <div style="font-size:12px;color:${textMuted};margin-bottom:4px;">Til fri brug</div>
        <div style="font-size:24px;font-weight:700;color:${remainColor};">${formatCurrency(data.remaining)}</div>`;
    if (data.total_income > 0) {
        const pct = Math.round((data.remaining / data.total_income) * 100);
        html += `<div style="font-size:12px;color:${textMuted};">${pct}% af indkomst</div>`;
    }
    html += `</div>`;

    // Pie chart placeholder
    html += `<div id="export-chart-container" style="background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:16px;margin-bottom:16px;">
        <div style="font-size:14px;font-weight:600;margin-bottom:12px;">Udgiftsfordeling</div>
        <div id="export-chart-img" style="text-align:center;"></div>
    </div>`;

    // Category totals
    const catEntries = Object.entries(data.category_totals);
    if (catEntries.length > 0) {
        html += `<div style="background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:16px;margin-bottom:16px;">
            <div style="font-size:14px;font-weight:600;margin-bottom:12px;">Kategorier</div>`;
        catEntries.forEach(([name, info], i) => {
            const color = EXPORT_COLORS[i % EXPORT_COLORS.length];
            const pct = data.total_expenses > 0
                ? Math.round((info.total / data.total_expenses) * 100) : 0;
            const border = i < catEntries.length - 1
                ? `border-bottom:1px solid ${borderColor};` : '';
            html += `<div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;${border}">
                <div style="display:flex;align-items:center;gap:8px;">
                    <div style="width:8px;height:8px;border-radius:50%;background:${color};"></div>
                    <span style="font-size:13px;">${esc(name)}</span>
                </div>
                <div style="text-align:right;">
                    <span style="font-size:13px;font-weight:500;">${formatCurrency(info.total)}</span>
                    <span style="font-size:11px;color:${textMuted};margin-left:6px;">${pct}%</span>
                </div>
            </div>`;
        });
        html += `</div>`;
    }

    // Detailed level
    if (level === 'detailed') {
        if (data.incomes.length > 0) {
            html += `<div style="background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:16px;margin-bottom:16px;">
                <div style="font-size:14px;font-weight:600;margin-bottom:12px;">Indkomst</div>`;
            data.incomes.forEach((inc, i) => {
                const border = i < data.incomes.length - 1
                    ? `border-bottom:1px solid ${borderColor};` : '';
                html += `<div style="display:flex;justify-content:space-between;padding:6px 0;${border}">
                    <span style="font-size:13px;">${esc(inc.person)}</span>
                    <span style="font-size:13px;font-weight:500;">${formatCurrency(inc.amount)}</span>
                </div>`;
            });
            html += `</div>`;
        }

        Object.entries(data.expenses_by_category).forEach(([catName, expenses]) => {
            html += `<div style="background:${cardBg};border:1px solid ${borderColor};border-radius:12px;padding:16px;margin-bottom:16px;">
                <div style="font-size:14px;font-weight:600;margin-bottom:8px;">${esc(catName)}</div>`;
            expenses.forEach((exp, i) => {
                const border = i < expenses.length - 1
                    ? `border-bottom:1px solid ${borderColor};` : '';
                html += `<div style="display:flex;justify-content:space-between;padding:6px 0;${border}">
                    <span style="font-size:13px;">${esc(exp.name)}</span>
                    <span style="font-size:13px;font-weight:500;">${formatCurrency(exp.amount)}</span>
                </div>`;
            });
            html += `</div>`;
        });
    }

    // Watermark
    html += `<div style="text-align:center;padding-top:8px;font-size:11px;color:${textMuted};opacity:0.6;">${esc(window.location.origin)}</div>`;

    div.innerHTML = html;
    return div;
}

function renderExportChart(exportDiv, categoryTotals) {
    const entries = Object.entries(categoryTotals);
    if (entries.length === 0) return;

    // Render the chart on a canvas placed directly inside the export div.
    // html-to-image handles <canvas> natively (calls toDataURL internally),
    // which is more reliable than an intermediate data-URL <img>.
    const container = exportDiv.querySelector('#export-chart-img');
    const canvas = document.createElement('canvas');
    canvas.width = 300;
    canvas.height = 300;
    canvas.style.cssText = 'width:200px;height:200px;margin:0 auto;display:block;';
    container.appendChild(canvas);

    return new Chart(canvas, {
        type: 'doughnut',
        data: {
            labels: entries.map(([name]) => name),
            datasets: [{
                data: entries.map(([, info]) => info.total),
                backgroundColor: entries.map((_, i) => EXPORT_COLORS[i % EXPORT_COLORS.length]),
                borderWidth: 0,
            }],
        },
        options: {
            animation: false,
            responsive: false,
            cutout: '60%',
            plugins: { legend: { display: false } },
        },
    });
}

window.BudgetImageExport = Object.freeze({ download });
})();
