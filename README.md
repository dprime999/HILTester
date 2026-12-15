# HILTester

**Automated hardware-in-the-loop (HIL) firmware validation and test station provisioning.**

HILTester turns a Raspberry Pi 5 into a dedicated embedded hardware test station. A custom VS Code extension provisions the boot drive, configures remote connectivity, deploys a prebuilt ARM64 Docker environment, and initializes a user-owned GitHub repository. Firmware changes can then trigger automatic compilation, physical MCU flashing, UART communication tests, fault injection, and logic analyzer verification of FreeRTOS firmware.

## System architecture

```mermaid
flowchart LR
    PC[Local PC / VS Code] -->|Git push| GH[User GitHub repository]
    PC -->|Provisioning / SSH over Tailscale| PI[Raspberry Pi 5]
    GH -->|Actions job / checkout| PI
    PI -->|Firmware and test artifacts| GH
    PI --> BOX[Docker HIL runner]
    BOX -->|USB| P[Pico plant]
    BOX -->|USB ST-LINK| D[STM32 DUT]
    P -->|UART| D
    D -->|GPIO signals| LA[Logic analyzer]
    LA -->|USB| BOX
```

The local PC is the configuration and development interface. GitHub stores source code and schedules jobs; the Pi executes the jobs against real hardware. After provisioning, the local PC does not need to remain connected for a submitted test to finish. The Pi and connected hardware must remain powered and online.

## Hardware and software requirements

| Component | Reference configuration |
| --- | --- |
| Test station | Raspberry Pi 5 with suitable power supply |
| Boot storage | Samsung 980 250 GB NVMe SSD in a USB 3 enclosure |
| Operating system | Raspberry Pi OS Lite (64-bit / ARM64), selected by the provisioning backend |
| Plant MCU | Raspberry Pi Pico (RP2040) |
| Device under test (DUT) | STM32 NUCLEO-F446RE with onboard ST-LINK |
| Instrumentation | 8-channel FX2-compatible USB logic analyzer (Saleae Logic-compatible) |
| Connections | USB data cables, jumper wires, common ground; powered USB hub if required |
| Local development PC | VS Code, Python 3.10+, Git, OpenSSH, Raspberry Pi Imager and Tailscale |
| Accounts | GitHub repository and appropriately scoped token; Tailscale account and auth key |

The reference setup takes approximately **30 minutes for full provisioning** using the Samsung 980 SSD over USB, compared with approximately 90 minutes using the previous storage setup. This is an observed configuration-dependent result, not a guaranteed benchmark; network speeds, disk performance and first-boot installation affect total time.

## Quick start: install from a release

### 1. Download and extract

