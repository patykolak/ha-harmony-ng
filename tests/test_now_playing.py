"""What a media player plays, reported to the Hub (Harmony-NG docs/API.md 13.4 title, artist).

Firmware with `device_state_media` takes `title` and `artist`; the remotes show them, with the
playing state and the volume, at the bottom of the activity screen (RF_MSG_NOW_PLAYING).
"""

from __future__ import annotations

from custom_components.harmony_ng.report import state_entry
from homeassistant.core import HomeAssistant, State

from .bridge_hub import FakeBridgeHub
from .test_bridge import later
from .test_export import add
from .test_state_reports import TV, accepted, answered, set_up


def test_title_and_artist() -> None:
    """From media_title and media_artist, only when the Hub takes them; cut to 63 bytes."""
    state = State(
        "media_player.salon",
        "playing",
        {"media_title": "So What", "media_artist": "Miles Davis", "volume_level": 0.35},
    )
    entry = state_entry("3", state, media=True)
    assert (entry["title"], entry["artist"], entry["playing"]) == (
        "So What",
        "Miles Davis",
        "playing",
    )
    assert "title" not in state_entry("3", state)
    long_title = State("media_player.salon", "playing", {"media_title": "ż" * 40})
    assert state_entry("3", long_title, media=True)["title"] == "ż" * 31
    radio = State("media_player.salon", "playing", {"media_title": "Trójka", "media_artist": ""})
    assert "artist" not in state_entry("3", radio, media=True)
    # not a media player: nothing of the kind
    assert "title" not in state_entry("3", State("light.a", "on", {"media_title": "x"}), media=True)


def _plain_ha(hub: FakeBridgeHub) -> None:
    for device in hub.plain_devices:
        if device["id"] == TV:
            device["stateSource"] = "ha"


async def test_reported_to_the_hub(hass: HomeAssistant, socket_enabled: None) -> None:
    """A new track goes in the next report; a Hub without the capability gets no title."""
    hub = FakeBridgeHub()
    _plain_ha(hub)
    await hub.start()
    try:
        player = add(hass, "media_player.salon", name="Salon", state=None)
        hass.states.async_set(
            "media_player.salon",
            "playing",
            {"media_title": "So What", "media_artist": "Miles Davis", "volume_level": 0.35},
        )
        entry = await set_up(hass, hub, mapping={TV: player})
        await answered(entry, hub, 1)
        (first,) = accepted(hub)
        assert first["states"][0]["title"] == "So What"
        assert hub.device_states[TV]["artist"] == "Miles Davis"
        hub.last_report_at = None
        hass.states.async_set(
            "media_player.salon",
            "playing",
            {
                "media_title": "Freddie Freeloader",
                "media_artist": "Miles Davis",
                "volume_level": 0.35,
            },
        )
        await hass.async_block_till_done()
        later(hass, 2.1)
        await answered(entry, hub, 2)
        assert accepted(hub)[1]["states"][0]["title"] == "Freddie Freeloader"
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()
    hub = FakeBridgeHub(media=False)
    _plain_ha(hub)
    await hub.start()
    try:
        entry = await set_up(hass, hub, mapping={TV: player})
        await answered(entry, hub, 1)
        assert "title" not in accepted(hub)[0]["states"][0]
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()
