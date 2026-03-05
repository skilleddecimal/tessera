/**
 * InfographAI Frontend Application
 * Handles authentication, slide generation, and user interactions
 */

// ═══════════════════════════════════════════════════════════════════════════════
// State Management
// ═══════════════════════════════════════════════════════════════════════════════

const state = {
    user: null,
    token: null,
    currentSlide: null,
    isGenerating: false
};

// ═══════════════════════════════════════════════════════════════════════════════
// API Helper
// ═══════════════════════════════════════════════════════════════════════════════

async function api(endpoint, options = {}) {
    const headers = {
        'Content-Type': 'application/json',
        ...options.headers
    };

    if (state.token) {
        headers['Authorization'] = `Bearer ${state.token}`;
    }

    const response = await fetch(endpoint, {
        ...options,
        headers,
        credentials: 'include'
    });

    if (!response.ok) {
        const error = await response.json().catch(() => ({ detail: 'Request failed' }));
        throw new Error(error.detail || 'Request failed');
    }

    return response.json();
}

// ═══════════════════════════════════════════════════════════════════════════════
// Authentication
// ═══════════════════════════════════════════════════════════════════════════════

async function checkAuth() {
    try {
        const data = await api('/api/auth/me');
        state.user = data;
        updateUIForUser(data);
    } catch (e) {
        // Not logged in
        state.user = null;
        updateUIForGuest();
    }
}

function updateUIForUser(user) {
    // Hide auth buttons, show user menu
    document.getElementById('authButtons').classList.add('hidden');
    document.getElementById('userMenu').classList.remove('hidden');
    document.getElementById('userName').textContent = user.name;
    document.getElementById('userTier').textContent = user.tier.toUpperCase();

    // Show dashboard, hide hero
    document.getElementById('heroSection').classList.add('hidden');
    document.getElementById('dashboardSection').classList.remove('hidden');

    // Show My Slides in nav
    document.getElementById('mySlidesBtnNav').style.display = 'block';

    // Update usage bar
    updateUsageBar(user);

    // Load user's slides
    loadMySlides();
}

function updateUIForGuest() {
    // Show auth buttons, hide user menu
    document.getElementById('authButtons').classList.remove('hidden');
    document.getElementById('userMenu').classList.add('hidden');

    // Show hero, hide dashboard
    document.getElementById('heroSection').classList.remove('hidden');
    document.getElementById('dashboardSection').classList.add('hidden');

    // Hide My Slides in nav
    document.getElementById('mySlidesBtnNav').style.display = 'none';
}

function updateUsageBar(user) {
    const limits = user.tier_limits;
    const used = user.slides_used_this_month;
    const limit = limits.slides_per_month;

    if (limit === -1) {
        // Unlimited
        document.getElementById('usageCount').textContent = `${used} slides used (Unlimited)`;
        document.getElementById('usageProgressBar').style.width = '0%';
        document.getElementById('upgradeBtn').classList.add('hidden');
    } else {
        const percent = Math.min(100, (used / limit) * 100);
        document.getElementById('usageCount').textContent = `${used} / ${limit} slides`;
        document.getElementById('usageProgressBar').style.width = `${percent}%`;

        // Show upgrade button for free/pro
        if (user.tier === 'free' || user.tier === 'pro') {
            document.getElementById('upgradeBtn').classList.remove('hidden');
        } else {
            document.getElementById('upgradeBtn').classList.add('hidden');
        }
    }
}

async function handleLogin(event) {
    event.preventDefault();

    const email = document.getElementById('loginEmail').value;
    const password = document.getElementById('loginPassword').value;
    const errorEl = document.getElementById('loginError');

    try {
        errorEl.classList.add('hidden');

        const data = await api('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ email, password })
        });

        state.token = data.token;
        state.user = data.user;

        hideModals();
        updateUIForUser(data.user);
        showToast('Welcome back, ' + data.user.name + '!', 'success');

    } catch (e) {
        errorEl.textContent = e.message;
        errorEl.classList.remove('hidden');
    }
}

