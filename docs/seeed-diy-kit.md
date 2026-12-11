# Seeed Studio TRMNL 7.5" (OG) DIY Kit with Terminus

Notes from getting the Seeed DIY kit (XIAO ESP32-S3, 4 buttons) running against a self-hosted
[Terminus](https://github.com/usetrmnl/terminus). Several of these cost days to work out.

## It is not an official TRMNL OG

The official TRMNL OG is an **ESP32-C3**. The Seeed DIY kit is an **ESP32-S3**. Firmware built for
one does not run on the other, and the panel gives no error when it gets the wrong one:

- Official `trmnl_og/FW*.bin` images are C3 images (chip id `0x0005` at byte 12 of the image
  header). The kit **silently rejects** them. A kit on firmware 1.8.10 kept downloading a C3 image
  every night (1.8.10 only attempts OTA once per 24 h) and stayed on 1.8.10 for weeks.
- **Never choose "TRMNL OG" in the web flasher** for this kit.
- The right build comes from TRMNL's flasher API, `https://trmnl.com/api/firmware/flash`, keyname
  **`seeed_OG_DIY_Kit`** -> `byod/seeed_OG_DIY_Kit/flash/FW<version>.bin`.

## Merged images vs OTA

The `seeed_OG_DIY_Kit` file is a **merged full-flash image**: bootloader at `0x0`, partition table
at `0x8000`, app at `0x10000`.

- Flashing it whole over USB **wipes NVS**, so the kit forgets its WiFi and its Terminus API key.
  Plan to redo the phone WiFi portal afterwards.
- For **OTA through Terminus** you need the app image alone: cut it out from `0x10000` (parse the
  ESP image segments, checksum and appended SHA-256; S3 chip id `0x0009`) and attach that to a
  Terminus firmware record linked to the device's model. Terminus offers it when the device has
  firmware updates enabled and the version differs.
- Between 1.8.10 and 1.8.19 the partition table changed (app slots grew to `0x1e0000`), so going
  from 1.8.10 to 1.8.19 needed the full merged image over USB, not OTA.

## Flashing over USB

- Enter flashing mode by **holding Key 3 for about 5 seconds**.
- The XIAO **disappears from USB while it is in deep sleep**. Wake it, or use Key 3, before
  running esptool.
- esptool needs `--before usb-reset` to get into the bootloader and `--after watchdog-reset` to boot
  afterwards. The usual RTS hard reset does not work over the S3's USB-JTAG.
- Back up the whole 16 MB flash first (`esptool read_flash 0 0x1000000 backup.bin`). **Keep the
  backup private**: its NVS region holds your WiFi password and the device API key.
- If the host has no Python venv, esptool runs fine from a throwaway Docker container with
  `--device /dev/ttyACM0`.

## Battery reading

- Firmware **1.8.10 reports a constant 4.2 V**: that is the firmware's placeholder when no battery
  pin is defined, not a real reading.
- **1.8.19** uses the `xiao_epaper_display` board config, which reads the battery on GPIO1 (ADC,
  enabled through GPIO6), so the voltage becomes real.
- Terminus turns voltage into percent with a linear scale. LiPo cells are not linear, so
  [`terminus/patches/battery-lipo-curve.diff`](../terminus/patches/battery-lipo-curve.diff) swaps in
  a standard LiPo discharge curve (3.80 V reads 40 %, not 67 %).

See also [Terminus gotchas](terminus-gotchas.md), especially the `firmware_reset` warning.
