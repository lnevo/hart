# Lower-deck lighting plan (Rev. 3, 21 Dec 2026)

Pittsburgh & Chartiers Valley Division. Made with Astra. This file holds the text and tables of the 7-page source PDF. The PDF is not in the repo: it names the WLED factory password and the owner's first name, and the repo has no tool to redact a PDF. The owner keeps it; it carries the diagrams (controller and run layout, wiring, peninsula plan view).

Redacted from the PDF: the WLED factory password and the broker address. The controllers and the broker hold them. The PDF named the controllers pcv-ll-*, with a pcv topic prefix; they are now hart-lower-north and hart-lower-south, topic prefix hart (D1222-8977).

## 1. Summary

Final two-controller design for dimmable, color-tunable lower-deck task lighting.

| Item | Value |
|------|-------|
| Planned LED tape | 49 ft |
| Independent WLED zones | 2 |
| Individually fused branches | 4 |

Controller locations and light runs (schematic only, not a scaled floor plan):

| Run | Controller | Length | Power | Current |
|-----|------------|--------|-------|---------|
| F1 north wall | C1 north | 11 ft | 40.2 W | 1.68 A |
| F2 closet | C1 north | 13 ft | 47.5 W | 1.98 A |
| F3 south peninsula + stub | C2 peninsula | 14 ft | 51.2 W | 2.13 A |
| F4 west wall | C2 peninsula | 11 ft | 40.2 W | 1.68 A |

C1 and C2 are each a GL-C-211WL on a 24 V, 120 W supply. C1 is on the north wall in an accessible dry location. C2 is at the peninsula, accessible from the aisle.

### Power budget

24 V, manufacturer maximum 12 W/m.

| Supply | Tape | LED load | DC current | 120 W load |
|--------|------|----------|------------|------------|
| North (C1) | 24 ft | 87.8 W | 3.66 A | 73.2% |
| Peninsula (C2) | 25 ft | 91.4 W | 3.81 A | 76.2% |
| Total | 49 ft | 179.2 W | 7.47 A* | Two supplies |

*Sum for planning only; the supplies remain electrically independent. Loads exclude controller consumption and cable loss.

Design margin matters. BTF recommends staying below 80% of supply rating (96 W / 4 A per adapter). C2 has only about 4.6 W of LED-only margin to that target. Measure the actual full-load DC current; do not add tape beyond the design without recalculating. [1, 2]

### Scope and measurement basis

Uses four agreed runs: 11 ft north, 13 ft closet, 14 ft south peninsula/stub, 11 ft west. The earlier repository-derived takeoff was preliminary; this is not an as-built overlay. Verify installed lengths, joists, closet turns, accessible cable paths and track clearance before cutting. Helix lighting is excluded.

## 2. Bill of materials

Final confirmed Amazon cart: Wi-Fi controllers, long silver channels and two connector kits.

| Qty | Item / specification | Purchase | Each | Extended |
|-----|----------------------|----------|------|----------|
| 2 | Gledopto GL-C-211WL, Wi-Fi, 5-channel analog PWM WLED controller | Amazon | $23.99 | $47.98 |
| 4 | BTF 24 V RGBCCT FCOB, 840 LED/m, 5 m / 12 mm / IP30 / 3000-6000 K | Amazon | $34.99 | $139.96 |
| 2 | BTF-LIGHTING 24 V / 120 W / 5 A, ETL-listed plug-in; 5.5 x 2.1 mm terminal adapter included | Amazon | $31.99 | $63.98 |
| 1 pack | Muzata U103 silver/milky, 10 x 2 m (6.6 ft), 16 mm inside width (20 m total) | Amazon | $69.99 | $69.99 |
| 2 packs | BTF 12 mm 6-pin RGBCCT COB connector kit; four ready-made jumpers total; extra clip-on parts | Amazon | $14.99 | $29.98 |
| 1 roll | 18 AWG six-conductor stranded tinned copper, 25 ft; seller lists 24 V compatibility; supplement from existing stock | Amazon | $24.99 | $24.99 |
| 1 pack | Anyongora 16 AWG 12/24 V inline ATC/ATO, 4 holders, included assorted blade fuses | Amazon | $7.99 | $7.99 |
| 1 pack | Eaton Bussmann ATC-3, 3 A / 32 V DC; 5 fuses; fit four holders, retain spare | Amazon search | $4.98 | $4.98 |
| 1 kit | Heat shrink assortment (in cart) | Amazon search | $6.99 | $6.99 |