async function handleRegister(event) {
    event.preventDefault();

    const name = document.getElementById('registerName').value;
    const email = document.getElementById('registerEmail').value;
    const password = document.getElementById('registerPassword').value;
    const errorEl = document.getElementById('registerError');

    try {
        errorEl.classList.add('hidden');

        const data = await api('/api/auth/register', {
            method: 'POST',
            body: JSON.stringify({ name, email, password })
        });

        state.token = data.token;
        state.user = data.user;

        hideModals();
        showToast('Welcome to InfographAI, ' + data.user.name + '!', 'success');

        // Fetch full user data with limits
        await checkAuth();

    } catch (e) {
        errorEl.textContent = e.message;
        errorEl.classList.remove('hidden');
    }
}

async function logout() {
    try {
        await api('/api/auth/logout', { method: 'POST' });
    } catch (e) {
        console.error('Logout error:', e);
    }

    state.user = null;
    state.token = null;
    updateUIForGuest();
    showToast('Signed out successfully');
}

// ═══════════════════════════════════════════════════════════════════════════════
// Modals
// ═══════════════════════════════════════════════════════════════════════════════

function showLoginModal() {
    hideModals();
    document.getElementById('loginModal').classList.remove('hidden');
    document.getElementById('loginEmail').focus();
}

function showRegisterModal() {
    hideModals();
    document.getElementById('registerModal').classList.remove('hidden');
    document.getElementById('registerName').focus();
}

function hideModals() {
    document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden'));
}

function switchToLogin() {
    hideModals();
    showLoginModal();
}

function switchToRegister() {
    hideModals();
    showRegisterModal();
}

function showPricing() {
    document.getElementById('pricing').scrollIntoView({ behavior: 'smooth' });
}

// ═══════════════════════════════════════════════════════════════════════════════
// Slide Generation
// ═══════════════════════════════════════════════════════════════════════════════

function usePrompt(prompt) {
    document.getElementById('promptInput').value = prompt;
    document.getElementById('promptInput').focus();
}

async function generateSlide() {
    if (state.isGenerating) return;

    const prompt = document.getElementById('promptInput').value.trim();
    if (!prompt) {
        showToast('Please enter a description for your slide', 'error');
        return;
    }

    const colorPalette = document.getElementById('colorPalette').value;
    const generateBtn = document.getElementById('generateBtn');

    // Show loading state
    state.isGenerating = true;
    generateBtn.disabled = true;
    generateBtn.querySelector('.btn-text').classList.add('hidden');
    generateBtn.querySelector('.btn-loading').classList.remove('hidden');

    try {
        const data = await api('/api/generate', {
            method: 'POST',
            body: JSON.stringify({
                prompt,
                color_palette: colorPalette
            })
        });

        state.currentSlide = data;

        // Update usage bar
        if (data.usage) {
            const updatedUser = { ...state.user, slides_used_this_month: data.usage.used };
            if (data.usage.limit) {
                updatedUser.tier_limits = { ...state.user.tier_limits, slides_per_month: data.usage.limit };
            }
            updateUsageBar(updatedUser);
        }

        // Show result
        showResult(data);
        showToast('Slide generated successfully!', 'success');

        // Reload slides list
        loadMySlides();

    } catch (e) {
        showToast(e.message, 'error');
    } finally {
        state.isGenerating = false;
        generateBtn.disabled = false;
        generateBtn.querySelector('.btn-text').classList.remove('hidden');
        generateBtn.querySelector('.btn-loading').classList.add('hidden');
    }
}

function showResult(data) {
    const resultSection = document.getElementById('resultSection');
    resultSection.classList.remove('hidden');

    document.getElementById('resultTitle').textContent = data.title;
    document.getElementById('resultTemplate').textContent = `Template: ${formatTemplateName(data.template_type)}`;

    // Update preview
    document.getElementById('previewTitle').textContent = data.title;

    const previewItems = document.getElementById('previewItems');
    previewItems.innerHTML = data.items.map((item, i) =>
        `<div class="preview-item" style="background: ${getColorForIndex(i)}">${item}</div>`
    ).join('');

    // Update download button data
    document.getElementById('downloadBtn').dataset.hash = data.file_hash;

    // Scroll to result
    resultSection.scrollIntoView({ behavior: 'smooth' });
}

