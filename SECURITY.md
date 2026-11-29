# Security

myFoam is a **local desktop tool**. Its server runs OpenFOAM, compiles C++ code and reads/writes files with
your user rights — that is its job. The protections below make sure that only *you*, through the local user
interface, can ask it to do so.

## Design

- **Loopback only.** The server binds to `127.0.0.1` and refuses to start with any other `--host`. Nothing in
  myFoam listens on the network; parallel runs use MS-MPI with shared memory only (`MSMPI_DISABLE_SOCK=1`).
- **No DNS rebinding.** Every `/api/*` request must carry a `Host` of `localhost`, `127.0.0.1` or `[::1]`.
- **No cross-site requests (CSRF).** A browser request is accepted only from the exact origin of the UI
  (`http://localhost:<port>` / `http://127.0.0.1:<port>`); `Origin: null` (sandboxed frames, `file://` pages,
  redirects) and `Sec-Fetch-Site: cross-site / same-site` are rejected. Every browser request that changes
  something must also carry the `X-myFoam: 1` header, which other web pages cannot add without a CORS
  preflight that the server never grants. The server sends no CORS headers, so other sites cannot read
  responses either.
- **Untrusted cases.** Opening a case runs nothing. Files are confined to the case folder, also through
  symbolic links; case zips never include what a link points to; a job file inside a case can only re-attach
  to the exact process it recorded (process id *and* creation time).
- **Exported reports** escape every value taken from the case.
- **Launcher.** The embedded app is extracted with a path-traversal check. A runtime found outside the exe
  folder is used only after you confirm it once. WSL distribution names from `myFoam.ini` are validated.

## Things to keep in mind

- OpenFOAM's `#codeStream`, `coded*` entries and `systemCall` run code from the case when *you* start a solver
  or utility. Only run cases you trust — the same as with plain OpenFOAM.
- The Windows `myFoam.exe` is not code-signed. Download it only from this repository's Releases page.
- Build scripts download third-party software. `tools/native/build_runtime.ps1` checks every download against a
  pinned hash (SourceForge only publishes SHA-1 for the two OpenFOAM archives). `tools/distro/provision.sh`
  adds the OpenFOAM apt repository with OpenCFD's own `add-debian-repo.sh`, as documented by OpenCFD.

## Reporting a vulnerability

Please use GitHub's **private vulnerability reporting** (Security → Report a vulnerability) or e-mail
saidcatalbas@gmail.com. Describe the steps to reproduce and the effect. There is no bounty, but every report
is welcome; fixes are released as soon as possible and credited if you wish.

---

**Türkçe özet:** myFoam yalnızca bu bilgisayardan (127.0.0.1) erişilen yerel bir araçtır. Başka web sayfaları
API'yi çağıramaz (Host/Origin/Sec-Fetch denetimi ve `X-myFoam` başlığı), indirilen bir vaka kendi klasörü
dışındaki dosyalara ulaşamaz. Güvenlik açığı bildirmek için GitHub'ın özel bildirim özelliğini ya da
saidcatalbas@gmail.com adresini kullanın.
