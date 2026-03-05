/**
 * Shape Recognition Dashboard - Frontend Application
 */

const API_BASE = '';

// ═══════════════════════════════════════════════════════════════════════════════
// State
// ═══════════════════════════════════════════════════════════════════════════════

let currentPage = 'dashboard';
let stats = null;
let chartTypes = null;
let chartCategories = null;
let dataTypes = [];  // Available data types from API

// ═══════════════════════════════════════════════════════════════════════════════
// Data Types
// ═══════════════════════════════════════════════════════════════════════════════

async function loadDataTypes() {
    /**
     * Load available data types from the API.
     */
    if (dataTypes.length > 0) return;  // Already loaded

    try {
        const response = await api('/api/data-types');
        dataTypes = response.data_types || [];
    } catch (error) {
        console.error('Failed to load data types:', error);
        // Fallback data types
        dataTypes = [
            { id: 'free_text', name: 'Free Text', max_chars: 200, description: 'Any text content' },
            { id: 'date', name: 'Date', max_chars: 10, description: 'Date format (e.g., 03/15/2024)' },
            { id: 'year', name: 'Year', max_chars: 4, description: '4-digit year (e.g., 2024)' },
            { id: 'number', name: 'Number', max_chars: 15, description: 'Formatted number (e.g., 1,500 or 2M)' },
            { id: 'percentage', name: 'Percentage', max_chars: 6, description: 'Percentage (e.g., 85%)' },
            { id: 'currency', name: 'Currency', max_chars: 15, description: 'Currency (e.g., $1,234)' },
            { id: 'short_label', name: 'Short Label', max_chars: 25, description: '1-3 concise words' },
            { id: 'title', name: 'Title', max_chars: 50, description: 'Heading text (5-8 words)' },
            { id: 'description', name: 'Description', max_chars: 150, description: 'Longer explanatory text' }
        ];
    }
}

function populateDataTypeCheckboxes(applicability) {
    /**
     * Populate the data type checkboxes in the classify modal.
     */
    const container = document.getElementById('dataTypeCheckboxes');
    const suggestionEl = document.getElementById('dataTypeSuggestion');

    if (!container) return;

    // Show auto-detection suggestion
    const suggestedType = applicability?.suggested_data_type || '';
    const confidence = applicability?.data_type_confidence || 0;

    if (suggestedType && confidence > 0) {
        const confPercent = Math.round(confidence * 100);
        const typeName = suggestedType.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        suggestionEl.innerHTML = `
            Suggested: <strong>${typeName}</strong>
            <span class="confidence">(${confPercent}% confidence)</span>
        `;
    } else {
        suggestionEl.innerHTML = 'Select data types this shape should accept';
    }

    // Get currently selected data types
    const selectedTypes = applicability?.data_types || ['free_text'];

    // Render checkboxes
    let html = '';
    dataTypes.forEach(dt => {
        const isChecked = selectedTypes.includes(dt.id);
        html += `
            <label class="data-type-checkbox-label" title="${dt.description}">
                <input type="checkbox" name="dataType" value="${dt.id}" ${isChecked ? 'checked' : ''}>
                <span>${dt.name}</span>
                <span class="max-chars">${dt.max_chars} chars</span>
            </label>
        `;
    });

    container.innerHTML = html;
}

function getSelectedDataTypes() {
    /**
     * Get the list of selected data types from checkboxes.
     */
    const checkboxes = document.querySelectorAll('input[name="dataType"]:checked');
    const selected = Array.from(checkboxes).map(cb => cb.value);
    return selected.length > 0 ? selected : ['free_text'];
}

// ═══════════════════════════════════════════════════════════════════════════════
// API Helpers
// ═══════════════════════════════════════════════════════════════════════════════

