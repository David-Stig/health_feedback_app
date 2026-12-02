const emailStatus = document.getElementById("email-validation-status");
const emailInput = document.getElementById("id_email");

if (emailStatus && emailInput) {
    const descriptionIds = emailInput.getAttribute("aria-describedby");
    emailInput.setAttribute("aria-describedby", [descriptionIds, emailStatus.id].filter(Boolean).join(" "));
    let checked = false;

    function updateEmailFeedback() {
        checked = true;
        let message = "";
        if (emailInput.validity.valueMissing) {
            message = "Enter an email address.";
        } else if (emailInput.validity.typeMismatch) {
            message = "Enter a valid email address, such as name@example.com.";
        }
        if (emailStatus.textContent !== message) emailStatus.textContent = message;
    }

    emailInput.addEventListener("blur", updateEmailFeedback);
    emailInput.addEventListener("invalid", updateEmailFeedback);
    emailInput.addEventListener("input", () => {
        if (checked) updateEmailFeedback();
    });
}
