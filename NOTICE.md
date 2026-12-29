# Notices / Bildirimler

## myFoam's own code — public domain

The myFoam source code in this repository (the `server/`, `web/`, `tests/` and `tools/` folders, except the
files listed under *Files adapted from OpenFOAM* below) is released into the **public domain** under
[The Unlicense](LICENSE). The author does not license it, restrict it or ask anything in return:
anyone may download, use, study, modify, rebrand, sell and redistribute it, with or without changes, for any
purpose. Attribution is welcome but not required.

The software is provided **"as is", without warranty of any kind**. CFD results must be checked by a qualified
person before they are used for any engineering, safety or business decision.

## Files adapted from OpenFOAM (GPL-3.0-or-later)

`tools/native/rules/win64Mingw/*` are wmake rule files adapted from OpenFOAM's own `wmake/rules` (Copyright
OpenCFD Ltd. / The OpenFOAM Foundation). They stay under the
[GNU General Public License v3 or later](https://www.gnu.org/licenses/gpl-3.0.html), like the originals.

## Bundled fonts (SIL Open Font License 1.1)

`web/fonts/ibm-plex-*.woff2` bundle the self-hosted **IBM Plex Sans** and **IBM Plex Mono** font subsets
(Copyright IBM Corp.) under the SIL Open Font License 1.1 (full licence in `web/fonts/OFL-IBM-Plex.txt`)
so the interface renders offline without external network requests.

## Third-party components in the Windows package

The Windows download (`myFoam-<version>-windows.zip`, published as a GitHub Release asset, not stored in this
repository) bundles a ready-to-run `runtime\` folder. Each component keeps its own licence; whoever
redistributes that package must follow those licences — in particular the GPL v3 source-code obligations for
OpenFOAM and the GCC/MSYS2 tools. The package itself contains the licence texts (`lisanslar\`).

| Component | Licence | Source |
|---|---|---|
| OpenFOAM v2606 (OpenCFD Ltd., official Windows/mingw build) | GPL-3.0-or-later | <https://develop.openfoam.com/Development/openfoam> (tag `OpenFOAM-v2606`), <https://sourceforge.net/projects/openfoam/files/v2606/> |
| cfMesh (OpenFOAM v2606 module), built for Windows by myFoam (`tools/native/build_cfmesh.py`) | GPL-3.0-or-later | The built source with myFoam's Windows changes: `cfmesh-src-v2606.zip` on each GitHub Release (<https://github.com/saidcatalbas/myFoam/releases>); original: `plugins/cfmesh` of the OpenFOAM v2606 source |
| Python 3.12 (embeddable) | PSF License | <https://www.python.org> |
| numpy | BSD-3-Clause | <https://numpy.org> |
| Microsoft MPI 10.1 | Microsoft MPI Redistributable License | <https://github.com/microsoft/Microsoft-MPI> |
| MSYS2 tools, mingw-w64 GCC | GPL / LGPL / various | <https://packages.msys2.org> |

In the package, about 130 OpenFOAM header files whose names differ only in letter case are renamed for the
case-insensitive Windows file system (`runtime\openfoam\OpenFOAM-v2606\src\case-renames.txt`). The ESI GCC 9
runtime DLLs are replaced by the GCC 16 ones from MSYS2.

If you compile your own solvers or libraries against OpenFOAM and give them to others, they are covered by the
GPL v3 too. This is not legal advice.

## Trademarks

This offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the OpenFOAM
software via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks.

ParaView, Windows, Microsoft and other names mentioned in this project are trademarks of their respective
owners.

---

## Türkçe özet

- **myFoam'un kendi kodu kamu malıdır** ([The Unlicense](LICENSE)). Yazarın koyduğu bir lisans ya da koşul
  yoktur: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir, kendi adıyla yeniden yayımlayabilir,
  satabilir ve dağıtabilir. Kaynak belirtmek hoş olur ama zorunlu değildir.
- Yazılım **olduğu gibi, hiçbir garanti olmadan** sunulur. CFD sonuçları mühendislik ya da güvenlik kararlarında
  kullanılmadan önce uzman biri tarafından doğrulanmalıdır.
- `tools/native/rules/win64Mingw/*` dosyaları OpenFOAM'un wmake kurallarından uyarlanmıştır ve onlar gibi
  **GPL v3** kapsamındadır.
- Windows paketindeki `runtime\` bileşenleri (OpenFOAM, cfMesh, Python, numpy, MS-MPI, MSYS2/GCC) kendi
  lisanslarına tabidir. myFoam'un Windows için derlediği cfMesh'in kaynağı (değişiklikleriyle) her GitHub
  Release'te `cfmesh-src-v2606.zip` olarak yayımlanır. Paketi yeniden dağıtan kişi bu lisanslara, özellikle OpenFOAM ve GCC için GPL v3'ün kaynak kodu
  koşullarına uymalıdır.
- Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir. OPENFOAM® ve OpenCFD® OpenCFD
  Limited'in ticari markalarıdır.
