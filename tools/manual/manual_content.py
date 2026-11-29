# Text of the user manuals (tools/manual/build_manual.py). Inline markup: **bold**, `code`.
VERSION = "1.5.2"
DATE = "2026-11-29"
AUTHOR = "Salih Said ÇATALBAŞ"
CONTACT = "saidcatalbas@gmail.com"

TR = {
    "file": "myFoam-Kilavuz-TR.docx",
    "title": "myFoam Kullanım Kılavuzu",
    "subtitle": "OpenFOAM v2606 için web arayüzü — Kullanım Kılavuzu",
    "tagline": "Çizin, mesh'leyin, kurun, çözün, sonuçları inceleyin — tek pencereden.",
    "version_line": "Sürüm **{v}** · {d}",
    "license_short": "myFoam'un kendi kodu kamu malıdır (The Unlicense): dilediğiniz gibi kullanabilir, değiştirebilir ve "
                     "dağıtabilirsiniz. Hiçbir garanti verilmez.",
    "footer": "Kullanım Kılavuzu",
    "toc": "İçindekiler",
    "toc_hint": "İçindekiler listesi boş görünürse: listeye sağ tıklayın → Alanı Güncelleştir.",
    "figure": "Şekil",
    "body": [
        ("h1", "1. myFoam nedir?"),
        ("p", "myFoam, açık kaynaklı CFD yazılımı OpenFOAM v2606'yı bir web arayüzünden kullanmanızı sağlar. Geometri "
              "çizme, mesh oluşturma, fizik ve sınır koşullarını kurma, çözücüyü çalıştırma, sonuçları görselleştirme ve "
              "hataları bulma adımlarının hepsi aynı pencerededir. Komut satırı ya da sözlük dosyası bilgisi gerekmez; "
              "isteyen yine de her dosyayı arayüzdeki editörde açıp düzenleyebilir."),
        ("bullets", [
            "**Kurulumsuz:** Windows paketinde OpenFOAM, Python, MS-MPI ve derleyici hazır gelir; WSL, yönetici izni ya da "
            "internet gerekmez.",
            "**Kayıpsız düzenleme:** formlar sözlüklerde yalnızca değiştirdiğiniz satırı günceller, yorumlarınız kalır; "
            "her değişiklikten önce dosya yedeklenir.",
            "**Teşhis motoru:** bir çalıştırma başarısız olursa hata Türkçe açıklanır, ilgili dosya ve satır gösterilir, "
            "çoğu durumda tek tıkla düzeltilir.",
            "**Görsel geri bildirim:** sağdaki 3B görünüm her adımda geometriyi, mesh'i ya da sonucu gösterir.",
        ]),
        ("h2", "Sistem gereksinimleri"),
        ("table", [
            ["", "En az", "Önerilen"],
            ["İşletim sistemi", "Windows 10 64 bit", "Windows 11 64 bit"],
            ["Bellek (RAM)", "8 GB", "16 GB ve üstü (1 milyon hücre ≈ 1–2 GB)"],
            ["İşlemci", "4 çekirdek", "8 çekirdek ve üstü (paralel çözüm)"],
            ["Disk", "2 GB boş alan", "SSD, vakalar için ek alan"],
            ["Tarayıcı", "Edge / Chrome (WebGL2)", "Güncel Edge ya da Chrome"],
        ], [4.2, 5.4, 6.8]),

        ("h1", "2. Kurulum ve ilk açılış"),
        ("steps", [
            "`myFoam-1.5.2-windows.zip` dosyasını indirin ve istediğiniz bir klasöre açın. Yolunda boşluk olmayan bir klasör "
            "(ör. `C:\\myFoam`) kendi kodunuzu derlerken sorun çıkarmaz.",
            "Klasördeki `myFoam.exe` dosyasına çift tıklayın. Windows \"bilinmeyen yayımcı\" uyarısı gösterirse **Ek bilgi → "
            "Yine de çalıştır** deyin (exe kod imzalı değildir).",
            "İlk açılış, Windows Defender dosyaları ilk kez taradığı için 30–60 saniye sürebilir; sonraki açılışlar birkaç "
            "saniyedir. Arayüz kendi penceresinde açılır.",
            "Saatin yanındaki myFoam simgesi (tepsi simgesi) arayüzü yeniden açar, günlüğü gösterir ve programı kapatır.",
        ]),
        ("note", "**Verileriniz nerede?** Vakalar `%USERPROFILE%\\myFoam\\cases`, ayarlar `%USERPROFILE%\\.myfoam` "
                 "klasöründedir. Programı kaldırmak için klasörü silmeniz yeterlidir; vakalarınız silinmez."),

        ("h1", "3. Arayüz"),
        ("p", "Ekran dört bölümden oluşur. **Sol menü** iş akışının adımlarını sırayla listeler (Hazırlık → Kurulum → "
              "Sayısal → Çözüm → Son işlem → Araçlar); adımın yanındaki renkli nokta durumunu gösterir (yeşil: hazır, "
              "turuncu: uyarı, kırmızı: hata). **Orta bölüm** seçili adımın formlarıdır. **Sağdaki 3B görünüm** fareyle "
              "döndürülür (sol tuş), kaydırılır (sağ tuş) ve yakınlaştırılır (tekerlek); `F` tuşu görünümü sığdırır. "
              "**Alttaki konsol** çalışan işin çıktısını canlı gösterir."),
        ("bullets", [
            "Üst çubukta açık vaka, çözücü, hücre sayısı ve zaman adımları; sağda **Ön kontrol** ve **Çalıştır** düğmeleri "
            "bulunur.",
            "3B görünümün araç çubuğunda yön görünümleri (+X, −Y, İzo…), gösterim modu, renk haritası, kırpma düzlemi ve "
            "ekran görüntüsü vardır. **Sahne** listesinden nesneleri gizleyip gösterebilirsiniz.",
            "Her alanın yanındaki **?** işareti o ayarın ne işe yaradığını açıklar.",
        ]),

        ("h1", "4. Örnek: bir araç gövdesinin etrafındaki akış"),
        ("p", "Bu bölümde, otomotiv aerodinamiğinde sık kullanılan bir test gövdesine benzeyen basit bir araç modelinin "
              "etrafındaki akışı baştan sona kuracağız: 40 m/s hava, kOmegaSST türbülans modeli, yaklaşık 850 bin hücre."),
        ("h2", "4.1 Vaka oluşturma"),
        ("steps", [
            "Sol menüden **Vaka** paneline gidin ve **Yeni vaka**'ya tıklayın.",
            "Ad olarak `ahmed` yazın, çözücü olarak **simpleFoam** (sıkıştırılamaz, kararlı) ve türbülans modeli olarak "
            "**kOmegaSST** seçin.",
            "**Oluştur** dediğinizde `system`, `constant` ve `0` klasörleri hazır şablonlarla yazılır.",
        ]),
        ("h2", "4.2 Geometri: CAD paneli"),
        ("p", "Harici bir CAD programına gerek yoktur. **CAD** panelinde **Profil çek** ile gövdenin yan profilini "
              "(x–y noktaları) girin ve genişlik kadar çekin. Ardından gövdeyi seçip **Akış alanı…** ile çevresine bir "
              "rüzgar tüneli kutusu ekleyin: myFoam kutudan gövdeyi çıkarır ve yüzleri hazır adlandırır (`inlet`, "
              "`outlet`, `sides`, gövdenin kendi adı)."),
        ("img", "01-cad.png", "CAD paneli — tünel içindeki gövde ve yüz adları (yamalar)"),
        ("bullets", [
            "**Sınırlar** bölümünde **Yüz seçerek adlandır**'a basıp 3B görünümde yüzlere tıklayarak ad verebilirsiniz. "
            "Aynı adı taşıyan yüzler tek bir mesh yaması olur.",
            "Bu örnekte zemin yüzüne `ground` adı verildi; böylece gövde zeminin hemen üstünde durur.",
            "**triSurface'e kaydet** modeli kapalı bir STL olarak `constant/triSurface` klasörüne yazar.",
        ]),
        ("h2", "4.3 Mesh: snappyHexMesh sihirbazı"),
        ("p", "**Mesh → snappyHexMesh** sekmesindeki sihirbaz, STL'yi tanır ve iç akış (akış alanı) olarak mesh'ler. "
              "Arka plan kutusunu (blockMesh) kendisi yazar ve akışkan bölgesinin içinde bir `locationInMesh` noktası seçer. "
              "Noktayı 3B görünümde bir yüzeye tıklayarak da koyabilirsiniz."),
        ("img", "02-snappy-wizard.png", "snappyHexMesh sihirbazı — tahmini hücre sayısı, y+ tablosu ve mesh sonrası denetim"),
        ("steps", [
            "**Yüzey seviyesi**'ni `(4 5)`, **Kenar seviyesi**'ni `6` yapın.",
            "**Hedef y+** için *y+ ≈ 30 (duvar fonksiyonu)* seçin, akış hızına `40`, referans uzunluğa `1.044` yazın. "
            "İlk katman kalınlığı korelasyondan hesaplanır.",
            "Sihirbaz, çalıştırmadan önce tahmini hücre sayısını gösterir (burada ~600 bin). **Oluştur** ve ardından "
            "**Paralel** açıkken **Mesh oluştur**'a basın.",
        ]),
        ("p", "Mesh bittiğinde her duvarın ilk hücre kalınlığı ve tahmini y+ değeri panelin üstünde listelenir; "
              "**Kalite** sekmesi checkMesh raporunu ve hatalı hücreleri gösterir."),
        ("img", "03-mesh-yplus.png", "Mesh kalitesi ve gövde üzerindeki yüzey mesh'i"),
        ("h2", "4.4 Fizik ve sınır koşulları"),
        ("p", "**Sınır Koşulları** panelinde **Rolleri otomatik ata** her yamaya bir rol verir: `inlet` hız girişi, "
              "`outlet` basınç çıkışı, `sides` kaymalı duvar, `ground` ve `ahmed` duvar. Rol, o yamadaki bütün alanların "
              "(U, p, k, omega, nut) koşullarını birlikte üretir."),
        ("img", "04-boundary.png", "Sınır koşulları — rol atama ve alan bazında koşullar"),
        ("steps", [
            "Listeden `inlet` yamasını seçin, hız vektörüne `40 0 0`, türbülans yoğunluğuna `0.01` yazıp **Rolü uygula**'ya "
            "basın.",
            "**Başlangıç** panelinde iç alanı girişle aynı yapın (U = 40 m/s, k ve omega türbülans hesaplayıcıdan).",
            "Sağ üstteki **Ön kontrol** düğmesi kurulumu çalıştırmadan denetler; eksik bir şema ya da uyumsuz bir koşul varsa "
            "Teşhis panelinde gösterir.",
        ]),
        ("h2", "4.5 Çalıştırma"),
        ("p", "**Çalıştır** paneli vakanın durumuna göre adımları önerir. Bu örnekte potentialFoam (başlangıç alanı) ve "
              "simpleFoam seçildi, **Paralel çalıştır** açıldı ve işlemci sayısı 8 yapıldı. myFoam mesh'i kendisi ayrıştırır "
              "(decomposePar) ve bitince birleştirir (reconstructPar)."),
        ("img", "05-run.png", "Canlı izleme — residual grafiği, Cd/Cl takibi ve yakınsama durumu"),
        ("bullets", [
            "**Yaz ve durdur** çözümü güvenle durdurur ve o anki sonucu yazar; **Öldür** hemen keser.",
            "İzlenen büyüklükler (Cd, Cl) oturduğunda yeşil *oturdu* etiketi görünür.",
            "Kalan süre ve ilerleme çubuğu controlDict'teki bitiş zamanına göre hesaplanır.",
        ]),
        ("h2", "4.6 Sonuçlar"),
        ("p", "**Sonuçlar** paneli açıldığında 3B görünüm boştur; neyi göreceğinizi üstteki **Görünüm** seçimiyle "
              "belirlersiniz: **Mesh** (yüzeyler ve hücre kenarları) ya da **Sonuç (alan)** (seçili alanla renklendirilmiş "
              "yüzeyler). Alan listesinden U, p, k gibi bir alan seçmek de görünümü Sonuç'a geçirir."),
        ("img", "06-results.png", "Orta düzlemde hız büyüklüğü — eğik arka yüzde akış ayrılması ve iz bölgesi"),
        ("bullets", [
            "**Kesit:** düzlem, hücre (crinkle) ya da kırpma; konum kaydırıcısıyla canlı taşınır.",
            "**Vektör okları:** kesit düzleminde ya da tüm hacimde.",
            "**OpenFOAM son işlem:** akım çizgileri ve eş-yüzeyler OpenFOAM'ın kendi fonksiyonlarıyla hesaplanır; akım "
            "çizgisi başlangıç çizgisi 3B'de seçilebilir.",
            "**Analiz:** min/maks konumu, noktada değer (prob), iki nokta arasında çizgi grafiği.",
        ]),
        ("img", "07-streamlines.png", "Gövde etrafındaki akım çizgileri (hıza göre renkli)"),
        ("p", "**Mühendislik özeti** çözücüyü yeniden çalıştırmadan yazılmış alanlardan hesaplanır: yama başına debi ve "
              "giren/çıkan dengesi, basınç düşümü, duvar başına y+ ve sürükleme/kaldırma katsayıları (Cd, Cl). Sonuçlar CSV "
              "ya da HTML rapor olarak indirilebilir. **Grafikler** paneli postProcessing tablolarını (ör. forceCoeffs) çizer."),
        ("img", "08-engineering.png", "Mühendislik özeti — debi dengesi, basınç düşümü, y+ ve Cd/Cl; gövde üzerinde basınç"),

        ("h1", "5. Hata çözme: Teşhis paneli"),
        ("p", "Bir iş başarısız olursa myFoam logu okur ve **Teşhis** panelinde sorunu açıklar: hangi dosya, hangi satır, "
              "hangi yama; neden olduğu ve ne yapılması gerektiği. Düzeltme biliniyorsa mavi düğmeyle tek tıkla uygulanır."),
        ("img", "09-diagnostics.png", "Teşhis — eksik ayrıklaştırma şeması, dosya/satır bilgisi ve tek tık düzeltme"),
        ("p", "Örnekte potentialFoam, `system/fvSchemes` içinde `div(div(phi,U))` terimi olmadığı için durdu. Teşhis "
              "satır numarasını ve önerilen girdiyi (`Gauss linear`) gösterdi; düğmeye basınca girdi eklendi ve çözüm yeniden "
              "başlatıldı."),
        ("bullets", [
            "**Ön kontrol**, aynı türden sorunları çalıştırmadan önce yakalar (eksik şema, uyumsuz sınır koşulu, eski "
            "ayrıştırma…).",
            "**Log seç…** ile eski bir logu da inceletebilirsiniz.",
            "Çözüm ıraksarsa (residual patlaması, Courant sayısı) sorunlu bölgenin 3B konumu işaretlenir.",
        ]),

        ("h1", "6. Derleyici: kendi kodunuz"),
        ("p", "**Derleyici** panelinde OpenFOAM'ın kendi şablonlarından yeni bir sınır koşulu, fonksiyon nesnesi ya da "
              "çözücü projesi başlatabilir, var olan bir çözücüyü klonlayabilirsiniz. Kod editörde düzenlenir, **Derle** ile "
              "wmake çalışır; g++ hataları Türkçe açıklanır ve sizin satırınıza eşlenir. Derlenen kütüphaneler sınır "
              "koşulu listelerinde otomatik görünür. Bu özellik Windows'ta da çalışır."),
        ("img", "10-compiler.png", "Derleyici — yeni bir sınır koşulu projesi ve C++ editörü"),

        ("h1", "7. İpuçları ve sık sorulanlar"),
        ("bullets", [
            "**Mesh çok mu büyük?** Sihirbazdaki tahmin 2 milyon hücreyi aşıyorsa seviyeyi bir azaltın; hücre sayısı "
            "4–8 kat düşer.",
            "**Paralel ne zaman?** Yaklaşık 500 bin hücrenin üstünde paralel çözüm ve paralel mesh kazandırır; küçük "
            "vakalarda seri daha hızlıdır.",
            "**Sonuç görünmüyor mu?** Sonuçlar panelinde **Görünüm**'ü *Mesh* ya da *Sonuç (alan)* yapın.",
            "**Bir ayarı geri almak:** **Dosyalar → Geçmiş** her dosyanın önceki sürümlerini tutar.",
            "**ParaView'da açmak:** Sonuçlar → Dışa aktar (VTK/EnSight).",
            "**Güvenlik:** myFoam yalnızca bu bilgisayardan (127.0.0.1) erişilebilir; başka web siteleri onu çağıramaz. "
            "İnternetten indirdiğiniz vakalardaki kodlu girdiler (`#codeStream`, `coded…`) çalıştırdığınızda kod "
            "çalıştırır; yalnızca güvendiğiniz vakaları çalıştırın.",
        ]),

        ("h1", "8. Lisans"),
        ("p", "myFoam'un kendi kodu **kamu malıdır** (The Unlicense). Yazar bu yazılımı lisanslamaz ve hiçbir koşul "
              "koymaz: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir ve dağıtabilir; kaynak belirtmek "
              "zorunlu değildir. Yazılım olduğu gibi, hiçbir garanti olmadan sunulur; CFD sonuçları önemli kararlardan önce "
              "doğrulanmalıdır."),
        ("p", "Windows paketindeki OpenFOAM (GPL v3), Python, numpy, MS-MPI ve MSYS2/GCC kendi lisanslarına tabidir; "
              "metinleri paketteki `lisanslar` klasöründedir. Bu yazılım OpenCFD Limited tarafından onaylanmamış veya "
              "desteklenmemiştir. OPENFOAM® ve OpenCFD®, OpenCFD Limited'in ticari markalarıdır."),
        ("p", f"İletişim: {AUTHOR} — {CONTACT}"),
    ],
}

