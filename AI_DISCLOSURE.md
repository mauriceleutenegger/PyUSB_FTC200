# AI disclosure

Parts of this repository were written with the help of Claude (Anthropic), an AI assistant,
working in Claude Code under the maintainer's direction. Each entry below records what Claude
did and what the maintainer reviewed. Code not listed here was written by the maintainer.

## 2026-12-08: Test harness
- Files: `tests/` (all files), `pytest.ini`, `requirements-dev.txt`, `.gitignore`,
  `AI_DISCLOSURE.md`, `README.md` ("Running tests" section)
- Claude: wrote all of these files. Also audited `FTC200.py` and `moxtek_control.py` against
  the Moxtek reference documents. The audit findings are encoded as `xfail` tests. No library or
  GUI code was changed.
- Maintainer: reviewed the audit findings, the test plan and the test code.

## 2026-12-08: Bug fixes from the audit
Claude wrote each fix below, one commit per fix, with matching test changes. The maintainer
approved the proposed fixes in advance and reviewed all the commits.
- `FTC200.py`: timeouts raised `AttributeError` (undefined `debug` flag).
- `FTC200.py`: replies failing validation (start byte, checksum, command echo) were decoded as valid.
- `FTC200.py`: stale or stray bytes in the input buffer misaligned all later replies.
- `FTC200.py`: waiting for a reply busy-waited at 100% CPU.
- `FTC200.py`: no way to close the port (`disconnect()` missing); `__del__` failed if the port never opened.
- `FTC200.py`: setpoint range checks raised `TypeError` if the limits had not been read yet.
- `FTC200.py`: `UpdateStatusFull`/`UpdateStatus` ignored errors; `PrintStatus` failed on values not yet read.
- `FTC200.py`, `moxtek_control.py`: HV-state and interlock indicators were never refreshed by polling.
- `moxtek_control.py`: three status-polling loops were started, and an exception stopped polling for good.
- `moxtek_control.py`: HV toggle called a non-existent method; several errors were never displayed.
- `moxtek_control.py`: rejected or invalid setpoints were not reported in the GUI.
- `FTC200.py`: setpoints with more than one decimal were truncated instead of rounded.
- `moxtek_control.py`: device auto-detection only worked on macOS.
- `moxtek_control.py`: HV indicator showed green for HV on; now red = on, green = off, grey = unknown.
- `FTC200.py`: added `ClearRemoteStatus` (command 0x5E), needed to release the front panel on disconnect.
- `moxtek_control.py`: Disconnect/Quit/window close now turn HV off, return the controller to local control and close the port (Disconnect previously crashed; Quit left HV on).
- `tests/test_hardware.py`: fixture uses the new debug flag, `ClearRemoteStatus` and `disconnect`.
- `moxtek_control.py`: interlock indicator now grey when not connected (was the last known colour).

## 2026-12-08: Read-only queries and context manager
Claude wrote each item below, one commit each, with tests against the simulator. The
maintainer chose the scope (read-only commands and the context manager only). The maintainer
reviewed and approved all commits in this section.
- `FTC200.py`: `GetTubeTypePreset` (0x46).
- `FTC200.py`: `GetControlVoltageForVoltage` (0x4C).
- `FTC200.py`: `GetHighVoltageRestoreOnPowerUp` (0x5D).
- `FTC200.py`: `ReadEEProm` (0x61).
- `FTC200.py`: `GetPSInputVoltage` (0x63).
- `FTC200.py`: context-manager support (`with FTC200(port) as ftc:`).
- `FTC200.py`: 0x4C/0x54 replies decoded as a 2-byte scale factor, as observed on hardware; new `VoltageScaleFactor` and `EmissionCurrentScaleFactor` attributes, shown in the status print-out. The maintainer confirmed the interpretation and ran the hardware session.

## 2026-12-08: Docstrings
- `FTC200.py`: Claude wrote module, class and method docstrings giving units (kV, uA), ranges and the return-code convention, and replaced outdated comments. The maintainer reviewed and approved it.
- `FTC200.py`: Claude made `PrintStatus` show units for the limits, use consistent labels ("Maximum HV", "Minimum emission current"), show "unknown" for any value not yet read, and keep lines within 79 characters. The maintainer reviewed and approved it.