Confirmed cart subtotal (before tax): $396.84.

Final cart confirmed by the owner on Dec 21. Savings vs Rev. 2: $23.99 (controllers $14.00; channels $9.99). Original Eaton fuses and BTF COB strips, supplies and two connector kits retained. Prices are pre-tax; purchase links reflect selected items.

### Already on hand / tools

WAGOs: 12 x three-port 221-413 and 4 x two-port 221-412 (or 16 three-port). Existing suitably rated wire, wire clips, screws, soldering iron/flux/solder, cutters/stripper, multimeter, fine saw/deburring tool and labels. Use short 18 AWG red/black copper leads from each included DC screw-terminal adapter to its controller. Verify the included adapter is rated for 24 V DC / 5 A; if not, use a correctly rated replacement. Measure cable routes against the 25 ft roll and supplement if needed. Verify heat-shrink sizes and safe fastener lengths.

### Channel and tape reserve

Four 5 m reels and ten 2 m channels each provide 65.6 ft (about 16.6 ft reserve). Use continuous tape across straight channel joints. Reuse channel offcuts around the peninsula; no recessed silicone channel.

## 3. Electrical wiring

Repeat the same parallel-branch circuit for C1 and C2. Keep their DC outputs separate. The wiring diagram is on page 3 of the source PDF.

Signal path, in order: 120 V AC outlet (listed switched strip / outlet, no mains dimmer), then the BTF adapter (24 V DC, 5 A max, factory AC cord), then the included DC5521 adapter (female barrel to screw terminals, 18 AWG leads; verify 24 V / 5 A), then the Gledopto GL-C-211WL (24 V DC input).

Controller terminals: V+ (+24 V), IO19 R*, IO18 G*, IO17 B*, IO16 WW*, IO4 CW*.

- V+ goes through a 6 x 3-port WAGO split to two branches, each with a 3 A DC fuse.
- Branch A, +24 V fused: C1 F1 north wall; C2 F3 south peninsula + stub.
- Branch B, +24 V fused: C1 F2 closet; C2 F4 west wall.
- Each branch cable carries R, G, B, CW, WW as 5 separate PWM conductors.
- The 5 PWM returns each split through one three-port 221-413 to Branch A and Branch B (repeat for R, G, B, CW, WW; each isolated from the other colors).

*Chosen GPIO-to-color mapping; match WLED hardware setup and verify each channel before full load.

### Terminal and fuse rules

- **Input:** confirm 24 V supply polarity at the included barrel adapter; connect + to input V+ and - to input V-. Use short 18 AWG copper leads; no separate pigtail needed if the adapter is rated for 5 A.
- **Common positive:** split controller V+ output, then insert one 3 A / 32 V DC fuse in each branch positive lead near the split. Join each holder output to its cable using two-port WAGO; fuse labels F1-F4.
- **Five separate switched returns:** one three-port WAGO per R/G/B/CW/WW channel. Never splice these five into one node or connect them to input V-. Match each conductor to the pad label, not jacket color.
- **Wire protection:** 18 AWG copper 6-core for branch feeds; V+ carries summed current. Use rated connectors/jumpers for the 3 A protected circuit, or solder suitable short leads. Seller does not state a verified clip connector current rating.
- **Isolation:** no sharing V+, V-, PWM outputs or end feeds between C1 and C2 or DCC/signal buses. Same-controller end injection only if needed and properly protected. Unplug AC before making changes.

## 4. Peninsula installation

Faceted aluminum sections follow the curved fascia without bending COB tape sideways. The plan view (7 facets, numbered 1 to 7, "illustrative 180-degree bulb, not a cut template") and the fascia cross-section are on page 4 of the source PDF.

### Sizing example

