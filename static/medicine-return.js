(() => {
const medicineToggle = document.getElementById('medicineToggle');
const medicineMenu = document.getElementById('medicineMenu');
const adminBtn = document.getElementById('adminBtn');
const adminDropdown = document.getElementById('adminDropdown');
const chevron = document.querySelector('.chevron');

if (medicineToggle && medicineMenu) {
	medicineToggle.addEventListener('click', function () {
		medicineMenu.classList.toggle('open');
		medicineToggle.setAttribute('aria-expanded', medicineMenu.classList.contains('open'));
	});
}

if (adminBtn && adminDropdown && chevron) {
	adminBtn.addEventListener('click', function () {
		adminDropdown.classList.toggle('show');
		chevron.classList.toggle('rotate');
	});

	window.addEventListener('click', function (event) {
		if (!document.querySelector('.profile').contains(event.target)) {
			adminDropdown.classList.remove('show');
			chevron.classList.remove('rotate');
		}
	});
}

const returnEstimate = document.getElementById('returnEstimate');
const returnQtyInputs = document.querySelectorAll('.return-qty');
const returnMedicineAccounts = JSON.parse(document.getElementById('medicineReturn').dataset.returnMedicines);
const returnMedicineName = document.getElementById('returnMedicineName');
const directReturnUnit = document.getElementById('directReturnUnit');
const directReturnUnitLabel = document.getElementById('directReturnUnitLabel');
const directReturnQuantity = document.getElementById('directReturnQuantity');
const directAvailableBoxes = document.getElementById('directAvailableBoxes');
const directAvailableStrips = document.getElementById('directAvailableStrips');

function syncDirectReturnMedicine() {
	const selectedName = returnMedicineName.value.trim().toLowerCase();
	const selectedMedicine = returnMedicineAccounts.find(function (medicine) {
		return String(medicine.medicine_name).trim().toLowerCase() === selectedName;
	});
	if (!selectedMedicine) {
		directReturnUnit.querySelector('option[value="strip"]').disabled = false;
		directReturnUnit.querySelector('option[value="box"]').disabled = false;
		directReturnQuantity.removeAttribute('max');
		directAvailableBoxes.textContent = '0 Boxes';
		directAvailableStrips.textContent = '0 Strips';
		directReturnQuantity.placeholder = '0';
		return;
	}
	const stripOption = directReturnUnit.querySelector('option[value="strip"]');
	const boxOption = directReturnUnit.querySelector('option[value="box"]');
	stripOption.disabled = selectedMedicine.available_strips <= 0;
	boxOption.disabled = selectedMedicine.available_boxes <= 0;
	if (directReturnUnit.value === 'strip' && stripOption.disabled) directReturnUnit.value = 'box';
	if (directReturnUnit.value === 'box' && boxOption.disabled) directReturnUnit.value = 'strip';
	directAvailableBoxes.textContent = selectedMedicine.available_boxes + ' Boxes';
	directAvailableStrips.textContent = selectedMedicine.available_strips + ' Strips';
	syncDirectReturnUnit();
}

function syncDirectReturnUnit() {
	const selectedName = returnMedicineName.value.trim().toLowerCase();
	const selectedMedicine = returnMedicineAccounts.find(function (medicine) {
		return String(medicine.medicine_name).trim().toLowerCase() === selectedName;
	});
	const unit = directReturnUnit.value;
	const unitLabel = unit === 'box' ? 'Box' : 'Strip';
	const available = selectedMedicine
		? Number(unit === 'box' ? selectedMedicine.available_boxes : selectedMedicine.available_strips)
		: 0;
	directReturnUnitLabel.textContent = unitLabel;
	directReturnQuantity.max = available;
	directReturnQuantity.placeholder = '0 ' + unitLabel;
	if (Number(directReturnQuantity.value || 0) > available) {
		directReturnQuantity.value = available > 0 ? available : '';
	}
}

if (returnMedicineName && directReturnUnit) {
returnMedicineName.addEventListener('input', syncDirectReturnMedicine);
returnMedicineName.addEventListener('change', syncDirectReturnMedicine);
directReturnUnit.addEventListener('change', syncDirectReturnUnit);
syncDirectReturnMedicine();
}

function updateReturnEstimate() {
	let total = 0;
	let hasQuantity = false;
	let valid = true;
	returnQtyInputs.forEach(function (input) {
		if (input.disabled) return;
		const quantity = Number(input.value || 0);
		if (!Number.isInteger(quantity) || quantity < 0 || quantity > Number(input.max)) valid = false;
		if (quantity > 0) hasQuantity = true;
		total += Math.round(quantity * Number(input.dataset.refund || 0) * 100) / 100;
	});
	if (returnEstimate) {
		const remainingPaid = Number(document.querySelector('[data-refundable-balance]').dataset.refundableBalance);
		returnEstimate.textContent = 'Tk ' + Math.min(Math.max(total, 0), remainingPaid).toFixed(2);
	}
	const saveButton = document.getElementById('saveMedicineReturn');
	if (saveButton) saveButton.disabled = !hasQuantity || !valid;
}

returnQtyInputs.forEach(function (input) {
	input.addEventListener('input', updateReturnEstimate);
});
updateReturnEstimate();
})();
