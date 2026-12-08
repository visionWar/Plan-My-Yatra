"""Photo banners and tiles. Pictures load straight from Wikimedia Commons.

Photographers are listed in PHOTO_CREDITS.md, which the "Photo credits" link shows to visitors
(most licences ask for that). Add a line there for every new photo.

Streamlit has no photo-with-text-on-top element, so these are small HTML blocks with our own
class names (all start with "pmy-"). Everything from outside is escaped before it goes in.
"""

from html import escape

import streamlit as st

from ui import common

FALLBACK = "linear-gradient(135deg,#14403A,#1F6F5C 55%,#E9B44C)"

STYLE = """<style>
.pmy-hero{position:relative;overflow:hidden;border-radius:24px;display:flex;flex-direction:column;
  justify-content:flex-end;color:#fff;animation:pmy-in .6s ease-out both}
.pmy-hero .pmy-shade{padding:28px 32px;flex:1;display:flex;flex-direction:column;justify-content:flex-end;
  background:linear-gradient(180deg,rgba(8,24,24,0) 20%,rgba(8,24,24,.82))}
.pmy-tile{position:relative;overflow:hidden;border-radius:18px;color:#fff;animation:pmy-in .6s ease-out both;
  box-shadow:0 8px 22px rgba(0,0,0,.22);transition:transform .35s ease,box-shadow .35s ease}
.pmy-tile img,.pmy-tile .pmy-blank{width:100%;height:100%;object-fit:cover;display:block;transition:transform .6s ease}
.pmy-tile .pmy-label{position:absolute;inset:auto 0 0 0;padding:36px 16px 14px;
  background:linear-gradient(180deg,transparent,rgba(8,24,24,.9))}
.pmy-tile .pmy-name{font-family:'Yatra One',serif;font-size:1.35rem;line-height:1.2}
.pmy-tile .pmy-line{font-size:.92rem;line-height:1.3;opacity:.92}
.pmy-tile:hover{transform:translateY(-6px);box-shadow:0 16px 34px rgba(0,0,0,.34)}
.pmy-tile:hover img{transform:scale(1.09)}
@keyframes pmy-in{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.pmy-hero,.pmy-tile,.pmy-tile *{animation:none!important;transition:none!important}}
</style>"""


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch(names: tuple[str, ...]) -> list[dict]:
    return common.api("GET", "/gallery", params={"name": list(names)})


def cards(names: list[str]) -> list[dict]:
    try:
        return _fetch(tuple(names))
    except common.ApiError:
        return []


def banner(title: str, subtitle: str, place: str, eyebrow: str = "", height: int = 210) -> None:
    """A wide photo with the page title on it."""
    found = cards([place])
    photo = found[0].get("photo") if found else None
    picture = f"url('{escape(photo['url'])}') center/cover" if photo else FALLBACK
    small = f'<div style="font-size:1.25rem;color:#F6CE7A;font-weight:600">{escape(eyebrow)}</div>' if eyebrow else ""
    st.html(
        f'{STYLE}<div class="pmy-hero" style="min-height:{height}px;background:{picture}"><div class="pmy-shade">{small}'
        f'<div style="font-size:2.7rem;line-height:1.15;font-family:\'Yatra One\',serif">{escape(title)}</div>'
        f'<div style="font-size:1.1rem;max-width:36rem">{escape(subtitle)}</div></div></div>')
    if st.session_state.pop("to_top", False):  # just came in: the front door may have been scrolled down
        st.html('<script>document.querySelector(".pmy-hero")?.scrollIntoView({block:"center"})</script>',
                unsafe_allow_javascript=True)


def tile(card: dict, name: str, line: str, height: int = 230) -> None:
    """A tall photo with its name on it. It lifts and zooms under the mouse."""
    photo = card.get("photo")
    image = (f'<img src="{escape(photo["url"])}" alt="Photo of {escape(name)}" loading="lazy">' if photo
             else f'<div class="pmy-blank" style="background:{FALLBACK}"></div>')
    st.html(f'{STYLE}<div class="pmy-tile" style="height:{height}px">{image}<div class="pmy-label">'
            f'<div class="pmy-name">{escape(name)}</div><div class="pmy-line">{escape(line)}</div></div></div>')


def picture(card: dict, label: str, height: int = 160) -> None:
    """A photo cropped to one size."""
    photo = card.get("photo")
    if not photo:
        st.html(f'<div style="height:{height}px;border-radius:14px;background:{FALLBACK}"></div>')
        return
    st.html(f'<img src="{escape(photo["url"])}" alt="{escape(label)}" loading="lazy" '
            f'style="width:100%;height:{height}px;object-fit:cover;border-radius:14px;display:block">')
