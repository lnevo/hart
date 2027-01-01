HART Digicon (CATS) on this Pi
==============================

Installed:
  /home/pi/JMRI/cats.jar          CATS 3.2 (stock)
  /home/pi/JMRI/designer.jar
  /home/pi/JMRI/cats.csh
  /home/pi/JMRI_UserFiles/cats/panels/HART_CTC.xml   <-- CATS CTC (HOLD_ONLY; SML)
  /home/pi/JMRI_UserFiles/cats/panels/HART_ABS.xml   <-- CATS ABS (HOLD_ONLY; paint JMRI/SML)

PanelPro vs CATS (same profile TCS_MQTT — sequential, never both):
  PanelPro  — edit/store JMRI tables, MQTT, Start Up. Then quit.
  CATS      — loads preference:tables.xml from the profile, then the Digicon XML.
  Never Store tables while CATS has a layout open (Rodney Black / cats-users).
  Desktop CATS icons refuse to start if PanelPro is still running.

Launch CATS (after quitting PanelPro):
  /home/pi/JMRI_UserFiles/cats/launch/launch_cats.sh
  # default panel = HART_CTC.xml

After the panel loads, wait 30 seconds before setting any route: CATS is
reading the layout's state from JMRI (Initial Refresh). Never use
Appearance > Refresh Layout during operations.

Desktop icons:
  CATS CTC -> HART_CTC.xml  (/home/pi/JMRI_UserFiles/cats/launch/launch_cats_ctc_desktop.sh)
  CATS ABS -> HART_ABS.xml  (HOLD_ONLY; paint JMRI/SML)

Or with an explicit panel:
  /home/pi/JMRI_UserFiles/cats/launch/launch_cats.sh /home/pi/JMRI_UserFiles/cats/panels/HART_CTC.xml
  /home/pi/JMRI_UserFiles/cats/launch/launch_cats.sh /home/pi/JMRI_UserFiles/cats/panels/HART_ABS.xml

Profile used: TCS_MQTT.3f32a166 (same as current PanelPro)

JMRI tables (routes, internal turnouts, etc.):
  Startup loads preference:tables.xml
  On this Pi, preference: → /home/pi/JMRI_UserFiles/  (NOT the profile folder)
  Live file: /home/pi/JMRI_UserFiles/tables.xml
  Repo mirror: jmri/layouts/hart/output/tables.xml
  Do not patch only ~/.jmri/TCS_MQTT.jmri/tables.xml — CATS will ignore it.

JMRI web home (STS link):
  SoR: cats/resources/jmri-web/servlet/home/Home.html
  Live: /home/pi/JMRI_UserFiles/web/servlet/home/Home.html
  STS = Shipper-driven Traffic Simulator → http://<this host>:8980/sts/ (link follows the page host)
  Install/refresh: run by sync_hart_package.sh --pi
  Full pack sync from Mac (SSH): ./tools/hosts/sync_hart_package.sh --pi
  Windows: ./tools/hosts/sync_hart_package.sh --win  (SSH :2222; do not use Dropbox)

JMRI Start Up scripts (profile PerformScript):
  preference:jython/panel_status.py
  preference:jython/signal_coordinator.py
  (copies live in /home/pi/JMRI_UserFiles/jython/. sync_hart_package.sh --pi
   unpacks into a /tmp folder and removes it when it finishes)
  LogixNG IQC:AUTO:0004 → preference:jython/hide_cats_desk_windows.py
  (unhold_signal_masts.py retired: Held belongs to CATS CTC — hold at
   load, unhold when a route is lined; masts boot Unheld anyway)
  (refreshed by sync_hart_package.sh --pi)

Do NOT run PanelPro and CATS at the same time on this profile.
PanelPro AutoIdentify desktop icon launches PanelPro by itself (not autostarted at login).

Blank Swing windows (tables, System Console, WiThrottle, analog clock) on labwc:
  Java needs _JAVA_AWT_WM_NONREPARENTING=1 (set in launchers + ~/.config/labwc/environment).
  Layout Editor can still paint without it because it redraws on a timer.
Use **CATS CTC** as the live CTC Digicon (HOLD_ONLY; JMRI SML owns aspects).
**CATS ABS** is Digicon reference (own lamps). Layout Editor is SML. No HOLD_ONLY.
Without CATS, Unhold + SML = ABS.

TrainStat (optional yard/trainmaster client)
============================================

Installed:
  /home/pi/JMRI_UserFiles/cats/trainstat/              TrainStat package
  /home/pi/JMRI_UserFiles/cats/trainstat/hart_trainstat.xml   connects to localhost:54321
  (light theme: black text on white/gray — stock demo was white-on-black and
   goes invisible under GTK LAF on modern Pi Java)

Launch (CATS must already be running):
  /home/pi/JMRI_UserFiles/cats/launch/launch_trainstat.sh
  # or desktop icon: TrainStat
  # launcher forces MetalLookAndFeel so colors stay readable

In CATS: Network menu should show Start TrainStat Server checked
(panel includes <TRAINSTATLABEL /> which enables it on load).

If text is washed out again: Bindings → Colors / Fonts, or reload
hart_trainstat.xml (File → Load). Backup of old dark config:
hart_trainstat.xml.bak_dark_*
