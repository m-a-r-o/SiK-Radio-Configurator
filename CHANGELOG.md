# Changelog

## v1.1.0

### Added
- **Copy to remote**: configure the radio on the drone over the air, without plugging it in.
  Through the ground radio, the remote radio gets the required link settings (plus any you mark),
  your changes go to both radios, then both reboot together and the link is checked. Use it to
  change the NETID on both radios at once.
- The **Radio B / remote** column now also shows the remote radio's values after Check link or
  Copy to remote.

### Changed
- Save to radio A now warns that changing a link setting like NETID on one radio cuts the link.
- More tolerant of reply formats from radios answering over the air.

## v1.0.0

First release.
- Read both radios side by side; differing settings shown in red.
- Edit radio A's values in place by double-clicking.
- Pair A → B: copy required settings from A to B over USB, reboot B, check the link.
- Check link: read the other radio's settings over the air and compare.
- Save and load settings profiles (JSON).
- Hover tips for every setting and button, with a Show tips toggle.
- Clear error messages: port in use, no answer, firmware mismatch, remote not responding.
