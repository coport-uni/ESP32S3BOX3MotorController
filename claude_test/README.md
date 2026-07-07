# claude_test

One-off probes and hardware diagnostics. Promote useful logic into the
bridge scripts / firmware and delete the probe when done.

| File | Purpose | Lessons |
|------|---------|---------|
| `test_group_interlock.py` | Offline (no-hardware) regression test for the paired-Z safety interlock: one motor faulting must emergency-stop the whole group. | `_sync` swallows per-thread exceptions, so paired motors must go through the group helpers (`jog_start`/`jog_stop`/`move_sync`), which call `stop_group_hard` (F7 + retries) on any fault. FakeMotor stubs let the logic run without pyftdi hardware. |
| `test_single_z.py` | Interactive bring-up probe for ONE freshly-assembled Z motor (single adapter, no paired partner). Auto-homing off; jog/move/home issued one command at a time from a prompt. | Use `MKSMotor.open(serial=…)` for a lone adapter instead of `open_xz` (which needs 3). `coord_invert` only affects F5 moves, not jog — a new assembly's wiring may differ from production Z, so `Z_INVERT`/`Z_COORD_INVERT` are exposed as constants to flip after the first direction check. |
