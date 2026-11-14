"""Vector barcodes for printed laboratory invoice identifiers."""
import base64
from io import BytesIO

from barcode import Code128
from barcode.errors import IllegalCharacterError
from barcode.writer import SVGWriter


def laboratory_barcode_data(invoice_no):
    value = str(invoice_no or '').strip()
    if not value:
        return ''
    output = BytesIO()
    try:
        Code128(value, writer=SVGWriter()).write(output, options={
            'module_width': 0.25, 'module_height': 10,
            'quiet_zone': 2.5, 'write_text': False,
            'background': 'white', 'foreground': 'black',
        })
    except IllegalCharacterError:
        # A legacy identifier outside Code 128's character set remains readable as text.
        return ''
    return 'data:image/svg+xml;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
