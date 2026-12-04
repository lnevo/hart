# Dispatching from home

How a remote dispatcher joins a session: the VPN, the voice channel that reaches the crews' radios, and the panel.

Your invite gives you three things this page refers to: the **VPN key** (a QR code or a `.conf` file), the **layout address** and the **voice password**. Keep them to yourself; the key works through the end of your session date.

## 1. Connect the VPN

Install the official **WireGuard** app (App Store, Google Play, or wireguard.com/install for Windows), add the key from your invite (scan the QR code on a phone, *Import tunnel from file* on a computer) and switch it on. Check it: with the tunnel on, `http://<layout address>:12080/` shows the railroad's JMRI page.

If the page will not load, the network you are on may block VPNs (some hotels and offices do); try a phone hotspot.

## 2. Join the voice channel

| Device | App |
|---|---|
| Windows, Mac, Linux | **Mumble** 1.5 from mumble.info. On a Mac, if it will not open the first time, right-click it and choose *Open*. |
| Android | **Mumla** (F-Droid or Google Play) |
| iPhone, iPad | **Mumble** from the App Store (old but works) |

Add a server: address = the layout address, port **64738**, user name = your name, password = the voice password. Then:

- **Set push-to-talk.** Desktop: *Settings → Audio Input → Transmit: Push To Talk*, and pick a key. Mumla: *Settings → Audio → Input method: Push to talk*. Without it, every sound in your room goes out on the radio.
- **Use a headset.** A speaker next to your microphone sends the crews' calls back to them.
- You will see **Desk radio** in the channel: that is the radio at the layout. Everything the crews say on the radio comes to you through it.

## 3. Talking to the crews

- Hold push-to-talk, wait a moment, then speak: a short tone keys the radio before your voice. Release when you finish ("…over").
- One talker at a time. While a crew is talking, wait; if another dispatcher holds the radio, your audio is not sent.
- Keep each call short. After 60 seconds the radio stops sending you until you release and press again.
- The operators at the layout can mute the desk radio at any time. If the crews do not answer, ask in the channel's chat.

## 4. The panel

- **JMRI web panel:** `http://<layout address>:12080/` → *Panels*. It shows the track, blocks and signals live.
- **Car orders (STS):** `http://<layout address>:8980/sts/`
- **CATS desk on your computer:** a downloadable JMRI profile with CATS is being prepared; until then use the web panel.

## If something does not work

| Problem | Try |
|---|---|
| Mumble says the server is unreachable | Is the VPN on? Is the port 64738? |
| The crews cannot hear you | Is push-to-talk set and held? Is Desk radio in the channel? Ask the layout whether the desk is muted. |
| You hear yourself or an echo | Use a headset; turn your speaker down. |
| Everything stops at once | The VPN dropped: switch it off and on. |
