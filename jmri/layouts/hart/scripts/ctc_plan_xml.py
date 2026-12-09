"""gen_ctc_track_plan.py's panel XML templates and icon URL prefixes; docs/parked/UNPARK.md"""

U = "program:resources/icons/USS/"
THIN = "preference:ctc/icons/"


BG = """<positionablelabel x="{x}" y="0" level="1" forcecontroloff="false" hidden="no" positionable="false" showtooltip="false" editable="true" icon="yes" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <icon url="{u}background/{gif}" scale="1.0">
        <rotation>0</rotation>
      </icon>
    </positionablelabel>"""

TURNOUT = """<turnouticon turnout="{name}" x="{x}" y="{y}" level="7" forcecontroloff="true" hidden="no" positionable="true" showtooltip="false" editable="true" tristate="false" momentary="false" directControl="false" class="jmri.jmrit.display.configurexml.TurnoutIconXml">
      <icons>
        <closed url="{closed}" scale="1.0">
          <rotation>0</rotation>
        </closed>
        <thrown url="{thrown}" scale="1.0">
          <rotation>0</rotation>
        </thrown>
        <unknown url="{unknown}" scale="1.0">
          <rotation>0</rotation>
        </unknown>
        <inconsistent url="{inconsistent}" scale="1.0">
          <rotation>0</rotation>
        </inconsistent>
      </icons>
      <iconmaps />
    </turnouticon>"""

# Occupancy jewels are display only (forcecontroloff): a click must never set a block occupied (R48).
LAMP = """<sensoricon sensor="{sensor}" x="{x}" y="{y}" level="10" forcecontroloff="true" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="false" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>{tip}</tooltip>
      <active url="{u}sensor/red-on.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}sensor/red-off.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}sensor/s-unknown.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}sensor/s-inconsistent.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

TRACK = """<positionablelabel x="{x}" y="{y}" level="3" forcecontroloff="false" hidden="no" positionable="true" showtooltip="false" editable="true" icon="yes" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <icon url="{url}{gif}" degrees="0" scale="1.0">
        <rotation>{rot}</rotation>
      </icon>
    </positionablelabel>"""

TEXT = """<positionablelabel x="{x}" y="{y}" level="4" forcecontroloff="false" hidden="no" positionable="true" showtooltip="false" editable="true" text="{text}" fontname="Dialog.plain" size="{size}" style="1" red="{red}" green="{green}" blue="{blue}" hasBackground="no" justification="left" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <tooltip>Text Label</tooltip>
    </positionablelabel>"""

SW_LEVER = """<sensoricon sensor="IS{uid}:LEVER" x="{x}" y="379" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="false" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>IS{uid}:LEVER</tooltip>
      <active url="{u}plate/levers/lever-left-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/lever-right-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/lever-unknown-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/lever-inconsistent-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

SW_IND = """<sensoricon sensor="IS{uid}:{kind}" x="{x}" y="340" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="false" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>IS{uid}:{kind}</tooltip>
      <active url="program:resources/icons/USS/sensor/{on}.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="program:resources/icons/USS/sensor/{off}.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="program:resources/icons/USS/sensor/s-unknown.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="program:resources/icons/USS/sensor/s-inconsistent.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

CODE_BTN = """<sensoricon sensor="IS{uid}:CB" x="{x}" y="632" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="true" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>IS{uid}:CB</tooltip>
      <active url="{u}plate/levers/code-press.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/code.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/code-unknown.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/code-inconsistent.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

