"""The sections of the generated tables.xml (ADR-029): SECTIONS in file order, MASTER_SECTIONS the ones whose beans come
from the device master, and the section of a sensor or turnout by its connection's prefix. The sections every JMRI
file has, and the order a Store writes their beans in, are the plugin's (schematic.jmri_xml). TablesBuildError is the
error of every tables build module (tables_build, jmri_bean, tables_sml).
"""

from __future__ import annotations

from . import schematic_plugin  # noqa: F401  puts the plugin on the path
from schematic.jmri_xml import (
    BLOCKS,
    CONDITIONALNGS,
    DIGITAL_ACTIONS,
    HEADS,
    INTERNAL_SENSORS,
    INTERNAL_TURNOUTS,
    LAYOUT_BLOCKS,
    LOGICS,
    LOGIXNGS,
    MASTS,
    MEMORIES,
    TIMEBASE,
)
from ..core.errors import HartlibError


class TablesBuildError(HartlibError, ValueError):
    """The template, the master rows, the discovered logic or the result cannot make a tables file."""


# master_beans' key: a section's key, ("blocks-names",) + BLOCKS (a names-only pass) or tables_build.START_ACTIONS
BeanKey = tuple["str | None", ...]

MQTT_SENSORS = ("sensors", "jmri.jmrix.mqtt.configurexml.MqttSensorManagerXml")
LCC_TURNOUTS = ("turnouts", "jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml")
MQTT_TURNOUTS = ("turnouts", "jmri.jmrix.mqtt.configurexml.MqttTurnoutManagerXml")
# The sections of the generated file, in order: (tag, class). The template holds exactly these; the Layout Editor
# build appends the panel after the last.
SECTIONS = (
    ("jmriversion", None),
    MQTT_SENSORS,
    INTERNAL_SENSORS,
    LCC_TURNOUTS,
    INTERNAL_TURNOUTS,
    MQTT_TURNOUTS,
    MEMORIES,
    HEADS,
    MASTS,
    BLOCKS,
    LAYOUT_BLOCKS,
    LOGICS,
    TIMEBASE,
    LOGIXNGS,
    CONDITIONALNGS,
    DIGITAL_ACTIONS,
)
# The sections whose beans come from the master only: the template holds their settings and no bean (read_template),
# so a block or mast never has two sources.
MASTER_SECTIONS = (MQTT_SENSORS, LCC_TURNOUTS, INTERNAL_TURNOUTS, MQTT_TURNOUTS, HEADS, MASTS, BLOCKS, LAYOUT_BLOCKS)
# The manager section of a sensor or turnout, by the system name's prefix (the connection's).
SENSOR_SECTIONS = (("M2S", MQTT_SENSORS), ("IS", INTERNAL_SENSORS))
TURNOUT_SECTIONS = (("M2T", MQTT_TURNOUTS), ("MTT", LCC_TURNOUTS), ("IT", INTERNAL_TURNOUTS))