async function api(endpoint, options = {}) {
    try {
        const response = await fetch(`${API_BASE}${endpoint}`, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options.headers,
            },
        });

        if (!response.ok) {
            throw new Error(`API error: ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Navigation
// ═══════════════════════════════════════════════════════════════════════════════

function initNavigation() {
    document.querySelectorAll('.nav-item').forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const page = item.dataset.page;
            navigateTo(page);
        });
    });
}

function navigateTo(page) {
    // Update nav
    document.querySelectorAll('.nav-item').forEach(item => {
        item.classList.toggle('active', item.dataset.page === page);
    });

    // Update pages
    document.querySelectorAll('.page').forEach(p => {
        p.classList.toggle('active', p.id === `page-${page}`);
    });

    currentPage = page;

    // Load page data
    switch (page) {
        case 'dashboard':
            loadDashboard();
            break;
        case 'shapes':
            loadShapes();
            break;
        case 'templates':
            loadTemplates();
            break;
        case 'history':
            loadHistory();
            break;
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Dashboard
// ═══════════════════════════════════════════════════════════════════════════════

async function loadDashboard() {
    await Promise.all([
        loadStats(),
        loadRecentHistory(),
    ]);
}

async function loadStats() {
    try {
        stats = await api('/api/stats');

        document.getElementById('statTotalShapes').textContent = stats.total_shapes;
        document.getElementById('statTemplates').textContent = stats.total_templates;
        document.getElementById('statStyles').textContent = stats.total_styles;
        document.getElementById('statExtractions').textContent = stats.recent_extractions;

        // Update charts
        updateCharts(stats);
    } catch (error) {
        console.error('Failed to load stats:', error);
    }
}

function updateCharts(data) {
    const colors = [
        '#3b82f6', '#22c55e', '#a855f7', '#f97316', '#ef4444', '#06b6d4'
    ];

    // Shape Types Chart
    if (chartTypes) chartTypes.destroy();

    const typeCtx = document.getElementById('chartShapeTypes').getContext('2d');
    chartTypes = new Chart(typeCtx, {
        type: 'doughnut',
        data: {
            labels: Object.keys(data.shapes_by_type),
            datasets: [{
                data: Object.values(data.shapes_by_type),
                backgroundColor: colors,
                borderWidth: 0,
            }]
        },
        options: {
            responsive: true,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: { color: '#94a3b8', padding: 16 }
                }
            }
        }
    });

    // Categories Chart
    if (chartCategories) chartCategories.destroy();

    const catCtx = document.getElementById('chartCategories').getContext('2d');
    chartCategories = new Chart(catCtx, {
        type: 'bar',
        data: {
            labels: Object.keys(data.shapes_by_category),
            datasets: [{
                label: 'Shapes',
                data: Object.values(data.shapes_by_category),
                backgroundColor: colors[0],
                borderRadius: 6,
            }]
        },
        options: {
            responsive: true,
            plugins: {
                legend: { display: false }
            },
            scales: {
                x: {
                    grid: { display: false },
                    ticks: { color: '#94a3b8' }
                },
                y: {
                    grid: { color: '#334155' },
                    ticks: { color: '#94a3b8' }
                }
            }
        }
    });
}

async function loadRecentHistory() {
    try {
        const history = await api('/api/history?limit=5');
        const tbody = document.querySelector('#recentHistoryTable tbody');

        if (history.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="text-align: center; color: var(--text-muted);">No learning sessions yet</td></tr>';
            return;
        }

        tbody.innerHTML = history.map(h => `
            <tr>
                <td>${getFileName(h.pptx_path)}</td>
                <td>${h.slide_index}</td>
                <td>${h.suggested_template || '-'}</td>
                <td><span class="badge ${h.suggested_confidence >= 0.7 ? 'badge-success' : 'badge-warning'}">${(h.suggested_confidence * 100).toFixed(0)}%</span></td>
                <td>${h.shapes_extracted}</td>
                <td>${formatDate(h.learned_at)}</td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Failed to load history:', error);
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Shapes
// ═══════════════════════════════════════════════════════════════════════════════

async function loadShapes() {
    const type = document.getElementById('filterType').value;
    const category = document.getElementById('filterCategory').value;
    const tier = document.getElementById('filterTier')?.value;

    let url = '/api/shapes?limit=100';
    if (type) url += `&type=${type}`;
    if (category) url += `&category=${category}`;

    try {
        const shapes = await api(url);
        const grid = document.getElementById('shapesGrid');

        if (shapes.length === 0) {
            grid.innerHTML = '<div class="loading">No shapes found</div>';
            return;
        }

        // Show shapes immediately
        console.log(`[Shapes] Loaded ${shapes.length} shapes`);

        // Use applicability from API if available, otherwise infer from shape name/category
        const shapesWithApplicability = shapes.map(s => ({
            ...s,
            applicability: s.applicability || inferApplicabilityFromShape(s)
        }));

        // Filter by tier if selected
        let filteredShapes = shapesWithApplicability;
        if (tier) {
            filteredShapes = shapesWithApplicability.filter(s => s.applicability.tier === parseInt(tier));
        }

        // Render all shapes quickly using template-based visuals
        grid.innerHTML = filteredShapes.map((s, index) => {
            const app = s.applicability || { tier: 1, tier_name: 'Universal', auto_confidence: 0.5 };
            const tierClass = `tier-${app.tier}`;
            const confidence = ((app.auto_confidence || 0.5) * 100).toFixed(0);

            // Build shape data for modal
            const shapeData = {
                id: s.id,
                semantic_name: s.name,
                shape_type: s.type,
                auto_shape_type: guessShapeType(s.name?.toLowerCase() || '', s.category?.toLowerCase() || ''),
                fill_color: '4472C4',
                size: { w: s.aspect_ratio || 1, h: 1 },
                applicability: app,
                meta_tags: { shape_pattern: s.category },
                has_svg_path: s.has_svg_path
            };

            // Render actual geometry if available, otherwise use template
            let shapeVisual;
            if (s.points && s.points.length >= 3) {
                // Use actual polygon points from database
                shapeVisual = renderPolygonPoints(s.points, '4472C4');
            } else if (s.auto_shape_type) {
                // Use auto_shape_type from database
                shapeVisual = renderShapeVisual({ auto_shape_type: s.auto_shape_type, shape_type: s.type }, '4472C4');
            } else {
                // Guess from name/category
                const shapeType = guessShapeType(s.name?.toLowerCase() || '', s.category?.toLowerCase() || '');
                shapeVisual = renderShapeVisual({ auto_shape_type: shapeType, shape_type: s.type }, '4472C4');
            }

            // Store shape data for click handler
            window._shapeRegistry = window._shapeRegistry || {};
            window._shapeRegistry[s.id] = shapeData;

            // Use data attribute for shape ID to avoid escaping issues
            return `
                <div class="shape-card shape-card-clickable" data-shape-id="${s.id}" onclick="handleShapeCardClick(this)">
                    <div class="shape-card-preview" id="preview-${s.id}">
                        ${shapeVisual}
                    </div>
                    <h4>${s.name}</h4>
                    <div class="shape-id">${s.id}</div>
                    <div class="shape-meta">
                        <span class="shape-tag type-${s.type}">${s.type}</span>
                        <span class="shape-tag">${s.category || 'unknown'}</span>
                        <span class="tier-badge ${tierClass}">${app.tier_name}</span>
                    </div>
                    <div class="confidence-bar">
                        <div class="confidence-fill" style="width: ${confidence}%"></div>
                    </div>
                </div>
            `;
        }).join('');

        // Note: Actual geometry loading available when clicking on a shape
    } catch (error) {
        console.error('Failed to load shapes:', error);
    }
}

// Render shape visual for registry - fetch actual shape data
async function renderShapeVisualFromRegistry(shape) {
    const color = '4472C4'; // Default blue

    // Try to get full shape data with SVG path
    try {
        const fullShape = await api(`/api/shapes/${shape.id}`);
        if (fullShape.svg_path) {
            return renderSvgPath(fullShape.svg_path, color);
        }
        if (fullShape.points && fullShape.points.length > 0) {
            return renderPolygonPoints(fullShape.points, color);
        }
    } catch (e) {
        // Fall back to template-based rendering
    }

    // Fallback to template-based rendering
    const category = (shape.category || '').toLowerCase();
    const name = (shape.name || '').toLowerCase();
    let shapeType = guessShapeType(name, category);
    return renderShapeVisual({ auto_shape_type: shapeType, shape_type: shape.type }, color);
}

// Infer applicability from shape data (client-side, no API call)
function inferApplicabilityFromShape(shape) {
    const name = (shape.name || '').toLowerCase();
    const category = (shape.category || '').toLowerCase();
    const id = (shape.id || '').toLowerCase();

    // Check for chevron/arrow shapes - template specific
    if (name.includes('chevron') || id.includes('chevron')) {
        return {
            tier: 2,
            tier_name: 'Template-Specific',
            preferred_templates: ['process_horizontal', 'chevron_process'],
            disallowed_templates: ['funnel', 'pyramid'],
            orientation: 'horizontal',
            auto_confidence: 0.85
        };
    }

    if (category === 'arrow' || name.includes('arrow')) {
        return {
            tier: 2,
            tier_name: 'Template-Specific',
            preferred_templates: ['process_horizontal', 'timeline'],
            disallowed_templates: [],
            orientation: name.includes('down') || name.includes('up') ? 'vertical' : 'horizontal',
            auto_confidence: 0.8
        };
    }

    // Trapezoid/funnel shapes
    if (name.includes('trapezoid') || name.includes('funnel')) {
        return {
            tier: 2,
            tier_name: 'Template-Specific',
            preferred_templates: ['funnel', 'pyramid'],
            disallowed_templates: ['process_horizontal'],
            orientation: 'vertical',
            auto_confidence: 0.85
        };
    }

    // Flowchart shapes
    if (category === 'flowchart' || name.includes('flowchart') || name.includes('decision')) {
        return {
            tier: 2,
            tier_name: 'Template-Specific',
            preferred_templates: ['flowchart', 'process_horizontal'],
            disallowed_templates: [],
            orientation: 'any',
            auto_confidence: 0.8
        };
    }

    // Builtin geometric shapes are universal
    if (id.startsWith('builtin_') || category === 'geometric') {
        return {
            tier: 1,
            tier_name: 'Universal',
            preferred_templates: [],
            disallowed_templates: [],
            orientation: 'any',
            auto_confidence: 0.9
        };
    }

    // Learned/custom shapes default to unique
    if (id.startsWith('learned_') || shape.type === 'freeform') {
        return {
            tier: 3,
            tier_name: 'Unique',
            preferred_templates: [],
            disallowed_templates: [],
            orientation: 'any',
            auto_confidence: 0.6
        };
    }

    // Default to universal
    return {
        tier: 1,
        tier_name: 'Universal',
        preferred_templates: [],
        disallowed_templates: [],
        orientation: 'any',
        auto_confidence: 0.5
    };
}

// Guess shape type from name and category
function guessShapeType(name, category) {
    if (category === 'arrow' || name.includes('arrow') || name.includes('chevron')) {
        if (name.includes('chevron') || name.includes('notched')) return 'CHEVRON';
        if (name.includes('right')) return 'RIGHT_ARROW';
        if (name.includes('left')) return 'LEFT_ARROW';
        if (name.includes('down')) return 'DOWN_ARROW';
        if (name.includes('up')) return 'UP_ARROW';
        return 'RIGHT_ARROW';
    }
    if (name.includes('trapezoid') || name.includes('funnel')) return 'TRAPEZOID';
    if (name.includes('diamond')) return 'DIAMOND';
    if (name.includes('hexagon')) return 'HEXAGON';
    if (name.includes('pentagon')) return 'PENTAGON';
    if (name.includes('star')) return 'STAR_5_POINT';
    if (name.includes('circle') || name.includes('oval')) return 'OVAL';
    if (name.includes('rounded')) return 'ROUNDED_RECTANGLE';
    if (category === 'flowchart') {
        if (name.includes('decision')) return 'FLOWCHART_DECISION';
        if (name.includes('terminator')) return 'FLOWCHART_TERMINATOR';
        return 'FLOWCHART_PROCESS';
    }
    return 'RECTANGLE';
}

// Render actual SVG path from PPTX extraction
function renderSvgPath(svgPath, color) {
    return `<svg viewBox="0 0 100 100" class="shape-svg" preserveAspectRatio="xMidYMid meet">
        <path d="${svgPath}" fill="#${color}" transform="scale(0.01)"/>
    </svg>`;
}

// Render polygon from extracted points
function renderPolygonPoints(points, color) {
    if (!points || points.length < 3) {
        return renderShapeVisual({ auto_shape_type: 'RECTANGLE' }, color);
    }

    // Normalize points to fit in viewBox
    const xs = points.map(p => p[0]);
    const ys = points.map(p => p[1]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);

    const width = maxX - minX || 1;
    const height = maxY - minY || 1;
    const scale = 90 / Math.max(width, height);

    const normalizedPoints = points.map(p => {
        const x = 5 + (p[0] - minX) * scale;
        const y = 5 + (p[1] - minY) * scale;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');

    return `<svg viewBox="0 0 100 100" class="shape-svg" preserveAspectRatio="xMidYMid meet">
        <polygon points="${normalizedPoints}" fill="#${color}"/>
    </svg>`;
}

// Open modal for shapes from registry
function openShapeModalFromRegistry(shapeData) {
    console.log('[openShapeModalFromRegistry] Called with:', shapeData);
    if (!shapeData) {
        console.error('[openShapeModalFromRegistry] No shape data provided!');
        alert('Error: Shape data not found. Please refresh the page.');
        return;
    }
    currentShapeData = shapeData;
    const modal = document.getElementById('shapeClassifyModal');
    if (!modal) {
        console.error('[openShapeModalFromRegistry] Modal element not found!');
        return;
    }
    modal.classList.remove('hidden');

    const app = shapeData.applicability || { tier: 1, auto_confidence: 0.5, allowed_templates: [], preferred_templates: [], orientation: 'any' };

    // Shape preview
    const previewBox = document.getElementById('modalShapePreview');
    previewBox.innerHTML = renderShapeVisual(shapeData, '4472C4');

    // Shape info
    document.getElementById('modalShapeName').textContent = shapeData.semantic_name || 'Unknown';
    document.getElementById('modalShapeType').textContent = shapeData.shape_type || 'Unknown';
    document.getElementById('modalShapePattern').textContent = shapeData.meta_tags?.shape_pattern || shapeData.auto_shape_type || 'Unknown';
    document.getElementById('modalShapeSize').textContent = 'From database';

    const fillSpan = document.getElementById('modalShapeFill');
    fillSpan.innerHTML = `<span class="color-swatch" style="background-color: #4472C4"></span> #4472C4`;

    // Smart suggestion
    const tierNames = { 1: 'Universal', 2: 'Template-Specific', 3: 'Unique' };
    document.getElementById('suggestedTier').textContent = tierNames[app.tier] || 'Universal';
    document.getElementById('suggestedConfidence').textContent = `${((app.auto_confidence || 0.5) * 100).toFixed(0)}% confidence`;

    const suggestedTemplates = app.preferred_templates?.length > 0
        ? `Suggested for: ${app.preferred_templates.join(', ')}`
        : 'Works on all templates';
    document.getElementById('suggestedTemplates').textContent = suggestedTemplates;

    // Pre-select current tier
    document.querySelectorAll('input[name="shapeTier"]').forEach(radio => {
        radio.checked = parseInt(radio.value) === app.tier;
    });

    // Pre-select orientation
    document.querySelectorAll('input[name="shapeOrientation"]').forEach(radio => {
        radio.checked = radio.value === (app.orientation || 'any');
    });

    // Show/hide template selection based on tier
    updateTemplateSelectionVisibility();

    // Populate template checkboxes
    populateTemplateCheckboxes(app);

    // Populate data type checkboxes
    loadDataTypes().then(() => {
        populateDataTypeCheckboxes(app);
    });

    // Add tier change listener (remove old ones first to avoid duplicates)
    document.querySelectorAll('input[name="shapeTier"]').forEach(radio => {
        radio.removeEventListener('change', updateTemplateSelectionVisibility);
        radio.addEventListener('change', updateTemplateSelectionVisibility);
    });
}

// ═══════════════════════════════════════════════════════════════════════════════
// Templates
// ═══════════════════════════════════════════════════════════════════════════════

async function loadTemplates() {
    try {
        const templates = await api('/api/templates');
        const list = document.getElementById('templatesList');

        if (templates.length === 0) {
            list.innerHTML = '<div class="loading">No templates found</div>';
            return;
        }

        list.innerHTML = templates.map(t => `
            <div class="template-card">
                <div class="template-header">
                    <div>
                        <h3>${t.name}</h3>
                        <span class="template-badge ${t.is_builtin ? '' : 'custom'}">${t.is_builtin ? 'Built-in' : 'Learned'}</span>
                    </div>
                    <span style="color: var(--text-muted)">${t.category}</span>
                </div>
                ${t.description ? `<p class="template-description">${t.description}</p>` : ''}
                <div class="template-styles">
                    ${t.styles.map(s => `
                        <span class="style-chip" title="Confidence: ${(s.confidence_score * 100).toFixed(0)}%">
                            ${s.style_name}
                        </span>
                    `).join('')}
                </div>
            </div>
        `).join('');
    } catch (error) {
        console.error('Failed to load templates:', error);
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Extraction
// ═══════════════════════════════════════════════════════════════════════════════

function initUpload() {
    const zone = document.getElementById('uploadZone');
    const input = document.getElementById('fileInput');
    const threshold = document.getElementById('optThreshold');
    const thresholdValue = document.getElementById('thresholdValue');

    // Threshold slider
    threshold.addEventListener('input', () => {
        thresholdValue.textContent = threshold.value;
    });

    // Click to upload
    zone.addEventListener('click', () => input.click());

    // Drag & drop
    zone.addEventListener('dragover', (e) => {
        e.preventDefault();
        zone.classList.add('dragover');
    });

    zone.addEventListener('dragleave', () => {
        zone.classList.remove('dragover');
    });

    zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('dragover');

        const file = e.dataTransfer.files[0];
        if (file && file.name.endsWith('.pptx')) {
            if (validateUploadSettings()) {
                uploadFile(file);
            }
        }
    });

    // File input change
    input.addEventListener('change', () => {
        if (input.files.length > 0) {
            if (validateUploadSettings()) {
                uploadFile(input.files[0]);
            } else {
                input.value = ''; // Clear the file input
            }
        }
    });
}

function validateUploadSettings() {
    const learnTemplate = document.getElementById('optLearnTemplate').checked;
    const templateType = document.getElementById('templateType').value;
    const useManualType = document.getElementById('useManualType').checked;

    const errors = [];

    // If learning template, require manual type selection
    if (learnTemplate) {
        if (templateType === 'auto') {
            errors.push('Please select a Template Type (not Auto-Detect) when learning templates.');
        }
        if (!useManualType) {
            errors.push('Please check "Use my selection instead of auto-detect" when learning templates.');
        }
    }

    if (errors.length > 0) {
        alert('Before uploading:\n\n' + errors.join('\n'));
        return false;
    }

    return true;
}

async function uploadFile(file) {
    const storeShapes = document.getElementById('optStoreShapes').checked;
    const learnTemplate = document.getElementById('optLearnTemplate').checked;
    const threshold = document.getElementById('optThreshold').value;

    // Get metadata values
    const templateType = document.getElementById('templateType').value;
    const templateName = document.getElementById('templateName').value;
    const templateDescription = document.getElementById('templateDescription').value;
    const templateTags = document.getElementById('templateTags').value;
    const useManualType = document.getElementById('useManualType').checked;

    // Debug logging
    console.log('[Upload Debug] templateType:', templateType, '| useManualType:', useManualType, '| learnTemplate:', learnTemplate);

    const formData = new FormData();
    formData.append('file', file);
    // Send booleans as strings for FastAPI compatibility
    formData.append('store_shapes', storeShapes ? 'true' : 'false');
    formData.append('learn_template', learnTemplate ? 'true' : 'false');
    formData.append('match_threshold', threshold);

    // Add metadata parameters
    console.log('[Upload Debug] Sending template_type:', templateType !== 'auto' ? templateType : 'NOT SENT (auto)');
    if (templateType && templateType !== 'auto') {
        formData.append('template_type', templateType);
    }
    if (templateName) {
        formData.append('template_name', templateName);
    }
    if (templateDescription) {
        formData.append('description', templateDescription);
    }
    if (templateTags) {
        formData.append('tags', templateTags);
    }
    // Send boolean as string for FastAPI compatibility
    formData.append('use_manual_type', useManualType ? 'true' : 'false');

    const resultsDiv = document.getElementById('extractResults');
    const statsDiv = document.getElementById('resultStats');
    const slidesDiv = document.getElementById('resultSlides');
    const detectionResultDiv = document.getElementById('detectionResult');

    // Show loading
    resultsDiv.classList.remove('hidden');
    statsDiv.innerHTML = '<div class="loading"><div class="spinner"></div></div>';
    slidesDiv.innerHTML = '';
    detectionResultDiv.classList.add('hidden');

    try {
        const response = await fetch('/api/extract', {
            method: 'POST',
            body: formData,
        });

        if (!response.ok) {
            throw new Error(`Upload failed: ${response.status}`);
        }

        const result = await response.json();

        // Display detection results if available
        if (result.detected_category || result.final_template_type) {
            detectionResultDiv.classList.remove('hidden');

            const categoryEl = document.getElementById('detectedCategory');
            const confidenceEl = document.getElementById('confidenceBadge');

            // Show detected category
            const displayCategory = result.final_template_type || result.detected_category || 'generic';
            categoryEl.textContent = displayCategory.replace(/_/g, ' ');

            // Show confidence with color coding
            if (result.detected_confidence !== null && result.detected_confidence !== undefined) {
                const confidence = result.detected_confidence;
                const confidencePercent = (confidence * 100).toFixed(0);
                let confidenceClass = 'low';
                if (confidence >= 0.7) confidenceClass = 'high';
                else if (confidence >= 0.4) confidenceClass = 'medium';

                confidenceEl.textContent = `${confidencePercent}% confidence`;
                confidenceEl.className = `confidence-badge ${confidenceClass}`;
            } else {
                confidenceEl.textContent = 'Manual selection';
                confidenceEl.className = 'confidence-badge high';
            }
        }

        // Display stats
        statsDiv.innerHTML = `
            <div class="result-stat">
                <span class="value">${result.slide_count}</span>
                <span class="label">Slides</span>
            </div>
            <div class="result-stat">
                <span class="value">${result.total_shapes}</span>
                <span class="label">Total Shapes</span>
            </div>
            <div class="result-stat">
                <span class="value">${result.custom_shapes}</span>
                <span class="label">Custom Shapes</span>
            </div>
            <div class="result-stat">
                <span class="value">${result.new_shapes_learned}</span>
                <span class="label">New Shapes Learned</span>
            </div>
        `;

        // Display match summary
        const matchHtml = Object.entries(result.match_summary)
            .map(([k, v]) => `<span class="badge badge-info">${k}: ${v}</span>`)
            .join(' ');

        statsDiv.innerHTML += `<div style="margin-top: 16px;">${matchHtml}</div>`;

        // Display template info if available
        if (result.template_name || result.tags) {
            let templateInfoHtml = '<div style="margin-top: 16px;">';
            if (result.template_name) {
                templateInfoHtml += `<span class="badge badge-success">Name: ${result.template_name}</span> `;
            }
            if (result.tags && result.tags.length > 0) {
                templateInfoHtml += result.tags.map(tag => `<span class="badge badge-info">#${tag}</span>`).join(' ');
            }
            templateInfoHtml += '</div>';
            statsDiv.innerHTML += templateInfoHtml;
        }

        // Display template learning result
        if (result.template_learned) {
            let learnedHtml = '<div class="template-learned-result" style="margin-top: 16px; padding: 12px; background: var(--success-bg, #dcfce7); border-radius: 8px;">';
            learnedHtml += `<strong style="color: var(--success-text, #166534);">Template Layout Learned!</strong><br>`;
            learnedHtml += `<span class="badge badge-success">ID: ${result.learned_template_id}</span> `;
            learnedHtml += `<span class="badge badge-info">${result.learned_components} components</span>`;
            if (result.learned_layout_rules) {
                const rules = result.learned_layout_rules;
                learnedHtml += `<div style="margin-top: 8px; font-size: 0.85em; color: var(--text-secondary);">`;
                learnedHtml += `Orientation: ${rules.orientation || 'N/A'} | `;
                learnedHtml += `Stages: ${rules.stage_count || 'N/A'} | `;
                learnedHtml += `Width Progression: ${rules.width_progression ? (rules.width_progression * 100).toFixed(0) + '%' : 'N/A'}`;
                learnedHtml += `</div>`;
            }
            learnedHtml += '</div>';
            statsDiv.innerHTML += learnedHtml;
        }

        // Display slides
        slidesDiv.innerHTML = result.slides.map(s => `
            <div class="slide-card">
                <h4>Slide ${s.index}</h4>
                <p>${s.total_shapes} shapes (${s.custom_shapes} custom)</p>
                <p>${s.unique_geometries} unique geometries</p>
            </div>
        `).join('');

        // Refresh dashboard stats
        loadStats();

        // Display shape preview panel with applicability info
        displayShapePreviewPanel(result);

    } catch (error) {
        statsDiv.innerHTML = `<div style="color: var(--accent-red);">Error: ${error.message}</div>`;
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Preview Panel
// ═══════════════════════════════════════════════════════════════════════════════

let currentShapeData = null;
let templateTypes = [];

// Load template types for the checkbox grid
async function loadTemplateTypes() {
    try {
        const response = await api('/api/template-types');
        templateTypes = response.categories.flatMap(cat =>
            cat.templates.map(t => ({ id: t.id, name: t.name, category: cat.label }))
        ).filter(t => t.id !== 'auto');
        console.log('[loadTemplateTypes] Loaded', templateTypes.length, 'templates from', response.categories.length, 'categories');
    } catch (error) {
        console.error('Failed to load template types:', error);
    }
}

function displayShapePreviewPanel(extractionResult) {
    const previewGrid = document.getElementById('shapePreviewGrid');

    if (!extractionResult.slides || extractionResult.slides.length === 0) {
        previewGrid.innerHTML = '<p style="color: var(--text-muted);">No shapes extracted</p>';
        return;
    }

    // Collect all shapes from all slides
    const allShapes = [];
    extractionResult.slides.forEach(slide => {
        if (slide.shapes) {
            slide.shapes.forEach(shape => {
                allShapes.push({
                    ...shape,
                    slideIndex: slide.index
                });
            });
        }
    });

    if (allShapes.length === 0) {
        previewGrid.innerHTML = '<p style="color: var(--text-muted);">No shapes with applicability data</p>';
        return;
    }

    // Show all shapes (up to 30)
    const shapesToShow = allShapes.slice(0, 30);

    if (shapesToShow.length === 0) {
        previewGrid.innerHTML = '<p style="color: var(--text-muted);">No shapes found</p>';
        return;
    }

    console.log(`[ShapePreview] Showing ${shapesToShow.length} of ${allShapes.length} shapes`);

    previewGrid.innerHTML = shapesToShow.map((shape, index) => {
        const app = shape.applicability || { tier: 1, tier_name: 'Universal', auto_confidence: 0.5 };
        const fillColor = shape.fill_color || '#6B7280';
        const tierClass = `tier-${app.tier}`;
        const confidence = (app.auto_confidence * 100).toFixed(0);
        const shapeVisual = renderShapeVisual(shape, fillColor);

        return `
            <div class="shape-preview-card" onclick="openShapeModal(${index}, ${JSON.stringify(shape).replace(/"/g, '&quot;')})">
                <div class="shape-preview-box">
                    ${shapeVisual}
                </div>
                <h5>${shape.semantic_name || shape.auto_shape_type || 'Shape'}</h5>
                <div class="shape-type">${shape.shape_type} - ${shape.auto_shape_type || 'custom'}</div>
                <span class="tier-badge ${tierClass}">${app.tier_name}</span>
                <div class="confidence-bar">
                    <div class="confidence-fill" style="width: ${confidence}%"></div>
                </div>
            </div>
        `;
    }).join('');
}

// Render actual shape visual using SVG
function renderShapeVisual(shape, fillColor) {
    const color = fillColor.replace('#', '');
    const autoShape = (shape.auto_shape_type || '').toUpperCase();

    // If shape has actual polygon points, render those first
    if (shape.path_points && shape.path_points.length >= 3) {
        return renderPolygonPoints(shape.path_points, color);
    }

    // Standard shape SVG templates
    const shapeTemplates = {
        'CHEVRON': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="0,0 70,0 100,30 70,60 0,60 30,30" fill="#${color}"/></svg>`,
        'NOTCHED_RIGHT_ARROW': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="0,10 60,10 60,0 100,30 60,60 60,50 0,50 15,30" fill="#${color}"/></svg>`,
        'RIGHT_ARROW': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="0,15 60,15 60,0 100,30 60,60 60,45 0,45" fill="#${color}"/></svg>`,
        'LEFT_ARROW': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="0,30 40,0 40,15 100,15 100,45 40,45 40,60" fill="#${color}"/></svg>`,
        'DOWN_ARROW': `<svg viewBox="0 0 60 100" class="shape-svg"><polygon points="15,0 45,0 45,60 60,60 30,100 0,60 15,60" fill="#${color}"/></svg>`,
        'UP_ARROW': `<svg viewBox="0 0 60 100" class="shape-svg"><polygon points="30,0 60,40 45,40 45,100 15,100 15,40 0,40" fill="#${color}"/></svg>`,
        'TRAPEZOID': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="15,0 85,0 100,60 0,60" fill="#${color}"/></svg>`,
        'DIAMOND': `<svg viewBox="0 0 100 100" class="shape-svg"><polygon points="50,0 100,50 50,100 0,50" fill="#${color}"/></svg>`,
        'HEXAGON': `<svg viewBox="0 0 100 87" class="shape-svg"><polygon points="25,0 75,0 100,43.5 75,87 25,87 0,43.5" fill="#${color}"/></svg>`,
        'PENTAGON': `<svg viewBox="0 0 100 95" class="shape-svg"><polygon points="50,0 100,36 81,95 19,95 0,36" fill="#${color}"/></svg>`,
        'RECTANGLE': `<svg viewBox="0 0 100 60" class="shape-svg"><rect x="0" y="0" width="100" height="60" fill="#${color}"/></svg>`,
        'ROUNDED_RECTANGLE': `<svg viewBox="0 0 100 60" class="shape-svg"><rect x="0" y="0" width="100" height="60" rx="10" fill="#${color}"/></svg>`,
        'OVAL': `<svg viewBox="0 0 100 60" class="shape-svg"><ellipse cx="50" cy="30" rx="50" ry="30" fill="#${color}"/></svg>`,
        'CIRCLE': `<svg viewBox="0 0 100 100" class="shape-svg"><circle cx="50" cy="50" r="50" fill="#${color}"/></svg>`,
        'STAR_5_POINT': `<svg viewBox="0 0 100 95" class="shape-svg"><polygon points="50,0 61,35 98,35 68,57 79,91 50,70 21,91 32,57 2,35 39,35" fill="#${color}"/></svg>`,
        'PARALLELOGRAM': `<svg viewBox="0 0 100 60" class="shape-svg"><polygon points="20,0 100,0 80,60 0,60" fill="#${color}"/></svg>`,
        'FLOWCHART_PROCESS': `<svg viewBox="0 0 100 60" class="shape-svg"><rect x="0" y="0" width="100" height="60" fill="#${color}"/></svg>`,
        'FLOWCHART_DECISION': `<svg viewBox="0 0 100 100" class="shape-svg"><polygon points="50,0 100,50 50,100 0,50" fill="#${color}"/></svg>`,
        'FLOWCHART_TERMINATOR': `<svg viewBox="0 0 100 50" class="shape-svg"><rect x="0" y="0" width="100" height="50" rx="25" fill="#${color}"/></svg>`,
        'BLOCK_ARC': `<svg viewBox="0 0 100 50" class="shape-svg"><path d="M 10,50 A 40,40 0 0 1 90,50 L 75,50 A 25,25 0 0 0 25,50 Z" fill="#${color}"/></svg>`,
        'DONUT': `<svg viewBox="0 0 100 100" class="shape-svg"><circle cx="50" cy="50" r="45" fill="none" stroke="#${color}" stroke-width="15"/></svg>`,
    };

    // Check for matching template
    for (const [key, svg] of Object.entries(shapeTemplates)) {
        if (autoShape.includes(key)) {
            return svg;
        }
    }

    // For freeform/custom shapes, try to render from points or show generic
    if (shape.shape_type === 'freeform' || shape.is_custom) {
        return `<svg viewBox="0 0 100 60" class="shape-svg">
            <polygon points="10,10 90,5 95,55 50,50 5,45" fill="#${color}" opacity="0.9"/>
            <text x="50" y="35" text-anchor="middle" fill="white" font-size="12">Custom</text>
        </svg>`;
    }

    // Default rectangle fallback
    return `<svg viewBox="0 0 100 60" class="shape-svg"><rect x="5" y="5" width="90" height="50" rx="5" fill="#${color}"/></svg>`;
}

function openShapeModal(index, shapeData) {
    currentShapeData = shapeData;
    const modal = document.getElementById('shapeClassifyModal');
    modal.classList.remove('hidden');

    // Populate modal with shape info
    const app = shapeData.applicability || { tier: 1, auto_confidence: 0.5, allowed_templates: [], preferred_templates: [], orientation: 'any' };

    // Shape preview - render actual shape
    const previewBox = document.getElementById('modalShapePreview');
    const fillColor = shapeData.fill_color || '#6B7280';
    previewBox.innerHTML = renderShapeVisual(shapeData, fillColor);

    // Shape info
    document.getElementById('modalShapeName').textContent = shapeData.semantic_name || shapeData.auto_shape_type || 'Unknown';
    document.getElementById('modalShapeType').textContent = shapeData.shape_type + (shapeData.auto_shape_type ? ` (${shapeData.auto_shape_type})` : '');
    document.getElementById('modalShapePattern').textContent = shapeData.meta_tags?.shape_pattern || 'Unknown';
    document.getElementById('modalShapeSize').textContent = `${shapeData.size?.w?.toFixed(2) || '?'}" x ${shapeData.size?.h?.toFixed(2) || '?'}"`;

    // Fill color swatch
    const fillSpan = document.getElementById('modalShapeFill');
    fillSpan.innerHTML = `<span class="color-swatch" style="background-color: #${fillColor.replace('#', '')}"></span> #${fillColor.replace('#', '')}`;

    // Smart suggestion
    const tierNames = { 1: 'Universal', 2: 'Template-Specific', 3: 'Unique' };
    document.getElementById('suggestedTier').textContent = tierNames[app.tier] || 'Universal';
    document.getElementById('suggestedConfidence').textContent = `${(app.auto_confidence * 100).toFixed(0)}% confidence`;

    const suggestedTemplates = app.preferred_templates?.length > 0
        ? `Suggested for: ${app.preferred_templates.join(', ')}`
        : 'Works on all templates';
    document.getElementById('suggestedTemplates').textContent = suggestedTemplates;

    // Pre-select current tier
    document.querySelectorAll('input[name="shapeTier"]').forEach(radio => {
        radio.checked = parseInt(radio.value) === app.tier;
    });

    // Pre-select orientation
    document.querySelectorAll('input[name="shapeOrientation"]').forEach(radio => {
        radio.checked = radio.value === (app.orientation || 'any');
    });

    // Show/hide template selection based on tier
    updateTemplateSelectionVisibility();

    // Populate template checkboxes
    populateTemplateCheckboxes(app);

    // Populate data type checkboxes
    loadDataTypes().then(() => {
        populateDataTypeCheckboxes(app);
    });

    // Add tier change listener (remove old ones first to avoid duplicates)
    document.querySelectorAll('input[name="shapeTier"]').forEach(radio => {
        radio.removeEventListener('change', updateTemplateSelectionVisibility);
        radio.addEventListener('change', updateTemplateSelectionVisibility);
    });
}

function updateTemplateSelectionVisibility() {
    const selectedTier = document.querySelector('input[name="shapeTier"]:checked')?.value;
    const templateSelection = document.getElementById('templateSelection');

    console.log('[updateTemplateSelectionVisibility] Selected tier:', selectedTier, 'Element found:', !!templateSelection);

    if (!templateSelection) {
        console.error('[updateTemplateSelectionVisibility] #templateSelection element not found!');
        return;
    }

    if (selectedTier === '2') {
        templateSelection.classList.remove('hidden');
        console.log('[updateTemplateSelectionVisibility] Showing template selection');
        // Make sure templates are populated
        if (currentShapeData) {
            populateTemplateCheckboxes(currentShapeData.applicability || {});
        }
    } else {
        templateSelection.classList.add('hidden');
        console.log('[updateTemplateSelectionVisibility] Hiding template selection');
    }
}

function populateTemplateCheckboxes(applicability) {
    const container = document.getElementById('templateCheckboxes');

    if (templateTypes.length === 0) {
        // Load template types if not already loaded
        loadTemplateTypes().then(() => {
            renderTemplateCheckboxes(container, applicability);
        });
    } else {
        renderTemplateCheckboxes(container, applicability);
    }
}

function renderTemplateCheckboxes(container, applicability) {
    const allowed = applicability.allowed_templates || [];
    const preferred = applicability.preferred_templates || [];

    console.log('[renderTemplateCheckboxes] Starting with', templateTypes.length, 'template types');

    if (!container) {
        console.error('[renderTemplateCheckboxes] Container not found!');
        return;
    }

    if (templateTypes.length === 0) {
        container.innerHTML = '<p class="no-templates" style="color: var(--accent-orange);">No templates loaded. Trying to reload...</p>';
        // Try to reload templates
        loadTemplateTypes().then(() => {
            if (templateTypes.length > 0) {
                renderTemplateCheckboxes(container, applicability);
            } else {
                container.innerHTML = '<p class="no-templates" style="color: var(--accent-red);">Failed to load templates. Check API connection.</p>';
            }
        });
        return;
    }

    // Group by category
    const byCategory = {};
    templateTypes.forEach(t => {
        if (!byCategory[t.category]) byCategory[t.category] = [];
        byCategory[t.category].push(t);
    });

    let html = '';
    Object.entries(byCategory).forEach(([category, templates]) => {
        // Skip auto-detect category
        if (category === 'Auto-Detect') return;

        // Add category header
        html += `<div class="template-category">
            <h6 class="template-category-header">${category}</h6>
            <div class="template-category-items">`;

        templates.forEach(t => {
            const isAllowed = allowed.includes(t.id);
            const isPreferred = preferred.includes(t.id);
            html += `
                <label class="template-checkbox-label" title="${t.name}">
                    <input type="checkbox" name="allowedTemplate" value="${t.id}" ${isAllowed || isPreferred ? 'checked' : ''}>
                    <span>${t.name}</span>
                </label>
            `;
        });

        html += `</div></div>`;
    });

    if (html === '') {
        html = '<p class="no-templates" style="color: var(--accent-orange);">No template categories found</p>';
    }

    container.innerHTML = html;
    console.log('[renderTemplateCheckboxes] Rendered', templateTypes.length, 'templates in', Object.keys(byCategory).length, 'categories');
}

function closeShapeModal() {
    const modal = document.getElementById('shapeClassifyModal');
    modal.classList.add('hidden');
    currentShapeData = null;
}

async function saveShapeClassification() {
    // Get shape ID - either from id field directly, or construct from geometry_hash
    let shapeId = null;
    if (currentShapeData?.id) {
        shapeId = currentShapeData.id;
    } else if (currentShapeData?.geometry_hash) {
        shapeId = `learned_${currentShapeData.geometry_hash}`;
    }

    if (!shapeId) {
        alert('No shape selected or shape has no ID');
        return;
    }

    console.log('[saveShapeClassification] Saving shape:', shapeId);

    const tier = parseInt(document.querySelector('input[name="shapeTier"]:checked')?.value || '1');
    const orientation = document.querySelector('input[name="shapeOrientation"]:checked')?.value || 'any';

    // Get selected templates
    const allowedTemplates = [];
    document.querySelectorAll('input[name="allowedTemplate"]:checked').forEach(cb => {
        allowedTemplates.push(cb.value);
    });

    // Get selected data types
    const selectedDataTypes = getSelectedDataTypes();

    // Build update payload
    const update = {
        tier: tier,
        orientation: orientation,
        data_types: selectedDataTypes,
    };

    if (tier === 2) {
        update.allowed_templates = allowedTemplates;
        update.preferred_templates = allowedTemplates;
        update.disallowed_templates = [];
    } else if (tier === 1) {
        update.allowed_templates = [];
        update.disallowed_templates = [];
        update.preferred_templates = [];
    } else if (tier === 3) {
        // Keep existing for unique shapes
        update.allowed_templates = currentShapeData.applicability?.allowed_templates || [];
        update.preferred_templates = currentShapeData.applicability?.preferred_templates || [];
    }

    try {
        console.log('[saveShapeClassification] Update payload:', update);

        const response = await fetch(`/api/shapes/${shapeId}/applicability`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(update)
        });

        if (response.ok) {
            // Update the local shape data
            const updatedApplicability = {
                ...currentShapeData.applicability,
                ...update,
                user_classified: true,
                auto_confidence: 1.0,
                tier_name: { 1: 'Universal', 2: 'Template-Specific', 3: 'Unique' }[tier]
            };
            currentShapeData.applicability = updatedApplicability;

            // Also update the shape registry so the grid shows updated info
            if (window._shapeRegistry && window._shapeRegistry[shapeId]) {
                window._shapeRegistry[shapeId].applicability = updatedApplicability;
            }

            // Close modal first
            closeShapeModal();

            // Refresh the shapes grid to show updated classification
            if (currentPage === 'shapes') {
                loadShapes();
            }

            // Update the shape preview card if visible (from extraction)
            const previewCard = document.querySelector(`.shape-preview-card[onclick*="${shapeId}"]`);
            if (previewCard) {
                const tierBadge = previewCard.querySelector('.tier-badge');
                if (tierBadge) {
                    tierBadge.className = `tier-badge tier-${tier}`;
                    tierBadge.textContent = updatedApplicability.tier_name;
                }
            }

            // Show success message
            console.log('[saveShapeClassification] Successfully saved classification for:', shapeId);
            alert('Shape classification saved successfully!');
        } else {
            const errorText = await response.text();
            console.error('Failed to save:', errorText);
            alert('Classification noted (shape may not be in database yet)');
            closeShapeModal();
        }
    } catch (error) {
        console.error('Error saving classification:', error);
        alert('Classification noted (shape may not be in database yet)');
        closeShapeModal();
    }
}

// Close modal on background click
document.addEventListener('click', (e) => {
    const modal = document.getElementById('shapeClassifyModal');
    if (e.target === modal) {
        closeShapeModal();
    }
});

// Close modal on Escape key
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closeShapeModal();
    }
});

// ═══════════════════════════════════════════════════════════════════════════════
// History
// ═══════════════════════════════════════════════════════════════════════════════

async function loadHistory() {
    try {
        const history = await api('/api/history?limit=50');
        const tbody = document.querySelector('#historyTable tbody');

        if (history.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" style="text-align: center; color: var(--text-muted);">No learning history</td></tr>';
            return;
        }

        tbody.innerHTML = history.map(h => `
            <tr>
                <td>${h.id}</td>
                <td title="${h.pptx_path}">${getFileName(h.pptx_path)}</td>
                <td>${h.slide_index}</td>
                <td>${h.suggested_template || '-'}</td>
                <td><span class="badge ${h.suggested_confidence >= 0.7 ? 'badge-success' : 'badge-warning'}">${(h.suggested_confidence * 100).toFixed(0)}%</span></td>
                <td>${h.user_choice || '-'}</td>
                <td>${h.was_new_template ? '<span class="badge badge-info">Yes</span>' : 'No'}</td>
                <td>${h.shapes_extracted}</td>
                <td>${formatDate(h.learned_at)}</td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Failed to load history:', error);
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Health Check
// ═══════════════════════════════════════════════════════════════════════════════

async function checkHealth() {
    const statusEl = document.getElementById('healthStatus');

    try {
        const health = await api('/api/health');
        const dot = statusEl.querySelector('.status-dot');
        const text = statusEl.querySelector('span:last-child');

        if (health.status === 'healthy') {
            dot.className = 'status-dot healthy';
            text.textContent = 'Connected';
        } else {
            dot.className = 'status-dot unhealthy';
            text.textContent = 'Error';
        }
    } catch (error) {
        const dot = statusEl.querySelector('.status-dot');
        const text = statusEl.querySelector('span:last-child');
        dot.className = 'status-dot unhealthy';
        text.textContent = 'Offline';
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Utilities
// ═══════════════════════════════════════════════════════════════════════════════

function getFileName(path) {
    if (!path) return '-';
    const parts = path.replace(/\\/g, '/').split('/');
    return parts[parts.length - 1];
}

function formatDate(dateStr) {
    if (!dateStr) return '-';
    const date = new Date(dateStr);
    return date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// ═══════════════════════════════════════════════════════════════════════════════
// Initialize
// ═══════════════════════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    initNavigation();
    initUpload();
    checkHealth();
    loadDashboard();
    loadTemplateTypes(); // Pre-load template types for shape classification
    initLearnTemplateToggle(); // Setup required field highlighting

    // Periodic health check
    setInterval(checkHealth, 30000);
});

function initLearnTemplateToggle() {
    const learnCheckbox = document.getElementById('optLearnTemplate');
    const templateTypeSelect = document.getElementById('templateType');
    const useManualCheckbox = document.getElementById('useManualType');

    if (!learnCheckbox) return;

    function updateRequiredIndicators() {
        const isLearning = learnCheckbox.checked;

        // Add/remove required class on template type
        if (templateTypeSelect) {
            templateTypeSelect.classList.toggle('required-field', isLearning);
            if (isLearning && templateTypeSelect.value === 'auto') {
                templateTypeSelect.classList.add('invalid-field');
            } else {
                templateTypeSelect.classList.remove('invalid-field');
            }
        }

        // Add/remove required class on "use manual type" checkbox label
        if (useManualCheckbox) {
            const label = useManualCheckbox.closest('label') || useManualCheckbox.parentElement;
            if (label) {
                label.classList.toggle('required-field', isLearning);
                if (isLearning && !useManualCheckbox.checked) {
                    label.classList.add('invalid-field');
                } else {
                    label.classList.remove('invalid-field');
                }
            }
        }
    }

    // Initial state
    updateRequiredIndicators();

    // Listen for changes
    learnCheckbox.addEventListener('change', updateRequiredIndicators);
    if (templateTypeSelect) {
        templateTypeSelect.addEventListener('change', updateRequiredIndicators);
    }
    if (useManualCheckbox) {
        useManualCheckbox.addEventListener('change', updateRequiredIndicators);
    }
}

// Handle shape card click - safely retrieve from registry
function handleShapeCardClick(element) {
    const shapeId = element.dataset.shapeId;
    console.log('[handleShapeCardClick] Clicked shape:', shapeId);

    if (!window._shapeRegistry) {
        console.error('[handleShapeCardClick] Shape registry not initialized!');
        alert('Error: Shape registry not available. Please refresh the page.');
        return;
    }

    const shapeData = window._shapeRegistry[shapeId];
    if (!shapeData) {
        console.error('[handleShapeCardClick] Shape not found in registry:', shapeId);
        console.log('[handleShapeCardClick] Available shapes:', Object.keys(window._shapeRegistry));
        alert('Error: Shape data not found. Please refresh the page.');
        return;
    }

    openShapeModalFromRegistry(shapeData);
}

// Make functions available globally for HTML onclick handlers
window.loadShapes = loadShapes;
window.openShapeModal = openShapeModal;
window.openShapeModalFromRegistry = openShapeModalFromRegistry;
window.closeShapeModal = closeShapeModal;
window.saveShapeClassification = saveShapeClassification;
window.handleShapeCardClick = handleShapeCardClick;

// ═══════════════════════════════════════════════════════════════════════════════
// Style Generation
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Generate TypeScript style JSON for a specific template type.
 */
async function generateTemplateStyle() {
    const templateType = document.getElementById('generateStyleType').value;

    if (!templateType) {
        alert('Please select a template type');
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/api/learned-templates/${templateType}/generate-style`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
        });

        if (response.ok) {
            const result = await response.json();
            console.log('[StyleGenerator] Generated style:', result);
            alert(`Style generated successfully!\n\nTemplate: ${result.template_type}\nStyles: ${result.styles_count}\nShapes: ${result.shapes_count}\n\nOutput: ${result.output_path}`);

            // Reload templates to show updated data
            loadTemplates();
        } else {
            const error = await response.text();
            console.error('[StyleGenerator] Failed to generate:', error);
            alert(`Failed to generate style: ${error}`);
        }
    } catch (error) {
        console.error('[StyleGenerator] Error:', error);
        alert(`Error generating style: ${error.message}`);
    }
}

/**
 * Generate TypeScript style JSON for all template types.
 */
async function generateAllStyles() {
    const templateTypes = [
        'funnel', 'pyramid', 'process_horizontal', 'process_vertical',
        'timeline', 'cycle_diagram', 'flowchart', 'hub_and_spoke'
    ];

    const results = [];
    const errors = [];

    for (const templateType of templateTypes) {
        try {
            const response = await fetch(`${API_BASE}/api/learned-templates/${templateType}/generate-style`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
            });

            if (response.ok) {
                const result = await response.json();
                results.push(`${templateType}: ${result.styles_count} styles, ${result.shapes_count} shapes`);
            } else {
                errors.push(`${templateType}: ${await response.text()}`);
            }
        } catch (error) {
            errors.push(`${templateType}: ${error.message}`);
        }
    }

    let message = 'Style Generation Complete!\n\n';
    if (results.length > 0) {
        message += 'Successful:\n' + results.map(r => `  - ${r}`).join('\n') + '\n\n';
    }
    if (errors.length > 0) {
        message += 'Errors:\n' + errors.map(e => `  - ${e}`).join('\n');
    }

    alert(message);
    loadTemplates();
}

window.generateTemplateStyle = generateTemplateStyle;
window.generateAllStyles = generateAllStyles;
