# LinksysVPN

LinksysVPN adds **AmneziaWG 3.1** and the **NSS ECM** module to DD-WRT r67173 for the **Linksys MR7500 v1** (Qualcomm IPQ6018). It is a hybrid firmware image: the build keeps the original FIT with Linux 6.12.123, Wi-Fi drivers and DD-WRT web interface. It adds kernel modules, the `awg` command-line tool and a VPN panel to the root filesystem. Standard WireGuard remains available.

**[UI2 release](https://github.com/kotopes/LinksysVPN/releases/tag/r67173-awg-ui2)** · [SHA-256 checksums](firmware/MR7500-v1/LinksysVPN-r67173/SHA256SUMS) · [Flash via U-Boot](#flashing-via-u-boot) · [Webflash restrictions](#webflash-restrictions)

> [!WARNING]
> **Do not use the web updater when the router is running DD-WRT r67173 or LinksysVPN UI2.** A slot-selection bug in the running firmware can damage both firmware slots. Use the U-Boot procedure below if its prerequisites match. Back up NAND and make sure you have UART access before flashing.

## Webflash restrictions

Choose the file based on the firmware **currently running**, not the version you want to install.

| File | Installation method | Verification |
| --- | --- | --- |
| `LinksysVPN-MR7500-r67173-awg-ui2-factory.img` | U-Boot, slot 1 only. Never upload this file to a web interface. | Written, read back and booted on an MR7500 v1. |
| `LinksysVPN-MR7500-r67173-awg-ui2-from-r67067-only-webflash.bin` | For **DD-WRT r67067 on MR7500 v1 only**, via **Administration → Firmware Upgrade**. Not for stock Linksys firmware, OpenWrt or r67173. | TRX header, CRC, partition bounds and payload verified offline. **Not flashed through the web interface on hardware.** |

The web updater runs **before** the new firmware boots. In [r67173](https://github.com/mirror/dd-wrt/blob/df576b98c415fe586e0f1ffac37fd8f96e436479/src/router/rc/mtd.c#L977-L1022) it opens the flash device before selecting the target slot. From slot 1 it can erase slot 2 but write to slot 1. DD-WRT [reverted the change in r67197](https://github.com/mirror/dd-wrt/commit/d12953e53cd109e8eaa5d1474b481c5c8facc50d). The filename does not enforce the version restriction.

The [r67067 updater](https://github.com/mirror/dd-wrt/blob/a63c5489f01f2c1e578e1a068d707081729947e2/src/router/rc/mtd.c#L778-L814) selects the inactive slot first. A web upgrade **overwrites that slot** and changes the next boot slot. Do not use it if you need to keep the inactive firmware. After installing UI2 by either method, **do not use its web updater for the next upgrade**.

## Flashing via U-Boot

These instructions cover **only the MR7500 v1 booting from slot 1** and the published **`r67173-awg-ui2` factory `.img`**. The tested bootloader was Linksys CBT U-Boot 1.0.12 (U-Boot 2016.01). Do not use the `.bin` file, a local rebuild or another release with these commands. Do not erase the second slot: DD-WRT stores NVRAM in its last 1 MiB.

### 1. Verify the download and prepare TFTP

1. Download [LinksysVPN-MR7500-r67173-awg-ui2-factory.img](https://github.com/kotopes/LinksysVPN/releases/download/r67173-awg-ui2/LinksysVPN-MR7500-r67173-awg-ui2-factory.img), not the GitHub source archive. Check the file with `sha256sum` on Linux or `Get-FileHash` in PowerShell.
2. Confirm the size is **31,590,400 bytes** (`0x1e20800`) and the SHA-256 is `5f86ae46d1c1c1908a9bb847d9100fb66fa2a79902120310f43da784eed60ecc`. Stop on any mismatch.
3. Connect the PC directly to **LAN2** on an isolated network. Set the PC's Ethernet address to `192.168.1.254/24`, with no gateway. The router will use `192.168.1.1` during the transfer.
4. Put a copy of the verified image in the TFTP server's root as `ui2.img`. Start a read-only TFTP server bound to `192.168.1.254`. Allow requests and transfer traffic from the router only.

### 2. Connect the serial console and check the layout

With power disconnected, attach a **3.3 V TTL** USB–UART adapter to J3. Starting at the pin nearest the blue LED, the router pins are **GND · unused · TX · RX · unused**. Connect GND to GND, router TX to adapter RX and router RX to adapter TX. Leave all power pins disconnected. Use the router's own power supply.

Open the serial terminal at **115200 baud, 8N1, no flow control**. Power on and press Space at `Hit any key to stop autoboot`. At the `IPQ6018#` prompt, run these commands **one at a time**:

```text
printenv boot_part auto_recovery prikern altkern kernsize loadaddr
nand info
nand bad
```

Continue only if all of the following match:

- `boot_part=1`, `auto_recovery=yes`, `prikern=b80000`, `altkern=5d80000`, `kernsize=800000`, `loadaddr=44000000`.
- NAND page size **2,048 bytes**, erase size **131,072 bytes**. `Device 0 bad blocks:` has no entries.
- You have a verified backup and stable power. If slot 2 is active or the layout differs, **stop**. Do not change the boot slot to force a match.

### 3. Load the image into RAM

The following IP settings are temporary. **Do not run `saveenv`.** U-Boot interprets the addresses and lengths below as hexadecimal.

```text
setenv ipaddr 192.168.1.1
setenv serverip 192.168.1.254
tftp 44000000 192.168.1.254:ui2.img
printenv filesize fileaddr
crc32 44000000 1e20800
```

Expect `Bytes transferred = 31590400`, `filesize=1e20800`, `fileaddr=44000000` and CRC32 **`371a0a08`**. If TFTP fails or any value differs, **do not erase NAND**. Up to this point the firmware is unchanged.

### 4. Write slot 1 and verify the readback

> [!CAUTION]
> The next command erases the entire first slot, from `0x00b80000` up to but not including `0x05d80000`. The second argument is the **erase length**, not the image length. Do not paste the whole procedure at once. After erasing, if any operation fails, reports a skipped block or times out, keep the router powered on at the serial console. Do not reset or repeat the erase blindly.

Erase slot 1 and wait for `OK`:

```text
nand erase b80000 5200000
```

Write **only the image length**. Wait for `31590400 bytes written: OK`:

```text
nand write 44000000 b80000 1e20800
```

Read the image back into a separate RAM buffer. Wait for `31590400 bytes read: OK`:

```text
nand read 46000000 b80000 1e20800
```

Check the CRC32 and compare the two buffers byte for byte:

```text
crc32 46000000 1e20800
cmp.b 44000000 46000000 1e20800
```

Proceed **only** if the CRC32 is `371a0a08` and U-Boot reports `Total of 31590400 byte(s) were the same`.

### 5. Boot and check DD-WRT

```text
reset
```

Let autoboot run uninterrupted. Watch for both FIT hash checks to report `OK`, followed by `Starting kernel`, UBI attaching `rootfs` and SquashFS mounting read-only. If boot fails, capture the serial log for recovery rather than erasing NVRAM.

Stop the TFTP server, remove any temporary firewall rules and restore the PC's network settings. The temporary U-Boot IP is not the DD-WRT LAN address. Reconnect using the router's configured LAN subnet, sign in and open **Services → VPN**. The **AmneziaWG 3.1** panel should show four profiles.

## Using the AmneziaWG panel

Open **Services → VPN** (`/PPTP.asp`). Choose one of four independent profiles, import a `.conf` file or paste its contents, enable the tunnel and click **Save & Apply**.

- **Leave the source subnet blank** to bring up the tunnel without changing client routes.
- **Enter an IPv4 source subnet** to route matching clients to destinations in `AllowedIPs` through the profile's own routing table (901–904). Use `/32` for a single client. Local and more specific routes in the main table take precedence.
- The router's default gateway and DNS settings stay unchanged. **There is no kill switch.** If the VPN fails, traffic may use the normal route.

DD-WRT stores keys in NVRAM and includes them in configuration backups. Use HTTPS or an isolated network to access the panel. The interface status does not confirm a handshake with the remote peer.

Hardware tests on the MR7500 v1 covered booting from NAND, importing and deleting profiles, handshakes between two local peers, and routing adjacent `/25` subnets through separate tunnels. External VPN throughput and hardware acceleration of VPN traffic have not been tested.

## Building the firmware

Run the following commands in **one Bash session on x86-64 Linux**, starting in the root of a LinksysVPN checkout. If you already have a prepared DD-WRT build tree, skip step 2.

### 1. Set up the environment and verify the base image

The UI2 build used Debian 13 (trixie) and the [DD-WRT toolchain](https://download1.dd-wrt.com/dd-wrtv2/downloads/toolchains/) `toolchain-aarch64_cortex-a53_gcc-15.2.0_musl`. Add its `bin` directory to `PATH`. The build uses the `aarch64-linux-uclibc-` command aliases supplied by this musl toolchain.

Use Python 3.11 or newer. Install the kernel build tools (`build-essential`, `bc`, `bison`, `flex`, `libelf-dev`, `libssl-dev`, `libncurses-dev`, `ccache`, `device-tree-compiler`) and `git`, `rsync`, `gawk`, `coreutils`, `diffutils`, `binutils`, `kmod`, `squashfs-tools`, `mtd-utils` and `u-boot-tools`.

You need the **original** MR7500 r67173 `factory-to-ddwrt.img`. It is not in this repository. If that revision is no longer in the [DD-WRT archive](https://download1.dd-wrt.com/dd-wrtv2/downloads/betas/2026/), use an archived copy that matches the SHA-256 below. Do not substitute another revision or a LinksysVPN release image.

Use absolute paths without spaces. The default workspace is `linksysvpn-build` next to your clone. If you already have the `linksysvpn-builder:r67173` container environment, mount the LinksysVPN checkout separately from the writable DD-WRT tree and run `export BASE=/inputs/factory-to-ddwrt.img TREE=/work/ipq60xx WORK=/work` before the following block.

```bash
set -eo pipefail
PROJECT=$(pwd -P)
BASE=${BASE:-$PROJECT/firmware/MR7500-v1/r67173/factory-to-ddwrt.img}
WORK=${WORK:-$(dirname "$PROJECT")/linksysvpn-build}
TREE=${TREE:-$WORK/ipq60xx}
ROUTER=$TREE/src/router
OUT=$WORK/out/LinksysVPN-MR7500-r67173-awg-ui2-factory.img

printf '%s  %s\n' b501394b99b3388af32387ef89b765e0b564a5031b209c5b5c6a61358f684a13 "$BASE" | sha256sum -c -
python3 -c 'import hashlib; assert hasattr(hashlib, "file_digest")'
aarch64-linux-uclibc-gcc -dumpmachine
```

### 2. Prepare a fresh DD-WRT build tree

Run this step once, starting with an empty `WORK` directory. The revisions below correspond to DD-WRT r67173, AmneziaWG kernel module `3.1.20261113-02` and tools `3.1.20260812`. Keep the upstream sources separate from the writable build tree.

```bash
mkdir -p "$WORK/src"
fetch_source() {
    local repo=$1 rev=$2 dst=$WORK/src/${1##*/}
    git init -q "$dst"
    git -C "$dst" remote add origin "https://github.com/$repo.git"
    if [[ $repo == mirror/dd-wrt ]]; then
        git -C "$dst" config remote.origin.promisor true
        git -C "$dst" config remote.origin.partialclonefilter blob:none
        git -C "$dst" sparse-checkout set --cone opt tools src/linux/universal/linux-6.12-nss \
            src/router src/include.{bcm,v23,v24} src/{led,ses,shared,switch,tools,wl} \
            src/{squashfs-tools,squashfs-tools-4.0-xp,squashfs-tools-fast}
    fi
    git -C "$dst" fetch --depth=1 origin "$rev"
    git -C "$dst" checkout -q --detach "$rev"
}
fetch_source mirror/dd-wrt df576b98c415fe586e0f1ffac37fd8f96e436479
fetch_source amnezia-vpn/amneziawg-linux-kernel-module 63ed35de3d3f135b17e8eae0b84949e7700303be
fetch_source amnezia-vpn/amneziawg-tools ee0f0a9aa34ff0a0da4b3433b9512781cfe02843

rsync -a --exclude=/.git/ "$WORK/src/dd-wrt/" "$TREE/"
cd "$ROUTER"
ln -s ../../opt opt
cp configs/ipq60xx/.config_mx4200_preflash .config
for repo in amneziawg-linux-kernel-module amneziawg-tools; do
    mkdir -p "amneziawg/$repo/src"
    rsync -a "$WORK/src/$repo/src/" "amneziawg/$repo/src/"
done
make -f Makefile.ipq60xx SHELL=/bin/bash DD_RELEASE=67173 kernel
```

Despite its name, `.config_mx4200_preflash` is the profile used by DD-WRT's MR7500 factory build script. The local kernel build provides headers and `Module.symvers`. It does not replace the kernel in the final image.

ECM needs NSS driver symbols for IPQ6018. The generic `qca-nss` target also builds other SoCs and can fail on a missing `qca808x_lib.h` for IPQ5018. The following block runs only the `#6018` build section of the pinned `qca-nss/Makefile`.

```bash
(
    cd "$ROUTER/qca-nss"
    export TOP="$ROUTER" SRCBASE="$TREE/src" LINUXDIR="$TREE/src/linux/universal/linux-6.12-nss"
    export CROSS_COMPILE=aarch64-linux-uclibc- ARCH=aarch64 KERNELRELEASE=6.12.123
    export INSTALLDIR="$WORK/ssdk/ipq6018"
    mkdir -p ipq6018
    cp -a qca-nss-{dp,crypto,drv,cfi,ecm-standard,mcs,eip,macsec,ppe,clients,hyfi-bridge} \
        qca-ovsmgr qca-ssdk shortcut-fe nss-ifb ipq6018/
    {
        printf 'mr7500:\n'
        sed -n '/^#6018$/,/^#ipq807x$/{ /^#ipq807x$/q; /^#/!p; }' Makefile
    } | make -j5 -f Makefile -f - mr7500
)
```

### 3. Build the factory image

Copy the LinksysVPN files into the prepared tree. The `mr7500-hybrid` target builds `amneziawg.ko`, `awg` and `ecm.ko`, installs the web panel and runs the [image packer](build_mr7500.py).

```bash
cd "$ROUTER"
test -s ../linux/universal/linux-6.12-nss/Module.symvers
for driver in qca-nss-drv qca-nss-dp qca-ssdk; do
    test -s "qca-nss/ipq6018/$driver/Module.symvers"
done
cp "$PROJECT"/{Makefile.linksysvpn,build_mr7500.py,mr7500_ubi.py} .
rsync -a "$PROJECT/awg/" awg/
make -f Makefile.linksysvpn -j6 SHELL=/bin/bash DD_RELEASE=67173 \
    MR7500_BASE="$BASE" MR7500_IMAGE="$OUT" mr7500-hybrid
```

### 4. Verify the result

The packer checks the base SHA-256, module architecture and `vermagic`, ECM dependencies, UBI layout and image size. It then extracts SquashFS from the new image and checks both the list of changed files and their contents.

```bash
cmp -n 8388608 "$BASE" "$OUT"
sha256sum "$OUT"
```

`cmp` should exit silently: the first 8 MiB containing the FIT must be unchanged. The [release checksums](firmware/MR7500-v1/LinksysVPN-r67173/SHA256SUMS) identify the published files. A fresh build may have a different SHA-256 because SquashFS and UBI metadata can change.

### 5. Package the optional webflash file

The release uses DD-WRT's [MR7500 packaging command](https://github.com/mirror/dd-wrt/blob/df576b98c415fe586e0f1ffac37fd8f96e436479/src/router/Makefile.ipq60xx#L447) on the verified UI2 factory image. This wraps the same firmware in a 28-byte `HDR0` TRX header with a CRC and pads the payload to a 4 KiB boundary. Renaming an `.img` does not produce a webflash file.

```bash
cd "$ROUTER"
WEB=${OUT%-factory.img}-from-r67067-only-webflash.bin
./tools/trx_n -m 184000000 -o "$WEB" "$OUT"
sha256sum "$WEB"
```

The `-m` value is the tool's buffer limit, **not** a safe flash size. The padded payload must fit the smaller DD-WRT firmware partition (`0x05100000` bytes, excluding NVRAM). Packaging does not fix the [running updater](#webflash-restrictions).

---

i receive thanks on Tron wallet: TWdXYLssDMZNCYaG1WjPUJXeSCaeFbuF1f
