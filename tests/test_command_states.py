"""Command states in device state reports (Harmony-NG docs/API.md 13.4 `commands`).

A plain Hub device that is a group of things switched one command each (the lights of a
room) reports the state of each command, from the entity it switches; the remotes draw it
on the buttons that send the command. The mapping first, then the reporter against the fake
bridge Hub, then the options steps.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pytest_homeassistant.common import MockConfigEntry

from custom_components.harmony_ng.const import (
    CONF_COMMAND_STATES,
    CONF_STATE_ENTITIES,
    CONF_TOKEN,
    DOMAIN,
)
from custom_components.harmony_ng.pyharmonyng import Device
from custom_components.harmony_ng.report import (
    MAX_COMMANDS,
    command_name_ok,
    command_state,
    commands_entry,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from .bridge_hub import ADMIN_TOKEN, FakeBridgeHub
from .conftest import HUB_ID, FakeTransport
from .test_bridge import later, until
from .test_export import add
from .test_state_reports import TV, accepted, answered, reporter

LIGHTS = "70321459"
LIGHT_COMMANDS = ("Sufit", "Kinkiet", "Lampa")


# The mapping


def test_command_state() -> None:
    """On, off or unknown by the closed list; a level when the entity has one and is on."""
    assert command_state(State("switch.a", "on")) == "on"
    assert command_state(State("switch.a", "off")) == "off"
    assert command_state(State("light.a", "on", {"brightness": 51})) == {
        "power": "on",
        "level": 0.2,
    }
    assert command_state(State("light.a", "off", {"brightness": 51})) == "off"
    assert command_state(State("fan.a", "on", {"percentage": 40})) == {"power": "on", "level": 0.4}
    assert command_state(State("cover.a", "open", {"current_position": 70})) == {
        "power": "on",
        "level": 0.7,
    }
    assert command_state(State("cover.a", "closed")) == "off"
    assert command_state(State("switch.a", "unavailable")) == "unknown"
    assert command_state(State("sensor.a", "21.5")) == "unknown"
    assert command_state(None) == "unknown"


def test_command_names() -> None:
    """1 to 47 bytes of text without control characters (device_state.c)."""
    assert command_name_ok("Sufit")
    assert command_name_ok("ł" * 23)
    assert not command_name_ok("ł" * 24)
    assert not command_name_ok("")
    assert not command_name_ok("Sufit\x01")
    assert not command_name_ok("Sufit\x85")


def test_a_device_made_of_its_commands() -> None:
    """Available while one entity is; on while one is on; off once every one is off."""
    off = {"A": State("light.a", "off"), "B": State("switch.b", "off")}
    assert commands_entry("9", off) == {
        "device": "9",
        "available": True,
        "power": "off",
        "commands": {"A": "off", "B": "off"},
    }
    one_on = {**off, "B": State("switch.b", "on")}
    assert commands_entry("9", one_on)["power"] == "on"
    one_unknown = {**off, "B": State("switch.b", "unavailable")}
    assert commands_entry("9", one_unknown)["power"] == "unknown"
    gone = {"A": None, "B": State("switch.b", "unavailable")}
    assert commands_entry("9", gone) == {
        "device": "9",
        "available": False,
        "power": "unknown",
        "commands": {"A": "unknown", "B": "unknown"},
    }
    assert "commands" not in commands_entry("9", off, with_commands=False)


# The reporter against the fake Hub


def add_lights(hub: FakeBridgeHub, commands: tuple[str, ...] = LIGHT_COMMANDS) -> None:
    """A plain MQTT device for the lights of a room, its state source ha."""
    hub.plain_devices.append(
        {
            "id": LIGHTS,
            "name": "Salon lights",
            "type": "MQTT",
            "manufacturer": "",
            "model": "",
            "controlPort": 0,
            "stateSource": "ha",
            "commands": [{"name": name} for name in commands],
        }
    )


def lights(hass: HomeAssistant) -> dict[str, er.RegistryEntry]:
    """The entities the light commands switch."""
    sufit = add(hass, "light.sufit", name="Sufit", state=None)
    kinkiet = add(hass, "light.kinkiet", name="Kinkiet", state=None)
    lampa = add(hass, "switch.lampa", name="Lampa", state=None)
    hass.states.async_set("light.sufit", "on", {"brightness": 255})
    hass.states.async_set("light.kinkiet", "on", {"brightness": 115})
    hass.states.async_set("switch.lampa", "off")
    return {"Sufit": sufit, "Kinkiet": kinkiet, "Lampa": lampa}


async def set_up(
    hass: HomeAssistant,
    hub: FakeBridgeHub,
    commands: dict[str, dict[str, er.RegistryEntry]],
    *,
    state: dict[str, er.RegistryEntry] | None = None,
) -> MockConfigEntry:
    options: dict[str, Any] = {
        CONF_COMMAND_STATES: {
            device: {name: e.id for name, e in mapped.items()}
            for device, mapped in commands.items()
        }
    }
    if state:
        options[CONF_STATE_ENTITIES] = {device: e.id for device, e in state.items()}
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HUB_ID,
        title="Living Room Hub",
        data={CONF_HOST: hub.host, CONF_PORT: hub.port, CONF_TOKEN: ADMIN_TOKEN},
        options=options,
        version=1,
        minor_version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_a_device_of_lights(hass: HomeAssistant, socket_enabled: None) -> None:
    """Each light's state under commands; a change of one goes in the next report."""
    hub = FakeBridgeHub()
    add_lights(hub)
    await hub.start()
    try:
        entry = await set_up(hass, hub, {LIGHTS: lights(hass)})
        await answered(entry, hub, 1)
        (first,) = accepted(hub)
        assert first["states"] == [
            {
                "device": LIGHTS,
                "available": True,
                "power": "on",
                "commands": {
                    "Kinkiet": {"power": "on", "level": 0.451},
                    "Lampa": "off",
                    "Sufit": {"power": "on", "level": 1.0},
                },
            }
        ]
        # The Hub keeps them and lists them with the entry
        assert hub.device_states[LIGHTS]["commands"]["Lampa"] == {"power": "off", "level": None}
        hub.last_report_at = None
        hass.states.async_set("switch.lampa", "on")
        await hass.async_block_till_done()
        later(hass, 2.1)
        await answered(entry, hub, 2)
        assert accepted(hub)[1]["states"][0]["commands"]["Lampa"] == "on"
        # Every light off: the device is off
        hub.last_report_at = None
        for entity_id in ("light.sufit", "light.kinkiet", "switch.lampa"):
            hass.states.async_set(entity_id, "off")
        await hass.async_block_till_done()
        later(hass, 2.1)
        await answered(entry, hub, 3)
        assert accepted(hub)[2]["states"][0]["power"] == "off"
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()


