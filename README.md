# LinksysVPN

LinksysVPN adds **AmneziaWG 3.1** and the **NSS ECM** module to DD-WRT r67173 for the **Linksys MR7500 v1** (Qualcomm IPQ6018). It is a hybrid firmware image: the build keeps the original FIT with Linux 6.12.123, Wi-Fi drivers and DD-WRT web interface. It adds kernel modules, the `awg` command-line tool and a VPN panel to the root filesystem. Standard WireGuard remains available.

**[Download the hardware-tested UI2 build](https://github.com/kotopes/LinksysVPN/releases/tag/r67173-awg-ui2)** · [SHA-256 checksums](firmware/MR7500-v1/LinksysVPN-r67173/SHA256SUMS)

> [!WARNING]
> This is a **factory image for U-Boot**, not a DD-WRT web upgrade file. Only the first firmware slot on the MR7500 v1 has been tested. Back up the NAND and make sure you have UART access before flashing. Do not erase the second slot: DD-WRT stores NVRAM in its last 1 MiB.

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

---

i receive thanks on Tron wallet: TWdXYLssDMZNCYaG1WjPUJXeSCaeFbuF1f
