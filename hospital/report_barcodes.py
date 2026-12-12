"""Vector Code 128 barcodes for printed laboratory invoice identifiers."""
import base64

from barcode import Code128
from barcode.errors import BarcodeError

# Code 128 needs a clear margin of at least 10 modules on each side to scan reliably.
QUIET_ZONE_MODULES = 10
# Narrowest bar, in millimetres. 0.30 mm reads on handheld scanners and phone cameras;
# long identifiers shrink towards the minimum so the symbol still fits its box.
PREFERRED_MODULE_MM = 0.30
MINIMUM_MODULE_MM = 0.19
MAXIMUM_WIDTH_MM = 64.0


def laboratory_barcode(invoice_no, *, maximum_width_mm=MAXIMUM_WIDTH_MM):
    """Return the barcode image and its print width for a lab number, or None.

    The SVG is drawn in module units and stretched by the page to ``width_mm``, so
    every bar stays an exact multiple of the narrowest bar at any print resolution.
    """
    value = str(invoice_no or '').strip()
    if not value:
        return None
    try:
        modules = Code128(value).build()[0]
    except BarcodeError:
        # A legacy identifier outside Code 128's character set remains readable as text.
        return None
    total = len(modules) + 2 * QUIET_ZONE_MODULES
    module_mm = min(PREFERRED_MODULE_MM, maximum_width_mm / total)
    if module_mm < MINIMUM_MODULE_MM:
        # Too long to print at a scannable size; the lab number is still shown as text.
        return None

    bars, position = [], 0
    while position < len(modules):
        end = position
        while end < len(modules) and modules[end] == modules[position]:
            end += 1
        if modules[position] == '1':
            bars.append(f'M{position + QUIET_ZONE_MODULES} 0h{end - position}v1h-{end - position}z')
        position = end
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} 1" '
        'preserveAspectRatio="none" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="1" fill="#fff"/>'
        f'<path d="{"".join(bars)}" fill="#000"/></svg>'
    )
    return {
        'src': 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('ascii')).decode('ascii'),
        'width_mm': round(module_mm * total, 2),
        'module_mm': round(module_mm, 3),
        'modules': total,
    }