Download the desired package from [GitHub Releases](https://github.com/dprime999/HILTester/releases), when available, and extract the entire release folder. You do not need to clone the HILTester developer repository or build its Docker image yourself.

A release contains the following core assets (version and optional directories may differ):

```text
HILTester-vX.Y.Z/
├── hiltester-vscode-X.Y.Z.vsix   # VS Code extension installer
├── interface/                  # Provisioning backend
├── Docker_tools/               # Docker configuration and build files
├── starter.tar.gz              # User repository template
├── runner-image.tar.gz         # Prebuilt ARM64 Docker image
├── release.json                # Release metadata
├── launch.py                   # Backend entry point
└── README.md
```

Keep the package extracted and its files together. The runner image is bundled locally; initial provisioning still needs internet access for OS downloads, software installation, GitHub and Tailscale.

### 2. Install the VS Code extension

1. Open VS Code and the extracted release folder.
2. Open **Extensions** (`Ctrl+Shift+X`).
3. Click the `...` menu and choose **Install from VSIX...**.
4. Select the `.vsix` file included in the release and reload VS Code if prompted.
5. Open the HILTester activity bar icon or run **HILTester: Open Dashboard** from the Command Palette (`Ctrl+Shift+P`).
6. Click **Select Release** and select the extracted folder containing `release.json` and `launch.py` (not the ZIP or a nested subdirectory).

### 3. Configure a project

Create a new, preferably empty, GitHub repository under your own account. Create a GitHub token with the permissions required to populate the repository and register its runner, and obtain a Tailscale auth key.

In HILTester, choose **New Project** and fill in the configuration:

| Configuration | What to enter |
| --- | --- |
| Project name | A local name for this test station |
| GitHub repository | `YOUR-USERNAME/YOUR-REPO` |
| Git branch | `main`, or leave blank for the default branch |
| Pi hostname / Linux username | Desired machine and account names |
| Wi-Fi SSID / country | Network name and regulatory country code |
| GitHub Actions workflow | `flash-thermostat.yml` for the thermostat demonstration |
| Repository already populated | Leave unchecked for a new empty repository |
| Run Actions after provisioning | Optional; enable only if hardware is connected and ready to flash |

Save configuration. Enter the GitHub token, Tailscale auth key and Wi-Fi password in **Credentials**, then save them. Review the hardware manifest and confirm your storage and MCU requirements. Never commit tokens, passwords or private SSH keys to the user repository.

### 4. Full provision a fresh Pi

1. Connect the USB NVMe boot drive to your local PC. Back up anything important: **flashing erases the selected drive**.
2. Choose **FULL PROVISION** in HILTester (or **DEPLOY-TEST** for an additional workflow run), selecting the fresh-Pi path.
3. Follow the interactive task terminal. Answer **No** when asked whether the Pi already has an OS, select the correct USB drive and type `ERASE` when prompted.
4. Once flashing completes, safely remove the drive and connect it to the Pi's USB 3 port. Connect the MCUs and analyzer, power on the Pi and press Enter when requested.
5. Allow first boot, network setup, SSH verification and deployment to finish. HILTester populates the user repository if needed, installs the runtime, imports the bundled image and configures the self-hosted runner.
6. In the user repository, open **Settings → Actions → Runners** and verify the runner is online and idle with the `hil` label.

```mermaid
flowchart TD
    A[Extract release / install VSIX] --> B[Select release / configure project]
    B --> C[Full Provision / flash USB SSD]
    C --> D[Move SSD to Pi / boot]
    D --> E[Wi-Fi / Tailscale / SSH]
    E --> F[Docker environment / GitHub runner / starter repository]
    F --> G[Clone user repository and begin testing]
```

### 5. Clone, edit and push

Provisioning populates the remote repository; it does not automatically make a local development clone.

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPO.git
cd YOUR-REPO
code .
```

Make a small change in `Host/Hardware/DUT/Thermostat2/Core/Src/main.c` (a comment in a CubeMX USER CODE block is sufficient for the first trial).

```bash
git add Host/Hardware/DUT/Thermostat2
git commit -m "Run thermostat hardware validation"
git push origin main
```

Open the **Actions** tab and select **Flash and Test Thermostat HIL**. The runner builds both MCU projects, uploads binaries, flashes the Pico and STM32, runs the Python tests and publishes results. You can also start the workflow manually using **Run workflow**. For a new YAML revision, start a new run rather than rerunning an old commit.

## User repository layout

```text
YOUR-REPO/
├── .github/workflows/
│   ├── main.yml                  # Blink / hardware qualification
│   └── flash-thermostat.yml       # Thermostat build, flash and test
├── Docker_tools/                 # Dockerfile, Compose and startup configuration
└── Host/Hardware/
    ├── Plant/
    │   ├── blink/
    │   └── uart_injector/         # Pico C/CMake firmware
    ├── DUT/
    │   ├── blink2/
    │   └── Thermostat2/           # STM32 CMake / FreeRTOS firmware
    └── TestPC/
        └── Test_Thermostat/
            ├── test.py           # Test sequences and assertions
            ├── uart.py           # Packet encoding / decoding
            └── analyzer.py       # Sigrok capture and GPIO monitoring
```

The parent HILTester repository additionally contains the extension source, provisioning backend and release tooling. Everyday firmware and test development belongs in your own starter repository.

## Hardware-in-the-loop connections

Connect each MCU and the logic analyzer to the Pi via USB data cables. Connect Pico GP0 (physical pin 1) to STM32 PA10 (Arduino D2), and connect the boards' grounds. The UART link uses 3.3 V logic, 115200 baud, 8 data bits, no parity and one stop bit. The STM32 returns packets using USART2 through the onboard ST-LINK virtual COM port, rather than a second wire back to the Pico.

```mermaid
flowchart LR
    T[Pi: Python test controller] -->|USB CDC commands| P[Pico: C plant model]
    P -->|GP0 TX to PA10 RX| D[STM32: C / FreeRTOS DUT]
    D -->|USART2 / ST-LINK USB| T
    D -->|Six GPIO outputs| L[FX2 logic analyzer]
    L -->|USB / Sigrok| T
```

### Logic analyzer wiring

| Analyzer input | STM32 pin | Signal |
| --- | --- | --- |
| D0 | PA0 | DUT_ON |
| D1 | PC0 | RTOS_ALIVE |
| D2 | PA1 | DUT_IDLE |
| D3 | PA4 | DUT_FAULT |
| D4 | PC1 | TX_TRIG |
| D5 | PB0 | ISR_ACTIVE |
| GND | GND | Common reference |

D6 and D7 are unused. Do not connect analyzer power outputs to MCU GPIOs. Confirm pin labels against the board pinout.

## Current demonstration: FreeRTOS thermostat

The Pico simulates a temperature-producing plant. Python controls the plant via two-byte commands; the STM32 processes incoming temperature packets and reports its state. Sigrok independently monitors physical GPIO outputs. The test controller determines when to raise, lower, reset or rapidly increase temperature to inject a fault.

| HIL test | Expected outcome |
| --- | --- |
| UART loopback | Send `02 67` and receive the identical packet from the DUT |
| Nominal behavior | OFF → ON → OFF as temperature rises and falls; no fault asserted |
| Fault injection | OFF → ON → FAULT on a rapid temperature increase beyond the permitted range |

```mermaid
stateDiagram-v2
    [*] --> OFF
    OFF --> ON: Temperature rises
    ON --> OFF: Temperature falls
    ON --> FAULT: Over-temperature injection
```

Illustrative GPIO waveforms (not to scale):

```text
Nominal          OFF          ON          OFF
DUT_ON       ____________|‾‾‾‾‾‾‾‾‾‾|____________
DUT_FAULT    ______________________________________

Fault            OFF          ON          FAULT
DUT_ON       ____________|‾‾‾‾‾‾‾‾‾‾|____________
DUT_FAULT    ________________________|‾‾‾‾‾‾‾‾‾‾‾‾

RTOS_ALIVE   __|‾‾|__|‾‾|__|‾‾|__|‾‾|__|‾‾|__
             ~104 ms between heartbeat transitions
```

In the demonstrated hardware setup, all three physical HIL tests passed along with four packet-level unit tests. The GPIO captures also show the independent FreeRTOS heartbeat continuing through the fault scenario. Heartbeat timing is observable in the artifacts; it is not currently a dedicated timing assertion.

### Test results

Download artifacts from the workflow run:

- `thermostat-firmware`: Pico `.uf2` and STM32 `.elf` files.
- `thermostat-test-results`: JUnit XML, stdout/stderr and GPIO transition logs, including Sigrok diagnostics.

## Create your own firmware projects

### STM32 DUT — STM32CubeMX

Use [STM32CubeMX](https://www.st.com/en/development-tools/stm32cubemx.html) to select your MCU/board, configure clocks, GPIOs, UARTs, interrupts and FreeRTOS middleware as required. Generate a **CMake** project under `Host/Hardware/DUT/<project-name>/` and retain the generated toolchain, source, startup and linker files. Place custom application code in USER CODE sections where appropriate so regeneration does not overwrite it.

### Pico plant — VS Code

Install the [Raspberry Pi Pico extension](https://marketplace.visualstudio.com/items?itemName=raspberry-pi.raspberry-pi-pico). Generate a C/C++ project for your board under `Host/Hardware/Plant/<project-name>/`. Keep the CMake project and source files; do not commit generated build directories. For the existing USB-controlled plant design, enable USB stdio and initialize it in firmware. A blank Pico may require one initial manual BOOTSEL flash before automatic reboot/flashing works.

### Python test controller

Create or adapt a directory under `Host/Hardware/TestPC/`. Define packet formats, plant stimuli, expected DUT responses, GPIO mapping, timeouts and fault cases. Keep the test controller, plant model and DUT protocol aligned.

### Update the workflow when changing projects

Edit `.github/workflows/flash-thermostat.yml` (or create a separate workflow). Changing source files within an existing project does not require editing YAML, but changing projects or hardware generally does.

```yaml
env:
  PLANT_DIR: Host/Hardware/Plant/uart_injector
  DUT_DIR: Host/Hardware/DUT/Thermostat2
  PLANT_BINARY: uart_injector.uf2
  DUT_BINARY: Thermostat2.elf
  TEST_DIR: Host/Hardware/TestPC/Test_Thermostat
```

Also update `on.push.paths`, build/toolchain paths, flash commands and OpenOCD target configuration as appropriate. Keep the self-hosted `hil` runner label and shared hardware concurrency group to avoid overlapping flashes. Add the workflow's own file to its path filters if you want YAML edits to trigger a run.

Set repository Actions variables `PICO_PORT` and `STM32_PORT` to the actual serial paths on your Pi; the reference workflow defaults are specific to the original devices. Find yours with:

```bash
ls -l /dev/serial/by-id/
```

Update the Python protocol and analyzer mapping for your new firmware. If your hardware needs additional dependencies not present in the image, update the Docker configuration and rebuild as required. Routine firmware and test edits do not require a new release or Pi provisioning.

## Troubleshooting and operational notes

| Symptom | Check |
| --- | --- |
| Pi not found | Power, USB boot, Wi-Fi, Tailscale and SSH; review task terminal |
| Runner offline | Pi connectivity and runner container status |
| Push does not trigger tests | Branch and workflow path filters; manually dispatch a new run |
| Pico cannot enter BOOTSEL | USB data cable, firmware USB stdio, initial manual BOOTSEL flash |
| UART timeout | GP0 to PA10/D2, common ground, baud rate and serial paths |
| Sigrok access denied | USB permissions for the runner; verify analyzer initialization step |
| Sigrok stops immediately | Continuous capture must keep stdin open (`stdin=subprocess.PIPE`) |
| Unexpected test result | Download JUnit and analyzer transition logs |

For the validated thermostat setup, retain the workflow's analyzer USB permission initialization and the open stdin pipe in the Python capture process. The reference analyzer USB ID is `0925:3881`; adapt permission handling for other models. Restrict this dedicated, elevated-access runner to trusted repositories and workflows. Do not run untrusted pull request code on hardware-connected runners.

## Developer notes

`Docker_tools/` contains the environment configuration for advanced customization. The release's prebuilt image is imported during provisioning; users do not need to pull the developer image for normal tests. If the Dockerfile changes, publish a new ARM64 image and regenerate the versioned release bundle before distributing it. Keep the tested starter workflows and Python fixes synchronized with the developer repository.