EN = {
    "file": "myFoam-Manual-EN.docx",
    "title": "myFoam User Manual",
    "subtitle": "A web interface for OpenFOAM v2606 — User Manual",
    "tagline": "Draw, mesh, set up, solve and review results — from one window.",
    "version_line": "Version **{v}** · {d}",
    "license_short": "myFoam's own code is in the public domain (The Unlicense): use, change and share it as you like. "
                     "No warranty.",
    "footer": "User Manual",
    "toc": "Contents",
    "toc_hint": "If the list of contents is empty: right-click it → Update Field.",
    "figure": "Figure",
    "body": [
        ("h1", "1. What is myFoam?"),
        ("p", "myFoam lets you use the open-source CFD software OpenFOAM v2606 from a web interface. Drawing the geometry, "
              "meshing, setting up physics and boundary conditions, running the solver, visualising results and finding "
              "errors all happen in the same window. You do not need the command line or to know the dictionary files — "
              "but every file can still be opened and edited in the built-in editor."),
        ("bullets", [
            "**No installation:** the Windows package brings OpenFOAM, Python, MS-MPI and a compiler; no WSL, admin rights "
            "or internet needed.",
            "**Lossless editing:** forms change only the line you edit in a dictionary and keep your comments; every file "
            "is backed up before it is changed.",
            "**Diagnostics engine:** when a run fails, the error is explained, the file and line are shown, and most "
            "problems can be fixed with one click.",
            "**Visual feedback:** the 3D view on the right shows the geometry, the mesh or the results at every step.",
        ]),
        ("p", "The user interface is in Turkish; this manual names each button the way it appears on screen and gives "
              "its meaning in English."),
        ("h2", "System requirements"),
        ("table", [
            ["", "Minimum", "Recommended"],
            ["Operating system", "Windows 10, 64-bit", "Windows 11, 64-bit"],
            ["Memory (RAM)", "8 GB", "16 GB or more (1 million cells ≈ 1–2 GB)"],
            ["Processor", "4 cores", "8 cores or more (parallel runs)"],
            ["Disk", "2 GB free", "SSD, extra space for cases"],
            ["Browser", "Edge / Chrome (WebGL2)", "Current Edge or Chrome"],
        ], [4.2, 5.4, 6.8]),

        ("h1", "2. Installation and first start"),
        ("steps", [
            "Download `myFoam-1.5.2-windows.zip` and extract it to any folder. A path without spaces (e.g. `C:\\myFoam`) "
            "avoids problems when you compile your own code.",
            "Double-click `myFoam.exe`. If Windows shows an \"unknown publisher\" warning, choose **More info → Run anyway** "
            "(the exe is not code-signed).",
            "The first start can take 30–60 seconds while Windows Defender scans the files for the first time; later starts "
            "take a few seconds. The interface opens in its own window.",
            "The myFoam tray icon next to the clock reopens the interface, shows the log and quits the program.",
        ]),
        ("note", "**Where is your data?** Cases are in `%USERPROFILE%\\myFoam\\cases`, settings in "
                 "`%USERPROFILE%\\.myfoam`. To uninstall, delete the folder; your cases stay."),

        ("h1", "3. The interface"),
        ("p", "The screen has four parts. The **left menu** lists the workflow steps in order (Hazırlık = preparation, "
              "Kurulum = setup, Sayısal = numerics, Çözüm = solve, Son işlem = post-processing, Araçlar = tools); the "
              "coloured dot next to a step shows its state (green: ready, orange: warning, red: error). The **middle part** "
              "holds the forms of the selected step. The **3D view** on the right rotates with the left mouse button, pans "
              "with the right button and zooms with the wheel; `F` fits the view. The **console** at the bottom shows the "
              "output of the running job live."),
        ("bullets", [
            "The top bar shows the open case, the solver, the cell count and the time steps, plus the **Ön kontrol** "
            "(pre-flight check) and **Çalıştır** (run) buttons.",
            "The 3D toolbar has view directions (+X, −Y, İzo = isometric…), display mode, colour map, clipping plane and "
            "screenshot. The **Sahne** (scene) list shows and hides objects.",
            "The **?** next to a field explains what the setting does.",
        ]),

        ("h1", "4. Example: flow around a car body"),
        ("p", "This chapter sets up the flow around a simple car-like body — similar to a classic automotive test body — "
              "from start to finish: air at 40 m/s, the kOmegaSST turbulence model, about 850 thousand cells."),
        ("h2", "4.1 Create a case"),
        ("steps", [
            "Open the **Vaka** (case) panel and click **Yeni vaka** (new case).",
            "Enter the name `ahmed`, pick the solver **simpleFoam** (incompressible, steady) and the turbulence model "
            "**kOmegaSST**.",
            "**Oluştur** (create) writes the `system`, `constant` and `0` folders from templates.",
        ]),
        ("h2", "4.2 Geometry: the CAD panel"),
        ("p", "No external CAD program is needed. In the **CAD** panel, use **Profil çek** (extrude profile) to enter the "
              "side profile of the body as x–y points and extrude it by its width. Then select the body and use **Akış "
              "alanı…** (flow domain) to put a wind-tunnel box around it: myFoam subtracts the body from the box and names "
              "the faces for you (`inlet`, `outlet`, `sides` and the body's own name)."),
        ("img", "01-cad.png", "CAD panel — the body inside the tunnel and the face names (patches)"),
        ("bullets", [
            "In the **Sınırlar** (boundaries) section, **Yüz seçerek adlandır** (name faces by picking) lets you click "
            "faces in 3D and name them. Faces with the same name become one mesh patch.",
            "In this example the floor is named `ground`, so the body sits just above the ground.",
            "**triSurface'e kaydet** (save to triSurface) writes the model as a closed STL to `constant/triSurface`.",
        ]),
        ("h2", "4.3 Mesh: the snappyHexMesh wizard"),
        ("p", "The wizard in **Mesh → snappyHexMesh** recognises the STL and meshes it as an internal flow (flow domain). "
              "It writes the background box (blockMesh) itself and picks a `locationInMesh` point inside the fluid. You "
              "can also place that point by clicking a surface in the 3D view."),
        ("img", "02-snappy-wizard.png", "snappyHexMesh wizard — estimated cell count, y+ table and post-mesh audit"),
        ("steps", [
            "Set **Yüzey seviyesi** (surface level) to `(4 5)` and **Kenar seviyesi** (edge level) to `6`.",
            "For **Hedef y+** (target y+) pick *y+ ≈ 30 (wall functions)*, enter `40` as the flow speed and `1.044` as the "
            "reference length. The first layer thickness is calculated from a correlation.",
            "The wizard shows the estimated cell count before running (here ~600 thousand). Click **Oluştur** (create), "
            "then **Mesh oluştur** (generate mesh) with **Paralel** switched on.",
        ]),
        ("p", "When the mesh is done, the first-cell thickness and the estimated y+ of every wall are listed at the top of "
              "the panel; the **Kalite** (quality) tab shows the checkMesh report and the bad cells."),
        ("img", "03-mesh-yplus.png", "Mesh quality and the surface mesh on the body"),
        ("h2", "4.4 Physics and boundary conditions"),
        ("p", "In the **Sınır Koşulları** (boundary conditions) panel, **Rolleri otomatik ata** (assign roles) gives every "
              "patch a role: `inlet` velocity inlet, `outlet` pressure outlet, `sides` slip wall, `ground` and `ahmed` "
              "walls. A role writes the conditions of all fields on that patch (U, p, k, omega, nut) together."),
        ("img", "04-boundary.png", "Boundary conditions — role assignment and per-field conditions"),
        ("steps", [
            "Select the `inlet` patch, enter `40 0 0` as the velocity and `0.01` as the turbulence intensity, then click "
            "**Rolü uygula** (apply role).",
            "In the **Başlangıç** (initial conditions) panel, set the internal field like the inlet (U = 40 m/s; k and "
            "omega from the turbulence calculator).",
            "**Ön kontrol** (pre-flight check) at the top right checks the setup without running; a missing scheme or "
            "an inconsistent condition is shown in the diagnostics panel.",
        ]),
        ("h2", "4.5 Run"),
        ("p", "The **Çalıştır** (run) panel suggests the steps that fit the state of the case. In this example potentialFoam "
              "(initial field) and simpleFoam are selected, **Paralel çalıştır** (run in parallel) is on with 8 "
              "processes. myFoam decomposes the mesh (decomposePar) and reconstructs the results at the end "
              "(reconstructPar)."),
        ("img", "05-run.png", "Live monitoring — residual plot, Cd/Cl tracking and convergence state"),
        ("bullets", [
            "**Yaz ve durdur** (write and stop) stops the solver safely and writes the current result; **Öldür** (kill) "
            "stops it at once.",
            "When a monitored quantity (Cd, Cl) settles, a green *oturdu* (settled) tag appears.",
            "The remaining time and the progress bar follow the end time in controlDict.",
        ]),
        ("h2", "4.6 Results"),
        ("p", "The **Sonuçlar** (results) panel opens with an empty 3D view; you choose what to show with the **Görünüm** "
              "(view) switch at the top: **Mesh** (surfaces and cell edges) or **Sonuç (alan)** (surfaces coloured by "
              "the selected field). Picking a field such as U, p or k also switches the view to the result."),
        ("img", "06-results.png", "Velocity magnitude on the mid-plane — flow separation at the slanted rear and the wake"),
        ("bullets", [
            "**Kesit** (slice): plane, cell (crinkle) or clip; the position slider moves it live.",
            "**Vektör okları** (arrows): on the slice plane or in the whole volume.",
            "**OpenFOAM post-processing:** streamlines and iso-surfaces are calculated by OpenFOAM's own functions; the "
            "streamline seed line can be picked in 3D.",
            "**Analysis:** location of min/max, value at a point (probe), line plot between two points.",
        ]),
        ("img", "07-streamlines.png", "Streamlines around the body (coloured by speed)"),
        ("p", "The **engineering summary** is calculated from the written fields without running the solver again: flow "
              "rate per patch and inflow/outflow balance, pressure drop, y+ per wall and the drag/lift coefficients "
              "(Cd, Cl). Results can be downloaded as CSV or an HTML report. The **Grafikler** (plots) panel draws the "
              "postProcessing tables (e.g. forceCoeffs)."),
        ("img", "08-engineering.png", "Engineering summary — flow balance, pressure drop, y+ and Cd/Cl; pressure on the body"),

        ("h1", "5. Troubleshooting: the diagnostics panel"),
        ("p", "When a job fails, myFoam reads the log and explains the problem in the **Teşhis** (diagnostics) panel: "
              "which file, which line, which patch; why it happened and what to do. When the fix is known, the blue button "
              "applies it with one click."),
        ("img", "09-diagnostics.png", "Diagnostics — missing discretisation scheme, file/line and one-click fix"),
        ("p", "In the example, potentialFoam stopped because the term `div(div(phi,U))` was missing in `system/fvSchemes`. "
              "The diagnostics showed the line number and the suggested entry (`Gauss linear`); one click added it and the "
              "run was started again."),
        ("bullets", [
            "**Ön kontrol** (pre-flight check) catches the same kind of problems before running (missing scheme, "
            "inconsistent boundary condition, stale decomposition…).",
            "**Log seç…** (choose log) analyses an older log.",
            "If the solution diverges (residual blow-up, Courant number), the 3D location of the problem area is marked.",
        ]),

        ("h1", "6. Compiler: your own code"),
        ("p", "In the **Derleyici** (compiler) panel you can start a new boundary condition, function object or solver "
              "project from OpenFOAM's own templates, or clone an existing solver. The code is edited in the editor; "
              "**Derle** (build) runs wmake; g++ errors are explained and mapped to your line. Compiled libraries appear "
              "in the boundary-condition lists automatically. This also works on Windows."),
        ("img", "10-compiler.png", "Compiler — a new boundary-condition project and the C++ editor"),

        ("h1", "7. Tips and FAQ"),
        ("bullets", [
            "**Mesh too big?** If the wizard's estimate is above 2 million cells, lower the level by one; the cell count "
            "drops 4–8 times.",
            "**When to run in parallel?** Above roughly 500 thousand cells parallel solving and meshing pay off; small "
            "cases are faster in serial.",
            "**Results not visible?** In the results panel set **Görünüm** (view) to *Mesh* or *Sonuç (alan)*.",
            "**Undo a setting:** **Dosyalar → Geçmiş** (files → history) keeps the earlier versions of every file.",
            "**Open in ParaView:** Results → export (VTK/EnSight).",
            "**Security:** myFoam can only be reached from this computer (127.0.0.1); other web sites cannot call it. "
            "Coded entries in downloaded cases (`#codeStream`, `coded…`) run code when you start a solver — only run "
            "cases you trust.",
        ]),

        ("h1", "8. Licence"),
        ("p", "myFoam's own code is in the **public domain** (The Unlicense). The author does not license it and sets no "
              "conditions: anyone may download, use, modify and redistribute it as they wish; attribution is not required. "
              "The software is provided as is, without any warranty; check CFD results before important decisions."),
        ("p", "OpenFOAM (GPL v3), Python, numpy, MS-MPI and MSYS2/GCC in the Windows package keep their own licences; the "
              "texts are in the package's `lisanslar` folder. This offering is not approved or endorsed by OpenCFD "
              "Limited, producer and distributor of the OpenFOAM software via www.openfoam.com, and owner of the "
              "OPENFOAM® and OpenCFD® trade marks."),
        ("p", f"Contact: {AUTHOR} — {CONTACT}"),
    ],
}

CONTENT = {"tr": TR, "en": EN}