async def test_commands_beside_the_device_entity(hass: HomeAssistant, socket_enabled: None) -> None:
    """A device with its own entity keeps its power from it, and adds its commands."""
    hub = FakeBridgeHub()
    for device in hub.plain_devices:
        if device["id"] == TV:
            device["stateSource"] = "ha"
    await hub.start()
    try:
        tv = add(hass, "media_player.tv", name="TV", state="off")
        mute = add(hass, "switch.tv_mute", name="TV mute", state="on")
        entry = await set_up(hass, hub, {TV: {"Mute": mute}}, state={TV: tv})
        await answered(entry, hub, 1)
        (first,) = accepted(hub)
        assert first["states"] == [
            {"device": TV, "available": True, "power": "off", "commands": {"Mute": "on"}}
        ]
        # The TV unavailable: rule 2, its commands are unknown too
        hub.last_report_at = None
        hass.states.async_set("media_player.tv", "unavailable")
        await hass.async_block_till_done()
        later(hass, 2.1)
        await answered(entry, hub, 2)
        assert accepted(hub)[1]["states"][0] == {
            "device": TV,
            "available": False,
            "power": "unknown",
            "commands": {"Mute": "unknown"},
        }
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()


async def test_not_on_a_hub_without_the_capability(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    """No device_state_commands: the device goes without commands, its power still from them."""
    hub = FakeBridgeHub(commands=False)
    add_lights(hub)
    await hub.start()
    try:
        entry = await set_up(hass, hub, {LIGHTS: lights(hass)})
        await answered(entry, hub, 1)
        (first,) = accepted(hub)
        assert first["states"] == [{"device": LIGHTS, "available": True, "power": "on"}]
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()


async def test_only_commands_the_device_has(hass: HomeAssistant, socket_enabled: None) -> None:
    """A command the Hub device no longer has, or a device without the source ha, is left out."""
    hub = FakeBridgeHub()
    add_lights(hub, ("Sufit", "Kinkiet"))
    await hub.start()
    try:
        entry = await set_up(hass, hub, {LIGHTS: lights(hass)})
        await answered(entry, hub, 1)
        assert set(accepted(hub)[0]["states"][0]["commands"]) == {"Sufit", "Kinkiet"}
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()
    hub = FakeBridgeHub()
    add_lights(hub)
    hub.plain_devices[-1].pop("stateSource")
    await hub.start()
    try:
        entry = await set_up(hass, hub, {LIGHTS: lights(hass)})
        later(hass, 3)
        await hass.async_block_till_done()
        assert reporter(entry).sources() == {}
        assert hub.reports == []
        await hass.config_entries.async_unload(entry.entry_id)
    finally:
        await hub.close()


# The options steps


LIGHTS_DEVICE = Device(
    id=LIGHTS,
    name="Salon lights",
    type="MQTT",
    manufacturer="",
    model="",
    control_port=0,
    commands=(*LIGHT_COMMANDS, "x" * 48),
    mqtt=True,
    state_source="ha",
)


def commands_transport(transport: FakeTransport, *, capable: bool = True) -> FakeTransport:
    hub = transport.snapshot.hub
    caps = {"device_state_reports"} | ({"device_state_commands"} if capable else set())
    transport.snapshot = replace(
        transport.snapshot, hub=replace(hub, capabilities=hub.capabilities | caps)
    )
    transport.inventory = replace(
        transport.inventory, devices=(*transport.inventory.devices, LIGHTS_DEVICE)
    )
    return transport


async def open_commands(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "commands"}
    )


