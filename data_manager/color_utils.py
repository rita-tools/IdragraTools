import colorsys
import hashlib


def with_alpha(color, alpha):
    """Return a Matplotlib hex color with its alpha channel replaced."""
    value = color.lstrip('#')
    if len(value) == 3:
        value = ''.join(channel * 2 for channel in value)
    elif len(value) == 4:
        value = ''.join(channel * 2 for channel in value[:3])
    elif len(value) == 8:
        value = value[:6]
    if len(value) != 6:
        raise ValueError('Unsupported hex color: %s' % color)
    return '#%s%s' % (value, alpha.lstrip('#'))

# Color generator; gives the same series the same color across sessions and machines unless already in use
def unique_color(key, used_colors):
    attempt = 0
    while True:
        digest = hashlib.sha256(('%s:%s' % (key, attempt)).encode('utf-8')).digest()
        hue = int.from_bytes(digest[:2], 'big') / 65536.0
        saturation = 0.58 + (digest[2] / 255.0) * 0.20
        value = 0.72 + (digest[3] / 255.0) * 0.22
        red, green, blue = colorsys.hsv_to_rgb(hue, saturation, value)
        color = '#%02X%02X%02XFF' % (
            round(red * 255), round(green * 255), round(blue * 255))
        if color not in used_colors:
            used_colors.add(color)
            return color
        attempt += 1
