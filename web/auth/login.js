/**
 * GeoPath PRO — Login Screen Logic
 * ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 * Handles authentication flow with eel backend.
 */

(function () {
    'use strict';

    const form = document.getElementById('login-form');
    const usernameInput = document.getElementById('login-username');
    const passwordInput = document.getElementById('login-password');
    const loginBtn = document.getElementById('login-btn');
    const errorBox = document.getElementById('login-error');
    const errorText = document.getElementById('login-error-text');
    const passToggle = document.getElementById('pass-toggle');
    const rememberMe = document.getElementById('remember-me');

    // ── PASSWORD VISIBILITY TOGGLE ──
    passToggle.addEventListener('click', () => {
        const isPassword = passwordInput.type === 'password';
        passwordInput.type = isPassword ? 'text' : 'password';
        passToggle.querySelector('.material-icons-round').textContent =
            isPassword ? 'visibility' : 'visibility_off';
    });

    // ── LOAD REMEMBERED USERNAME ──
    const saved = localStorage.getItem('geopath_remember');
    if (saved) {
        try {
            const data = JSON.parse(saved);
            usernameInput.value = data.username || '';
            rememberMe.checked = true;
        } catch (e) { /* ignore */ }
    }

    // ── FORM SUBMIT ──
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        errorBox.classList.add('hidden');

        const username = usernameInput.value.trim();
        const password = passwordInput.value;

        if (!username || !password) {
            showError('Kullanıcı adı ve şifre giriniz.');
            return;
        }

        // Loading state
        loginBtn.classList.add('loading');
        loginBtn.disabled = true;

        try {
            const result = await eel.authenticate(username, password)();

            if (result && result.success) {
                // Save remember me
                if (rememberMe.checked) {
                    localStorage.setItem('geopath_remember', JSON.stringify({ username }));
                } else {
                    localStorage.removeItem('geopath_remember');
                }

                // Store session
                sessionStorage.setItem('geopath_user', JSON.stringify({
                    username: result.username,
                    role: result.role,
                    display_name: result.display_name,
                    login_time: new Date().toISOString()
                }));

                // Success animation → redirect
                document.querySelector('.login-card').classList.add('success');
                setTimeout(() => {
                    window.location.href = '/index.html';
                }, 600);

            } else {
                loginBtn.classList.remove('loading');
                loginBtn.disabled = false;
                showError(result?.error || 'Hatalı kullanıcı adı veya şifre.');
            }
        } catch (err) {
            console.error('Login error:', err);
            loginBtn.classList.remove('loading');
            loginBtn.disabled = false;
            showError('Sunucuya bağlanılamadı. Lütfen tekrar deneyin.');
        }
    });

    function showError(msg) {
        errorText.textContent = msg;
        errorBox.classList.remove('hidden');
        // Shake inputs
        document.getElementById('ig-user').style.animation = 'none';
        document.getElementById('ig-pass').style.animation = 'none';
        requestAnimationFrame(() => {
            document.getElementById('ig-user').style.animation = '';
            document.getElementById('ig-pass').style.animation = '';
        });
    }

    // ── ENTER KEY ON INPUTS ──
    usernameInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            passwordInput.focus();
        }
    });

    // ── AUTO FOCUS ──
    if (usernameInput.value) {
        passwordInput.focus();
    } else {
        usernameInput.focus();
    }

})();
