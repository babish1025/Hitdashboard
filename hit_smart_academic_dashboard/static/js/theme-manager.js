/**
 * HIT Smart Academic Dashboard - Theme Manager
 * Supports: Light, Dark, and System Default themes
 * Persists user preference in localStorage under 'hit_theme_preference'
 */

(function() {
    'use strict';

    const STORAGE_KEY = 'hit_theme_preference';
    const VALID_THEMES = ['light', 'dark', 'system'];
    const DEFAULT_THEME = 'system';

    /**
     * Safely reads theme preference from localStorage
     * @returns {'light' | 'dark' | 'system'}
     */
    function getStoredPreference() {
        try {
            const stored = localStorage.getItem(STORAGE_KEY);
            if (stored && VALID_THEMES.includes(stored)) {
                return stored;
            }
        } catch (e) {
            console.warn('[ThemeManager] LocalStorage access failed:', e);
        }
        return DEFAULT_THEME;
    }

    /**
     * Detects OS/device color scheme preference
     * @returns {'light' | 'dark'}
     */
    function getSystemTheme() {
        if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
            return 'dark';
        }
        return 'light';
    }

    /**
     * Resolves effective theme ('light' or 'dark') given a preference
     * @param {'light' | 'dark' | 'system'} preference
     * @returns {'light' | 'dark'}
     */
    function getEffectiveTheme(preference) {
        if (preference === 'system') {
            return getSystemTheme();
        }
        return preference === 'light' ? 'light' : 'dark';
    }

    /**
     * Updates theme selector UI across the page
     * @param {'light' | 'dark' | 'system'} preference
     * @param {'light' | 'dark'} effectiveTheme
     */
    function updateUI(preference, effectiveTheme) {
        // 1. Update dropdown option buttons
        const optionBtns = document.querySelectorAll('[data-theme-value]');
        optionBtns.forEach(btn => {
            const val = btn.getAttribute('data-theme-value');
            const isSelected = val === preference;
            
            if (isSelected) {
                btn.classList.add('active');
                btn.setAttribute('aria-selected', 'true');
            } else {
                btn.classList.remove('active');
                btn.setAttribute('aria-selected', 'false');
            }

            const checkIcon = btn.querySelector('.theme-check-icon');
            if (checkIcon) {
                if (isSelected) {
                    checkIcon.classList.remove('d-none');
                } else {
                    checkIcon.classList.add('d-none');
                }
            }
        });

        // 2. Update toggle button icons and labels
        const activeIcons = document.querySelectorAll('.theme-active-icon');
        activeIcons.forEach(icon => {
            icon.className = 'theme-active-icon bi';
            if (preference === 'system') {
                icon.classList.add('bi-laptop');
            } else if (preference === 'light') {
                icon.classList.add('bi-sun-fill');
            } else {
                icon.classList.add('bi-moon-stars-fill');
            }
        });

        const activeLabels = document.querySelectorAll('.theme-active-label');
        activeLabels.forEach(label => {
            if (preference === 'system') {
                label.textContent = 'Auto';
            } else if (preference === 'light') {
                label.textContent = 'Light';
            } else {
                label.textContent = 'Dark';
            }
        });

        // 3. Update tooltip / title if toggle button exists
        const toggleBtns = document.querySelectorAll('.theme-toggle-btn');
        toggleBtns.forEach(btn => {
            const displayPref = preference === 'system' ? `System (${effectiveTheme})` : (preference === 'light' ? 'Light' : 'Dark');
            btn.setAttribute('title', `Change theme (Current: ${displayPref})`);
        });
    }

    /**
     * Updates Chart.js charts if present on the page
     * @param {'light' | 'dark'} effectiveTheme
     */
    function updateCharts(effectiveTheme) {
        if (typeof Chart !== 'undefined' && Chart.instances) {
            const isDark = effectiveTheme === 'dark';
            const textColor = isDark ? '#B3BED0' : '#667085';
            const gridColor = isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.06)';

            Object.values(Chart.instances).forEach(chart => {
                try {
                    if (chart.options && chart.options.scales) {
                        Object.values(chart.options.scales).forEach(scale => {
                            if (scale.ticks) scale.ticks.color = textColor;
                            if (scale.grid) scale.grid.color = gridColor;
                        });
                    }
                    if (chart.options && chart.options.plugins && chart.options.plugins.legend) {
                        if (chart.options.plugins.legend.labels) {
                            chart.options.plugins.legend.labels.color = textColor;
                        }
                    }
                    chart.update();
                } catch (err) {
                    console.warn('[ThemeManager] Chart update error:', err);
                }
            });
        }
    }

    /**
     * Applies theme preference immediately
     * @param {'light' | 'dark' | 'system'} preference
     * @param {boolean} [persist=true]
     */
    function applyTheme(preference, persist = true) {
        if (!VALID_THEMES.includes(preference)) {
            preference = DEFAULT_THEME;
        }

        if (persist) {
            try {
                localStorage.setItem(STORAGE_KEY, preference);
            } catch (e) {
                console.warn('[ThemeManager] LocalStorage write failed:', e);
            }
        }

        const effectiveTheme = getEffectiveTheme(preference);

        // Apply attribute to html root element
        document.documentElement.setAttribute('data-theme', effectiveTheme);
        document.documentElement.setAttribute('data-theme-preference', preference);

        // Update UI
        updateUI(preference, effectiveTheme);

        // Update charts
        updateCharts(effectiveTheme);

        // Dispatch themeChanged event for any dynamic scripts
        const eventDetail = {
            preference: preference,
            effectiveTheme: effectiveTheme,
            isDark: effectiveTheme === 'dark',
            isLight: effectiveTheme === 'light'
        };

        window.dispatchEvent(new CustomEvent('themeChanged', { detail: eventDetail }));
        document.dispatchEvent(new CustomEvent('themeChanged', { detail: eventDetail }));
    }

    /**
     * Attaches event listeners to theme selector buttons
     */
    function attachListeners() {
        const optionBtns = document.querySelectorAll('[data-theme-value]');
        optionBtns.forEach(btn => {
            const handleSelection = function(e) {
                e.preventDefault();
                const themeVal = this.getAttribute('data-theme-value');
                applyTheme(themeVal, true);

                // Close bootstrap dropdown if present
                const dropdownEl = this.closest('.dropdown');
                if (dropdownEl) {
                    const toggleBtn = dropdownEl.querySelector('[data-bs-toggle="dropdown"]');
                    if (toggleBtn && typeof bootstrap !== 'undefined' && bootstrap.Dropdown) {
                        const instance = bootstrap.Dropdown.getInstance(toggleBtn);
                        if (instance) {
                            instance.hide();
                        }
                    }
                }
            };

            btn.addEventListener('click', handleSelection);
            btn.addEventListener('keydown', function(e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    handleSelection.call(this, e);
                }
            });
        });

        // Listen for OS color scheme change
        if (window.matchMedia) {
            const mql = window.matchMedia('(prefers-color-scheme: dark)');
            const handleMqlChange = function() {
                if (getStoredPreference() === 'system') {
                    applyTheme('system', false);
                }
            };
            if (mql.addEventListener) {
                mql.addEventListener('change', handleMqlChange);
            } else if (mql.addListener) {
                mql.addListener(handleMqlChange);
            }
        }
    }

    // Public API
    window.HITThemeManager = {
        getPreference: getStoredPreference,
        getEffectiveTheme: function() {
            return getEffectiveTheme(getStoredPreference());
        },
        setTheme: function(theme) {
            applyTheme(theme, true);
        },
        init: function() {
            const currentPref = getStoredPreference();
            applyTheme(currentPref, false);
            attachListeners();
        }
    };

    // Initialize immediately or on DOM ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', window.HITThemeManager.init);
    } else {
        window.HITThemeManager.init();
    }
})();
