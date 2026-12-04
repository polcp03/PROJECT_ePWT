# ePWT — Electric Powertrain Learning Bench

![The quad, its architecture, the measured back-EMF and a CAN log under throttle](09_reviews/cover/cover.png)

An electric mini-quad used as a hands-on platform for power electronics, electric machines,
control and model-based development.

The hardware exists and runs: PMSM motor, VESC inverter, 13S5P Li-ion pack, BMS, ESP32. This
project is not about building the vehicle. It is about **measuring, modelling, instrumenting
and controlling it from first principles**, and writing down what was checked and what was not.

**Status, December 2026.** Motor characterised. Longitudinal vehicle model built, with its
predictions frozen and waiting for vehicle data. CAN logger working on the bench. Vehicle
control unit board designed and in bring-up.

## What has been shown so far

Each row says what was measured, under which conditions, and where the evidence is.

| Result | Number and conditions | Evidence |
|---|---|---|
| Motor characterised without a reliable datasheet | **3 pole pairs**: 25 Hall cycles counted per sprocket turn against 25.1 predicted, later confirmed by opening the motor (9 slots, 6 poles). **Magnet flux linkage 16.86 mWb** from the open-circuit back-EMF on an oscilloscope: two captures at 1310 and 2510 rpm, 0.17 % apart. Cross-check from the inverter's no-load telemetry: 16.75 mWb, 0.6 % lower | [`03_hardware/motor-parameters.md`](03_hardware/motor-parameters.md) |
| The inverter's own motor detection is not a calibration reference | Its flux detection repeats within a session (15.86–15.98 mWb, three runs at 40 A) but ranges from 15.9 to 17.0 mWb between sessions, with the conditions not recorded. The oscilloscope value went into its configuration instead | [`03_hardware/motor-parameters.md`](03_hardware/motor-parameters.md), [`03_hardware/vesc/`](03_hardware/vesc/README.md) |
| Longitudinal vehicle model with predictions written before measuring | Two fidelity levels in Simulink, built by script so the model can be diffed. Level 2 reproduces level 1 exactly while its extensions are empty. **Not validated yet**: no vehicle run has been compared with it | [`04_model/`](04_model/), [predictions](04_model/results/C01_predictions.md) |
| Every number in a review deck traced to its source | An audit script maps each figure on a slide to the repository line behind it: 65 numbers in the October deck, none without an origin | [`09_reviews/`](09_reviews/README.md) |
| CAN logger for the inverter, robust to switching noise | Bench test, wheels in the air: 137 s, 33 783 frames, 12 s under current with peaks of 49 A motor and 29 A battery. One corrupted frame at inverter power-on, none under current, no overflows, no bus errors. Before the fix the same test gave about 3 150 corrupted frames in 70 s, and earlier still, watchdog resets | [`05_firmware/arduino/can_logger/`](05_firmware/arduino/can_logger/README.md), [EXP-002](07_experiments/EXP-002-spi-noise-can-logger.md) |
| Rough low-speed control traced to two causes | An over-tight chain explained the hard start: 30 % duty did not turn the motor, 2 % does with the chain one link longer. A 19° spread in Hall sensor placement explains the current ripple below the sensor-to-observer handover. Answered on the bench; behaviour under load is still open | [EXP-003](07_experiments/EXP-003-low-speed-control.md) |
| Axle loads and centre of gravity measured | Rear weight fraction 0.50 empty and 0.66 with rider; CG height from a tilt test | [`06_data/2026-11-06_mass-cg/`](06_data/2026-11-06_mass-cg/results.md) |

## What is not solved

Open points are part of the record. The full list, with what would close each one, is in
[`03_hardware/open-questions.md`](03_hardware/open-questions.md).

- **Phase resistance.** The inverter's detection gave 28.0 mΩ in September and 18.8 mΩ in
  November at the same current. The cause is not found. A four-wire measurement is pending.
- **An ESP32 was destroyed** on 7 September while fitting the first CAN sniffer. A ground loop
  between the inverter and the PC is the leading hypothesis; it has not been measured yet
  ([EXP-001](07_experiments/EXP-001-ground-loop-vesc-pc.md)).
- **The model has no vehicle correlation yet.** Until it has, its predictions are predictions.
- **The logger has not run on the moving vehicle**, nor for longer than a few minutes.

## Where to start

