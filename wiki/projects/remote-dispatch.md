# Remote dispatcher

Status: paused (2026-12-08, by the owner: a plan on the to-do list, not open work; picked back up when the owner is ready)
Goal: Lets a dispatcher outside the house run a session over the home VPN, talking to crews on the FRS radio. The voice link, remote JMRI profile, invite portal and radio cable are built; a phone test, a test with a real voice, instructions and a first session remain.

Opened 2026-12-03. Stage 1 passed on the Mac on 2026-12-08.

A dispatcher who is not in the house runs a session: they hear the crews on the FRS channel, answer on it, and work the CATS desk or the JMRI panel over the home VPN. The VPN is built and live (home network project, 2026-12-03); this plan is what the railroad side still needs. It shares its hardware and voice link with the AI dispatcher ([plan F](../../archive/history/wiki/projects/future-directions.md#f-an-ai-dispatcher-on-the-frs-radios)), so the link is built once for both.

## Owner rulings

| # | Ruling |
|---|--------|
| 1 | The remote dispatcher talks and listens on the FRS channel through the desk radio. The Part 95 reading below is recorded; going ahead is the owner's call. |
| 2 | The Mac holds the radio cable and runs the desk bridge; the Mumble server runs on the Pi (owner, 2026-12-30). The cable is not on the Pi, which has no free USB port, nor on the Windows box, which has unexplained power-loss shutdowns; the Mac also sits away from the layout's radios. |
| 3 | The voice link is Mumble, self-hosted on the Pi (moved from the Mac, owner, 2026-12-30), reached only through the VPN. |
| 4 | The remote dispatcher uses the JMRI web panel, or a downloaded JMRI profile with CATS, with instructions for the VPN and JMRI. |
| 5 | A remote dispatcher's JMRI has the same access as a local JMRI host: JMRI owns Signal Mast Logic, CATS holds and releases signals for its routes (owner, 2026-12-04). |
| 6 | The CATS desks at the layout are off during a remote session (owner, 2026-12-04). |
| 7 | The invite portal is this project's current work, not a later one (owner, 2026-12-04). |
| 8 | The invite form offers one job for now, **Remote Dispatcher**; jobs live in `www/remote/jobs.json` so local operators can be added later, with their own instructions and possibly no VPN key (owner, 2026-12-04). |
| 9 | `/remote/admin/` (moved to `/admin/vpn/` on 2026-12-18) uses the same password as `/status/` (owner, 2026-12-04); the browser signing key stays as a second lock. |
| 10 | The remote JMRI profile has the Pi's VPN address in it directly, published with the site (R47); other LAN and VPN addresses stay private. |
| 11 | The first download is the JMRI profile only, no CATS; its Start Up keeps `panel_status.py` and `signal_coordinator.py` and drops `sts_car_sync.py` and the web and simple servers (2026-12-04). |

**Part 95 reading (2026-12-03, Cornell's copy; eCFR did not load):** §95.345 forbids operating a Personal Radio Services station by remote control unless the service's own subpart allows it, and the FRS subpart (§95.531 to §95.593) has no such exception as far as read. §95.347 says the same of automatic control, which bears on plan F's stage 2 and later. Check the official eCFR text before the first remote session.

**Owner's position (2026-12-03):** local operators are present at the radio during a remote session (the control point §95.343 asks for), and they make sure nothing malfunctions and the band is not abused. Nothing transmits on its own: each transmission is a human's request, and the reply is monitored. Audio at the station keys the radio, as a VOX microphone in the room would. The rules aim at rogue stations run from elsewhere and at unattended automated broadcasts; this is neither, and the owner counts it a legitimate use of the band.

## Design

```
remote dispatcher ── WireGuard ──► home VPN ──► Pi: JMRI web 12080, MQTT 1883, WiThrottle 12090, STS 8980, Mumble 64738
                                                └── Mac: desk bridge ── APRS-K1 ── BF-88ST ── FRS channel
```

- **Radio to Mac:** the BF-88ST and the BTECH APRS-K1 PRO cable from plan F. The cable keys the radio whenever the Mac plays sound on it, so no PTT wiring, but it drops in the pauses of speech. Faint static under each transmission holds it keyed (stage 1 test, 2026-12-08). The radio's VOX stays off. The cable's sensitivity knob stays where it was set on 2026-12-08, just below where it keys the radio by itself; the levels below depend on it. Only the cable's left channel carries audio to the radio.
- **Mumble server:** Debian's `mumble-server` service on the Pi, port 64738 (TCP and UDP), one channel. It starts at boot and the Pi's automatic updates keep it current; its settings are in `/etc/mumble/mumble-server.ini` on the Pi, not in this repo. `tools/hosts/mac/mumble/mumble.sh up`, `down` and `status` run from the Mac and act on the Pi's service. The server password is handed out with the VPN invite (`mumble.sh password` reads the Mac's owner-only copy in `~/.config/hart/`, never in the repo; change it there and on the Pi together). The server listens on the house network too, so the password is what keeps it private.
- **Desk bridge:** `mumble.sh bridge --input <cable> --output <cable>` (`desk_bridge.py`, its own venv from `mumble.sh setup`, which needs `brew install opus`) runs on the Mac and joins the channel on the Pi as *Desk radio*. Radio audio passes a voice gate to the channel; a dispatcher's audio plays out the cable after a 400 ms tone (1 kHz, −24 dBFS peak) so the radio has keyed before the first word, over static at −50 dBFS RMS in the voice band that runs until the transmission ends (`--static-dbfs`). The dispatcher's audio is turned down 10 dB and held under −13 dBFS peak (`--voice-gain-db`, `--voice-ceiling-dbfs`): louder audio overdrove the cable and nothing went out. One talker at a time, a 60 s transmit timer, half duplex (nothing is sent while it transmits), `mumble.sh mute` / `unmute`, and every transmission logged in `~/Library/Logs/hart-mumble-desk.log`. The stock Mumble client was the first idea, but Homebrew dropped its Mac build (Gatekeeper, 2026-09); the bridge is what plan F needs anyway. macOS system sounds must not go to the cable, since any sound on it transmits.
- **Desk view:** the JMRI web panel at port 12080 works with no change. The downloadable profile is JMRI 5.16 with CATS 3.2 and the ADR-034 overlay, its MQTT connection on the Pi's VPN address, the CATS desk from `cats/`. It never stores tables ([PanelPro owns `tables.xml`](../../AGENTS.md)).
- **Addresses:** VPN and LAN addresses stay out of this repo; instructions get them from the invite (home network project's invite contract).

## Stages

| # | Stage | Who | Estimate | Done when |
|---|-------|-----|----------|-----------|
| 1 | Cable on the Mac: it lists the APRS-K1 as a sound device, a call from a second radio records cleanly, a played phrase keys the radio. **Done 2026-12-08:** it shows as *AB13X USB Audio* (the Mac's default output stays elsewhere); a call recorded cleanly; a synthetic phrase went out whole over static at −54 dBFS once the knob was turned up (now −50 after a later cut-out). Left: a real person's voice, with real background noise | owner + agent | done but a real voice | the three checks pass |
| 2 | Mumble server and desk bridge on the Mac. **Built 2026-12-04** and checked end to end through the BlackHole loopback in place of the cable: radio to dispatcher heard in full after about 0.4 s, dispatcher to radio after about 0.2 s with the lead-in, nothing echoed back, mute held. The server moved to the Pi on 2026-12-30; logins checked from the Mac, no audio yet. Left: a test from the owner's phone on the VPN, then the real cable at stage 1 | agent | done but the phone test | the phone hears a radio call and its push-to-talk is heard on a second radio, under 1 s each way |
| 3 | Guest port for Mumble: the home network project forwards port 64738 (TCP and UDP) on the Pi's VPN address to the Mac, so guests reach Mumble at the same address as the Pi's four ports and issued guest keys need no change (network agent, 2026-12-03); the Mac has a fixed address reservation for it. Since 2026-12-30 the forward ends on the Pi; not yet tested over the VPN | network agent | **done 2026-12-04**: guest test reached Mumble (TCP open, UDP ping answered 1.5) and still nothing else | the `test guest` key reaches Mumble and still nothing else |
| 4 | Remote profile (rulings 5, 10, 11): `tools/hosts/remote/build_remote_profile.py` builds `HART_Remote_JMRI.zip` in the site build, linked from the guest page with install steps. **Done 2026-12-04:** PanelPro ran it against a loopback broker holding the live retained state (it loaded the tables, both scripts ran, the coordinator stayed Disabled under the Pi's claim, nothing was published); a container on a temporary guest key read the Pi's MQTT through the VPN (key revoked after). Left: a real session over the VPN | agent | done but a real session | a remote PanelPro over the VPN shows the live panels and its switches throw |
| 5 | Dispatcher instructions: WireGuard, Mumble (server, password, push-to-talk), the web panel, the profile; written for the invite portal's `dispatcher` job | agent | half a day | the owner reads them back |
| 7 | Invite portal (ruling 7), to the home network project's invite contract; how it works is under [Invite portal](#invite-portal). **Live 2026-12-04** at `/remote/` (owner OK'd the server change: PHP for `/remote/api/` only, the PHP SQLite package added); the API answers, the home agent is built and its dry run is next. The owner made the signing key and ran the test invite (2026-12-06) | owner + network agent | **done 2026-12-06** | a test invite from the owner's phone ends with a working tunnel, Mumble and the web panel |
| 6 | First remote session with a friend as dispatcher | owner | one session | a log of delay, clipped words and desk problems |

## Invite portal

An admin page on the website makes an invite signed by an Ed25519 key that never leaves the owner's browser. The page asks for the same login as `/status/` (owner, 2026-12-04, replacing an earlier no-password ruling), and every admin request is signed by the same key, fresh to five minutes and used once, and the server checks it against the owner's public key. PHP runs only for `/remote/api/`; the rest of the site stays static. The guest's link makes their WireGuard key in the browser and sends only the public half. The home agent (network project) polls, checks the signature, installs the key and answers with the address, server key and Mumble password, which never touch the repo. The guest page then shows the QR code, the `.conf` and the dispatcher instructions.

## Remote profile

Kept: the LCC simulator (`M`), the MQTT connection (`M2`) with the Mac's topics on the Pi's VPN address, `tables.xml`, `panel_status.py` and `signal_coordinator.py` with the modules they load, the two window scripts `tables.xml` runs, and the panel icons it names. Stripped: the last will (an empty `LastWillTopic`, so a remote JMRI never publishes `track/state`), `sts_car_sync.py`, the web and simple servers, `nodeIdentity.xml` and the per-node folders, roster and Operations Pro files. Also in the zip, in `mqtt-fix/`: the ADR-034 MQTT fix jar with its source and a licence note; the guest page says how to load it through `jmri.conf` (owner asked, 2026-12-04). Not yet: CATS.

## Open

- **A dropped VPN link:** settled 2026-12-04: the remote profile has no last will, so a dropped remote JMRI leaves nothing retained.
- **Sidetone:** whether the cable feeds the Mac's own transmit back into its input; if so, the desk client must not send while it plays.
