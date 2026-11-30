document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input) return;

    const showIcon = button.querySelector(".password-toggle__icon--show");
    const hideIcon = button.querySelector(".password-toggle__icon--hide");
    button.hidden = false;
    button.addEventListener("click", () => {
        const reveal = input.type === "password";
        input.type = reveal ? "text" : "password";
        button.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
        showIcon.hidden = reveal;
        hideIcon.hidden = !reveal;
    });
});
