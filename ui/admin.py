"""The admin portal's own pieces: its header and number tiles, and the listing cards.

The header and tiles are small HTML blocks with their own font (Outfit) and "pmy-" class names,
so nothing else in the app changes. st.html drops inline SVG, so the icons are pictures.
"""

from base64 import b64encode
from html import escape

import streamlit as st

from . import common

STYLE = """<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;700&display=swap');
.pmy-admin{font-family:'Outfit',sans-serif;animation:pmy-rise .5s ease-out both}
.pmy-head{border-radius:22px;padding:26px 30px;color:#fff;
  background:linear-gradient(120deg,#12312D,#1F6F5C 60%,#2F7FA3)}
.pmy-head .pmy-big{font-size:2.1rem;font-weight:700;line-height:1.2}
.pmy-head .pmy-small{opacity:.85;font-size:1rem}
.pmy-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}
.pmy-stat{border-radius:18px;padding:18px;color:#fff;transition:transform .25s ease,box-shadow .25s ease}
.pmy-stat:hover{transform:translateY(-5px);box-shadow:0 14px 28px rgba(0,0,0,.3)}
.pmy-stat img{width:30px;height:30px;display:block;margin-bottom:10px}
.pmy-stat .pmy-value{font-size:2.3rem;font-weight:700;line-height:1}
.pmy-stat .pmy-what{font-size:.98rem;opacity:.9}
.pmy-section{font-family:'Outfit',sans-serif;font-size:1.35rem;font-weight:700;margin-top:6px}
@keyframes pmy-rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.pmy-admin,.pmy-stat{animation:none;transition:none}}
</style>"""

# Simple line drawings, 24 by 24.
ICONS = {
    "accounts": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/>'
                '<circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.7 0 4.5 1.8 4.5 4.5"/>',
    "tourists": '<rect x="5" y="7" width="14" height="14" rx="3"/><path d="M9 7V5a3 3 0 0 1 6 0v2"/>'
                '<path d="M8 13h8"/>',
    "guides": '<path d="M3 20 10 7l4 7 2-3 5 9z"/><circle cx="17" cy="5" r="2"/>',
    "drivers": '<path d="M4 16v-4l2-5h12l2 5v4z"/><path d="M4 12h16"/><circle cx="8" cy="17" r="1.8"/>'
               '<circle cx="16" cy="17" r="1.8"/>',
}


def _icon(name: str) -> str:
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#fff" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
    return f"data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}"


def header(title: str, line: str) -> None:
    st.html(f'{STYLE}<div class="pmy-admin pmy-head"><div class="pmy-big">{escape(title)}</div>'
            f'<div class="pmy-small">{escape(line)}</div></div>')


def section(title: str) -> None:
    st.html(f'{STYLE}<div class="pmy-section">{escape(title)}</div>')


def tiles(items: list[tuple[str, str, int, str]]) -> None:
    """items: (icon name, label, number, colour)."""
    cards = "".join(
        f'<div class="pmy-stat" style="background:{colour}"><img src="{_icon(icon)}" alt="">'
        f'<div class="pmy-value">{int(value)}</div><div class="pmy-what">{escape(label)}</div></div>'
        for icon, label, value, colour in items)
    st.html(f'{STYLE}<div class="pmy-admin pmy-grid">{cards}</div>')


def _remove_button(kind: str, number: int, label: str, warning: str, success: str) -> None:
    """A second click inside the popover, so nothing is taken down by accident."""
    with st.popover(label, icon=":material/delete:"):
        st.write(warning)
        st.button(f"Yes, {label.lower()}", key=f"remove_{kind}_{number}", type="primary",
                  on_click=common.act, args=(f"/admin/{kind}/{number}/remove", success))


def listing_card(kind: str, item: dict, approved: bool) -> None:
    with st.container(border=True, height="stretch"):
        if kind == "guides":
            st.markdown(f":green[:material/hiking:] **{item['name']}**")
            st.markdown(f":material/location_on: {item['city']}  \n:material/payments: "
                        f"₹{item['rate_per_day_inr']:,} a day  \n:material/call: {item['phone']}")
            st.caption(f":material/translate: {item['languages']}  \n:material/interests: {item['specialities']}")
        else:
            st.markdown(f":blue[:material/local_taxi:] **{item['owner_name']}** · {item['vehicle_type']}")
            st.markdown(f":material/location_on: {item['city']}  \n:material/payments: "
                        f"₹{item['rate_per_day_inr']:,} a day  \n:material/call: {item['phone']}")
            st.caption(f":material/pin: {item['number_plate']}  \n:material/airline_seat_recline_normal: "
                       f"{item['seats']} seats")
        if approved:
            if item.get("available", True):
                st.badge("Taking requests", icon=":material/check_circle:", color="green")
            else:
                st.badge("Paused by the owner", icon=":material/pause_circle:", color="orange")
        with st.container(horizontal=True):
            if approved:
                _remove_button(kind, item["id"], "Remove", "Travellers will no longer see this listing, and its "
                               "upcoming requests will be cancelled. No message is sent to them.", "Removed.")
            else:
                st.button("Mark verified", key=f"verify_{kind}_{item['id']}", type="primary",
                          icon=":material/verified:", on_click=common.act,
                          args=(f"/admin/{kind}/{item['id']}/verify", "Approved."))
                _remove_button(kind, item["id"], "Reject", "This application will not be shown to travellers. "
                               "The person can apply again.", "Rejected.")


def listings(approved: bool) -> list[tuple[str, dict]]:
    return [(kind, item) for kind in ("guides", "vehicles")
            for item in common.api("GET", f"/admin/{kind}", params={"verified": approved})]
