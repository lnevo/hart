#!/usr/bin/env bash
# The profile's saved panel window sizes take the installed tables' (tools/hosts/panel_window_sizes.py): JMRI opens a
# panel at the size user-interface.xml saved for it, over the tables'. JMRI rewrites that file while it runs and when
# it quits, so with JMRI running on the profile the step is skipped; the next deploy with PanelPro quit sets them.
#
# Run by apply_hart_package_local.sh from the deploy drop after it installs tables.xml. HART: the drop.
# JMRI_USERFILES: JMRI_UserFiles. HART_PI_PROFILE: the profile id (TCS_MQTT when unset).
set -euo pipefail
HART="${HART:?HART must name the deploy drop}"
UF="${JMRI_USERFILES:-$HOME/JMRI_UserFiles}"
PI_PROFILE="${HART_PI_PROFILE:-TCS_MQTT}"
SIZES="$HART/cats/scripts/panel_window_sizes.py"
# PanelPro, CATS or another JMRI app on the profile, by command line: jmri_profile_match.sh (beside this script in
# the drop). CATS names the profile as --profile=<id> as well as -Dorg.jmri.profile=<id>; either counts.
if [[ -f "$SIZES" && -f "$UF/tables.xml" && ! "$PI_PROFILE" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]]; then
  echo "Panel window sizes NOT set: HART_PI_PROFILE='$PI_PROFILE' is not a JMRI profile id."
elif [[ -f "$SIZES" && -f "$UF/tables.xml" ]]; then
  source "$HART/cats/scripts/pi/jmri_profile_match.sh"
  running=0
  jmri_profile_running "$PI_PROFILE" || running=$?
  if [[ "$running" -eq 0 ]]; then
    echo "Panel window sizes NOT set: JMRI runs on the profile $PI_PROFILE and would overwrite user-interface.xml." \
      "Quit PanelPro (tools/hosts/pi_quit_panelpro.sh --for-deploy) or CATS and deploy again."
  elif [[ "$running" -ne 1 ]]; then
    echo "Panel window sizes NOT set: cannot tell whether JMRI runs on the profile $PI_PROFILE (ps could not list the processes)."
  else
    shopt -s nullglob
    windows=("$HOME/.jmri/${PI_PROFILE%%.*}.jmri/profile/"*/user-interface.xml)
    shopt -u nullglob
    if [[ ${#windows[@]} -eq 0 ]]; then
      echo "Panel window sizes: no user-interface.xml in ~/.jmri/${PI_PROFILE%%.*}.jmri; JMRI opens each panel at the tables' size"
    fi
    # why: bash 3.2 (the tests on a Mac) calls an empty array unset under set -u and would stop here
    for ui in ${windows[@]+"${windows[@]}"}; do
      echo "Panel window sizes -> $ui"
      python3 "$SIZES" "$ui" --tables "$UF/tables.xml" --backup \
        || echo "WARN: panel window sizes not set in $ui (the reason is above)"
    done
  fi
fi
