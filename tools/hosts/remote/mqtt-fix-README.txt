JMRI MQTT race fix for JMRI 5.16.0 (build 909e15189e) only.

hart-mqtt-race-fix.jar holds one JMRI class, jmri.jmrix.mqtt.MqttAdapter, compiled from
MqttAdapter.java beside it: JMRI 5.16's source with the change from JMRI pull request #16004
(https://github.com/JMRI/JMRI/pull/16004), which stops PanelPro dropping its MQTT connection
while the panels load. It is part of JMRI, free software under the GNU General Public License,
version 2 (https://www.jmri.org/COPYING).

Install: see step 5 of your invite page. Remove it (the jar and its jmri.conf entry) when you
move to a newer JMRI.
