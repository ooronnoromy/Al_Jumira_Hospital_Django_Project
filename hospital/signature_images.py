"""Validate and normalize uploaded signature images for safe inline printing."""
import base64
from io import BytesIO

from django import forms
from PIL import Image, ImageChops, ImageOps


def signature_image_data(upload):
    if upload.size > 2 * 1024 * 1024:
        raise forms.ValidationError('Choose an image smaller than 2 MB.')
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            if image.format not in ('PNG', 'JPEG', 'WEBP'):
                raise forms.ValidationError('Use a PNG, JPG or WebP image.')
            if image.width > 4096 or image.height > 4096:
                raise forms.ValidationError('Use an image no larger than 4096 × 4096 pixels.')
            image = ImageOps.exif_transpose(image).convert('RGBA')
            image.thumbnail((900, 360))
            output = BytesIO()
            image.save(output, format='PNG')
    except (OSError, ValueError, Image.DecompressionBombError):
        raise forms.ValidationError('This image could not be read. Choose another file.')
    return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')


def trim_signature_image_data(data):
    """Remove blank image borders so the visible ink sits immediately above its name."""
    if not data or not data.startswith('data:image/png;base64,'):
        return data
    try:
        raw = base64.b64decode(data.split(',', 1)[1], validate=True)
        with Image.open(BytesIO(raw)) as source:
            image = source.convert('RGBA')
            white = Image.new('RGBA', image.size, 'white')
            visible = Image.alpha_composite(white, image)
            ink = ImageChops.difference(visible.convert('RGB'), white.convert('RGB'))
            bounds = ink.convert('L').point(lambda value: 255 if value > 20 else 0).getbbox()
            if not bounds or bounds == (0, 0, image.width, image.height):
                return data
            output = BytesIO()
            image.crop(bounds).save(output, format='PNG')
            return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
    except (OSError, ValueError, Image.DecompressionBombError):
        return data
