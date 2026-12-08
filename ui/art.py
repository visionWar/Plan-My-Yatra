"""The app logo, drawn as SVG."""


def logo() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 210 40" width="210" height="40">'
        '<rect width="40" height="40" rx="12" fill="#1F6F5C"/><circle cx="29" cy="12" r="4" fill="#FFD166"/>'
        '<path d="M5 31 L16 13 L22 22 L27 17 L36 31Z" fill="#fff"/><path d="M16 13 L20 19 L17 18 L15 21 L13 18Z" fill="#8FB8D0"/>'
        '<text x="50" y="27" font-family="Poppins, Segoe UI, sans-serif" font-size="19" font-weight="700" '
        'fill="#E9B44C">Plan My Yatra</text></svg>')