LOCK_TOGGLE = """<sensoricon sensor="IS{uid}:LOCKTOGGLE" x="{x}" y="541" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="false" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>IS{uid}:LOCKTOGGLE</tooltip>
      <active url="{u}plate/levers/switch-on.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/switch-off.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/switch-unknown.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/switch-inconsistent.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

LOCK_CAP = """<positionablelabel x="{x}" y="{y}" level="4" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" text="{text}" fontname="Dialog.plain" size="11" style="0" red="255" green="255" blue="255" hasBackground="no" justification="centre" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <tooltip>Text Label</tooltip>
    </positionablelabel>"""

# Original 15-col machine: odd on SWITCH (y=356), even on SIGNAL (y=470),
# centred on the 65px plate. x = column origin + 29.
PLATE_NUM = """<positionablelabel x="{x}" y="{y}" level="4" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" text="{text}" fontname="Dialog.plain" size="11" style="0" red="255" green="255" blue="255" hasBackground="no" justification="centre" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <tooltip>Text Label</tooltip>
    </positionablelabel>"""
SWITCH_PLATE_Y = 356
SIGNAL_PLATE_Y = 470

SIG_LEVER = """<multisensoricon x="{x}" y="492" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" updown="false" class="jmri.jmrit.display.configurexml.MultiSensorIconXml">
      <tooltip>IS{uid}:LDGL,IS{uid}:NGL,IS{uid}:RDGL</tooltip>
      <active url="{u}plate/levers/lever-left-wide.gif" scale="1.0" sensor="IS{uid}:LDGL">
        <rotation>0</rotation>
      </active>
      <active url="{u}plate/levers/lever-vertical-wide.gif" scale="1.0" sensor="IS{uid}:NGL">
        <rotation>0</rotation>
      </active>
      <active url="{u}plate/levers/lever-right-wide.gif" scale="1.0" sensor="IS{uid}:RDGL">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/lever-inactive-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/lever-unknown-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/lever-inconsistent-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
    </multisensoricon>"""

SIG_LEVER_LN = """<multisensoricon x="{x}" y="492" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" updown="false" class="jmri.jmrit.display.configurexml.MultiSensorIconXml">
      <tooltip>IS{uid}:LDGL,IS{uid}:NGL,</tooltip>
      <active url="{u}plate/levers/lever-left-wide.gif" scale="1.0" sensor="IS{uid}:LDGL">
        <rotation>0</rotation>
      </active>
      <active url="{u}plate/levers/lever-vertical-wide.gif" scale="1.0" sensor="IS{uid}:NGL">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/lever-inactive-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/lever-unknown-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/lever-inconsistent-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
    </multisensoricon>"""

SIG_LEVER_NR = """<multisensoricon x="{x}" y="492" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" updown="false" class="jmri.jmrit.display.configurexml.MultiSensorIconXml">
      <tooltip>,IS{uid}:NGL,IS{uid}:RDGL</tooltip>
      <active url="{u}plate/levers/lever-vertical-wide.gif" scale="1.0" sensor="IS{uid}:NGL">
        <rotation>0</rotation>
      </active>
      <active url="{u}plate/levers/lever-right-wide.gif" scale="1.0" sensor="IS{uid}:RDGL">
        <rotation>0</rotation>
      </active>
      <inactive url="{u}plate/levers/lever-inactive-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="{u}plate/levers/lever-unknown-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="{u}plate/levers/lever-inconsistent-wide.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
    </multisensoricon>"""

KNOCKOUT = """<positionablelabel x="{x}" y="454" level="3" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" icon="yes" class="jmri.jmrit.display.configurexml.PositionableLabelXml">
      <icon url="program:resources/icons/USSpanels/Panels/knockout.gif" degrees="0" scale="1.0">
        <rotation>0</rotation>
      </icon>
    </positionablelabel>"""

GREEN_JEWEL = """<sensoricon sensor="IS{uid}:{kind}" x="{x}" y="454" level="10" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" momentary="false" icon="yes" class="jmri.jmrit.display.configurexml.SensorIconXml">
      <tooltip>IS{uid}:{kind}</tooltip>
      <active url="program:resources/icons/USS/sensor/green-on.gif" scale="1.0">
        <rotation>0</rotation>
      </active>
      <inactive url="program:resources/icons/USS/sensor/green-off.gif" scale="1.0">
        <rotation>0</rotation>
      </inactive>
      <unknown url="program:resources/icons/USS/sensor/s-unknown.gif" scale="1.0">
        <rotation>0</rotation>
      </unknown>
      <inconsistent url="program:resources/icons/USS/sensor/s-inconsistent.gif" scale="1.0">
        <rotation>0</rotation>
      </inconsistent>
      <iconmaps />
    </sensoricon>"""

MAST = """<signalmasticon signalmast="{name}" x="{x}" y="{y}" level="11" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" degrees="0" clickmode="0" litmode="false" scale="0.5" imageset="{imageset}" class="jmri.jmrit.display.configurexml.SignalMastIconXml">
      <tooltip>{name}</tooltip>
    </signalmasticon>"""

HEAD = """<signalheadicon signalhead="{head}" x="{x}" y="{y}" level="11" forcecontroloff="false" hidden="no" positionable="true" showtooltip="true" editable="true" clickmode="0" litmode="false" degrees="0" class="jmri.jmrit.display.configurexml.SignalHeadIconXml">
      <tooltip>{name}</tooltip>
      <icons>
        <held url="{stop}" scale="1.0">
          <rotation>0</rotation>
        </held>
        <dark url="{unk}" scale="1.0">
          <rotation>0</rotation>
        </dark>
        <red url="{stop}" scale="1.0">
          <rotation>0</rotation>
        </red>
        <yellow url="{rest}" scale="1.0">
          <rotation>0</rotation>
        </yellow>
        <green url="{clr}" scale="1.0">
          <rotation>0</rotation>
        </green>
        <lunar url="{rest}" scale="1.0">
          <rotation>0</rotation>
        </lunar>
        <flashred url="{stop}" scale="1.0">
          <rotation>0</rotation>
        </flashred>
        <flashyellow url="{rest}" scale="1.0">
          <rotation>0</rotation>
        </flashyellow>
        <flashgreen url="{clr}" scale="1.0">
          <rotation>0</rotation>
        </flashgreen>
        <flashlunar url="{rest}" scale="1.0">
          <rotation>0</rotation>
        </flashlunar>
      </icons>
      <iconmaps />
    </signalheadicon>"""
