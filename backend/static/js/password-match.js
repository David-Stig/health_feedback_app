const createUserForm = document.querySelector("[data-validate-password-match]");

if (createUserForm) {
    const password = createUserForm.elements.namedItem("password1");
    const confirmation = createUserForm.elements.namedItem("password2");
    const status = createUserForm.querySelector("#password-match-status");
    const descriptions = confirmation.getAttribute("aria-describedby");
    confirmation.setAttribute("aria-describedby", [descriptions, status.id].filter(Boolean).join(" "));

    const strength = createUserForm.querySelector("#password-strength");
    const meter = strength.querySelector("meter");
    const strengthStatus = strength.querySelector("#password-strength-status");
    const minimumLength = Number(strength.dataset.minimumLength);
    const suggestedLength = Math.max(minimumLength + 4, 14);
    const passwordDescriptions = password.getAttribute("aria-describedby");
    password.setAttribute("aria-describedby", [passwordDescriptions, strengthStatus.id].filter(Boolean).join(" "));

    function updatePasswordStrength() {
        const value = password.value;
        const length = Array.from(value).length;
        let score = 0;
        let message = "";
        if (length > 0) {
            if (length < minimumLength) {
                score = 1;
                message = `Weak. Use at least ${minimumLength} characters.`;
            } else if (/^\p{Decimal_Number}+$/u.test(value)) {
                score = 1;
                message = "Weak. Use more than digits alone.";
            } else if (new Set(value).size < 4) {
                score = 1;
                message = "Weak. Avoid repeating the same few characters.";
            } else if (length < suggestedLength) {
                score = 2;
                message = `Fair. Try a passphrase with at least ${suggestedLength} characters.`;
            } else {
                score = 3;
                message = "Strong estimate. Final checks run on submission.";
            }
        }
        meter.value = score;
        meter.hidden = score === 0;
        if (strengthStatus.textContent !== message) strengthStatus.textContent = message;
    }

    function updatePasswordMatch() {
        const hasConfirmation = confirmation.value !== "";
        const mismatch = hasConfirmation && password.value !== confirmation.value;
        const message = hasConfirmation
            ? (mismatch ? "Passwords do not match." : "Passwords match.")
            : "";
        status.classList.toggle("field-errors", mismatch);
        if (status.textContent !== message) status.textContent = message;
        return !mismatch;
    }

    for (const field of [password, confirmation]) {
        field.addEventListener("input", updatePasswordMatch);
        field.addEventListener("change", updatePasswordMatch);
    }
    password.addEventListener("input", updatePasswordStrength);
    password.addEventListener("change", updatePasswordStrength);
    createUserForm.addEventListener("submit", (event) => {
        if (!updatePasswordMatch()) {
            event.preventDefault();
            confirmation.focus();
        }
    });
    updatePasswordMatch();
    updatePasswordStrength();
}