- 66 in nominal bulb width gives a 33 in outer radius. At a 3 in inset, an illustrative mounting radius is 30 in.
- 7 facets around a full half-circle: approx. 13.35 in per chord; angle change approx. 25.7 degrees.
- BTF cut interval: 41.5 mm (1.63 in). For illustration, eight marked intervals give 332 mm (13.07 in) of tape per facet.
- Seven facets have 6 internal joints; allow two more for transitions if needed (8 total). Measure the actual 14 ft route first; a partial bulb needs fewer joints. See jumper allocation below.

### Fascia cross-section

- Downward light, slightly inboard. Set channels back about 2-4 in from the fascia where geometry permits; test illumination on tracks before final mounting.
- Reserve two 2 m channels per straight wall/closet run (check turns first); use offcuts and remaining stock for facets and the stub. Deburr and clip to wood, not foam or track.
- Continuous tape over straight channel seams; cut only at marked pads where the strip must turn. Mount jumpers out of sight, accessible, with strain relief.

### Two original BTF connector kits

Jumper budget: 4 factory-made; assemble only 2-4 additional solderless jumpers as needed using pairs of the 8 clip connectors and precut leads. The four reels also list 8 six-pin connectors and four short leads; use verified factory feed leads for F1-F4. Keep 90-degree pieces only for true right angles and straight clips only for tape splices. Verify connector/lead ratings; use rated soldered leads if clip ratings or fit cannot be verified. No separate JST connectors needed.

## 5. WLED configuration

Two local devices, each with one analog five-channel RGBCCT output.

| Setting | C1 - North | C2 - South |
|---------|------------|----------------|
| Hostname | hart-lower-north | hart-lower-south |
| LED hardware type | PWM RGB+CCT / RGBCCT | PWM RGB+CCT / RGBCCT |
| Virtual length | 1 (one analog output) | 1 (one analog output) |
| Supply | 24 V DC / 120 W | 24 V DC / 120 W |
| Network | Dedicated Wi-Fi; DHCP reservation | Dedicated Wi-Fi; DHCP reservation |

GL-C-211WL GPIO setup: vendor lists IO19, IO18, IO17, IO16 and IO4. Proposed R=19, G=18, B=17, WW=16, CW=4; enter the pins by WLED channel label to match the diagram, not as an assumed factory default. Test each color on a small strip; GPIO16 may flash on reset. Leave the IO33 DIY interface unused. [3]

Power one controller at a time. Connect to the controller's WLED-AP access point (factory password if unchanged), then join the dedicated layout Wi-Fi via WiFi Setup. Reserve DHCP addresses; set LED Preferences > Hardware setup to PWM RGB+CCT, length 1. Retain vendor ESP32 firmware if correct; save a backup after testing. No Ethernet required.

### Operating scenes

Starting values; tune once installed.

| ID | Preset | Brightness | Suggested light |
|----|--------|------------|-----------------|
| 1 | Day operations | 65% | Neutral white 4000-4500 K |
| 2 | Switching / service | 100%* | Neutral/cool white 4500-5000 K |
| 3 | Morning | 35% | Warm white 3000 K |
| 4 | Dusk | 20% | Warm white / muted amber |
| 5 | Night | 5-12% | Muted blue or dim warm white |
| 6 | Photography | Adjust | 5000 K; verify camera flicker |
| 7 | All off | 0% | Off |

*Only after measured full-load current and thermal checks pass. The WLED automatic brightness limiter does not support analog PWM outputs; it is not electrical protection. Start at low brightness and do not enable unsafe mixed-channel combinations. [4]

### Two zones, not four independently controlled colors

Branches on one controller share brightness, color and CCT. Use WLED Sync Interfaces/UDP group to coordinate both devices, or disable sync for independent north/peninsula operation. Save the same preset IDs on both; keep local manual control and avoid public internet exposure. [5, 6]

## 6. MQTT integration

Use the railroad Wi-Fi and a local MQTT broker for individual zones or synchronized lighting scenes.

How control flows: PC&V applications (JMRI / layout software, automation / MQTT client) publish to the local MQTT broker (the existing broker if available, TCP port 1883). The WLED controllers C1 North and C2 South (Wi-Fi, 1 PWM zone each) connect to it.

A publisher sends commands by topic. Both controllers maintain connections to the same broker and subscribe to their unique device topic and optional common group topic. Status returns to the broker.

### Proposed broker settings

