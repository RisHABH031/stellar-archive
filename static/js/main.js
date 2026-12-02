document.addEventListener("DOMContentLoaded", () => {
    // Mobile navbar toggle
    const navToggle = document.getElementById("navToggle");
    const navLinks = document.getElementById("navLinks");
    const overlay = document.getElementById("aiLoadingOverlay");
    
    if (overlay) {
        document.querySelectorAll(".ai-quiz-form").forEach((form) => {
            form.addEventListener("submit", () => {
                overlay.hidden = false;
            });
        });
    }

    if (navToggle && navLinks) {
        navToggle.addEventListener("click", () => {
            navLinks.classList.toggle("open");
        });
    }

    // Show / Hide password toggles on login & register forms
    document.querySelectorAll(".toggle-pass").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = document.getElementById(btn.dataset.target);
            if (!input) return;
            const isHidden = input.type === "password";
            input.type = isHidden ? "text" : "password";
            btn.textContent = isHidden ? "Hide" : "Show";
        });
    });
});