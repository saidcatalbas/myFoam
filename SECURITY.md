# Security

myFoam is a **local desktop tool**. Its server runs OpenFOAM, compiles C++ code and reads/writes files with
your user rights — that is its job. The protections below make sure that only *you*, through the local user
interface, can ask it to do so.

## Design

- **Loopback only.** The server binds to `127.0.0.1` and refuses to start with any other `--host` (the one
  exception is inside the Docker image, see below). Nothing in
  myFoam listens on the network; parallel runs use MS-MPI with shared memory only (`MSMPI_DISABLE_SOCK=1`).
- **No DNS rebinding.** Every `/api/*` request must carry a `Host` of `localhost`, `127.0.0.1` or `[::1]`.
- **Only your user account.** On a computer shared by several users, loopback is shared too. The server looks up
  which process opened each connection (Windows: the TCP owner table and that process's user SID; Linux:
  `/proc/net/tcp`) and refuses connections from another user account. On Windows an unknown owner is refused
  (fail closed). `MYFOAM_PEERCHECK=0` turns the check off.
- **No framing, no MIME sniffing.** Every response carries `X-Frame-Options: SAMEORIGIN`,
  `Content-Security-Policy: frame-ancestors 'self'` and `X-Content-Type-Options: nosniff`, so another page
  cannot load the UI in a hidden frame (clickjacking).
- **No cross-site requests (CSRF).** A browser request is accepted only from the exact origin of the UI
  (`http://localhost:<port>` / `http://127.0.0.1:<port>`); `Origin: null` (sandboxed frames, `file://` pages,
  redirects) and `Sec-Fetch-Site: cross-site / same-site` are rejected. Every browser request that changes
  something must also carry the `X-myFoam: 1` header, which other web pages cannot add without a CORS
  preflight that the server never grants. The server sends no CORS headers, so other sites cannot read
  responses either.
- **Untrusted cases.** Opening a case runs nothing. Files are confined to the case folder, also through
  symbolic links; case zips never include what a link points to; a job file inside a case can only re-attach
  to the exact process it recorded (process id *and* creation time).
  Set and zone names, tutorial paths and coded-object clean-up paths are checked before any file is touched.
- **Exported reports** escape every value taken from the case.
- **Privacy in exports.** Case zips and generated reports replace your home folder path with `~` and the
  computer name with `<host>` in text files (OpenFOAM logs start with both), so sharing a case does not share
  your user name or computer name. Mesh and field data are left as they are.
- **Remote runs** log in with SSH keys only (`BatchMode=yes`); no password is asked for or stored, and key files
  are only passed to `ssh` by path. Every remote argument is shell-quoted and remote paths are validated; results
  are unpacked only inside the case folder (no absolute paths, `..`, links or device files).
- **Launcher.** The embedded app is extracted with a path-traversal check. A runtime found outside the exe
  folder is used only after you confirm it once. WSL distribution names from `myFoam.ini` are validated.
- **No automatic network traffic; opt-in update check.** myFoam contacts nothing on the internet by itself —
  no telemetry, no background update check. *Settings → Check for updates* queries the GitHub release feed
  (`api.github.com`, HTTPS, User-Agent `myFoam-updater`) only when you press it. *Download and install* fetches
  `myFoam.exe` over HTTPS (redirects to plain HTTP are refused) and swaps it in only if its size and SHA-256
  match the `digest` published in the release feed; a missing or wrong digest means nothing is installed (fail
  closed). The server re-reads the feed itself instead of trusting values from the page, and both actions are
  POST requests that need the `X-myFoam` header, so no other web page can trigger them.
- **Runtime overlay.** The files the launcher writes into `runtime\` at start come from inside the exe, are
  checked against their SHA-256, and are confined to `runtime\tools` and `runtime\openfoam`.
- **Docker image.** Inside a container the server binds `0.0.0.0` — allowed only with `MYFOAM_CONTAINER=1`
  *and* a container marker file — and keeps the `Host`/`Origin`/CSRF checks. Publish the port to the host's
  loopback only (`-p 127.0.0.1:8642:8642`), never to all interfaces.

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
dışındaki dosyalara ulaşamaz. Paylaşılan bir bilgisayarda başka kullanıcı hesaplarından gelen bağlantılar
reddedilir; dışa aktarılan vaka zip'leri ve raporlarda kullanıcı klasörünüz `~`, bilgisayar adınız `<host>`
olarak yazılır. myFoam kendiliğinden internete bağlanmaz: güncelleme denetimi yalnızca Ayarlar'daki
düğmeye bastığınızda yapılır; indirilen `myFoam.exe` SHA-256 özeti tutmazsa kurulmaz. Docker imajında portu
yalnızca `127.0.0.1` üzerinde yayımlayın. Güvenlik açığı bildirmek için GitHub'ın özel bildirim özelliğini ya da
saidcatalbas@gmail.com adresini kullanın.
