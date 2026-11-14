"""Print identifiers generated from the prescription's actual saved values."""
from .report_barcodes import laboratory_barcode


def prescription_barcodes(patient, prescription_no):
    from .legacy_views import format_uhid

    return {
        'patient_barcode': laboratory_barcode(format_uhid(patient.get('id')))
            if patient.get('id') else None,
        'prescription_barcode': laboratory_barcode(prescription_no)
            if prescription_no and prescription_no != 'Not saved' else None,
    }