async def test_commands_step_needs_the_capability(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, fake_transport: FakeTransport
) -> None:
    commands_transport(fake_transport, capable=False)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert (await open_commands(hass, mock_config_entry))["reason"] == "commands_firmware_too_old"
    await hass.config_entries.async_unload(mock_config_entry.entry_id)


async def test_commands_step_maps_and_reports(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, fake_transport: FakeTransport
) -> None:
    """A device with the source ha, then its commands; names the Hub cannot keep left out."""
    commands_transport(fake_transport)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    entities = lights(hass)
    result = await open_commands(hass, mock_config_entry)
    assert result["step_id"] == "commands"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"device": LIGHTS}
    )
    assert result["step_id"] == "command_map"
    assert [str(key) for key in result["data_schema"].schema] == list(LIGHT_COMMANDS)
    assert result["description_placeholders"]["max"] == str(MAX_COMMANDS)
    hass.states.async_set("light.yaml_only", "on")
    refused = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Sufit": "light.yaml_only"}
    )
    assert refused["errors"] == {"base": "commands_refused"}
    done = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"Sufit": "light.sufit", "Kinkiet": "light.kinkiet", "Lampa": "switch.lampa"},
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options[CONF_COMMAND_STATES] == {
        LIGHTS: {name: entity.id for name, entity in entities.items()}
    }
    rep = reporter(mock_config_entry)
    assert rep.sources()[LIGHTS].commands == (
        ("Kinkiet", "light.kinkiet"),
        ("Lampa", "switch.lampa"),
        ("Sufit", "light.sufit"),
    )
    await until(lambda: fake_transport.bridge_requests)
    _action, report = fake_transport.bridge_requests[-1]
    assert report["states"][0]["commands"]["Lampa"] == "off"
    # The form shows the mapping; every field emptied stops reporting the device's commands
    result = await open_commands(hass, mock_config_entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"device": LIGHTS}
    )
    keys = {str(key): key for key in result["data_schema"].schema}
    assert keys["Sufit"].description == {"suggested_value": "light.sufit"}
    await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert mock_config_entry.options[CONF_COMMAND_STATES] == {}
    assert rep.sources() == {}
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