function formatTemplateName(name) {
    return name
        .split('_')
        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' ');
}

function getColorForIndex(index) {
    const colors = ['#3B82F6', '#2563EB', '#1D4ED8', '#1E40AF', '#1E3A8A', '#8B5CF6'];
    return colors[index % colors.length];
}

async function downloadSlide() {
    if (!state.currentSlide) return;

    try {
        const response = await fetch(`/api/download/${state.currentSlide.file_hash}`, {
            headers: state.token ? { 'Authorization': `Bearer ${state.token}` } : {},
            credentials: 'include'
        });

        if (!response.ok) {
            throw new Error('Download failed');
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = state.currentSlide.filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

        showToast('Download started!', 'success');

    } catch (e) {
        showToast('Download failed: ' + e.message, 'error');
    }
}

function newSlide() {
    document.getElementById('resultSection').classList.add('hidden');
    document.getElementById('promptInput').value = '';
    document.getElementById('promptInput').focus();
    state.currentSlide = null;
}

// ═══════════════════════════════════════════════════════════════════════════════
// My Slides
// ═══════════════════════════════════════════════════════════════════════════════

async function loadMySlides() {
    try {
        const data = await api('/api/my-slides?limit=12');
        renderSlides(data.slides);
    } catch (e) {
        console.error('Failed to load slides:', e);
    }
}

function renderSlides(slides) {
    const grid = document.getElementById('slidesGrid');

    if (!slides || slides.length === 0) {
        grid.innerHTML = `
            <div class="empty-state">
                <p>No slides yet. Create your first one above!</p>
            </div>
        `;
        return;
    }

    grid.innerHTML = slides.map(slide => `
        <div class="slide-card" onclick="previewSlide('${slide.file_hash}')">
            <div class="slide-card-header">
                <span class="slide-card-template">${formatTemplateName(slide.template_type || 'Slide')}</span>
                <span class="slide-card-date">${formatDate(slide.created_at)}</span>
            </div>
            <div class="slide-card-prompt">${escapeHtml(slide.prompt)}</div>
        </div>
    `).join('');
}

function formatDate(dateStr) {
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now - date;
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));

    if (diffDays === 0) {
        return 'Today';
    } else if (diffDays === 1) {
        return 'Yesterday';
    } else if (diffDays < 7) {
        return `${diffDays} days ago`;
    } else {
        return date.toLocaleDateString();
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

async function previewSlide(fileHash) {
    try {
        const response = await fetch(`/api/download/${fileHash}`, {
            headers: state.token ? { 'Authorization': `Bearer ${state.token}` } : {},
            credentials: 'include'
        });

        if (!response.ok) {
            throw new Error('Download failed');
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `slide_${fileHash}.pptx`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

        showToast('Download started!', 'success');

    } catch (e) {
        showToast('Download failed', 'error');
    }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Toasts
// ═══════════════════════════════════════════════════════════════════════════════

function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;

    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100%)';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// ═══════════════════════════════════════════════════════════════════════════════
// Keyboard Shortcuts
// ═══════════════════════════════════════════════════════════════════════════════

document.addEventListener('keydown', (e) => {
    // Escape to close modals
    if (e.key === 'Escape') {
        hideModals();
    }

    // Ctrl/Cmd + Enter to generate
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        if (state.user && document.activeElement.id === 'promptInput') {
            e.preventDefault();
            generateSlide();
        }
    }
});

// ═══════════════════════════════════════════════════════════════════════════════
// Initialize
// ═══════════════════════════════════════════════════════════════════════════════

document.addEventListener('DOMContentLoaded', () => {
    checkAuth();
});
