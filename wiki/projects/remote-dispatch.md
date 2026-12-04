# Remote dispatcher

Status: active

Opened 2026-12-03. Stages 1 and 2 wait on the radio hardware.

A dispatcher who is not in the house runs a session: they hear the crews on the FRS channel, answer on it, and work the CATS desk or the JMRI panel over the home VPN. The VPN is built and live (home network project, 2026-12-03); this plan is what the railroad side still needs. It shares its hardware and voice link with the AI dispatcher ([plan F](../../archive/history/wiki/projects/future-directions.md#f-an-ai-dispatcher-on-the-frs-radios)), so the link is built once for both.

## Owner rulings (2026-12-03)

| # | Ruling |
|---|--------|
| 1 | The remote dispatcher talks and listens on the FRS channel through the desk radio. The Part 95 reading below is recorded; going ahead is the owner's call. |
| 2 | The Mac holds the radio cable and runs the voice link (the Pi has no free USB port; the Windows box has unexplained power-loss shutdowns, and the Mac sits away from the layout's radios). |
| 3 | The voice link is Mumble, self-hosted on the Mac, reached only through the VPN. |
| 4 | The remote dispatcher uses the JMRI web panel, or a downloaded JMRI profile with CATS, with instructions for the VPN and JMRI. |

**Part 95 reading (2026-12-03, Cornell's copy; eCFR did not load):** §95.345 forbids operating a Personal Radio Services station by remote control unless the service's own subpart allows it, and the FRS subpart (§95.531 to §95.593) has no such exception as far as read. §95.347 says the same of automatic control, which bears on plan F's stage 2 and later. Check the official eCFR text before the first remote session.

**Owner's position (2026-12-03):** local operators are present at the radio during a remote session (the control point §95.343 asks for), and they make sure nothing malfunctions and the band is not abused. Nothing transmits on its own: each transmission is a human's request, and the reply is monitored. Audio at the station keys the radio, as a VOX microphone in the room would. The rules aim at rogue stations run from elsewhere and at unattended automated broadcasts; this is neither, and the owner counts it a legitimate use of the band.

## Design

```
remote dispatcher ── WireGuard ──► home VPN ──► Pi: JMRI web 12080, MQTT 1883, WiThrottle 12090, STS 8980
                                            └──► Mac: Mumble server (new guest port) ── Mumble desk client ── APRS-K1 ── BF-88ST ── FRS channel
```

- **Radio to Mac:** the BF-88ST and the BTECH APRS-K1 PRO cable from plan F. The cable keys the radio whenever the Mac plays sound on it, so no PTT wiring. The radio's VOX stays off.
- **Mumble server:** in Docker on the Mac (`mumblevoip/mumble-server`), one channel, a server password handed out with the VPN invite. It starts with the Mac and the Mac does not sleep during a session.
- **Desk client:** the Mumble client on the Mac with the APRS-K1 as its input and output. Radio traffic comes in on voice activation and goes to the remote dispatcher; their push-to-talk audio plays out the cable and keys the radio. Noise suppression and echo cancellation off; macOS system sounds go to another output, since any sound on the cable transmits.
- **No code in stages 1 to 3.** A small bridge service (pymumble) replaces the desk client only when plan F needs it: a mute key, a transmit log, one talker at a time.
- **Desk view:** the JMRI web panel at port 12080 works with no change. The downloadable profile is JMRI 5.16 with CATS 3.2 and the ADR-034 overlay, its MQTT connection on the Pi's VPN address, the CATS desk from `cats/`. It never stores tables ([PanelPro owns `tables.xml`](../../AGENTS.md)).
- **Addresses:** VPN and LAN addresses stay out of this repo; instructions get them from the invite (home network project's invite contract).

## Stages

| # | Stage | Who | Estimate | Done when |
|---|-------|-----|----------|-----------|
| 1 | Cable on the Mac: it lists the APRS-K1 as a sound device, a call from a second radio records cleanly, a played phrase keys the radio | owner + agent | 1 h, once the hardware is in | the three checks pass |
| 2 | Mumble server and desk client on the Mac; test from the owner's phone on the VPN (admin key), both directions, delay measured | agent | half a day | the phone hears a radio call and its push-to-talk is heard on a second radio, under 1 s each way |
| 3 | Guest port for Mumble: the home network project forwards port 64738 (TCP and UDP) on the Pi's VPN address to the Mac, so guests reach Mumble at the same address as the Pi's four ports and issued guest keys need no change (network agent, 2026-12-03); the Mac has a fixed address reservation for it | network agent | 1 h | the `test guest` key reaches Mumble and still nothing else |
| 4 | Remote profile: a script builds the JMRI profile zip with CATS from the repo; a check that it holds no tables Store and the MQTT host is a placeholder the instructions fill in | agent | 1 day | the zip runs on a clean Windows and Mac account over the VPN |
| 5 | Dispatcher instructions: WireGuard, Mumble (server, password, push-to-talk), the web panel, the profile; written for the invite portal's `dispatcher` job | agent | half a day | the owner reads them back |
| 6 | First remote session with a friend as dispatcher | owner | one session | a log of delay, clipped words and desk problems |

## Open

- **One desk dispatches at a time.** A remote CATS desk and the Pi or Windows desk would both command routes. Decide: the local desks are view-only during a remote session, or they stay off.
- **The invite portal** (contract in the home network project) is the HART side's to build; it is a project of its own and stage 5 only supplies its `dispatcher` text.
- **Sidetone:** whether the cable feeds the Mac's own transmit back into its input; if so, the desk client must not send while it plays.