Under WLED Config > Sync Interfaces > MQTT:

| Setting | C1 - North | C2 - South |
|---------|------------|----------------|
| Enable MQTT | Yes (reboot) | Yes (reboot) |
| Broker / port | Local broker, port 1883 | Same local broker, port 1883 |
| Client ID | hart-lower-north | hart-lower-south |
| Device topic | hart/lighting/lower/north | hart/lighting/lower/south |
| Group topic | hart/lighting/lower/all | hart/lighting/lower/all |

Use a unique client ID and broker-specific credentials. MQTT availability depends on the shipped WLED build; check the setting on arrival. Keep MQTT on the private layout LAN: WLED MQTT is not encrypted. Leave retained command messages off unless you intentionally want persistent commands. [10]

### Example commands

Publish text or JSON payloads.

| Action | Topic | Payload |
|--------|-------|---------|
| Both on | hart/lighting/lower/all | ON |
| North ~50% | hart/lighting/lower/north | 128 |
| South blue | hart/lighting/lower/south/col | #0000FF |
| Both day scene | hart/lighting/lower/all/api | {"ps":1} |
| Both off | hart/lighting/lower/all | OFF |

Feedback: subscribe to `hart/lighting/lower/+/g` for brightness (0-255), `+/c` for color, and `+/v` for XML API state (use the full topic prefix for each). Use matching preset IDs on both controllers. Disable UDP send/receive sync if independent MQTT zone control is desired; group MQTT commands can still set both zones.

Example: activate the day-operations preset by publishing `{"ps":1}` to `hart/lighting/lower/all/api` on the broker.

## 7. Commissioning and references

Build and verify one branch before connecting all four. Record the as-built values.

### Pre-power and load test

- **Measure and label:** mark F1-F4, final tape lengths, cable routes and controller locations. Keep supplies ventilated, dry, accessible and separated from railroad electrical buses. Avoid the utility sink/drain and moving trains.
- **Bench test:** with AC unplugged, check continuity, correct polarity and absence of shorts, then connect a small test strip and verify red, green, blue, warm white, cool white.
- **Fit and fuse:** install a 3 A ATC fuse per branch only after confirming all downstream wire, jumpers and connectors are appropriately rated. Do not substitute larger fuses if one opens; investigate the load or fault.
- **Measure load:** use a suitable DC current meter or clamp on the single supply conductor, not across supply terminals. Test individual branches and both branches together at the highest permitted brightness/color combination. Aim for less than 4 A total per adapter; verify voltage drop on loaded runs (design target under 0.72 V / 3%).
- **Thermal and field test:** run at maximum intended output until temperatures stabilize; check strips, connectors, barrel adapters, fuses and power bricks for abnormal heat, odor, flicker and voltage drop. Check rail clearance, sight lines, DCC interference and glare. If limits or ratings cannot be verified, stop and revise.

### As-built commissioning record

| Branch | Actual ft | At 24 V (A) | End voltage | Notes / pass |
|--------|-----------|-------------|-------------|--------------|
| F1 North | | | | |
| F2 Closet | | | | |
| F3 Peninsula | | | | |
| F4 West | | | | |

C1 combined current: ____ A. C2 combined current: ____ A. Test date: ________.

### Technical references

The source PDF links each reference, and the links are not copied here.

1. BTF-Lighting 840 LED/m analog RGBCCT strip: 12 W/m, 41.5 mm cut interval and 80% supply guidance.
2. BTF-LIGHTING 24 V / 120 W adapter: ETL listing, DC5521 plug and included terminal connector.
3. Gledopto GL-C-211WL: Wi-Fi, 12-24 V, 15 A total, 10 A per channel; vendor manual: GPIOs 19/18/17/16/4.
4. WLED settings: analog PWM limitation and hardware preferences.
5. WLED UDP sync groups.
6. WLED presets.
7. Muzata U103 silver 10 x 2 m long channels, selected Amazon item.
8. WAGO 221 handling instructions.
9. HART benchwork: original plywood plan (prior takeoff; not remeasured).
10. WLED MQTT interface: topics, state publishing, optional local broker.

Also linked: GL-C-211WL full user instructions, BTF COB connector kit contents, WLED JSON API.