1. [`03_hardware/motor-parameters.md`](03_hardware/motor-parameters.md): how each motor
   parameter was obtained, including the attempts that were wrong.
2. [`07_experiments/`](07_experiments/README.md): hypothesis, measurement, conclusion.
3. [`08_decisions/`](08_decisions/README.md): why things are the way they are, with the
   discarded alternatives. Start with the vehicle control unit architecture
   ([DEC-005](08_decisions/DEC-005-vcu-architecture.md)) and grounding
   ([DEC-008](08_decisions/DEC-008-grounding-and-emc.md)).
4. [`05_firmware/arduino/can_logger/`](05_firmware/arduino/can_logger/README.md): embedded
   C++ on the ESP32, one job per module, with its acceptance test and result.
5. [`09_reviews/`](09_reviews/README.md): the review decks, as PDF.

## How the work is done

- **Measure before modelling, predict before measuring.** A number without a source does not
  go into a deck.
- **Requirements with a number and a test** ([`00_system/requirements.md`](00_system/requirements.md)).
  A requirement that its test does not meet is marked as such.
- **AI-assisted software, human-owned contracts.** Code is written with an AI coding agent.
  The module contract and the acceptance test, with its number, are written by the author
  before the code exists.
- **Reviews with engineering mentors.** The decks are in [`09_reviews/`](09_reviews/README.md).

## Repository

This is a curated copy of the author's private workspace: hardware notes, model, firmware,
test data, experiments, decisions and review decks. Plans and study notes are not published.

| Path | Contents |
|---|---|
| `00_system/` | Requirements with IDs and numbers, and how each one is verified |
| `03_hardware/` | Vehicle baseline, measured motor parameters, inverter configuration, EMC study, open questions |
| `04_model/` | Simulink model, its parameters, analysis scripts and results |
| `05_firmware/` | Embedded code (ESP32 / Arduino) and the vehicle control unit board design |
| `06_data/` | Test campaigns, one folder per run: `YYYY-MM-DD_<test>` |
| `07_experiments/` | Hypothesis, measurement, conclusion |
| `08_decisions/` | Engineering decisions and discarded alternatives |
| `09_reviews/` | Mentor review decks, the scripts that build them, and their images |

## Toolchain

MATLAB R2023b with Simulink, Python (numpy, pandas, scipy, matplotlib), arduino-cli with the
ESP32 core, VESC Tool. Details in
[DEC-002](08_decisions/DEC-002-technical-environment.md).

<details>
<summary><b>MATLAB and Simulink from an AI coding agent (MCP)</b>: setup and pitfalls</summary>

Simulink is driven from the coding agent through the MathWorks
[Simulink Agentic Toolkit](https://github.com/matlab/simulink-agentic-toolkit), which runs
on top of the [MATLAB MCP Server](https://github.com/matlab/matlab-mcp-server).

The agent reads model structure, queries parameters and runs simulations. The working rule
is that the author places and wires the blocks himself; the two C01 build scripts were
written with the agent and say so in their headers.

**Daily use.** Open MATLAB first, then the agent. The server attaches to an *existing*
MATLAB session, so MATLAB must already be running: if the agent starts first it fails with
`failed to attach to MATLAB session` and needs a restart. To check the bridge from a session,
run `feature('getpid')`: a reply means it is up.

**Setup.** MATLAB R2023a or later with Simulink, plus `agenticToolkitInstaller.mltbx` from
the toolkit's GitHub releases, installed as a MATLAB add-on. Then, in MATLAB:

```matlab
setupAgenticToolkit("install", Toolkit=["matlab","simulink"], Prompt=false)
cd <this repository>
setupAgenticToolkit("configure", Toolkit=["matlab","simulink"], ...
    Agents="claude-code", Scope="project", DisableTelemetry=true, Prompt=false)
```

The generated configuration holds absolute paths for one machine, so it is regenerated on
each machine rather than copied.

Two things that are easy to get stuck on:

- If the agent binary is not on `PATH`, autodetection fails silently. Pass it explicitly:
  `AgentCLI="claude-code=/full/path/to/claude"`.
- The project MCP server must be approved before it starts. The approval is machine-local.
  Some clients never show the prompt; in that case write it by hand:
  `{"enabledMcpjsonServers": ["matlab"]}`.

Finally, add `satk_initialize` to MATLAB's `startup.m` so the bridge opens on every launch.

</details>
