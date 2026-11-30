const actionDialog = document.getElementById("submission-action");
const actionForm = actionDialog.querySelector("form");
const actionTitle = actionDialog.querySelector("h2");
const choices = [...document.querySelectorAll("[data-submission-checkbox]")];
const selectAll = document.querySelector("[data-submission-select-all]");
const bulkAction = document.querySelector("[data-submission-bulk]");
const clearSelection = document.querySelector("[data-submission-clear]");
const countLabel = document.querySelector("[data-submission-count]");
const reason = actionForm.elements.namedItem("reason");
const explanation = actionForm.elements.namedItem("explanation");

function selectedIds() {
    return choices.filter((choice) => choice.checked).map((choice) => choice.value);
}

function updateSelection() {
    const count = selectedIds().length;
    countLabel.textContent = `${count} selected`;
    selectAll.checked = count === choices.length && count > 0;
    selectAll.indeterminate = count > 0 && count < choices.length;
    bulkAction.disabled = count === 0;
    clearSelection.disabled = count === 0;
}

function openAction(ids) {
    actionForm.reset();
    if (reason) explanation.required = false;
    const inputs = ids.map((id) => {
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "submission_ids";
        input.value = id;
        return input;
    });
    actionDialog.querySelector("[data-action-ids]").replaceChildren(...inputs);
    const subject = ids.length === 1 ? "submission" : `${ids.length} submissions`;
    actionTitle.textContent = `${actionTitle.dataset.verb} ${subject}?`;
    actionDialog.showModal();
}

if (selectAll) {
    selectAll.addEventListener("change", () => {
        choices.forEach((choice) => { choice.checked = selectAll.checked; });
        updateSelection();
    });
    clearSelection.addEventListener("click", () => {
        choices.forEach((choice) => { choice.checked = false; });
        updateSelection();
    });
    choices.forEach((choice) => choice.addEventListener("change", updateSelection));
    bulkAction.addEventListener("click", () => openAction(selectedIds()));
    updateSelection();
}

document.querySelectorAll("[data-submission-action]").forEach((button) => {
    button.addEventListener("click", () => openAction([button.dataset.submissionAction]));
});
actionDialog.querySelector("[data-action-cancel]").addEventListener("click", () => actionDialog.close());
if (reason) {
    reason.addEventListener("change", () => { explanation.required = reason.value === "other"; });
}
