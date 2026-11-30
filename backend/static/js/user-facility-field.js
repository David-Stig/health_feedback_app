const accountRole = document.getElementById("id_role");
const accountFacility = document.getElementById("id_facility");

function updateFacilityField() {
    const isFacilityStaff = accountRole.value === "facility_staff";
    accountFacility.disabled = !isFacilityStaff;
    accountFacility.required = isFacilityStaff;
    if (!isFacilityStaff) accountFacility.value = "";
}

accountRole.addEventListener("change", updateFacilityField);
updateFacilityField();
