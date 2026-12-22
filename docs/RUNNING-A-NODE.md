# Running a node

A node is a Linux machine (a Raspberry Pi 4 or 5 is ideal) with boards plugged
into its USB ports. It asks the coordinator for work, flashes the board, watches
the serial console, and reports back.

## What it costs you

- Power for the Pi and boards: a few watts.
- Bandwidth: firmware downloads of up to 16 MiB per job.
- Your boards' flash wears a little with every job. ESP32 flash is rated for about
  100,000 erase cycles per sector, so this takes years at normal job rates.
- Trust: firmware runs on your boards, and boards with Wi-Fi or BLE can use radio.
  Read the [security model](SECURITY-MODEL.md) and use `accept_projects` to run
  jobs only for projects you trust.

## 1. Install

```bash
sudo apt install python3-venv
python3 -m venv ~/firmgrid && . ~/firmgrid/bin/activate
python3 -m pip install "firmgrid[node]"
sudo usermod -aG dialout "$USER"   # serial port access; log out and in again
```

## 2. Find your boards

```bash
firmgrid node discover
```

Each board prints a stable path under `/dev/serial/by-id/`. Use that path, not
`/dev/ttyUSB0`, which can change after a reboot.

A bridge chip (CP210x, CH340, FTDI) does not reveal which ESP32 is behind it, so
you tell FirmGrid the family in the config.

## 3. Describe them

Copy [examples/node.example.yaml](../examples/node.example.yaml) to `node.yaml`, then:

```bash
firmgrid node check --config node.yaml
```

### Reset wiring

Most dev boards wire the serial adapter's RTS line to the chip's EN (reset) pin.
That is `reset: rts`, the default. If a board has no auto-reset circuit, set
`reset: none`; jobs on it should not rely on a `reset` step.

### Power cycling (recommended)

A firmware bug can hang a board so hard that its USB serial port disappears.
If your hub can switch power per port, FirmGrid can cut and restore power before
every job and after any job that ends in an error:

```bash
sudo apt install uhubctl
sudo uhubctl            # lists hubs, their locations and ports
```

Then add to the board in `node.yaml`:

```yaml
    power:
      hub: "1-1"   # the location uhubctl printed
      port: 2
      off_s: 2     # optional, seconds without power
```

uhubctl needs permission to switch hubs. Either run the agent with a udev rule
that gives your user access to the hub (see the uhubctl README), or skip this
section; boards still work without it. On a Raspberry Pi 4 or 5 the built-in
ports switch together, so a cycle there resets every board on them; a hub with
per-port switching is better for more than one board.

### Flash inside a container (recommended)

By default esptool runs as your user. With a sandbox it runs in a container that
has no network, a read-only filesystem, no Linux capabilities, the firmware
mounted read-only, and only the one serial port it is flashing.

```bash
sudo apt install podman
podman build -t localhost/firmgrid-flasher:0.1 -f containers/flasher.Containerfile containers
```

Then add to `node.yaml`:

```yaml
sandbox:
  runtime: podman                        # or docker
  image: localhost/firmgrid-flasher:0.1
```

## 4. Get a token and run

Ask the coordinator admin to register your node. Put the token in a file only
you can read:

```bash
mkdir -p ~/.config/firmgrid
install -m 600 /dev/null ~/.config/firmgrid/node.token
nano ~/.config/firmgrid/node.token
firmgrid node run --config node.yaml
```

## 5. Run it as a service

`/etc/systemd/system/firmgrid-node.service`:

```ini
[Unit]
Description=FirmGrid node agent
After=network-online.target
Wants=network-online.target

[Service]
User=pi
ExecStart=/home/pi/firmgrid/bin/firmgrid node run --config /home/pi/node.yaml
Restart=on-failure
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/home/pi/.local/share/firmgrid
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now firmgrid-node
journalctl -u firmgrid-node -f
```

The agent finishes its current job before it stops on `SIGTERM`.
