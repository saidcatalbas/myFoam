# Text of the user manuals (tools/manual/build_manual.py).
# Inline markup: *italic* for interface labels, file names and terms. Block kinds: h1, h2, p, steps, fig, table, refs.
VERSION = "1.13.0"
AUTHOR = "Salih Said ÇATALBAŞ"
CONTACT = "saidcatalbas@gmail.com"

TR = {
    "file": "myFoam-Kilavuz-TR.docx",
    "shots": "",
    "title": "myFoam Kullanım Kılavuzu",
    "subtitle": "OpenFOAM v2606 için Web Tabanlı Kullanıcı Arayüzü",
    "doc_kind": "Kullanım Kılavuzu",
    "version_line": "Sürüm {v}",
    "date": "Aralık 2026",
    "toc": "İçindekiler",
    "toc_empty": "İçindekiler listesini görmek için bu alana sağ tıklayıp Alanı Güncelleştir komutunu seçiniz.",
    "figure": "Şekil",
    "table": "Tablo",
    "body": [
        ("h1", "1. Giriş"),
        ("h2", "1.1 Amaç ve kapsam"),
        ("p", "myFoam, açık kaynaklı hesaplamalı akışkanlar dinamiği yazılımı OpenFOAM v2606 (Weller vd., 1998; "
              "OpenCFD, 2026) için geliştirilmiş, web tarayıcısında çalışan bir kullanıcı arayüzüdür. Program, bir analizin geometri hazırlığından sonuçların "
              "değerlendirilmesine kadar uzanan aşamalarını tek bir pencerede toplar: geometri oluşturma, hesaplama ağı "
              "üretimi, fiziksel modelin ve sınır koşullarının tanımlanması, çözücünün yürütülmesi, sonuçların "
              "görselleştirilmesi ve hataların incelenmesi. Arayüzün yaptığı her değişiklik OpenFOAM'ın kendi sözlük "
              "dosyalarına yazılır; dolayısıyla myFoam ile hazırlanan bir vaka, komut satırından da aynı biçimde "
              "çalıştırılabilir."),
        ("p", "Bu kılavuz, programın kurulumunu ve temel kullanımını, araç gövdesi etrafındaki üç boyutlu dış akışı "
              "konu alan bir örnek üzerinden anlatmaktadır. Okuyucunun sonlu hacimler yönteminin ve OpenFOAM vaka "
              "yapısının temel kavramlarına aşina olduğu varsayılmıştır. OpenFOAM'ın kendisine ilişkin ayrıntılar için "
              "kaynakçada verilen kullanıcı kılavuzuna başvurulmalıdır (OpenCFD, 2026)."),
        ("p", "Örnek uygulamadan önce, geometrinin program içinde oluşturulmasını sağlayan parametrik CAD modelleyicisi "
              "(taslaklar ve taslaktan üretilen katılar) tanıtılmıştır. Örnek uygulamanın ardından son işlem "
              "fonksiyonları, hataların incelenmesi, eşlenik ısı transferi, hazır başlangıç vakaları ve gelişmiş fizik "
              "modelleri, parametrik çalışmalar ve mesh bağımsızlığı, doğrulama vakaları, raporlama araçları, uzak "
              "çalıştırma ve vaka geçmişi ele alınmıştır. CAD modelleyicisine, Ahmed gövdesi örneğine ve son işlem "
              "fonksiyonlarına ilişkin sonuçlar myFoam 1.9.0 ile, diğer bölümlerdeki sonuçlar myFoam 1.8.0 ile elde "
              "edilmiştir. Bütün çözümler Windows üzerinde, dört fiziksel çekirdekli bir dizüstü bilgisayarda "
              "yürütülmüştür; verilen çözüm süreleri bu donanıma aittir."),
        ("h2", "1.2 Sistem gereksinimleri"),
        ("p", "Windows paketi, OpenFOAM'ın resmî Windows derlemesini, gömülü bir Python yorumlayıcısını, paralel "
              "hesaplama için Microsoft MPI kütüphanesini, *cfMesh* ağ üreticisini (*cartesianMesh*, *tetMesh*, "
              "*pMesh*, *cartesian2DMesh*) ve kullanıcı kodunun derlenmesi için MSYS2/GCC araçlarını içerir. Bu nedenle "
              "ayrıca bir kurulum, yönetici izni ya da internet bağlantısı gerekmez. Önerilen donanım {T:sys'da} "
              "verilmiştir. Kaynak koddan çalıştırıldığında program, OpenFOAM v2606 kurulu bir Linux sisteminde ya da "
              "WSL ortamında da kullanılabilir."),
        ("table", "Önerilen sistem özellikleri", [
            ["Bileşen", "En az", "Önerilen"],
            ["İşletim sistemi", "Windows 10, 64 bit", "Windows 11, 64 bit"],
            ["Bellek", "8 GB", "16 GB ve üzeri"],
            ["İşlemci", "4 çekirdek", "8 çekirdek ve üzeri"],
            ["Disk alanı", "2 GB", "SSD üzerinde ek vaka alanı"],
            ["Tarayıcı", "WebGL2 destekli Edge veya Chrome", "Güncel Edge veya Chrome"],
        ], [4.0, 5.5, 6.5], "sys"),
        ("p", "Bellek gereksinimi büyük ölçüde hücre sayısına bağlıdır. Bir milyon hücrelik bir hesaplama ağı için "
              "yaklaşık 1–2 GB bellek ayrılması gerektiği kabul edilebilir."),
        ("h2", "1.3 Yazım kuralları"),
        ("p", "Metinde arayüzdeki düğme, panel ve alan adları ile dosya adları eğik yazı ile gösterilmiştir (örneğin "
              "*Mesh oluştur* düğmesi, *system/controlDict* dosyası). Ekran görüntüleri arayüzün Türkçe sürümünden "
              "alınmıştır."),

        ("h1", "2. Kurulum ve ilk çalıştırma"),
        ("p", "Program, *myFoam-<sürüm>-windows.zip* biçiminde adlandırılan tek bir arşiv olarak dağıtılır. Kurulum "
              "aşağıdaki adımlardan oluşur:"),
        ("steps", [
            "Arşiv, yolunda boşluk bulunmayan bir klasöre (örneğin *C:\\myFoam*) açılır. Boşluk içermeyen bir yol, "
            "kullanıcı kodunun derlenmesi sırasında oluşabilecek sorunları önler.",
            "Klasördeki *myFoam.exe* çalıştırılır. Dosya kod imzalı olmadığından Windows bir uyarı gösterebilir; bu "
            "durumda *Ek bilgi* ve ardından *Yine de çalıştır* seçilir.",
            "İlk açılışta Windows Defender paket içeriğini taradığı için başlatma 30–60 saniye sürebilir. Sonraki "
            "açılışlar birkaç saniye içinde tamamlanır ve arayüz kendi penceresinde açılır.",
        ]),
        ("p", "Vakalar *%USERPROFILE%\\myFoam\\cases*, program ayarları ise *%USERPROFILE%\\.myfoam* klasöründe saklanır. "
              "Programı kaldırmak için kurulum klasörünü silmek yeterlidir; vaka klasörleri bu işlemden etkilenmez. "
              "Sunucu yalnızca yerel bilgisayardan (127.0.0.1) erişilebilir; başka bir bilgisayar ya da bir web sitesi "
              "programa komut gönderemez."),

        ("h1", "3. Arayüzün düzeni"),
        ("p", "Ana pencere dört bölgeden oluşur. Sol kenardaki menü, bir analizin aşamalarını uygulanma sırasına göre "
              "listeler: hazırlık (vaka, CAD, geometri, mesh, bölgeler), kurulum (fizik, sınır ve başlangıç koşulları), "
              "sayısal ayarlar (şemalar, çözüm ayarları, kontrol), çözüm, son işlem ve araçlar. Her adımın yanındaki "
              "işaret, o adımın durumunu belirtir: hazır, uyarı içeren ya da hatalı. Ortadaki bölümde seçilen adıma ait "
              "formlar yer alır. Sağdaki üç boyutlu görünüm farenin sol tuşuyla döndürülür, sağ tuşuyla kaydırılır ve "
              "tekerlekle yakınlaştırılır; *F* tuşu görünümü sahnedeki nesnelere sığdırır. Alttaki konsol, çalışan "
              "işlerin çıktısını eş zamanlı olarak gösterir."),
        ("p", "Üst çubukta açık vakanın adı, seçili çözücü, hücre sayısı ve kayıtlı zaman adımları görüntülenir. Aynı "
              "çubuktaki *Ön kontrol* düğmesi kurulumu çözücüyü çalıştırmadan denetler; *Çalıştır* düğmesi ise çözüm "
              "paneline geçer. *Rehber* düğmesi; ilk vaka, CAD, CHT ve sonuçlar gibi konularda panelleri adım adım "
              "tanıtan rehberli turları açar ve her adımda ilgili arayüz öğesini vurgular. Çubuğun sağındaki dil düğmesi "
              "etkin dilin kısaltmasını (örneğin *TR*) gösterir ve arayüz dilinin seçildiği bir menü açar: *Türkçe*, "
              "*English*, *Deutsch*, *Español* ve Çince. Dil değişikliği menüleri, panelleri, iletileri ve grafik "
              "etiketlerini kapsar; seçim sonraki açılışlar için saklanır."),
        ("p", "Formlardaki girdiler, OpenFOAM sözlüklerinde yalnızca ilgili satırı değiştirir. Dosyadaki açıklamalar, "
              "*#include* yönergeleri ve makro tanımları korunur ve her değişiklikten önce dosyanın bir yedeği alınır. "
              "Önceki sürümlere *Dosyalar* panelindeki *Geçmiş* bölümünden ulaşılabilir."),

        ("h1", "Parametrik CAD modelleme: taslaklar ve katı işlemleri", "cad"),
        ("p", "*CAD* paneli, akış hacmini ya da akış içindeki cisimleri hesaplama ağı üretilmeden önce harici bir CAD "
              "yazılımına gerek duymadan program içinde oluşturmak için kullanılan parametrik bir katı modelleyicidir. "
              "Panel; hazır HAD şekilleri, kısıtlı iki boyutlu taslaklar, katı işlemleri (radyus, pah, kabuk, ayna, "
              "hizalama, boolean ve dizi), ölçüm aracı, bölge gövdeleri, iki boyutlu dilimler, çok bölgeli (CHT) "
              "ayrıştırma ve adlı model parametreleriyle doğrudan *snappyHexMesh* veya *cfMesh* için kapalı ve yüzeyleri "
              "adlandırılmış STL paketleri üretir. Bu bölümde modelin yapısı, taslaklar, katı işlemleri, özel HAD "
              "araçları ve modelleyicinin sınırlamaları anlatılmıştır."),
        ("h2", "Model ağacı, temel cisimler ve hazır HAD şekilleri"),
        ("p", "Geometri oluşturan bütün komutlar tek bir *Ekle* menüsünde toplanır; yanında yalnızca o anki seçime uyan "
              "işlemler gösterilir (örneğin tek taslakta çekme ve döndürme, iki taslakta süpürme ve loft, tek gövdede "
              "radyus, kabuk, ayna, dizi, hizalama ve akış alanı, birden çok gövdede boolean ve bölgelere ayırma). "
              "Panelin üstündeki *Adımlar* şeridi modelin durumunu dört aşamada izler: ① geometri (gövde sayısı ve "
              "kapalılık), ② akış alanı, ③ sınır adları ve ④ mesh. *Mesh'e gönder* komutu modeli *constant/triSurface* "
              "klasörüne yazar ve *snappyHexMesh* sihirbazını tek tıkla açar; model sonradan değiştirildiğinde şerit "
              "güncelliğin bozulduğunu bildirir."),
        ("p", "Model bir ağaç yapısında tutulur. Ağacın her düğümü bir temel cisim (kutu, silindir, koni, küre, simit, "
              "boru, kama, dirsek), hazır bir HAD şekli, bir taslak, taslaktan üretilen bir katı, içe aktarılmış bir "
              "STL/OBJ/VTK yüzeyi (vaka klasöründen ya da doğrudan bilgisayardan yüklenebilir), bir dizi (doğrusal ya da "
              "dairesel kopyalar), bir kabuk/ayna/radyus adımı ya da bir boolean işlemidir (birleştirme, çıkarma, "
              "kesişim). Boolean düğümünde ilk alt düğüm hedef, diğerleri araç olarak kullanılır. Her düğümün sonucuna "
              "ayrıca öteleme, döndürme ve ölçekleme uygulanabilir. Bir parametre değiştirildiğinde ona bağlı bütün "
              "düğümler yeniden hesaplanır; geri al ve yinele komutları bütün değişiklikleri kapsar. Model, vaka "
              "klasöründe *cad/<ad>.json* dosyasında saklanır."),
        ("p", "*Ekle → Hazır CFD şekilleri* menüsü, yüzleri önceden adlandırılmış dokuz parametrik akış ve katı şekli "
              "sunar: 4 haneli NACA kanat profili (veter, açıklık, hücum açısı ve mesh için isteğe bağlı düz sonlu firar "
              "kenarı kalınlığı; *airfoil*), düz boru akış hacmi (*inlet*, *outlet*, *wall*), giriş ve çıkış düz "
              "bölümlü dirsek, 20°–160° açılı dal ve ayarlanabilir konumlu T / Y-bağlantı (*inlet*, *outlet*, "
              "*inlet2*/*outlet2*, *wall*), venturi / lüle, daire ↔ dikdörtgen kanal geçişi / difüzör ve eksantrik "
              "redüksiyon, eşit aralıklı 2–32 dallı kollektör / dağıtıcı (manifold; isteğe bağlı kapalı uç), helisel "
              "boru / serpantin (düz giriş–çıkış uçlarıyla) ve kanatçıklı soğutucu (*base*, *heatsink*)."),
        ("p", "*Akış alanı…* komutu, seçilen gövdelerin sınır kutusuna göre bir tünel kutusu ekler ve gövdeleri bu "
              "kutudan çıkarır. Dış akışta kutunun akış yukarı ve akış aşağı uzunlukları gövde boyunun, yan, üst ve alt "
              "boşlukları gövde genişliğinin ve yüksekliğinin katları olarak girilir; zemin (isteğe bağlı *Zemin "
              "aralığı* ile) ve simetri düzlemi seçenekleri bulunur. Akış +x yönünde kabul edilir; kutunun yüzleri "
              "*inlet*, *outlet* ve seçeneklere göre *sides*, *symmetry* ya da *ground* olarak adlandırılır. İç akış "
              "için gövdenin çevresine her yönde eşit pay bırakılır. Yeni oluşturulan akış alanlarında *Gövdeyi izle* "
              "varsayılan olarak açıktır: gövde elle ya da bir parametreyle büyüyüp küçüldüğünde akış alanı kutusu "
              "payları koruyarak kendiliğinden güncellenir."),
        ("h2", "Taslaklar, ölçüler ve geometrik kısıtlar"),
        ("p", "Taslak, bir düzlem üzerinde çizilen iki boyutlu bir geometridir. Düzlem, ana düzlemlerden biri (XY, XZ, "
              "YZ) ve bu düzlemin normali boyunca bir öteleme ya da üç boyutlu görünümde seçilen bir gövde yüzünün "
              "düzlemi olarak tanımlanır. Bir gövde yüzü seçildiğinde o yüzün sınır kenarları taslak düzlemine kesikli "
              "referans kenarları olarak yansıtılır; imleç bu kenarların köşe ve orta noktalarına yakalanır ve kenarlar "
              "tek tıkla ölçü/kısıt bağlanabilen yardımcı çizgilere kopyalanabilir. Taslak düzenleyicisi tam ekran bir "
              "çizim alanında açılır ({F:17-cad-sketch}); araç çubuğu *Çizim*, *Düzenle*, *Kısıt* ve *Seçili* "
              "gruplarına ayrılmıştır. Çizim araçları; zincir hâlinde çizgi, üç noktadan ya da merkezden yay, daire, "
              "iki köşeden ya da merkezden dikdörtgen, yuva / oluk (slot), elips, düzgün çokgen, noktalardan geçen eğri "
              "(merkezcil Catmull–Rom eğrisi) ve noktadır. Düzenleme araçları ise köşe yuvarlama, pah, kırpma, ayna, "
              "kapalı döngü ofseti, taşıma ya da kopyalama ve döndürmedir. İmleç ızgaraya, varlıkların uç, orta, merkez, "
              "çeyrek ve kesişim noktalarına ve yatay ya da dikey hizalara yakalanır. Her araç fareyle ya da durum "
              "çubuğundaki alana koordinat yazılarak kullanılır: *x y* mutlak, *@dx dy* göreli, *@uzunluk<açı* kutupsal "
              "koordinatı belirtir; bir çizgi için tek bir sayı ise fare yönünde o uzunluğu verir. Seçili bir varlığın "
              "uç noktaları, merkezi, yarıçapı ve açıları sağdaki alanlarda sayısal olarak düzenlenebilir. Geometri bir "
              "nokta listesinden ya da ASCII DXF dosyasından (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE ve SPLINE "
              "varlıkları, birim çarpanıyla) da alınabilir."),
        ("fig", "17-cad-sketch.png", "Taslak düzenleyicisi: Ahmed gövdesinin XZ düzlemindeki yan profili. Seçili yayın "
                                  "merkezi, yarıçapı ve açıları sağda sayısal olarak gösterilmektedir; altta profil "
                                  "özeti ve eğri çözünürlüğü yer alır."),
        ("p", "Taslakta geometrik kısıtlar (yatay, dikey, çakışık, eğri üzerinde, paralel, dik, teğet, eşit, eşmerkezli, "
              "orta nokta, simetrik, sabit) ve sürükleyici ya da referans ölçüler (uzunluk, yatay/dikey/hizalı uzaklık, "
              "yarıçap, çap, açı) tanımlanabilir. Çizim sırasında yatay/dikey çizgiler, dikdörtgen kenarları, yuva "
              "teğetleri ve köşe yuvarlamaları kendiliğinden kısıtlanır; seçim yapıldığında yan panel yalnızca seçilen "
              "varlıklara uyan kısıt düğmelerini listeler. Kısıt çözücüsü (Levenberg–Marquardt) sürükleme ve ölçü "
              "değişikliklerinde en küçük geometri değişimini bularak profili günceller; durum çubuğu kalan serbestlik "
              "derecesini (DOF) gösterir, tam tanımlı varlıklar yeşil, çelişen ya da gereksiz kısıtlar kırmızı çizilir. "
              "Taslak ölçüleri doğrudan CAD panelindeki *Özellikler* bölümünden de değiştirilebilir ve model "
              "parametrelerine ifade olarak bağlanabilir."),
        ("p", "Taslaktaki kapalı döngüler kendiliğinden bulunur; iç içe döngüler tek–çift kuralına göre delikli "
              "bölgeler oluşturur. Açık uçlar, dallanmalar ve kendini kesen varlıklar düzenleyicide belirtilir; "
              "yardımcı olarak işaretlenen varlıklar profile katılmaz. Yay, daire ve eğriler tam geometri olarak "
              "saklanır ve yalnızca katı üretilirken, tam çember başına belirli sayıda doğru parçasıyla (varsayılan "
              "64) ya da bir kiriş toleransıyla çokgenleştirilir."),
        ("h2", "Taslaktan katı üretme"),
        ("p", "Taslaktan dört tür katı üretilebilir:"),
        ("bullets", [
            "*Çekme:* taslağın seçilen bölgeleri (ya da tamamı) taslak normali boyunca çekilir. Yön normal, ters, "
            "simetrik (mesafenin yarısı her iki yana) ya da iki yönlü (iki ayrı mesafe) seçilebilir; ±89°'den küçük "
            "bir eğim (koniklik) açısı verilebilir. XY düzlemindeki bir taslak doğrudan *2B akış alanı* olarak "
            "simetrik çekilebilir (*back* / *front* kapaklarıyla).",
            "*Döndürme:* profil, taslağın x ya da y ekseni veya taslaktaki bir çizgi çevresinde tam ya da kısmi bir "
            "açıyla döndürülür.",
            "*Süpürme:* bir taslaktaki profil, başka bir taslaktaki yol boyunca süpürülür. *Profili yolun başına "
            "hizala* seçeneği açıkken profil merkezi kendiliğinden yolun başlangıcına taşınır ve yola dik yerleşir; "
            "kesit yol boyunca dönmesini en aza indiren çerçevelerle taşınır, köşelerde gönye kesitleri kullanılır.",
            "*Loft:* iki ya da daha fazla kesit taslağı arasında geçiş oluşturulur. Eşleşen sayıda delik içeren içi "
            "boş kesitler (halka / kanal / lüle geçişleri) desteklenir; üç ve daha çok kesitte *Yumuşak geçiş* "
            "seçeneği kesitler arasını Catmull–Rom eğrisiyle yumuşatır.",
        ]),
        ("p", "Üretilen katının yan yüzleri taslaktaki varlık kimlikleriyle (örneğin *cekme1_e3*), kapakları alt ve "
              "üst ya da başlangıç ve bitiş olarak etiketlenir. Bir yayın ya da eğrinin bütün parçaları aynı etiketi "
              "taşıdığından tek bir yüz olarak adlandırılır ve çokgenleştirme ayarı değiştirildiğinde yüz adı "
              "korunur. Taslaktan üretilen bir katı, var olan bir gövdeyle birleştirilebilir, ondan çıkarılabilir ya da "
              "onunla kesiştirilebilir; bu işlem, hedef gövdenin ilk, yeni katının ikinci alt düğüm olduğu bir boolean "
              "düğümü oluşturur. Katı, taslak değiştirildiğinde yeniden üretilir. Önceki sürümlerde nokta listesiyle "
              "tanımlanmış profil çekme ve döndürme düğümleri taslağa dönüştürülebilir. {F:18-cad-solid}, iki "
              "taslaktan çekilen katıların kesişimiyle oluşturulan Ahmed gövdesini göstermektedir."),
        ("fig", "18-cad-solid.png", "İki taslaktan üretilen gövde: yan profil (*taslak1*) simetrik olarak, üstten görünüş "
                                 "(*taslak2*) düşey olarak çekilmiş ve iki katının kesişimi alınmıştır."),
        ("h2", "Katı işlemleri: radyus / pah, kabuk, ayna, hizalama ve boolean"),
        ("p", "Temel cisimler, hazır şekiller ve taslaktan üretilen katılar üzerinde aşağıdaki parametrik katı "
              "işlemleri uygulanabilir:"),
        ("bullets", [
            "*Boolean ve dizi:* birleştirme, çıkarma ve kesişim işlemleri ikili uzay bölümleme (BSP) ağaçlarıyla "
            "(Thibault ve Naylor, 1987) yapılır; sonuç çakışık köşeleri birleştirilmiş, T-birleşimleri giderilmiş, "
            "kapalı ve manifold bir üçgen ağıdır. Doğrusal ve dairesel dizi ile gövdeler çoğaltılabilir.",
            "*Radyus / Pah (3B):* seçili gövdenin üzerine bir radyus/pah düğümü eklenir; *Kenar seç* kipinde üç "
            "boyutlu görünümde tıklanan keskin kenarlar yuvarlatılır ya da pahlanır. Dış kenarlardan malzeme kesilir, "
            "iç kenarlara dolgu eklenir; buluşan kenarlar gönyelenir ve üç dik dış kenarın köşesine küre parçası "
            "konur. Kenarlar yüz etiket çiftleriyle saklandığından ana gövde boyutu değiştiğinde radyus parametrik "
            "olarak güncellenir.",
            "*Kabuk (et kalınlığı):* kapalı bir gövdeyi tek tip duvar kalınlığıyla *İçe oy* (dış ölçüler korunur — "
            "kutu, kanal, kap) ya da *Dışa sar* (iç akışkan hacmi korunur — boru, dirsek, kollektör veya serpantin "
            "etrafına CHT katı cidarı oluşturma) biçiminde kabuğa çevirir. *Açık yüz seç* komutuyla üç boyutlu "
            "görünümde tıklanan yüzler (örneğin boru giriş ve çıkışları ya da kutu üst kapağı) açık bırakılır.",
            "*Ayna (simetri):* seçili gövdeyi XY, XZ veya YZ düzlemine (isteğe bağlı ofsetle) göre aynalar; *Aslını "
            "koru ve birleştir* açıkken yarım gövde simetriğiyle tek kapalı katıda birleştirilir.",
            "*Hizala / Yasla:* tek gövdeyi orijine ya da zemin düzlemine (Z = 0) oturtur; iki ya da daha fazla gövde "
            "seçildiğinde gövdeleri ilk seçilen sabit hedef gövdeye eksen başına en küçük, merkez, en büyük ya da "
            "−/+ taraftan (isteğe bağlı boşlukla) hizalar ve tam temas ettirir.",
        ]),
        ("p", "*Sınırlar* bölümü yüz adlarını, her addaki yüz sayısını ve toplam alanı listeler; *Yüz seçerek adlandır* "
              "komutu üç boyutlu görünümde tıklanan yüzlere ad verir. *Mesh'e gönder* (ya da *triSurface'e kaydet*) "
              "komutu modeli *constant/triSurface* klasörüne çok bölgeli bir STL dosyası olarak yazar: her yüz adı STL "
              "dosyasında ayrı bir bölge olur ve *snappyHexMesh* bu bölgeleri ayrı yamalar olarak oluşturur."),
        ("h2", "Ölçüm, bölge gövdeleri, parametreler ve 2B vakalar"),
        ("p", "CAD paneli, harici bir araca geçmeden doğrudan çözüm kurulumuna bağlanan dört yardımcı yetenek daha "
              "içerir:"),
        ("bullets", [
            "*Ölçüm aracı (M):* iki nokta arası mesafe (köşeye yakalama ve dx/dy/dz bileşenleriyle), kenar uzunluğu, "
            "yüz alanı ve normali, iki düz yüz arası açı, gövde boyutu/hacmi/alanı ve iki gövde arasındaki en kısa "
            "boşluk (değme ve kesişme ayrımıyla) modelin biriminde ölçülür ve sahnede çizilir.",
            "*Bölge gövdeleri (inceltme, MRF, gözenekli):* bölmesi olmayan bir modelde üst düzey bir gövdeye "
            "*İnceltme bölgesi*, *Dönen bölge (MRF)* ya da *Gözenekli bölge* rolü verilebilir. Bölge gövdesi yarı "
            "saydam çizilir ve ana yüzeye girmez; *Mesh'e gönder* onu ayrı STL olarak yazar ve *snappyHexMeshDict* "
            "(*refinementRegions*), *system/topoSetDict.cadZones*, *constant/MRFProperties* ve *fvOptions* "
            "(Darcy–Forchheimer katsayıları ölçülen Δp, U ve L değerlerinden hesaplanır) girdilerini kendiliğinden "
            "kurar. *Mesh* ve *Çalıştır* panelleri ağ üretiminden sonra *topoSet* ve hücre sayısı denetimini ekler.",
            "*Adlı model parametreleri:* *Parametreler* bölümünde tanımlanan değerler (*D = 0.1*, *L = 10*D*) her "
            "gövde ölçü kutusunda ve taslak ölçüsünde matematiksel ifade (*D/2*, *2*pi*0.1*, *sqrt(A)*) olarak "
            "kullanılabilir. Bir parametre değiştirildiğinde bağlı bütün ölçüler ve gövdeyi izleyen akış alanı tek "
            "adımda güncellenir; parametreler *Parametrik Çalışma* panelinde geometri taraması için de seçilebilir.",
            "*İki boyutlu (2B) vakalar:* *Akış alanı…* penceresindeki *2B (XY)* seçeneği ya da XY taslaktan *2B akış "
            "alanı* çekmesi, z ekseni boyunca tek dilim kalınlığında *back* / *front* kapaklı bir yüzey üretir. "
            "*Mesh'e gönder* 2B kaydını vakaya yazar; *snappyHexMesh* sihirbazı kapaksız uzatılmış kopya "
            "(*<ad>_2d.stl*) ile ağı kurar, ardından *extrudeMesh* ağı tek hücre kalınlığında yeniden oluşturur ve "
            "*front* / *back* yamalarını ağda ve bütün alanlarda *empty* yapar. Sınır tabakası, bölge gövdeleri ve "
            "paralel ağ üretimi 2B kipte de çalışır.",
        ]),
        ("h2", "Çok bölgeli modeller: bölgelere ayırma", "cad-regions"),
        ("p", "Çıkarma işlemi tek bir katı bırakır: araç olarak kullanılan gövde modelden silinir. Katı–akışkan eşlenik "
              "ısı transferi gibi çok bölgeli problemlerde ise iç içe olan ya da birbirine değen gövdelerin her biri "
              "ayrı bir bölge olarak korunmalıdır; örneğin bir borunun cidarı katı, içindeki hacim akışkan bölgedir. "
              "*Bölgelere ayır…* komutu, seçilen gövdelerden bu amaçla bir *bölme* düğümü oluşturur. Bölme düğümünde "
              "gövdeler birbirini kesmeyen parçalara ayrılır: kesişen hacim listede altta olan gövdeye verilir, üstteki "
              "gövdeler ondan oyulur. İç içe iki silindirde dıştaki silindir üste, içteki silindir alta yazıldığında "
              "üstteki halka biçimli cidara dönüşür, alttaki ise bütün olarak iç hacmi verir ({F:20-cad-regions}). "
              "Çıkarma işlemi daha önce yapılmışsa işlem düğümünün *Özellikler* bölümündeki *Bölgelere ayır…* düğmesi "
              "düğümü bölmeye çevirir ve çıkarılan gövdeyi ayrı bir bölge olarak geri getirir; bu durumda çıkarılan "
              "gövde akışkan bölge olarak önerilir. Sıra yanlış kurulduğunda, yani içteki gövde üstte kaldığında, o "
              "gövdeden geriye hacim kalmaz; program bunu model ağacında ve bölge listesinde bildirir."),
        ("fig", "20-cad-regions.png", "İç içe iki silindirden oluşturulan iki bölgeli model: katı boru cidarı (*boru*) "
                                   "ve akışkan iç hacim (*akiskan*). Solda bölge listesi, yama adları ve arayüz satırı "
                                   "görülmektedir."),
        ("p", "Her bölgenin adı ve türü (akışkan ya da katı) bölme düğümünün özelliklerinde verilir; ad, OpenFOAM'da "
              "bölge klasörünün adı olur. Program her bölgenin hacmini, en dar yerindeki kalınlığı ve komşularıyla "
              "ortak yüzey alanını gösterir. İki bölgenin ortak yüzeyi *arayüz* olarak işaretlenir ve *Sınırlar* "
              "listesinde ayrı bir satırda yer alır. Arayüzlere ad verilmez; hesaplama ağı bölgelere ayrıldığında bu "
              "yüzeyler *<a>_to_<b>* yamalarına dönüşür. Bölgelerin dışa bakan yüzleri diğer modellerde olduğu gibi "
              "adlandırılır; akışkan bölgenin giriş ve çıkış yüzlerine *inlet* ve *outlet* adlarının verilmesi önerilir. "
              "Bu adlar verilmeden dışa aktarılan akışkan bölgenin bütün dış yüzeyi tek bir duvar yaması olur; program "
              "dışa aktarmadan önce bunu sorar. Hiçbir bölgenin akışkan olmadığı model de ayrıca belirtilir."),
        ("p", "Listede gösterilen kalınlık bölgenin en ince yerindeki değerdir: bir kanatçığın ya da sacın kalınlığı, "
              "bir gövde ile duvar arasında kalan aralık. Hesaplama ağının çözünürlüğü bu değere göre önerilir. İki "
              "durumda model dışa aktarılmaz ve neden bölge listesinde hata olarak gösterilir. Birincisi, bir bölgenin "
              "altındaki gövdeler tarafından birbirine değmeyen ayrı hacimlere bölünmesidir; örneğin kanalı boydan boya "
              "kesen bir plaka akışkanı ikiye ayırır. Bölge noktası bu hacimlerden yalnızca birini doldurabildiğinden "
              "her hacim ayrı bir gövde olarak modellenmelidir. İkincisi, modelde birden çok görünür bölme düğümünün "
              "bulunmasıdır: bütün bölgeler tek bir bölmede toplanmalıdır. Bu nedenle ikinci kez *Bölgelere ayır…* "
              "komutu verildiğinde seçilen gövdeler var olan bölmeye eklenir."),
        ("p", "*Çok bölgeli olarak dışa aktar* komutu üç işi birlikte yapar. Model *constant/triSurface* klasörüne tek "
              "bir STL dosyası olarak yazılır; dosyada her yama ayrı bir bölgedir ve iki bölge arasındaki her arayüz "
              "yalnızca bir kez bulunur. Bölgelerin adları ve türleri vakanın bölge listesine işlenir. Her bölgenin "
              "içinde, duvarlardan en uzak yerde bir nokta hesaplanır ve *snappyHexMesh* sözlüğünün *locationsInMesh* "
              "girdisi için saklanır. Vaka tek bölgeli ise komut, onay alındıktan sonra vakayı çok bölgeli vakaya "
              "dönüştürür: çözücü *chtMultiRegionSimpleFoam* ya da *chtMultiRegionFoam* olur, bölge sözlükleri yazılır "
              "ve tek bölgeli alan dosyaları kaldırılır. Dönüştürmeden önce vakanın anlık görüntüsü alınır."),
        ("p", "*Mesh* panelindeki sihirbaz çok bölgeli modeli tanır. Arka plan kutusu modelin sınır kutusuna göre "
              "oluşturulur; bütün yüzeylere ve keskin kenarlara aynı inceltme seviyesi uygulanır. Seviye, en ince "
              "bölgenin kalınlığı boyunca yaklaşık dört hücre bulunacak biçimde önerilir. İki hücrenin altında "
              "*snappyHexMesh* hata vermeden bölgeleri birbirine karıştırabildiğinden sihirbaz bu durumu ayrıca "
              "belirtir. *Mesh oluştur* komutu ağ üretiminden sonra *splitMeshRegions* aracını, bölge alanlarının "
              "oluşturulmasını ve bir bölge denetimini kendiliğinden çalıştırır ({F:21-region-mesh}). Denetim; hücresi "
              "olmayan bölgeleri, ağda duvar olarak kalan arayüzleri, başka bir bölgeye taşan yamaları, ağda bulunmayan "
              "model yamalarını, arka plan kutusundan kalan yamaları ve oluşmayan arayüzleri bildirir ve bu durumlarda "
              "işi başarısız sayar. Mevcut arka plan kutusu korunacaksa kutunun modeli tümüyle içine alması gerekir. "
              "Sözlük oluşturulduktan sonra *snappyHexMesh* sekmesi bölgelerin durumunu ve en ince bölgedeki hücre "
              "sayısını gösterir; çözünürlük buradaki düğmeyle sihirbaza dönülerek yeniden ayarlanır. Model yeniden "
              "dışa aktarıldığında eski ağ ve eski sözlük ayrıca bildirilir. Malzemeler, ısı kaynakları ve sınır "
              "koşulları Bölüm {S:cht-regions'te} anlatıldığı gibi bölge bölge tanımlanır."),
        ("fig", "21-region-mesh.png", "Bölgelere ayrılmış hesaplama ağı ve *Çok Bölge (CHT)* paneli: iki bölge, hücre "
                                   "bölgeleri ve *akiskan_to_boru* / *boru_to_akiskan* arayüz yamaları."),
        ("h2", "Sınırlamalar"),
        ("p", "Taslak kısıtları eğriyi (spline) eğri olarak kısıtlamaz, yalnızca kontrol noktalarını; çok büyük "
              "taslaklarda (600 değişkenden fazla) tanımlılık analizi atlanır. Katılardaki 3B radyus ve pah düzlemsel "
              "segmentlerle yaklaşıklanır; dış ve iç kenarın aynı köşede buluştuğu köşeler ve üçten fazla kenarın "
              "buluştuğu köşeler yaklaşık kapanır. Kabuk işleminde et kalınlığı gövdenin en ince yerinin yarısından "
              "küçük olmalıdır. Eğri yüzeyler düzlemsel yüzlerle yaklaşık olarak temsil edilir ve boolean işlemlerinin "
              "süresi çokgen sayısıyla artar. STEP ve IGES gibi B-rep CAD biçimleri doğrudan içe aktarılamaz; bu tür "
              "geometriler başka bir programda STL, OBJ ya da VTK biçimine dönüştürüldükten sonra doğrudan CAD paneline "
              "ya da *Geometri* paneline yüklenebilir."),

        ("h1", "Örnek uygulama: Ahmed gövdesi etrafında akış", "ahmed"),
        ("h2", "Problemin tanımı"),
        ("p", "Ahmed gövdesi, taşıt aerodinamiğinde iz bölgesi yapısını ve arka yüz eğiminin sürükleme kuvvetine "
              "etkisini incelemek için yaygın olarak kullanılan basitleştirilmiş bir araç modelidir (Ahmed vd., 1984). "
              "Bu bölümde boyu 1,044 m, genişliği 0,389 m ve yüksekliği 0,288 m olan, ön kenarları 0,1 m yarıçapla "
              "yuvarlatılmış ve arka üst yüzü 0,222 m boyunca 25° eğimli bir gövde ele alınmıştır. Gövde zeminden "
              "0,05 m yukarıdadır; orijinal deney modelindeki taşıyıcı ayaklar modele eklenmemiştir."),
        ("p", "Serbest akış hızı, Lienhart ve Becker (2003) deneylerinde olduğu gibi 40 m/s alınmıştır. Havanın "
              "kinematik viskozitesi 1,5 × 10⁻⁵ m²/s kabul edildiğinde, gövde boyuna dayalı Reynolds sayısı yaklaşık "
              "2,8 × 10⁶ olur. Akış sıkıştırılamaz ve zamandan bağımsız kabul edilmiş, türbülans k-ω SST modeliyle "
              "(Menter, 1994) ve duvar fonksiyonları kullanılarak modellenmiştir. Hesaplamada OpenFOAM'ın *simpleFoam* "
              "çözücüsü kullanılmıştır."),
        ("h2", "Vakanın oluşturulması"),
        ("p", "Yeni bir vaka *Vaka* panelindeki *Yeni vaka* komutuyla oluşturulur. Vakaya *ahmed* adı verilir, çözücü "
              "olarak *simpleFoam*, türbülans modeli olarak *kOmegaSST* seçilir. Program bu seçimlere uygun *system*, "
              "*constant* ve *0* klasörlerini hazır şablonlardan oluşturur."),
        ("h2", "Geometrinin hazırlanması"),
        ("p", "Gövde, Bölüm {S:cad'da} anlatılan araçlarla iki taslaktan oluşturulmuştur. Birinci taslak (*taslak1*), XZ "
              "düzleminde gövdenin yan profilidir: alt kenar z = 0,05 m'de, üst kenar z = 0,338 m'dedir; ön alt ve ön "
              "üst köşeler 0,1 m yarıçaplı yaylarla yuvarlatılmış, arka üst köşede x = 0,822 m'den x = 1,044 m'ye "
              "uzanan 25° eğimli kenar çizilmiştir ({F:17-cad-sketch}). Bu profil simetrik olarak 0,389 m çekilmiştir "
              "(*cekme1*). İkinci taslak (*taslak2*), z = 0,05 m yüksekliğindeki XY düzleminde gövdenin üstten "
              "görünüşüdür; ön köşeleri yine 0,1 m yarıçapla yuvarlatılmış ve profil düşey yönde 0,288 m çekilmiştir "
              "(*cekme2*). İki katının kesişimi, ön kenarları hem yan hem üst görünüşte yuvarlatılmış gövdeyi verir "
              "({F:18-cad-solid}). Bu yöntemde iki yuvarlatmanın buluştuğu ön köşelerin biçimi deney modelindekinden "
              "biraz farklıdır."),
        ("p", "Gövdenin çevresine uzunluğu 7,3 m, genişliği 2,4 m ve yüksekliği 1,15 m olan bir tünel kutusu "
              "yerleştirilmiş ve gövde bu kutudan çıkarılmıştır (*akis_alani*). Giriş yüzü gövde burnunun 2,1 m "
              "önünde, çıkış yüzü gövdenin arka yüzünün yaklaşık 4,2 m gerisindedir; tünel tabanı zemin düzlemidir "
              "(z = 0). Gövde ön alanının tünel kesitine oranı yaklaşık %4'tür. Yüzlere verilen adlar {T:ahmed-faces'da}, "
              "modelin son hâli {F:01-cad'da} gösterilmiştir. *triSurface'e kaydet* komutu modeli 168 üçgenden oluşan, "
              "beş bölgeli *constant/triSurface/akis_alani.stl* dosyası olarak yazmıştır."),
        ("table", "Akış hacminin yüzey adları", [
            ["Yüzey adı", "Yüz sayısı", "Alan [m²]", "Açıklama"],
            ["inlet", "1", "2,76", "Giriş (x = −2,1 m)"],
            ["outlet", "1", "2,76", "Çıkış (x = 5,2 m)"],
            ["sides", "3", "34,3", "Tünelin yan ve üst yüzleri"],
            ["ground", "1", "17,5", "Zemin (z = 0)"],
            ["ahmed", "11", "1,52", "Gövde yüzeyleri"],
        ], [3.0, 2.6, 2.6, 7.8], "ahmed-faces"),
        ("fig", "01-cad.png", "CAD panelinde akış hacmi (*akis_alani*): tünel kutusu ile ondan çıkarılan gövde ve "
                              "yüzey adlarının listesi."),
        ("h2", "Hesaplama ağının oluşturulması"),
        ("p", "Hesaplama ağı *snappyHexMesh* ile üretilmiştir. (*Mesh* panelinde ayrıca *blockMesh* ve *Araçlar* "
              "sekmesinde Windows paketine de dâhil olan *cfMesh* — *cartesianMesh*, *tetMesh*, *pMesh* ve "
              "*cartesian2DMesh* — seçenekleri bulunur.) *Mesh* panelindeki sihirbaz, giriş ve çıkış yüzleri "
              "bulunan kapalı bir STL dosyasını iç akış hacmi olarak tanır, arka plan kutusunu (*blockMeshDict*) yazar "
              "ve akışkan bölgesinin içinde bir *locationInMesh* noktası belirler. Kullanılan ayarlar "
              "{T:snappy'da} verilmiştir. Gövde ve zemin aynı inceltme seviyesindedir; iz bölgesi için ayrı bir hacim "
              "inceltmesi tanımlanmamıştır. İlk sınır tabakası kalınlığı, zemin için hedef y+ ≈ 30 alınarak "
              "korelasyondan hesaplanmıştır. Sihirbaz işlem öncesinde hücre sayısını yaklaşık 625 bin (390 bin–1 "
              "milyon aralığında) olarak tahmin etmiştir ({F:02-snappy-wizard})."),
        ("table", "snappyHexMesh ayarları", [
            ["Ayar", "Değer"],
            ["Arka plan ağı", "21 × 7 × 3 hücre (hücre boyutu yaklaşık 0,37 m)"],
            ["Gövde ve zemin yüzey inceltmesi", "Seviye 4–5 (hücre boyutu 23,3–11,6 mm)"],
            ["Keskin kenar inceltmesi", "Seviye 6 (5,8 mm)"],
            ["Giriş, çıkış ve yan yüzler", "İnceltme yok"],
            ["Seviyeler arası hücre sayısı", "3"],
            ["Sınır tabakası (gövde ve zemin)", "12 katman; ilk kalınlık 0,72 mm; büyüme oranı 1,2"],
        ], [7.0, 9.0], "snappy"),
        ("fig", "02-snappy-wizard.png", "snappyHexMesh sihirbazı: tahmini hücre sayısı, duvarlara ait y+ tahmini ve "
                                        "hesaplama ağı sonrası denetim."),
        ("p", "Hesaplama ağı tek işlemcide 896 saniyede üretilmiştir; bu sürenin 386 saniyesi yüzey inceltmesine, 174 "
              "saniyesi yüzeye yapıştırmaya, 324 saniyesi sınır tabakası eklemeye aittir. Katmanlardan önce 263 294 olan "
              "hücre sayısı katmanlarla 842 340'a çıkmıştır. Mesh sonrası denetim, gövdede katman kapsamasının düşük "
              "kaldığını bildirmiştir: bütün duvar yüzlerinin %95'ine katman eklenmiş ve istenen katman hücrelerinin "
              "%88'i oluşturulmuş, ancak gövdede ortalama katman sayısı 6/12, katman kalınlığı ise hedefin %48'i "
              "olmuştur. *checkMesh* denetimlerinin tamamı geçilmiştir; ağın özellikleri {T:mesh'da}, gövde üzerindeki "
              "yüzey ağı {F:03-mesh-yplus'da} gösterilmiştir."),
        ("table", "Hesaplama ağının özellikleri", [
            ["Özellik", "Değer"],
            ["Hücre sayısı", "842 340"],
            ["Altı yüzlü / prizma / çok yüzlü hücre", "778 649 / 1654 / 62 019"],
            ["En büyük / ortalama ortogonal olmama açısı", "64,7° / 7,2°"],
            ["En büyük çarpıklık", "2,39"],
            ["En büyük en-boy oranı", "64,7"],
            ["Ortalama ilk hücre kalınlığı, zemin / gövde", "0,71 mm / 3,44 mm"],
            ["Tahmini ortalama y+, zemin / gövde", "28,9 / 181"],
        ], [9.5, 6.5], "mesh"),
        ("fig", "03-mesh-yplus.png", "Hesaplama ağının kalite raporu, yama listesi ve gövde üzerindeki yüzey ağı."),
        ("p", "y+ tahmini, çözümden önce düz levha (gövde) ve kanal (zemin) korelasyonlarıyla yapılır. Zemindeki "
              "ortalama değer (28,9) duvar fonksiyonu için alt sınırdadır. Gövdede ortalama ilk hücre kalınlığının "
              "hedefin yaklaşık beş katı olması, katmanların gövdenin bir bölümünde oluşmadığını gösterir; buna bağlı "
              "olarak tahmini y+ değerleri geniş bir aralığa (9–1491) yayılmıştır. Çözümden sonra ölçülen y+ değerleri "
              "Bölüm {S:post-ahmed'da} verilmiştir."),
        ("h2", "Fiziksel model ve sınır koşulları"),
        ("p", "Sınır koşulları, her yamaya bir rol atanarak tanımlanır. Rol, o yamadaki bütün alanların (U, p, k, ω, "
              "νt) sınır koşullarını birbiriyle tutarlı biçimde üretir. *Sınır Koşulları* panelindeki *Rolleri otomatik "
              "ata* komutu yama adlarından ve tiplerinden yararlanarak {T:roles'da}ki atamayı önermiştir. Panelin "
              "görünümü {F:04-boundary'da} verilmiştir."),
        ("table", "Yamalara atanan roller", [
            ["Yama", "Rol", "Hız koşulu"],
            ["inlet", "Hız girişi", "Sabit hız, 40 m/s"],
            ["outlet", "Basınç çıkışı", "inletOutlet"],
            ["sides", "Kaymalı duvar", "slip"],
            ["ground, ahmed", "Duvar", "noSlip"],
        ], [4.0, 5.0, 7.0], "roles"),
        ("fig", "04-boundary.png", "Sınır koşulları paneli: yama listesi, rol ataması ve alanlara ait koşullar."),
        ("p", "Girişte türbülans yoğunluğu %1 (k = 0,24 m²/s²) alınmış, uzunluk ölçeği giriş kesitinin hidrolik "
              "çapının (1,55 m) 0,07 katı olarak 0,109 m hesaplanmıştır (ω = 8,22 1/s). İç alan başlangıç değerleri "
              "giriş koşullarıyla aynıdır. Sayısal ayarlar program şablonundan alınmıştır: SIMPLEC algoritması "
              "(*consistent yes*), hız için *bounded Gauss linearUpwind*, k ve ω için *bounded Gauss limitedLinear 1*, "
              "gradyanlar için *cellLimited Gauss linear 1* şemaları ve denklemler için 0,9 gevşetme katsayısı. "
              "Sürükleme ve kaldırma katsayıları *forceCoeffs* fonksiyon nesnesiyle, gövde ön alanı (0,112 m²) ve "
              "gövde boyu referans alınarak her iterasyonda hesaplanır. *Ön kontrol* yalnızca bilgi düzeyinde notlar "
              "vermiştir (Bölüm {S:diag})."),
        ("h2", "Çözümün yürütülmesi", "ahmed-run"),
        ("p", "Çözüm, *Çalıştır* panelinde yalnızca *simpleFoam* adımı seçilerek sekiz işlemde paralel olarak "
              "başlatılmıştır; başlangıç alanı *potentialFoam* ile oluşturulmamıştır. Program hesaplama ağını "
              "*decomposePar* ile ayrıştırır (scotch yöntemi), çözücüyü çalıştırır ve sonuçları *reconstructPar* ile "
              "birleştirir. İlk denemede *decomposePar* adımı, *0/p* dosyasındaki iç alanın 844 822 değer içermesi, "
              "hesaplama ağının ise 842 340 hücreden oluşması nedeniyle durmuştur. *0/U* ve *0/p* dosyaları, vakada "
              "daha önce üretilmiş başka bir hesaplama ağı için yazılmış hücre değerleri içeriyordu ve ağ yeniden "
              "üretildiğinde güncellenmemişti. Hatanın teşhisi ve giderilmesi Bölüm {S:diag'da} anlatılmıştır; iç alanlar "
              "uniform değerlere çevrildikten sonra çözüm yeniden başlatılmıştır."),
        ("p", "Çözüm boyunca artıklar, kuvvet katsayıları ve alanların en küçük ve en büyük değerleri eş zamanlı "
              "olarak izlenir ({F:05-run}). *İzlenen büyüklükler* satırı, her katsayının son penceredeki ortalamasının "
              "bir önceki pencereye göre değişimini değerlendirerek oturmuş ve değişmekte olan büyüklükleri ayrı "
              "renklerle gösterir. Kalan süre, çözücünün bildirdiği yürütme süresinden tahmin edilir. *Yaz ve durdur* "
              "komutu çözümü güvenli biçimde sonlandırarak o anki alanları diske yazar."),
        ("fig", "05-run.png", "Çözüm sırasında artıkların, kuvvet katsayılarının ve alan sınırlarının eş zamanlı "
                              "izlenmesi."),
        ("p", "Çözüm 400 iterasyon sürmüş ve dört fiziksel çekirdekli dizüstü bilgisayarda sekiz işlemle 8424 s "
              "(yaklaşık 2 saat 20 dakika; iterasyon başına ortalama 21 s) almıştır. Hız ve basınç artıkları başlangıç "
              "değerlerine göre 3,9–4,5 mertebe (son değerler Ux için 3,3 × 10⁻⁵, p için 6,3 × 10⁻⁵), k ve ω artıkları "
              "yaklaşık 3 mertebe azalmıştır; son iterasyonda yerel süreklilik hatası 7,0 × 10⁻⁵'tir. Sürükleme "
              "katsayısı 150. iterasyondan sonra 0,3666 ile 0,3693 arasında kalmış, son 100 iterasyonda 0,3672–0,3678 "
              "aralığına daralmıştır; kaldırma katsayısı son 100 iterasyonda 0,2711 ile 0,2743 arasında değişmiştir. "
              "Çözüm boyunca ω alanı birkaç hücrede aralıklı olarak alt sınıra çekilmiştir (*bounding*); bu "
              "hücrelerdeki en küçük değer −4 1/s, alanın ortalaması ise 4,7 × 10³ 1/s'dir. Çözücü bittikten sonra "
              "program sonuçları *reconstructPar* ile 5 s'de birleştirmiştir."),
        ("h2", "Sonuçların incelenmesi"),
        ("p", "*Sonuçlar* paneli üç boyutlu görünüm boş olarak açılır; *Mesh* seçeneği yüzeyleri, *Sonuç (alan)* "
              "seçeneği ise seçili alanla renklendirilmiş yüzeyleri ve kesitleri gösterir. {F:06-results} simetri "
              "düzlemindeki (y = 0) hız büyüklüğünü göstermektedir; gövde görünümde gizlenmiş, böylece kesitteki boş "
              "bölge gövdenin biçimini vermiştir. Hız, ön kenarların çevresinde serbest akış hızının yaklaşık 1,5 "
              "katına (59 m/s) ulaşmakta, eğik yüzün ve dik arka yüzün arkasında düşük hızlı bir iz bölgesi "
              "oluşmaktadır."),
        ("fig", "06-results.png", "Simetri düzleminde hız büyüklüğü; gövde gizlenmiştir, kesitteki boş bölge gövdenin izdüşümüdür."),
        ("p", "Eğik yüzdeki akış yapısı, son işlem fonksiyonlarıyla hesaplanan duvar kayma gerilmesinden incelenmiştir "
              "(Bölüm {S:post-ahmed}). Kayma gerilmesinin eğik yüz boyunca akış yönündeki bileşeni, yüz alanının "
              "%29'unda ters işaretlidir, yani bu bölgede akış ters yöndedir. Ters akış gövdenin orta bölümünde (|y| < "
              "0,1 m) yoğunlaşmakta ve orada eğik yüz alanının %35–70'ini kaplamakta, yan kenarlara yakın bölgelerde "
              "ise akış yüzeye bağlı kalmaktadır. Hesaplanan akışta ayrıca ön kenarların hemen arkasında, x = 0,09–0,43 "
              "m aralığında, tavanın %16'sını ve yan yüzlerin %8'ini kaplayan küçük ayrılma kabarcıkları bulunmaktadır."),
        ("p", "Akım çizgileri OpenFOAM'ın *streamLine* fonksiyon nesnesiyle hesaplanır. {F:07-streamlines'da}ki akım "
              "çizgileri, gövdenin 0,25 m önünde (−0,25; −0,26; 0,06) ve (−0,25; 0,26; 0,40) noktaları arasında uzanan "
              "bir tohum çizgisi üzerindeki 70 noktadan başlatılmıştır. Gövdenin üzerinden ve yanlarından geçen akım "
              "çizgilerinin eğik yüzün yan kenarlarından ayrılarak iz bölgesinde birbirine sarıldığı görülmektedir."),
        ("fig", "07-streamlines.png", "Gövdenin önündeki bir tohum çizgisinden başlatılan akım çizgileri (hız büyüklüğüne göre renklendirilmiş)."),
        ("p", "*Mühendislik özeti* yazılmış alanlardan, çözücüyü yeniden çalıştırmadan hesaplanır ({F:08-engineering}). "
              "Özet; yamalardan geçen debiyi ve giriş–çıkış dengesini, basınç düşümünü, duvar başına y+ değerlerini ve "
              "kuvvet katsayılarını içerir. Bu örnekte giriş ve çıkış debileri 110,4 m³/s, aralarındaki fark 1,1 × 10⁻⁵ "
              "m³/s'dir. Yalnızca basınç kuvvetinden hesaplanan sürükleme katsayısı 0,3408'dir. *Kuvvetleri OpenFOAM "
              "ile hesapla* komutu *forces* ve *forceCoeffs* fonksiyon nesnelerini kayıtlı sonuç üzerinde çalıştırarak "
              "viskoz katkıyı da verir: Cd = 0,3677 (basınç 0,3408, viskoz 0,0269) ve Cl = 0,2742. Sürükleme kuvvetinin "
              "%93'ü basınçtan kaynaklanmaktadır. Bu değerler çözüm sırasında kaydedilen katsayılarla aynıdır."),
        ("fig", "08-engineering.png", "Mühendislik özeti: debi dengesi, yama değerleri, basınç düşümü ve OpenFOAM ile hesaplanan kuvvet katsayıları; sağda gövde üzerindeki kinematik basınç."),
        ("h2", "Deney sonuçlarıyla karşılaştırma"),
        ("p", "Ahmed vd. (1984), 25° eğimli gövde için sürükleme katsayısını yaklaşık 0,29 olarak bildirmiştir. "
              "Hesaplanan değer (0,368) bunun yaklaşık %27 üzerindedir; yalnızca basınçtan gelen sürükleme (0,341) bile "
              "deneysel toplam değeri aşmaktadır. Örnek, yöntemin gösterilmesi amacıyla tek bir ağ üzerinde ve zamandan "
              "bağımsız bir RANS çözümüyle hazırlanmıştır; fark bu çerçevede değerlendirilmelidir. Farka katkıda "
              "bulunabilecek başlıca etkenler şunlardır: eğik yüzde kısmen ayrılan ve zamana bağlı yapılar içeren "
              "akışın zamandan bağımsız k-ω SST modeliyle hesaplanması; gövdede katman kalınlığının hedefin ancak "
              "%48'ine ulaşması ve yüzey alanının %11'inde y+ değerinin 300'ün üzerinde kalması; ön kenarların "
              "arkasında hesaplanan ayrılma kabarcıkları; kesitsel tıkanma oranının (%4) düzeltilmemesi; deneydeki "
              "zemin sınır tabakasının ve taşıyıcı ayakların modellenmemesi. Ağ bağımsızlığı bu örnekte "
              "incelenmemiştir. Nicel doğrulama amaçlı bir çalışmada Bölüm {S:study'da} anlatılan yöntemle ağ "
              "bağımsızlığı incelenmeli, gövde çevresinde katman kapsaması artırılmalı ve iz bölgesi ayrıca "
              "inceltilmelidir."),

        ("h1", "Son işlem fonksiyonları", "post"),
        ("p", "OpenFOAM'da çözüm sonrası hesaplamaların büyük bölümü fonksiyon nesneleriyle (*functionObject*) yapılır. "
              "Bu nesneler çözüm sırasında *controlDict* dosyasından ya da çözüm bittikten sonra *postProcess* "
              "aracıyla çalıştırılır ve her biri ayrı bir sözlük girdisi gerektirir. *Son İşlem Fonksiyonları* paneli bu "
              "girdileri bir formdan üretir, çalıştırır ve çıktılarını program içinde gösterir."),
        ("h2", "Fonksiyon kataloğu"),
        ("p", "Panelde yedi grupta toplanmış 41 fonksiyon bulunur ({T:post-cat}). Her fonksiyon için birimleri ve "
              "açıklamalarıyla birlikte bir parametre formu gösterilir; yama, alan ve hücre bölgesi seçimleri vakanın "
              "kendi listelerinden yapılır. Formda fonksiyonun hangi alanlara ihtiyaç duyduğu ve ne ürettiği belirtilir; "
              "üretilecek sözlük girdisi çalıştırmadan önce önizlenebilir. Bir vakada aynı fonksiyon farklı "
              "parametrelerle birden çok kez tanımlanabilir. Fonksiyon listesi vaka klasöründe *.myfoam/post.json* "
              "dosyasında saklanır."),
        ("table", "Son işlem fonksiyonlarının grupları", [
            ["Grup", "Fonksiyonlar", "Çalıştırma"],
            ["Türetilmiş alanlar", "Büyüklük, bileşenler, gradyan, diverjans, girdaplılık, Q ve λ2 kriterleri, "
             "enstrofi, akış tipi, akım fonksiyonu, Courant, Peclet ve Mach sayıları, statik ve toplam basınç ile Cp, "
             "alan toplama ve çıkarma, ifadeyle alan, hücre merkezleri ve hacimleri, türbülans alanları, Reynolds "
             "gerilme tensörü", "postProcess; Peclet, Mach, türbülans alanları ve Reynolds gerilmesi: çözücü"],
            ["Duvar ve ısı büyüklükleri", "y+, duvar kayma gerilmesi, duvar ısı akısı, ısı taşınım katsayısı", "Çözücü"],
            ["Kuvvetler", "Kuvvet ve moment; Cd, Cl, Cm katsayıları", "Çözücü"],
            ["İntegraller ve istatistikler", "Yama ve hacim değerleri (debi, ortalama, integral, en küçük ve en "
             "büyük), iki yama arası basınç düşümü, konumlu en küçük ve en büyük değerler, alan istatistikleri, "
             "histogram, zaman ortalaması", "postProcess"],
            ["Örnekleme", "Prob noktaları, çizgiler boyunca örnekleme, yüzeyler (kesit, eş-değer yüzeyi, yama)",
             "postProcess"],
            ["Görselleştirme", "Akım çizgileri, eş-değer yüzeyi, kesit düzlemi", "postProcess"],
            ["Serbest fonksiyon", "Kurulu OpenFOAM'un yapılandırılmış fonksiyonlarından herhangi biri "
             "(*postProcess -func*)", "postProcess"],
        ], [3.6, 8.4, 4.0], "post-cat"),
        ("h2", "Çalıştırma ve çıktılar"),
        ("p", "Etkin fonksiyonlar tek bir iş olarak çalıştırılır. Türbülans ya da termofiziksel modele ihtiyaç duyan "
              "fonksiyonlar (y+, duvar kayma gerilmesi, kuvvetler gibi) çözücünün *-postProcess* kipinde, diğerleri "
              "*postProcess* aracıyla çalıştırılır. Program sözlükleri *system/myFoamPostSolver* ve "
              "*system/myFoamPost* dosyalarına yazar ve önce çözücü adımını yürütür; böylece bu adımda üretilen "
              "alanlar diğer fonksiyonlarda kullanılabilir. Zaman seçimi son zaman adımı, *Sonuçlar* panelinde seçili "
              "zaman, tek bir zaman, bütün zamanlar, bir zaman aralığı ya da bir zaman listesi olarak yapılır; 0 "
              "klasörünün dahil edilmesi ayrıca seçilir. Ayrıştırılmış vakalarda seçilen zamanlar yalnızca "
              "*processor* klasörlerinde bulunuyorsa fonksiyonlar paralel çalıştırılır ve yeni alanlar isteğe bağlı "
              "olarak *reconstructPar* ile birleştirilir. Fonksiyonlar *controlDict* dosyasına da eklenebilir; bu "
              "durumda sonraki çözümler sırasında çalışırlar."),
        ("p", "İş bittiğinde program ürettiği çıktıları toplar ve panelde listeler: zaman klasörlerine yazılan yeni "
              "hacim alanları (*Sonuçlar* panelinde görüntülenebilir), *postProcessing* klasöründeki tablolar (son ve "
              "ortalama değerleriyle; seçilen sütunlar panelde çizilir), prob ve çizgi örnekleri, VTK biçimindeki "
              "yüzeyler ve akım çizgileri (üç boyutlu görünümde açılır) ve histogramlar. Başarısız adımlar log "
              "satırlarıyla birlikte gösterilir ve *Teşhis* paneline aktarılabilir."),
        ("h2", "Ahmed gövdesi örneği", "post-ahmed"),
        ("p", "Ahmed gövdesi çözümü için panelde yedi fonksiyon tanımlanmıştır: y+; gövde ve zemin için duvar kayma "
              "gerilmesi; basınç katsayısı Cp (ρ∞ = 1,2 kg/m³, U∞ = 40 m/s, p∞ = 0); giriş ve çıkış yamalarındaki debi; "
              "gövdenin 0,2 m ve 0,5 m arkasından (x = 1,244 m ve x = 1,544 m) geçen iki düşey çizgi boyunca U ve p "
              "örneklemesi; simetri düzleminde kesit ve akım çizgileri. Fonksiyonlar son zaman adımı (t = 400) için tek "
              "bir işte çalıştırılmıştır. y+ ve duvar kayma gerilmesi *simpleFoam -postProcess* ile 8 s'de, diğer beş "
              "fonksiyon *postProcess* ile 28 s'de hesaplanmıştır; sonuçlar birleştirilmiş olduğundan iş seri olarak "
              "yürütülmüştür. {F:19-post}, panelin çıktı bölümünü ve *streamLine* fonksiyonunun ürettiği akım "
              "çizgilerini göstermektedir."),
        ("fig", "19-post.png", "Son İşlem Fonksiyonları panelinin çıktı bölümü: duvar kayma gerilmesi, debi ve gövdenin 0,2 m arkasındaki düşey çizgi boyunca U ve p; üç boyutlu görünümde akım çizgileri."),
        ("p", "Ölçülen y+ değerleri, ağ oluşturulduktan sonra yapılan tahminle uyumludur. Zeminde y+ 11 ile 48 "
              "arasında, alan ağırlıklı ortalaması 33'tür (tahmin 28,9) ve zemin alanının %84'ünde 30 ile 100 "
              "arasındadır. Gövdede y+ 10 ile 1000 arasına yayılmıştır; panelin gösterdiği yüz ortalaması 114, alan "
              "ağırlıklı ortalama 132'dir. Gövde yüzey alanının %23'ünde y+ 11–30, %29'unda 30–100, %37'sinde 100–300 "
              "aralığında, %11'inde ise 300'ün üzerindedir. 300'ü aşan alanın yarıdan fazlası gövdenin son 0,22 m'lik "
              "bölümünde (eğik yüz, yan yüzlerin arka ucu ve dik arka yüz) yer almaktadır."),
        ("p", "Giriş ve çıkış yamalarından geçen debiler −110,40 ve 110,40 m³/s'dir; işaret, akışın yüz normaline göre "
              "yönünü gösterir. Cp alanı *static(p)_coeff* adıyla zaman klasörüne yazılır ve *Sonuçlar* panelinde "
              "görüntülenebilir. Gövde üzerinde Cp −2,92 ile 1,03 arasındadır; durma noktasındaki değerin 1'i biraz "
              "aşması, referans basınç olarak çıkıştaki basıncın (p∞ = 0) alınmasından kaynaklanır, çünkü girişteki "
              "statik basınç bundan 30 m²/s² yüksektir. Gövdenin 0,2 m arkasındaki çizgide zeminden 0,066 ile 0,106 m "
              "yükseklikler arasında ters akış vardır (en küçük Ux = −4,2 m/s) ve hız 0,04 ile 0,20 m arasında 20 "
              "m/s'nin altındadır. 0,5 m arkada ters akış görülmez; hız zemine yakın bölgede 22 m/s'ye kadar düşmekte, "
              "0,12 m'nin üzerinde 30 m/s'yi aşmaktadır."),
        ("h2", "Sınırlamalar"),
        ("p", "Program, OpenFOAM'ın Windows derlemesinde güvenilir biçimde çalışmayan iki özelliği kullanmaz: "
              "düzenli ifade (regex) anahtarlı sözlük girdileri yerine yama ve alan adları tek tek yazılır, derlenen "
              "(coded) fonksiyon nesneleri ise üretilmez. Katalogda bulunmayan bir fonksiyon, *Serbest fonksiyon* "
              "seçeneğiyle OpenFOAM'ın yapılandırılmış fonksiyonları arasından adı ve argümanlarıyla çalıştırılabilir; "
              "bu durumda parametrelerin doğruluğu kullanıcıya aittir."),

        ("h1", "Hataların incelenmesi", "diag"),
        ("p", "Bir iş başarısız olduğunda myFoam ilgili log dosyasını okur ve *Teşhis* panelinde sorunun nedenini "
              "açıklar. Açıklamada sorunun bulunduğu dosya, sözlük yolu, dosyadaki ve logdaki satır numarası ve varsa "
              "yama ya da alan adı yer alır; nedeni bilinen durumlarda bir düzeltme önerilir ve tek bir komutla "
              "uygulanabilir. *Ön kontrol*, aynı türden sorunların bir bölümünü çözücü çalıştırılmadan önce yakalar."),
        ("fig", "09-diagnostics.png", "Teşhis paneli: Ahmed gövdesi örneğinde *decomposePar* hatasının açıklaması, "
                                      "önerilen düzeltmeler ve ön kontrol notları."),
        ("p", "{F:09-diagnostics}, Ahmed gövdesi örneğinde (Bölüm {S:ahmed-run}) *decomposePar* adımının başarısız "
              "olmasından sonra alınmıştır. OpenFOAM log dosyasında yalnızca bir listenin boyutunun beklenenden farklı "
              "olduğunu bildirmiştir. Teşhis paneli bu iletiyi; alanın adı (p), dosya (*0/p*), sözlük yolu "
              "(*internalField*), dosyadaki satır (21) ve logdaki satır (151) bilgileriyle birlikte, alanın 844 822 "
              "değer içerdiğini, hesaplama ağının ise 842 340 hücreden oluştuğunu belirten bir açıklamaya "
              "dönüştürmüştür. Açıklamada olası neden (alanın başka bir hesaplama ağı için yazılmış olması) ve iki "
              "çözüm yolu verilmiştir: iç alanı uniform bir değerle yeniden oluşturmak ya da *mapFields* ile eski "
              "çözümü yeni ağa aktarmak."),
        ("p", "*İç alanı uniform değere çevir* düzeltmesi, alanın sabit değerli sınırlarından birindeki uniform değeri, "
              "böyle bir sınır yoksa sıfırı iç alana yazar ve dosyanın önceki hâlini yedekler. Aynı işlem *Başlangıç* "
              "panelinde, hücre değerleri liste olarak yazılmış her alanın yanında bulunan *Uniform yap* düğmesiyle "
              "de yapılabilir. Örnekte U için girişteki (40, 0, 0) m/s, p için çıkıştaki 0 değeri kullanılmış ve iş "
              "yeniden başlatılmıştır. Aynı paneldeki ön kontrol bölümü, *snappyHexMesh*'in yazdığı yardımcı "
              "alanlarda (*nSurfaceLayers*, *thickness*, *thicknessFraction*) hesaplama ağında bulunmayan bir yama "
              "için tanımlanmış girdileri bilgi düzeyinde listelemiştir; bu girdiler çözümü etkilemez."),
        ("p", "Log çözümlemesinin kapsadığı başlıca durumlar şunlardır: eksik sözlük girdileri ve ayrıklaştırma "
              "şemaları, tanımlanmamış ya da geçersiz sınır koşulları, kısıt tipi uyumsuzlukları, tanınmayan model "
              "adları (geçerli seçeneklerin listesiyle birlikte), basınç referansı, eksik dosyalar, başka bir hesaplama "
              "ağına ait alan dosyaları, sözdizimi ve boyut hataları, paralel çalıştırma, hesaplama ağı üretimi, "
              "fonksiyon nesneleri ve termofiziksel modeller. Iraksayan çözümlerde artıkların hızla büyüdüğü ya da "
              "Courant sayısının yükseldiği bölgenin konumu üç boyutlu görünümde işaretlenir."),

        ("h1", "6. Katı–akışkan eşlenik ısı transferi"),
        ("p", "Eşlenik ısı transferi (CHT) problemlerinde akışkan bölgelerdeki taşınımla katı bölgelerdeki iletim aynı "
              "anda çözülür; örnekler arasında elektronik soğutma, ısı değiştiricileri ve cidar ısıl yüklemeleri sayılabilir. "
              "OpenFOAM bu problemler için kararlı durumda *chtMultiRegionSimpleFoam*, zamana bağlı durumda "
              "*chtMultiRegionFoam* çözücülerini sağlar. Bu çözücülerde her bölgenin kendi hesaplama ağı, alanları "
              "(*0/<bölge>*), fiziksel özellikleri (*constant/<bölge>*) ve sayısal ayarları (*system/<bölge>*) bulunur; "
              "bölgelerin türleri *constant/regionProperties* dosyasında listelenir. Bölgelerin temas ettiği yüzeylerde "
              "sıcaklık ve ısı akısının sürekliliği *turbulentTemperatureRadCoupledMixed* sınır koşuluyla sağlanır."),
        ("h2", "6.1 Bölgelerin tanımlanması", "cht-regions"),
        ("p", "Yeni bir CHT vakası, *Yeni vaka* sihirbazında bu iki çözücüden biri seçilerek oluşturulur. Sihirbazda her "
              "bölgenin adı, türü (akışkan ya da katı), malzemesi ve katı bölgeler için hacimsel ısı üretimi girilir. "
              "Program bölgelerin özellik ve ayar dosyalarını oluşturur ve vakayı *Çok Bölge (CHT)* panelinde açar. "
              "Hesaplama ağı önce tek parça olarak üretilir; her bölge bu ağda bir hücre bölgesine (*cellZone*) karşılık "
              "gelmelidir. Hücre bölgeleri üç yoldan elde edilebilir:"),
        ("steps", [
            "*blockMesh* ile oluşturulan bir ağda kutu, silindir gibi seçimlerle (*topoSet*). Sihirbazın *Kanal mesh'i "
            "+ katı bloklar* seçeneği, dikdörtgen bir kanal ve içindeki kutu biçimli katı bölgeler için bunu hazır yazar.",
            "*snappyHexMesh* ile, her bölgenin içinde bir nokta verilerek (*locationsInMesh*). Katı parçaların ve akış "
            "hacminin yüzeyleri bölgeleri birbirinden ayırır.",
            "Hücre bölgeleri tanımlı olarak içe aktarılan bir ağ ile (örneğin Fluent veya STAR-CCM+ ağları).",
        ]),
        ("p", "Bölgelerin geometrisi *CAD* panelinde hazırlanıyorsa ikinci yolun bütün adımları *Çok bölgeli olarak dışa "
              "aktar* komutuyla kendiliğinden yapılır (Bölüm {S:cad-regions}): yüzey, bölge listesi ve bölge noktaları "
              "modelden üretilir, tek bölgeli bir vaka da bu sırada çok bölgeli vakaya dönüştürülebilir."),
        ("p", "Hiçbir hücre bölgesine girmeyen hücreler, seçilen bir akışkan bölgeye katılır. *Bölgelere ayır* komutu "
              "*splitMeshRegions* aracını çalıştırır, her bölgenin ağını ayrı olarak yazar, bölge alanlarını oluşturur ve "
              "bölgeler arasındaki yamaları (*<a>_to_<b>*) ısıl olarak bağlar. Üst çubuktaki *Bölge* seçimi, *Fizik*, "
              "*Sınır Koşulları*, *Başlangıç*, *Şemalar* ve *Çözüm Ayarları* panellerinin hangi bölgenin dosyalarını "
              "gösterdiğini belirler. Katı bölgelerde dış yüzeyler yalıtılmış, sabit sıcaklıklı, ısı akısı verilmiş ya da "
              "dış taşınımlı olarak tanımlanabilir; arayüzlere temas direnci eklenebilir."),
        ("h2", "Örnek: kanal içinde ısıtılan alüminyum blok", "cht-example"),
        ("p", "Örnek vakada 0,2 m uzunluğunda, 0,04 m yüksekliğinde ve 0,02 m genişliğinde bir hava kanalının tabanında "
              "0,03 × 0,01 × 0,02 m boyutlarında bir alüminyum blok bulunmaktadır. Blokta 1 W ısı üretilmekte, hava kanala "
              "1 m/s hız ve 300 K sıcaklıkla girmektedir. Hidrolik çapa dayalı Reynolds sayısı yaklaşık 1700 olduğundan "
              "akış laminer kabul edilmiştir. Kanalın duvarları ve bloğun dış yüzeyleri yalıtılmıştır; ısı yalnızca "
              "blok–hava arayüzünden havaya geçebilir. Vaka, sihirbazın kanal ve katı blok seçeneğiyle oluşturulmuştur; parametreleri {T:cht'da} "
              "verilmiştir."),
        ("table", "Isıtılan blok örneğinin parametreleri", [
            ["Parametre", "Değer"],
            ["Çözücü", "chtMultiRegionSimpleFoam (laminer)"],
            ["Bölgeler", "hava (akışkan), blok (katı, alüminyum)"],
            ["Hücre sayısı (toplam / blok)", "20 000 / 750"],
            ["Giriş hızı ve sıcaklığı", "1 m/s, 300 K"],
            ["Isı üretimi", "1 W"],
            ["Alüminyumun ısıl iletkenliği", "205 W/(m·K)"],
            ["İterasyon sayısı / çözüm süresi", "2000 / yaklaşık 5 dakika"],
        ], [7.5, 8.5], "cht"),
        ("fig", "11-cht.png", "Isıtılan blok örneği: katı ve akışkan bölgelerinde ortak renk ölçeğiyle sıcaklık "
                              "dağılımı (z = 0,01 m kesiti) ve bölge sıcaklık özeti."),
        ("p", "Çözüm sonunda blok sıcaklığı 375,3–375,4 K aralığındadır; alüminyumun yüksek ısıl iletkenliği nedeniyle "
              "blok içindeki sıcaklık farkı 0,1 K'nin altında kalmıştır. Son 1000 iterasyonda blok sıcaklığındaki değişim "
              "0,2 K'dir. 1 W'lık ısı, kütle debisi yaklaşık 9,3 × 10⁻⁴ kg/s olan havanın ortalama sıcaklığını yaklaşık "
              "1,1 K yükseltir; {F:11-cht'da} bloğun arkasındaki sıcak iz bölgesi açıkça görülmektedir. Blok ile hava "
              "arasındaki 75 K'lik sıcaklık farkı, yaklaşık 10⁻³ m²'lik arayüz alanı üzerinden 13 W/(m²·K) mertebesinde "
              "bir ortalama ısı taşınım katsayısına karşılık gelir. Bu örnek, iş akışını göstermek amacıyla kaba bir ağla "
              "hazırlanmıştır; mühendislik amaçlı bir çalışmada ağ bağımsızlığı incelenmelidir."),
        ("p", "OpenFOAM'ın kendi CHT örnekleri (*Vaka → Tutorial*, örneğin *multiRegionHeater*) de kullanılabilir. Bu "
              "örneklerin hazırlık betiği (*Allrun.pre*) *Çalıştır* panelinde ilk adım olarak önerilir."),
        ("h2", "6.3 Sonuçların değerlendirilmesi: enerji dengesi, ısı taşınım katsayısı ve sıcak nokta"),
        ("p", "Çok bölgeli vakalarda *Sonuçlar* panelinde *Isı dengesi ve bölge sıcaklıkları* bölümü bulunur. *Hesapla* "
              "komutu, seçili zaman adımında yazılmış alanlardan ve çözücüyü yeniden çalıştırmadan üç tür bilgi üretir "
              "({F:16-cht-balance}). Birincisi bütün vakanın enerji dengesidir: katılardaki ısı kaynakları, giriş ve çıkışlardan "
              "taşınan entalpi akısı, dış duvarlardan geçen ısı ve zamana bağlı çözümlerde bölgelerde depolanan ısı "
              "toplanır. Giren ve çıkan ısı arasındaki fark %2'yi aşarsa çözümün yakınsamamış olabileceği belirtilir. "
              "İkincisi her duvar ve arayüz için geçen ısı, ortalama ve en büyük ısı akısı, ortalama ve en büyük duvar "
              "sıcaklığı ile akışkan tarafındaki ısı taşınım katsayısı h ve Nusselt sayısı Nu'dur:"),
        ("p", "h = q_taş / (T_w − T_ref),     Nu = h·L / k(T_ref)"),
        ("p", "Burada q_taş yalnızca taşınımla geçen ortalama ısı akısı, T_w ortalama duvar sıcaklığı, T_ref referans "
              "sıcaklık, L karakteristik uzunluk ve k akışkanın ısıl iletkenliğidir. T_ref varsayılan olarak girişteki "
              "akışkanın kütle debisi ağırlıklı sıcaklığı, L ise giriş kesitinin hidrolik çapı alınır; her ikisi de "
              "değiştirilebilir. Arayüzden geçen ısı iki bölgenin tarafından ayrı ayrı hesaplanır ve aradaki fark, "
              "bölgeler arası bağlantının yakınsama ölçütü olarak gösterilir. Üçüncüsü bölge sıcaklıklarıdır: her bölge "
              "için en küçük, en büyük ve hacim ağırlıklı ortalama sıcaklık listelenir; *En sıcak nokta* düğmesi en "
              "sıcak hücreyi üç boyutlu görünümde işaretler. *Isı akısına göre renklendir* komutu duvar ısı akısını bir "
              "alan olarak yazar ve yüzeyleri bu alana göre renklendirir."),
        ("fig", "16-cht-balance.png", "Isıtılan blok örneğinde enerji dengesi, arayüz ve duvar ısı akıları, ısı taşınım "
                                      "katsayısı ve bölge sıcaklıkları; üç boyutlu görünümde arayüzdeki ısı akısı ve en "
                                      "sıcak nokta."),
        ("p", "Bölüm {S:cht-example'da}ki örnek için 2000 iterasyon sonunda arayüzden geçen ısı, katı tarafında 1,000 W, akışkan "
              "tarafında 1,001 W olarak hesaplanmıştır; fark %0,08'dir. Ortalama arayüz ısı akısı 1001 W/m²'dir; en "
              "büyük değer (1883 W/m²) soğuk havanın çarptığı akış yukarı yüzdedir. Ortalama arayüz sıcaklığı 375,39 K "
              "ve T_ref = 300 K ile ısı taşınım katsayısı 13,28 W/(m²·K), L = 0,02667 m ve k = 0,02609 W/(m·K) ile "
              "Nusselt sayısı 13,57 bulunmuştur; Bölüm {S:cht-example'da}ki kaba tahminle uyumludur. En sıcak nokta 375,41 K "
              "(102,3 °C) ile bloğun yalıtılmış tabanında, akış aşağı kenara yakın bir hücrededir."),
        ("p", "Buna karşın enerji dengesinde %−3,7'lik bir fark bulunmuş ve program çözümün yakınsamamış olabileceği "
              "uyarısını vermiştir. Çıkıştan taşınan entalpi akısı (kütle debisi 9,29 × 10⁻⁴ kg/s, çıkıştaki ortalama "
              "sıcaklık 301,09 K) 1,038 W olup bloğun ürettiği 1 W'tan büyüktür. Arayüzdeki fark küçük olduğundan "
              "dengesizlik akışkan bölgenin enerji denkleminden kaynaklanmaktadır. Çözüm 4000 iterasyona "
              "uzatıldığında blok sıcaklığı 375,4 K'de, ısı taşınım katsayısı 13,28 W/(m²·K)'de kalmış, ancak enerji "
              "dengesindeki fark %−8,5'e yükselmiştir. Artıkların 10⁻³ (h) ve 2 × 10⁻² (p_rgh) düzeyinde "
              "durağanlaşmasıyla birlikte bu davranış, bloğun arkasındaki ısıl izde kararlı çözücünün bastıramadığı "
              "zamana bağlı yapılara işaret etmektedir. Bu durumda blok sıcaklığı gibi katıya ait büyüklükler "
              "kullanılabilir; çıkış sıcaklığı gibi akışkana ait büyüklükler için çözüm *chtMultiRegionFoam* ile zamana "
              "bağlı olarak yürütülmeli ve sonuçların zaman ortalaması alınmalıdır."),
        ("h2", "6.4 Isıl ışınım"),
        ("p", "Doğal taşınımın zayıf olduğu ya da yüzey sıcaklıklarının yüksek olduğu problemlerde ısının önemli bir "
              "bölümü ışınımla aktarılabilir. *Çok Bölge (CHT)* panelindeki *Isıl ışınım* bölümünde her akışkan bölge "
              "için ışınım modeli (*fvDOM* ya da *P1*), soğurma katsayısı, fvDOM için yön sayısı ve ışınımın kaç "
              "iterasyonda bir çözüleceği seçilir. fvDOM ışınım şiddetini üç boyutta 4·nPhi·nTheta yönde çözer ve hava "
              "gibi saydam ortamlar için önerilir; P1 tek bir alan çözdüğünden yalnızca soğurucu (optik olarak kalın) "
              "ortamlarda güvenilirdir. Işınım yalnızca akışkan bölgelerde çözülür; katılar opak kabul edilir ve yüzey "
              "yayıcılıklarıyla hesaba katılır. Her duvar ve arayüz için yayıcılık ε ayrı ayrı girilir; arayüzlerde "
              "varsayılan değer katının malzemesinden alınır ve yüzey listesinden (örneğin parlak alüminyum 0,05, "
              "eloksallı alüminyum 0,8, mat siyah boya 0,95) seçilebilir. Giriş ve çıkış açıklıkları kara cisim kabul "
              "edilir. *Uygula* komutu *radiationProperties* ve *boundaryRadiationProperties* sözlüklerini, *G*, "
              "*IDefault* ve *qr* alanlarını ve arayüz koşullarındaki ışınım girdilerini yazar."),
        ("p", "Örnek, blok yüzeyi eloksallı alüminyum (ε = 0,8) ve kanal duvarları ε = 0,9 alınarak fvDOM modeliyle "
              "(nPhi = nTheta = 2, yani 16 yön; her iterasyonda çözüm) yeniden çözülmüştür. Sonuçlar {T:rad'da} "
              "ışınımsız çözümle karşılaştırılmıştır. Arayüzden geçen 1 W'ın 0,30 W'ı ışınımla, 0,70 W'ı taşınımla "
              "aktarılmış ve bloğun en yüksek sıcaklığı 375,4 K'den 353,3 K'e, yani 22 K düşmüştür. Kanal duvarları "
              "yalıtılmış (*zeroGradient*) olduğundan bu duvarlara düşen ışınım enerjisi modelden çıkar; program bu "
              "durumu ışınım bölümünde uyarı olarak belirtir ve enerji dengesinde duvarlardan çıkan ısı olarak gösterir "
              "(net 0,29 W). Işınımlı çözümde enerji dengesindeki fark %1,8 ile %2'lik sınırın altında kalmıştır. "
              "Gerçek bir uygulamada kanal duvarlarının sıcaklığı ya da dış ortamla ısı alışverişi tanımlanmalıdır."),
        ("table", "Işınımın ısıtılan blok örneğine etkisi (2000 iterasyon)", [
            ["Büyüklük", "Işınımsız", "fvDOM, ε = 0,8"],
            ["Bloğun en yüksek sıcaklığı [K]", "375,41", "353,29"],
            ["Arayüzden geçen ısı, taşınım / ışınım [W]", "1,00 / 0", "0,70 / 0,30"],
            ["Çıkıştan taşınan entalpi akısı [W]", "1,038", "0,685"],
            ["Duvarlardan çıkan net ışınım [W]", "0", "0,29"],
            ["Isı taşınım katsayısı h [W/(m²·K)]", "13,28", "13,20"],
            ["Nusselt sayısı", "13,57", "13,49"],
            ["Enerji dengesindeki fark", "%−3,7", "%1,8"],
        ], [8.4, 3.6, 4.0], "rad"),

        ("h1", "7. Hazır başlangıç vakaları ve gelişmiş fizik modelleri"),
        ("p", "Hareketli mesh, Lagrange parçacıkları, yanma, kavitasyon ve faz değişimi gibi modeller, OpenFOAM'da "
              "birden fazla sözlüğün birbiriyle tutarlı biçimde düzenlenmesini gerektirir. myFoam bu modeller için iki "
              "yol sunar: kurulumu tamamlanmış ve parametreleri değiştirilebilen başlangıç vakaları ile *Fizik & Model* "
              "panelinde her model için ayrı ayar bölümleri."),
        ("h2", "7.1 Hazır başlangıç vakaları"),
        ("p", "*Yeni vaka* penceresinin *Hazır başlangıç vakaları* sekmesi, {T:starters'da}ki sekiz vakayı kategorilere "
              "ayrılmış kartlar hâlinde listeler ({F:12-starters}). Bir kart seçildiğinde vakanın parametreleri, birimleri ve "
              "açıklamalarıyla birlikte bir formda gösterilir; örneğin karıştırıcı için devir hızı, kanat sayısı, tank "
              "perdesi sayısı, kinematik viskozite ve benzetimin kaç tur süreceği girilir. Parametreler yalnızca "
              "başlangıç değerlerini değil, geometriyi ve fiziksel modeli de belirler. *Oluştur* komutu hesaplama "
              "ağını, alanları ve sözlükleri yazar, vakaya ilişkin notları ve çalıştırılacak adımların listesini "
              "gösterir; *Çalıştır* bu adımları tek bir iş olarak başlatır."),
        ("table", "Hazır başlangıç vakaları", [
            ["Vaka", "Çözücü", "İncelenen olay"],
            ["Karıştırma tankı (kayan mesh)", "pimpleFoam", "AMI arayüzünde dönen kanatlı rotor"],
            ["Salınan silindir", "pimpleFoam", "Mesh deformasyonu (displacementLaplacian)"],
            ["Bindirmeli mesh (overset) silindiri", "overPimpleDyMFoam", "Arka plan ağı üzerinde hareket eden ayrı ağ"],
            ["Yaylı silindir", "pimpleFoam", "Girdap kaynaklı titreşim, 6 serbestlik dereceli katı cisim"],
            ["Parçacıklı kanal akışı", "MPPICFoam", "Lagrange parçacıkları, iki yönlü etkileşim"],
            ["Metan–hava karşıt akış alevi", "reactingFoam", "Laminer difüzyon alevi, tek adımlı kimya"],
            ["Kavitasyonlu venturi", "interPhaseChangeFoam", "Boğazda buharlaşma (Schnerr–Sauer, Kunz, Merkle)"],
            ["Soğuk duvarda yoğuşma", "interCondensating​EvaporatingFoam", "Doyma sıcaklığının altındaki duvarda "
             "sıvı film oluşumu"],
        ], [4.8, 4.9, 6.3], "starters"),
        ("fig", "12-starters.png", "*Yeni vaka* penceresinde hazır başlangıç vakaları ve seçilen karıştırıcı vakasının "
                                   "parametreleri."),
        ("h2", "7.2 Hareketli mesh"),
        ("p", "*Fizik & Model* panelindeki *Hareketli mesh* bölümünde hareket türü seçilir: sabit, katı cisim hareketi, "
              "bindirmeli (overset), deforme olan ya da 6 serbestlik dereceli mesh. Katı cisim hareketi bir hücre "
              "bölgesine ya da bütün ağa uygulanabilir; dönme, açısal salınım, doğrusal salınım ve öteleme hareketleri "
              "merkez, eksen, devir hızı, genlik ve frekans değerleriyle tanımlanır. Dönen bölge ile sabit bölge "
              "arasındaki kayan arayüzler (AMI çiftleri) listelenir; dönen bir bölgenin AMI arayüzü yoksa uyarı "
              "verilir. *3B'de göster* komutu hareket eden bölgeyi ve ekseni üç boyutlu görünümde gösterir. *Sonuçlar* "
              "panelinde her zaman adımında ağın hareket etmiş konumu okunur."),
        ("p", "Karıştırıcı başlangıç vakasında dört kanatlı rotor 60 dev/dk (ω = 6,283 rad/s) ile dönmekte, rotor "
              "bölgesi tanktan bir çift *cyclicAMI* yamasıyla ayrılmaktadır. 3070 hücreli iki boyutlu ağda kinematik "
              "viskozite 10⁻⁵ m²/s, kanat ucu hızı 0,314 m/s ve rotor çapına dayalı Reynolds sayısı yaklaşık "
              "3,1 × 10³'tür. *pimpleFoam* ile iki tur süren çözüm yaklaşık 48 saniyede tamamlanmıştır."),
        ("h2", "7.3 Parçacık, yanma, kavitasyon ve faz değişimi"),
        ("p", "Lagrange parçacık, yanma, kavitasyon ve faz değişimi çözücüleri seçildiğinde *Fizik & Model* panelinde "
              "genel türbülans ve termofiziksel özellik bölümlerinin yerine bu modellere özgü bölümler görüntülenir: "
              "parçacık bulutu (enjeksiyon, boyut dağılımı, duvarla etkileşim) ve sürekli faz; yanma modeli ve reaksiyon "
              "katsayıları; kavitasyon modeli ve buhar basıncı; faz değişimi için doyma sıcaklığı ya da basıncı ve "
              "model. Her yazma işleminden önce ilgili dosyaların yedeği alınır."),
        ("p", "Parçacıklı kanal başlangıç vakasında hava kanala 2 m/s hızla girmekte; girişten saniyede 0,5 g kütle "
              "debisiyle, ortalama çapı 100 µm (standart sapma çapın %10'u) ve yoğunluğu 2500 kg/m³ olan katı "
              "parçacıklar püskürtülmektedir. Parçacıklar saniyede 5000 parselle temsil edilmiştir. 500 hücreli ağda "
              "*MPPICFoam* ile 0,2 s süren çözüm yaklaşık 20 saniyede tamamlanmıştır. Son zaman adımında kanalda 578 "
              "parsel bulunmaktadır; parsel çapları 72–125 µm aralığında, ortalama 99,9 µm'dir. Parçacık hızlarının "
              "ortalaması 1,69 m/s, en büyüğü 2,06 m/s'dir. Yerçekimi nedeniyle parçacıklar akış yönünde ilerledikçe "
              "kanal tabanına doğru çökmektedir ({F:13-particles}). *Sonuçlar* panelindeki *Parçacıklar* bölümünde bulut "
              "seçilir, parçacıklar çapa, hıza ya da herhangi bir bulut alanına göre renklendirilir ve nokta boyutu "
              "değiştirilir; parsel sayısı ile çap ve hız istatistikleri aynı bölümde verilir."),
        ("fig", "13-particles.png", "Parçacıklı kanal akışı: çapa göre renklendirilmiş parseller (t = 0,2 s) ve "
                                    "*Parçacıklar* bölümündeki istatistikler."),

        ("h1", "Parametrik çalışma ve mesh bağımsızlığı", "study"),
        ("h2", "8.1 Parametrik çalışma ve vaka karşılaştırma"),
        ("p", "*Parametrik Çalışma* paneli, bir vakanın parametreleri değiştirilmiş kopyalarını (varyantlarını) "
              "oluşturur, çalıştırır ve sonuçlarını bir tabloda toplar. Değiştirilebilecek parametreler; sınır koşulu "
              "değerleri, viskozite, CHT vakalarında ısı gücü, blockMesh hücre sayısı çarpanı, herhangi bir sözlük "
              "girdisi ve vakaya gönderilmiş bir CAD modelinin adlı parametreleridir. CAD parametresi seçildiğinde "
              "tarayıcı her değer birleşimi için CAD geometrisini (varsa 2B dilimi ve bölge gövdeleriyle birlikte) "
              "yeniden üretir; sunucu her varyantta arka plan kutusunu ve *snappyHexMesh* kutu bölgelerini aynı hücre "
              "boyutuyla yeni yüzeye uydurur, *locationInMesh* noktasını yeniden bulur ve ağı kurduktan sonra çözücüyü "
              "çalıştırır. Değerler tam faktöriyel (bütün kombinasyonlar) ya da tek tek (her seferinde bir parametre) "
              "düzende birleştirilir. Varyantlar vaka klasörünün yanında *<vaka>_study* klasöründe ayrı vakalar olarak "
              "oluşturulur; temel vakaya yazılmaz. Varyantlar sırayla ya da belirli sayıda eş zamanlı olarak, isteğe "
              "bağlı olarak MPI ile paralel çalıştırılır. Her varyant için artıklar ve yakınsama kararı, mühendislik "
              "özeti, fonksiyon nesnelerinin son değerleri, alanların en küçük ve en büyük değerleri, seçilen "
              "noktalardaki değerler, hücre sayısı ve çözüm süresi toplanır. Sonuçlar sıralanabilir bir tabloda "
              "gösterilir, CSV olarak kaydedilebilir ve parametreye karşı çizilebilir."),
        ("p", "*Karşılaştır* paneli iki ila dört vakayı (örneğin bir çalışmanın varyantlarını) yan yana getirir: artık "
              "geçmişleri aynı grafikte çizilir, mühendislik özetleri ilk vakaya göre yüzde farklarıyla listelenir, bir "
              "çizgi boyunca alan değerleri karşılaştırılır ve aynı ağı kullanan vakalar için fark alanının "
              "istatistikleri hesaplanır."),
        ("h2", "8.2 Izgara yakınsama indeksi"),
        ("p", "Çözümün hesaplama ağına bağlı belirsizliği, *Mesh bağımsızlığı* çalışmasında Roache (1994) tarafından "
              "önerilen ve Celik vd. (2008) tarafından bir uygulama yöntemi olarak tanımlanan ızgara yakınsama indeksi "
              "(GCI) ile tahmin edilir. Program, temel vakanın ağından sabit bir inceltme oranıyla (r ≥ 1,3) 3–5 ağ "
              "üretir; blockMesh ağlarında yön başına hücre sayıları ölçeklenir ve kademelendirme korunur, "
              "snappyHexMesh ağlarında arka plan ağı ölçeklenir. İzlenen bir φ büyüklüğü için en ince üç ağın "
              "sonuçlarından aşağıdaki değerler hesaplanır (1 en ince ağı gösterir):"),
        ("steps", [
            "Temsilî hücre boyutu h = (V/N)^(1/3), iki boyutlu ağlarda h = (A/N)^(1/2); inceltme oranları r₂₁ = h₂/h₁ "
            "ve r₃₂ = h₃/h₂.",
            "Farklar ε₂₁ = φ₂ − φ₁ ve ε₃₂ = φ₃ − φ₂; R = ε₂₁/ε₃₂ oranı 0 ile 1 arasındaysa yakınsama monotondur, "
            "negatifse salınımlıdır.",
            "Görünür mertebe p = |ln|ε₃₂/ε₂₁| + q(p)| / ln r₂₁, burada q(p) = ln[(r₂₁ᵖ − s)/(r₃₂ᵖ − s)] ve "
            "s = işaret(ε₃₂/ε₂₁); denklem sabit nokta yinelemesiyle çözülür.",
            "Richardson ekstrapolasyonu φ_ext = (r₂₁ᵖ·φ₁ − φ₂)/(r₂₁ᵖ − 1), yaklaşık bağıl hata "
            "e_a = |(φ₁ − φ₂)/φ₁| ve ekstrapole bağıl hata e_ext = |(φ_ext − φ₁)/φ_ext|.",
            "İnce ağın ızgara yakınsama indeksi GCI_ince = 1,25·e_a/(r₂₁ᵖ − 1). GCI₃₂/(r₂₁ᵖ·GCI₂₁) oranı 1'e "
            "yakınsa çözümler asimptotik bölgededir.",
        ]),
        ("p", "Sonuç sade bir dille de özetlenir: GCI değeri büyüklüğün sayısal belirsizliği olarak (örneğin ±0,0015) "
              "ifade edilir; yakınsama salınımlı ya da ıraksaksa veya çözümler asimptotik bölgede değilse bu durum "
              "belirtilir ve daha ince ağlar önerilir. Kesintiye uğrayan bir çalışma *Devam et* komutuyla kaldığı "
              "yerden sürdürülebilir."),
        ("h2", "8.3 Örnek: kapak sürüklemeli kavite"),
        ("p", "Yöntem, Re = 100 kapak sürüklemeli kavite akışına (*icoFoam*, 64 × 64 hücreli temel ağ, ikinci "
              "mertebeden ayrıklaştırma) uygulanmıştır. 1,5 inceltme oranıyla 96 × 96 (9216 hücre), 64 × 64 (4096 "
              "hücre) ve 43 × 43 (1849 hücre) ağlar üretilmiş ve üç varyant eş zamanlı olarak çözülmüştür; çözüm "
              "süreleri sırasıyla 226, 103 ve 61 s'dir. İzlenen büyüklükler, düşey merkez çizgisinde y = 0,4531 "
              "noktasındaki yatay hız U_x ve yatay merkez çizgisinde x = 0,2344 noktasındaki düşey hız U_y'dir. Noktasal "
              "değerler, en yakın hücre merkezlerine en küçük kareler yöntemiyle uydurulan ikinci mertebeden bir "
              "fonksiyondan okunur; böylece farklı ağlarda tam olarak aynı noktanın değerleri karşılaştırılır. Sonuçlar "
              "{T:gci'da} ve {F:14-gci'da} verilmiştir."),
        ("table", "Kavite akışında mesh bağımsızlığı sonuçları (Re = 100)", [
            ["Büyüklük", "U_x (x = 0,5; y = 0,4531)", "U_y (x = 0,2344; y = 0,5)"],
            ["φ₁ / φ₂ / φ₃", "−0,21300 / −0,21172 / −0,20914", "0,17886 / 0,17789 / 0,17552"],
            ["Yakınsama türü (R)", "Monoton (0,496)", "Monoton (0,408)"],
            ["Görünür mertebe p", "1,795", "2,286"],
            ["φ_ext", "−0,21420", "0,17949"],
            ["e_a (ağ 1–2)", "%0,60", "%0,54"],
            ["e_ext (ağ 1–2)", "%0,56", "%0,35"],
            ["GCI_ince", "%0,70 (±0,0015)", "%0,44 (±0,0008)"],
            ["Asimptotik oran", "1,006", "1,005"],
        ], [4.6, 5.7, 5.7], "gci"),
        ("fig", "14-gci.png", "*Parametrik Çalışma* panelinde mesh bağımsızlığı: üç ağın sonuçları, GCI hesabı, karar "
                              "metni ve φ(h) grafiği."),
        ("p", "Her iki büyüklükte yakınsama monotondur ve görünür mertebe, kullanılan ikinci mertebeden şemalarla "
              "uyumlu olarak 1,8–2,3 aralığındadır. İnce ağın GCI değeri U_x için %0,70, U_y için %0,44'tür. Asimptotik "
              "oranların 1'e yakın olması (1,006 ve 1,005), çözümlerin asimptotik bölgede olduğunu gösterir. Program bu "
              "sonuçlardan ince ağın yeterli olduğu kararını vermiştir."),

        ("h1", "Doğrulama vakaları", "validation"),
        ("p", "*Doğrulama Vakaları* paneli, çözüm zincirinin (hesaplama ağı, sınır koşulları, çözücü ve son işlem) "
              "doğru çalıştığını yayımlanmış verilerle denetlemek için yedi kıyaslama vakası içerir. Panel bir vaka "
              "açmadan kullanılır: *Yeni vaka oluştur ve çalıştır* komutu vakayı kurar, çözer ve sonuçları kaynakta "
              "verilen değerlerle karşılaştırır. Her ölçüt için myFoam değeri, referans değeri, hata ve tolerans "
              "listelenir, genel karar (geçti, uyarı ya da kaldı) verilir ve referans veriler kesikli çizgiyle myFoam "
              "sonuçlarıyla aynı grafikte çizilir ({F:15-validation}). *Yeniden değerlendir* komutu çözümü tekrarlamadan "
              "karşılaştırmayı yeniler; değerlendirme vaka klasöründeki *.myfoam/validation.json* dosyasına yazılır."),
        ("p", "Vakalar ve kaynakları şunlardır: kapak sürüklemeli kavite, Re = 100 ve Re = 1000 (Ghia vd., 1982); iki "
              "paralel levha arasında tam gelişmiş laminer akış (düzlem Poiseuille akışı, analitik çözüm); düz levha "
              "sınır tabakası (Blasius benzerlik çözümü; Schlichting ve Gersten, 2017); Re = 100'de silindir "
              "etrafında periyodik girdap kopması (Strouhal sayısı için Williamson, 1996; sürükleme katsayısı için "
              "Park vd., 1998); türbülanslı geriye dönük basamak akışı (Driver ve Seegmiller, 1985) ve iki katmanlı "
              "kompozit duvarda bir boyutlu ısı iletimi (CHT, seri ısıl dirençlerle analitik çözüm). {T:validation'da} bu "
              "kılavuz için yürütülen çözümlerin sonuçları verilmiştir. Vakalar aynı bilgisayarda eş zamanlı olarak ve "
              "her biri tek işlemcide çözülmüştür; çözüm süreleri 4 s (Poiseuille) ile 1244 s (silindir) arasındadır."),
        ("table", "Doğrulama vakalarının sonuçları", [
            ["Vaka", "Hücre", "Ölçüt", "Sapma", "Tolerans"],
            ["Kavite, Re = 100", "4096", "u(y), v(x): en büyük |Δ|/U", "0,0034; 0,0087", "0,02"],
            ["Kavite, Re = 1000", "16 384", "u(y), v(x): en büyük |Δ|/U", "0,0055; 0,0105", "0,03"],
            ["Düzlem Poiseuille", "3000", "dp/dx; u_maks/U_ort", "%0,22; %0,11", "%1"],
            ["Blasius levhası", "7200", "Cf, x/L = 0,1–0,9 (ortalama)", "%0,46", "%3"],
            ["Silindir, Re = 100", "14 432", "St; ortalama C_D", "%0,25; %2,3", "%3; %5"],
            ["Geriye dönük basamak", "16 320", "x_r/h", "%2,6", "%5"],
            ["Kompozit duvar (CHT)", "70", "T_ara; q", "< 10⁻⁹", "%0,2; %0,5"],
        ], [4.2, 1.9, 4.8, 2.8, 2.3], "validation"),
        ("fig", "15-validation.png", "*Doğrulama Vakaları* paneli: Re = 100 kavite vakasının sonucu, ölçütler ve Ghia "
                                     "vd. (1982) verileriyle karşılaştırılan merkez çizgisi hız profilleri."),
        ("p", "Yedi vakanın tamamı geçmiştir. Kavite akışlarında merkez çizgileri boyunca hızların Ghia vd. (1982) "
              "değerlerinden en büyük sapması kapak hızının en çok %1,05'i kadardır. Poiseuille akışında basınç "
              "gradyanı −1,1973 (analitik −1,2) ve en büyük hızın ortalama hıza oranı 1,4983 (analitik 1,5) "
              "bulunmuştur. Blasius levhasında x/L = 0,5'te Cf·√Re_x = 0,6615'tir (benzerlik çözümünde 0,664). "
              "Silindir vakasında t = 90–150 aralığındaki dokuz periyottan Strouhal sayısı 0,1654 (referans 0,165), "
              "ortalama sürükleme katsayısı 1,360 (referans 1,33) ve kaldırma katsayısı genliği 0,342 hesaplanmıştır. "
              "Geriye dönük basamakta k-ω SST modeli ve duvar fonksiyonlarıyla yeniden tutunma uzunluğu x_r/h = 6,10 "
              "bulunmuştur; deneysel değer 6,26 ± 0,10'dur. Kompozit duvarda arayüz sıcaklığı (356,164 K) ve iki "
              "katmandaki ısı akısı (89 863 W/m²) analitik çözümle makine duyarlılığında örtüşmektedir."),

        ("h1", "10. Rapor, animasyon, yüzey dağılımı ve sinyal spektrumu"),
        ("h2", "10.1 Vaka raporu"),
        ("p", "*Rapor* paneli bir vakanın kurulumunu, hesaplama ağını, yakınsamasını ve sonuçlarını tek bir belgede "
              "toplar. Rapor sekiz bölümden oluşur: vaka bilgileri, hesaplama ağı, sınır koşulları, fiziksel "
              "özellikler, sayısal ayarlar, yakınsama, sonuçlar ve görüntüler. Verisi bulunmayan bölümler kapalı gelir "
              "ve her bölüm ayrıca açılıp kapatılabilir. Başlık, yazar ve raporun başına eklenecek notlar girilebilir. "
              "Rapor HTML, Word (DOCX) ya da her iki biçimde *<vaka>/report* klasörüne yazılır; HTML dosyası "
              "görüntüleri kendi içinde taşır. Rapor metni Türkçe arayüzde Türkçe, diğer dillerde İngilizce üretilir "
              "ve grafikler arayüz koyu temada olsa da beyaz zemin üzerine çizilir. Görüntüler *Sonuçlar* panelinde "
              "hazırlanan üç boyutlu görünümden (*Görünümü rapora ekle*) ya da yüzey dağılımı ve spektrum "
              "grafiklerinden (*Rapora ekle*) eklenir ve her birine bir açıklama yazılabilir."),
        ("h2", "10.2 Animasyon"),
        ("p", "*Sonuçlar* panelindeki *Animasyon dışa aktar (GIF / WebM)* bölümü, üç boyutlu görünümü seçilen zaman "
              "aralığında kare kare kaydeder. Başlangıç ve bitiş zamanı, kaçar zaman adımı atlanacağı, saniyedeki kare "
              "sayısı ve görüntü genişliği seçilir. GIF dosyası programın kendi kodlayıcısıyla, WebM dosyası "
              "tarayıcının video kodlayıcısıyla üretilir. Hareketli mesh vakalarında ağın hareketi de animasyona "
              "yansır."),
        ("h2", "10.3 Yüzey dağılımı"),
        ("p", "*Yüzey dağılımı (Cp, Cf — duvar kesiti)* bölümü bir duvar yamasını bir düzlemle keser ve kesit boyunca "
              "basınç katsayısı Cp = (p − p∞)/(½ρU∞²), yüzey sürtünme katsayısı Cf = |τ_w|/(½ρU∞²), basınç, duvar "
              "kayma gerilmesi, duvar ısı akısı, y+ ve sıcaklık değerlerini yay uzunluğuna ya da bir eksene karşı "
              "çizer. Referans basınç, hız ve yoğunluk düzenlenebilir; sıkıştırılamaz çözücülerde basınç kinematik "
              "olduğundan ρ = 1 alınır. Sonuçlar CSV olarak kaydedilebilir ya da rapora eklenebilir. Örnek olarak "
              "Bölüm {S:validation'da}ki silindir vakası (D = 1 m, U∞ = 1 m/s) t = 150 anında orta düzlemde kesilmiştir. Ön durma "
              "noktasında Cp = 1,12, durma noktasından yaklaşık 84° uzaklıkta en küçük değer Cp = −1,25 ve arka "
              "noktada Cp = −0,68 bulunmuştur. p∞ olarak çıkıştaki basınç (0) kullanıldığından durma noktasındaki "
              "değer 1'in biraz üzerindedir; serbest akışın statik basıncı girildiğinde bu fark ortadan kalkar."),
        ("h2", "10.4 Sinyal spektrumu"),
        ("p", "*Sinyal spektrumu (FFT: prob, kuvvet katsayıları)* bölümü, *postProcessing* klasöründeki prob, kuvvet ve "
              "kuvvet katsayısı gibi zaman serilerinin genlik spektrumunu hesaplar; aynı pencere *Grafikler* panelindeki "
              "*Spektrum (FFT)* düğmesiyle de açılır. Seçilen zaman aralığındaki sinyal eşit aralıklı örneklere "
              "aktarılır, doğrusal eğilimi çıkarılır ve Hann penceresiyle çarpılır; baskın frekans, komşu frekans "
              "aralıkları arasında Gauss enterpolasyonuyla belirlenir. Karakteristik uzunluk L ve hız U girildiğinde "
              "Strouhal sayısı St = f·L/U hesaplanır; pencere beş periyottan kısaysa uyarı verilir. Silindir vakasında "
              "kaldırma katsayısının t = 90–150 aralığındaki (yaklaşık 9,9 periyot) spektrumunda baskın frekans "
              "0,1653 Hz, genlik 0,342 bulunmuştur; D = 1 m ve U = 1 m/s ile St = 0,165'tir. Bu değer, doğrulama "
              "panelinin sıfır geçişlerinden hesapladığı 0,1654 değeriyle uyumludur. Sürükleme katsayısı ise "
              "beklendiği gibi bu frekansın iki katında (0,331 Hz) salınmaktadır."),

        ("h1", "11. Uzak çalıştırma"),
        ("p", "*Uzak Çalıştırma* paneli bir vakayı SSH üzerinden bir Linux iş istasyonuna ya da hesaplama kümesine "
              "gönderir. Bağlantı profili; kullanıcı ve sunucu adı, port, anahtar dosyası, uzak çalışma klasörü, "
              "OpenFOAM ortam dosyası (*bashrc*), çalıştırmadan önce yürütülecek komutlar, iş zamanlayıcısı (yok, "
              "SLURM ya da PBS), işlemci sayısı ve MPI komutundan oluşur ve *%USERPROFILE%\\.myfoam\\remote.json* "
              "dosyasında saklanır. Yalnızca anahtarla oturum açma desteklenir; parola sorulmaz ve saklanmaz. "
              "*Bağlantıyı sına* komutu uzak sistemin işletim sistemini, çekirdek sayısını, OpenFOAM sürümünü, "
              "çözücünün ve *mpirun*, *sbatch*, *qsub* komutlarının bulunup bulunmadığını ve boş disk alanını gösterir."),
        ("p", "*Gönder* komutu vakayı (isteğe bağlı olarak hesaplama ağıyla birlikte) uzak klasöre yükler ve çalıştırma "
              "betiğini başlatır; betik gönderilmeden önce görüntülenebilir. İşlemci sayısı birden büyükse "
              "*decomposeParDict* buna göre güncellenir; zamanlayıcı seçildiğinde iş kuyruğa verilir. *Uzak işler* "
              "listesinde her işin durumu, artıkların eş zamanlı grafiği ve log dosyasının son satırları izlenir ve iş "
              "iptal edilebilir. *Sonuçları indir* komutu son ya da bütün zaman adımlarını, *postProcessing* klasörünü "
              "ve logları indirir. *processor* klasörleri indirilmez ve dosyalar yalnızca vaka klasörünün içine "
              "açılır. *Çalıştır* panelindeki *Uzakta çalıştır…* düğmesi de bu paneli açar."),

        ("h1", "12. Geçmiş, güncellemeler ve gizlilik"),
        ("h2", "12.1 Vaka geçmişi"),
        ("p", "*Geçmiş* paneli vaka kurulumunun anlık görüntülerini saklar. Bir anlık görüntü *system*, *constant* "
              "(hesaplama ağı hariç), *0*, *0.orig* ve *.myfoam* klasörlerindeki dosyaları içerir. Görüntüler *Anlık "
              "görüntü al* komutuyla elle ya da şablon yenileme, çözücü veya model değişikliği, CHT bölge listesinin "
              "değiştirilmesi gibi riskli işlemlerden önce kendiliğinden alınır. Değişmeyen dosyalar önceki görüntüye "
              "bağlantı olarak saklandığından ek disk alanı kaplamaz. İki görüntü arasındaki ya da bir görüntü ile "
              "şimdiki kurulum arasındaki farklar dosya ve satır düzeyinde gösterilir. Bütün dosyalar ya da seçilen "
              "dosyalar geri yüklenebilir; geri yüklemeden önce şimdiki durumun görüntüsü alınır. Önemli görüntüler "
              "sabitlenerek otomatik temizlemeden korunur."),
        ("h2", "12.2 Güncellemeler"),
        ("p", "*Ayarlar* penceresindeki *Güncellemeleri denetle* komutu yalnızca kullanıcı bastığında GitHub üzerindeki "
              "son sürümü sorgular; program kendiliğinden ağ bağlantısı kurmaz. Windows paketinde yeni bir sürüm "
              "varsa *İndir ve kur* komutu yeni *myFoam.exe* dosyasını indirir, boyutunu ve SHA-256 özetini sürüm "
              "kaydında yayımlanan değerlerle karşılaştırır ve programı yeniden başlatır; özet yayımlanmamışsa kurulum "
              "yapılmaz. Çalışma ortamına ilişkin küçük düzeltmeler *myFoam.exe* içinde taşındığından güncelleme için "
              "paketin tamamının yeniden indirilmesi gerekmez. Her sürümde ayrıca tek başına *myFoam.exe* dosyası ve "
              "*SHA256SUMS.txt* özet listesi yayımlanır."),
        ("h2", "12.3 Güvenlik ve gizlilik"),
        ("p", "Sunucu yalnızca yerel bilgisayardan (127.0.0.1) gelen bağlantıları kabul eder. Birden çok kullanıcının "
              "oturum açtığı bir bilgisayarda, sunucuyu başlatan kullanıcıdan başka bir işletim sistemi hesabından "
              "gelen bağlantılar reddedilir. Sunucu yanıtları başka bir sayfanın içinde çerçevelenmeyi ve içerik "
              "türünün tahmin edilmesini yasaklar; küme, bölge ve dosya adları ile yollar sunucuda doğrulanır. Dışa "
              "aktarılan vaka arşivlerinde (zip) ve raporlarda kullanıcı klasörünün yolu *~* ile, bilgisayar adı "
              "*<host>* ile değiştirilir; böylece paylaşılan dosyalarda kullanıcı adı ve bilgisayar adı yer almaz."),

        ("h1", "13. Kullanıcı kodu: derleyici paneli"),
        ("p", "*Derleyici* paneli, OpenFOAM şablonlarından yeni bir sınır koşulu, fonksiyon nesnesi ya da çözücü "
              "projesi başlatmayı veya var olan bir çözücüyü kopyalayarak değiştirmeyi sağlar. Kaynak kod panelin "
              "düzenleyicisinde değiştirilir ve *Derle* komutuyla *wmake* çalıştırılır. Derleyici hataları açıklamalı "
              "olarak listelenir ve kullanıcının kodundaki ilgili satıra eşlenir. Derlenen kütüphaneler sınır koşulu "
              "listelerinde kendiliğinden görünür. Bu işlevler Windows üzerinde de çalışır. {F:10-compiler'da} yeni bir "
              "sınır koşulu projesi görülmektedir."),
        ("fig", "10-compiler.png", "Derleyici paneli: yeni bir sınır koşulu projesi ve C++ düzenleyicisi."),

        ("h1", "14. Lisans ve atıf"),
        ("p", "myFoam'un kendi kaynak kodu kamu malı olarak yayımlanmıştır (The Unlicense). Yazar bu yazılım için bir "
              "lisans koşulu öne sürmez; yazılım dilendiği gibi indirilebilir, kullanılabilir, değiştirilebilir ve "
              "dağıtılabilir. Yazılım olduğu gibi, hiçbir garanti verilmeksizin sunulmaktadır ve hesaplama sonuçları "
              "mühendislik kararlarında kullanılmadan önce doğrulanmalıdır."),
        ("p", "Windows paketinde yer alan OpenFOAM (GPL v3), Python, numpy, Microsoft MPI ve MSYS2/GCC bileşenleri "
              "kendi lisanslarına tabidir; lisans metinleri paketteki *lisanslar* klasöründedir. Bu yazılım OpenCFD "
              "Limited tarafından onaylanmamış veya desteklenmemiştir. OPENFOAM® ve OpenCFD®, OpenFOAM yazılımının "
              "üreticisi ve dağıtıcısı olan OpenCFD Limited'in ticari markalarıdır."),
        ("p", f"İletişim: {AUTHOR}, {CONTACT}"),

        ("h1u", "Kaynakça"),
        ("refs", [
            "Ahmed, S. R., Ramm, G. ve Faltin, G. (1984). Some salient features of the time-averaged ground vehicle "
            "wake. *SAE Technical Paper 840300*.",
            "Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., Coleman, H. ve Raad, P. E. (2008). Procedure for "
            "estimation and reporting of uncertainty due to discretization in CFD applications. *Journal of Fluids "
            "Engineering*, 130(7), 078001.",
            "Driver, D. M. ve Seegmiller, H. L. (1985). Features of a reattaching turbulent shear layer in divergent "
            "channel flow. *AIAA Journal*, 23(2), 163–171.",
            "Ghia, U., Ghia, K. N. ve Shin, C. T. (1982). High-Re solutions for incompressible flow using the "
            "Navier-Stokes equations and a multigrid method. *Journal of Computational Physics*, 48(3), 387–411.",
            "Lienhart, H. ve Becker, S. (2003). Flow and turbulence structure in the wake of a simplified car model. "
            "*SAE Technical Paper 2003-01-0656*.",
            "Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering applications. "
            "*AIAA Journal*, 32(8), 1598–1605.",
            "OpenCFD Ltd. (2026). *OpenFOAM User Guide, v2606*. https://www.openfoam.com",
            "Park, J., Kwon, K. ve Choi, H. (1998). Numerical solutions of flow past a circular cylinder at Reynolds "
            "numbers up to 160. *KSME International Journal*, 12(6), 1200–1205.",
            "Roache, P. J. (1994). Perspective: a method for uniform reporting of grid refinement studies. *Journal "
            "of Fluids Engineering*, 116(3), 405–413.",
            "Schlichting, H. ve Gersten, K. (2017). *Boundary-Layer Theory* (9. baskı). Springer, Berlin.",
            "Thibault, W. C. ve Naylor, B. F. (1987). Set operations on polyhedra using binary space partitioning "
            "trees. *Computer Graphics (SIGGRAPH '87)*, 21(4), 153–162.",
            "Weller, H. G., Tabor, G., Jasak, H. ve Fureby, C. (1998). A tensorial approach to computational "
            "continuum mechanics using object-oriented techniques. *Computers in Physics*, 12(6), 620–631.",
            "Williamson, C. H. K. (1996). Vortex dynamics in the cylinder wake. *Annual Review of Fluid Mechanics*, "
            "28, 477–539.",
        ]),
    ],
}

EN = {
    "file": "myFoam-Manual-EN.docx",
    "shots": "en",
    "title": "myFoam User Manual",
    "subtitle": "A Web-Based User Interface for OpenFOAM v2606",
    "doc_kind": "User Manual",
    "version_line": "Version {v}",
    "date": "December 2026",
    "toc": "Contents",
    "toc_empty": "To display the table of contents, right-click here and choose Update Field.",
    "figure": "Figure",
    "table": "Table",
    "body": [
        ("h1", "1. Introduction"),
        ("h2", "1.1 Purpose and scope"),
        ("p", "myFoam is a browser-based user interface for OpenFOAM v2606, the open-source computational fluid dynamics "
              "software (Weller et al., 1998; OpenCFD, 2026). It brings the stages of an analysis together in a single window, from the preparation of the "
              "geometry to the evaluation of the results: geometry modelling, mesh generation, the definition of the "
              "physical model and the boundary conditions, running the solver, visualising the results and examining "
              "errors. Every change made in the interface is written to OpenFOAM's own dictionary files, so a case "
              "prepared with myFoam can equally be run from the command line."),
        ("p", "This manual describes the installation and basic use of the program by means of an example, the "
              "three-dimensional external flow around a vehicle body. The reader is assumed to be familiar with the "
              "basic concepts of the finite-volume method and with the structure of an OpenFOAM case. For details of "
              "OpenFOAM itself, the user guide listed in the references should be consulted (OpenCFD, 2026)."),
        ("p", "Before the example, the parametric CAD modeller that builds the geometry inside the program (sketches "
              "and solids made from them) is introduced. After the example, the later chapters cover the "
              "post-processing functions, the examination of errors, conjugate heat transfer, starter cases and "
              "advanced physical models, parametric studies and mesh independence, validation cases, the reporting "
              "tools, remote runs and the case history. The results concerning the CAD modeller, the Ahmed body "
              "example and the post-processing functions were obtained with myFoam 1.9.0, those of the other chapters "
              "with myFoam 1.8.0. All runs were made on Windows on a laptop computer with four physical cores; the "
              "run times given refer to this hardware."),
        ("h2", "1.2 System requirements"),
        ("p", "The Windows package contains the official Windows build of OpenFOAM, an embedded Python interpreter, the "
              "Microsoft MPI library for parallel computation, the *cfMesh* mesher (*cartesianMesh*, *tetMesh*, *pMesh*, "
              "*cartesian2DMesh*) and the MSYS2/GCC tools for compiling user code. No separate installation, "
              "administrator rights or internet connection are therefore required. The recommended hardware is given in "
              "{T:sys}. When run from the source code, the program can also be used on a Linux system or under WSL with "
              "OpenFOAM v2606 installed."),
        ("table", "Recommended system configuration", [
            ["Component", "Minimum", "Recommended"],
            ["Operating system", "Windows 10, 64-bit", "Windows 11, 64-bit"],
            ["Memory", "8 GB", "16 GB or more"],
            ["Processor", "4 cores", "8 cores or more"],
            ["Disk space", "2 GB", "Additional space for cases on an SSD"],
            ["Browser", "Edge or Chrome with WebGL2", "Current Edge or Chrome"],
        ], [4.0, 5.5, 6.5], "sys"),
        ("p", "The memory requirement depends mainly on the number of cells. Roughly 1–2 GB of memory should be allowed "
              "for a mesh of one million cells."),
        ("h2", "1.3 Conventions"),
        ("p", "Names of buttons, panels and fields in the interface, as well as file names, are set in italics (for "
              "example the *Generate mesh* button or the *system/controlDict* file). The screenshots were taken from the "
              "English version of the interface."),

        ("h1", "2. Installation and first start"),
        ("p", "The program is distributed as a single archive named in the form *myFoam-<version>-windows.zip*. "
              "Installation consists of the following steps:"),
        ("steps", [
            "Extract the archive into a folder whose path contains no spaces (for example *C:\\myFoam*). A path without "
            "spaces avoids problems when user code is compiled.",
            "Run *myFoam.exe* in that folder. Because the file is not code-signed, Windows may show a warning; in that "
            "case choose *More info* and then *Run anyway*.",
            "On the first start, Windows Defender scans the contents of the package, so start-up may take 30–60 "
            "seconds. Later starts take a few seconds, and the interface opens in its own window.",
        ]),
        ("p", "Cases are stored in *%USERPROFILE%\\myFoam\\cases* and the program settings in *%USERPROFILE%\\.myfoam*. "
              "To remove the program, it is sufficient to delete the installation folder; the case folders are not "
              "affected. The server can only be reached from the local computer (127.0.0.1); neither another computer "
              "nor a web site can send commands to the program."),

        ("h1", "3. Layout of the interface"),
        ("p", "The main window consists of four areas. The menu on the left lists the stages of an analysis in the order "
              "in which they are carried out: preparation (case, CAD, geometry, mesh, zones), setup (physics, boundary "
              "and initial conditions), numerics (schemes, solution settings, control), solution, post-processing and "
              "tools. The mark next to each stage indicates its state: ready, with warnings, or with errors. The centre "
              "area holds the forms of the selected stage. The three-dimensional view on the right is rotated with the "
              "left mouse button, panned with the right button and zoomed with the wheel; the *F* key fits the view to "
              "the objects in the scene. The console at the bottom shows the output of running jobs as it is produced."),
        ("p", "The top bar displays the name of the open case, the selected solver, the number of cells and the stored "
              "time steps. Its *Pre-flight check* button checks the setup without running the solver, and the *Run* "
              "button opens the solution panel. The *Guide* button opens guided tours that introduce the panels step "
              "by step on topics such as the first case, CAD, CHT and results, highlighting the relevant element of the "
              "interface at every step. The language button on the right of the bar shows the code of the active "
              "language (for example *EN*) and opens a menu in which the interface language is chosen: *Türkçe*, "
              "*English*, *Deutsch*, *Español* and Chinese. A change of language covers the menus, panels, messages and "
              "plot labels, and the choice is kept for later sessions."),
        ("p", "Entries made in the forms change only the corresponding line of an OpenFOAM dictionary. Comments, "
              "*#include* directives and macro definitions in the file are preserved, and a backup of the file is taken "
              "before every change. Earlier versions are available under *History* in the *Files* panel."),

        ("h1", "Parametric CAD modelling: sketches and solid operations", "cad"),
        ("p", "The *CAD* panel is a parametric solid modeller built to create flow volumes and bodies placed in a flow "
              "entirely inside the program, without an external CAD package. With ready-made CFD shapes, constrained "
              "two-dimensional sketches, solid operations (fillet, chamfer, shell, mirror, align, Booleans and arrays), "
              "a measure tool, zone bodies, two-dimensional slices, multi-region (CHT) partitioning and named model "
              "parameters, it produces closed, patch-named STL packages ready for *snappyHexMesh* or *cfMesh*. This "
              "chapter describes the model tree, sketches, solid operations, CFD-specific CAD tools and the limitations "
              "of the modeller."),
        ("h2", "Model tree, primitive bodies and ready CFD shapes"),
        ("p", "Everything that creates geometry is placed under a single *Add* menu; beside it, the toolbar shows only "
              "the operations that match the current selection (for example extrude and revolve for a single sketch, "
              "sweep and loft for two sketches, fillet, shell, mirror, pattern, align and flow domain for one body, and "
              "Booleans or split into regions for multiple bodies). A *Steps* strip at the top tracks four stages: "
              "① geometry (body count and closedness), ② flow domain, ③ boundary names and ④ mesh. *Send to mesh* "
              "writes the surface to *constant/triSurface* and opens the *snappyHexMesh* wizard in one click, and the "
              "strip warns whenever the model has changed since the last export."),
        ("p", "A model is held as a tree. Each node of the tree is a primitive body (box, cylinder, cone, sphere, torus, "
              "pipe, wedge, elbow), a ready CFD shape, a sketch, a solid made from a sketch, an imported STL/OBJ/VTK "
              "surface (chosen from the case folder or uploaded directly from disk), an array (linear or circular "
              "copies), a shell, mirror or fillet step, or a Boolean operation (union, subtraction, intersection). In a "
              "Boolean node the first child is the target and the others are tools. A translation, rotation and scaling "
              "can also be applied to the result of every node. When a parameter is changed, all nodes that depend on it "
              "are recomputed; undo and redo cover every change. The model is stored in the case folder as "
              "*cad/<name>.json*."),
        ("p", "The *Add → CFD shapes* menu offers nine parametric fluid and solid shapes with pre-named faces: a "
              "4-digit NACA airfoil (chord, span, angle of attack and optional flat finite trailing-edge thickness for "
              "meshing; *airfoil*), a straight pipe flow volume (*inlet*, *outlet*, *wall*), an elbow with straight "
              "inlet and outlet runs, an angled T / Y-junction (branch angle 20°–160° and adjustable position; *inlet*, "
              "*outlet*, *inlet2*/*outlet2*, *wall*), a venturi / nozzle, a circle ↔ rectangle duct transition / "
              "diffuser and eccentric reducer, a manifold / distributor with 2–32 evenly spaced branches (with optional "
              "end cap), a helical pipe / coil with straight leads, and a finned heat sink (*base*, *heatsink*)."),
        ("p", "The *Flow domain…* command adds a tunnel box around the bounding box of the selected bodies and "
              "subtracts the bodies from it. For external flow the upstream and downstream lengths of the box are "
              "given as multiples of the body length, and the side, top and bottom clearances as multiples of the "
              "body width and height; a ground plane (with an optional *Ground clearance*) and a symmetry plane are "
              "available as options. The flow is assumed to be in the +x direction; the faces of the box are named "
              "*inlet*, *outlet* and, depending on the options, *sides*, *symmetry* or *ground*. For internal flow an "
              "equal margin is left around the body in every direction. Newly created flow domains have *Follow the "
              "body* enabled by default: when the body grows or shrinks by hand or through a model parameter, the "
              "surrounding tunnel box automatically resizes while keeping its margins."),
        ("p", "The default names given to new nodes are Turkish words in every interface language, for example "
              "*taslak* (sketch), *cekme* (extrusion) and *kutu* (box); the *Flow domain…* command names its "
              "nodes *tunel* (tunnel) and *akis_alani_<body>* (flow domain). The names used in the example of Chapter {S:ahmed} are of this kind; every node can be "
              "renamed."),
        ("h2", "Sketches, dimensions and geometric constraints"),
        ("p", "A sketch is a two-dimensional geometry drawn on a plane. The plane is one of the principal planes (XY, "
              "XZ, YZ) with an offset along its normal, or the plane of a body face picked in the three-dimensional "
              "view. When a body face is picked, its boundary edges are projected onto the sketch plane as dashed "
              "reference edges whose corners and midpoints can be snapped to or copied into construction lines with one "
              "click. The sketch editor opens as a full-screen drawing area ({F:17-cad-sketch}) with grouped toolbars "
              "(*Draw*, *Edit*, *Constraints*, *Selected*). The drawing tools are chained lines, arcs through three "
              "points or about a centre, circles, rectangles from two corners or about a centre, slots, ellipses, "
              "regular polygons, curves through points (centripetal Catmull–Rom splines) and points. The editing tools "
              "are fillet, chamfer, trim, mirror, offset of a closed loop, move or copy, and rotate. The cursor snaps "
              "to the grid, to the end, mid, centre, quadrant and intersection points of entities, and to horizontal "
              "and vertical alignments. Every tool can be used with the mouse or by typing coordinates in the field of "
              "the status bar: *x y* gives absolute, *@dx dy* relative and *@length<angle* polar coordinates, and for a "
              "line a single number gives that length in the direction of the mouse. The end points, centre, radius and "
              "angles of a selected entity can be edited numerically on the right. Geometry can also be taken from a "
              "list of points or from an ASCII DXF file (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE and SPLINE entities, "
              "with a unit factor)."),
        ("fig", "17-cad-sketch.png", "The sketch editor: side profile of the Ahmed body in the XZ plane. The centre, "
                                  "radius and angles of the selected arc are shown numerically on the right, with the "
                                  "profile summary and the curve resolution below."),
        ("p", "Geometric constraints (horizontal, vertical, coincident, on curve, parallel, perpendicular, tangent, "
              "equal, concentric, midpoint, symmetric, fixed) and driving or reference dimensions (length, horizontal / "
              "vertical / aligned distance, radius, diameter, angle) can be placed on any sketch. While drawing, "
              "horizontal/vertical lines, rectangles, slot tangencies and corner fillets are constrained automatically; "
              "when entities are selected, the side panel offers only the constraint buttons that apply to them. A "
              "Levenberg–Marquardt solver finds the smallest geometry update on drags and dimension edits; the status "
              "bar reports the remaining degrees of freedom (DOF), fully defined entities turn green, and conflicting "
              "or redundant constraints are highlighted in red. Sketch dimensions can also be edited directly from the "
              "CAD panel's *Properties* view and linked to named model parameters."),
        ("p", "Closed loops in a sketch are found automatically; nested loops form regions with holes according to the "
              "even–odd rule. Open ends, branches and self-intersecting entities are reported in the editor, and "
              "entities marked as construction geometry do not take part in the profile. Arcs, circles and curves are "
              "stored as exact geometry and are converted into polygons only when a solid is made, either with a given "
              "number of segments per full circle (64 by default) or with a chord tolerance."),
        ("h2", "Solids from sketches"),
        ("p", "Four kinds of solid can be made from sketches:"),
        ("bullets", [
            "*Extrude:* the selected regions of a sketch (or all of them) are extruded along the sketch normal. The "
            "direction can be normal, reversed, symmetric (half the distance to each side) or two-sided (two "
            "separate distances), and a draft (taper) angle smaller than ±89° can be given. A sketch in the XY plane "
            "can also be extruded directly as a *2D flow domain* with *back* and *front* caps.",
            "*Revolve:* the profile is revolved about the x or y axis of the sketch, or about a line of the sketch, "
            "through a full or partial angle.",
            "*Sweep:* the profile of one sketch is swept along a path in another sketch. When *Align profile to path "
            "start* is enabled, the profile centre is automatically moved to the start of the path and oriented "
            "perpendicular to it; the section is carried along the path with frames that minimise its rotation, and "
            "mitred sections are used at corners.",
            "*Loft:* a transition is made between two or more section sketches. Hollow sections with matching hole "
            "counts (annular ducts and nozzles) are supported, and for three or more sections *Smooth transition* "
            "interpolates stations along a Catmull–Rom spline.",
        ]),
        ("p", "The side faces of the resulting solid are labelled with the identifiers of the sketch entities (for "
              "example *cekme1_e3*), and the caps as bottom and top or start and end. Because all segments of an arc or "
              "a curve carry the same label, they are named as one face, and the face name is kept when the "
              "resolution of the polygons is changed. A solid made from a sketch can be joined to an existing body, "
              "subtracted from it or intersected with it; this creates a Boolean node whose first child is the target "
              "body and whose second child is the new solid. The solid is regenerated when the sketch changes. "
              "Extrusion and revolution nodes defined by point lists in earlier versions can be converted into "
              "sketches. {F:18-cad-solid} shows the Ahmed body formed by the intersection of two solids extruded "
              "from two sketches."),
        ("fig", "18-cad-solid.png", "Body made from two sketches: the side profile (*taslak1*) extruded symmetrically and "
                                 "the plan view (*taslak2*) extruded vertically, followed by the intersection of the two "
                                 "solids."),
        ("h2", "Solid operations: fillet / chamfer, shell, mirror, align and Booleans"),
        ("p", "The following parametric solid operations can be applied to primitives, ready shapes and sketch-based "
              "solids:"),
        ("bullets", [
            "*Booleans and arrays:* union, subtraction and intersection are performed with binary space partitioning "
            "(BSP) trees (Thibault and Naylor, 1987), yielding a closed, manifold triangle mesh whose coincident "
            "vertices are merged and whose T-junctions are removed. Linear and circular arrays create repeated copies.",
            "*3D Fillet / Chamfer:* adds a parametric fillet/chamfer node above the selected body; in *Pick edges* "
            "mode, sharp edges clicked in the 3D view are rounded or chamfered. Outer edges are cut and inner edges "
            "are filled; meeting edges are mitred and a spherical patch closes three-edge orthogonal outer corners. "
            "Because edges are stored by face-tag pairs, fillets re-evaluate automatically when the source body is "
            "resized.",
            "*Shell (wall thickness):* turns a closed solid into a uniform-thickness shell, either *Hollow inward* "
            "(keeping outer dimensions — enclosures, ducts, cups) or *Wrap outward* (keeping the inner fluid volume — "
            "creating a solid CHT pipe wall around a pipe, bend, manifold or coil). With *Pick open faces*, faces "
            "clicked in the 3D view (such as pipe inlets/outlets or a box top) are left open.",
            "*Mirror (symmetry):* mirrors the selected body across the XY, XZ or YZ plane (with an optional offset); "
            "when *Keep original and merge* is enabled, the half-body merges with its reflection into one closed solid.",
            "*Align / Flush:* seats a single body on the origin or the ground plane (Z = 0), or aligns and flushes "
            "selected bodies against the first (fixed) target body per axis (min, centre, max, flush −/+ with an "
            "optional gap).",
        ]),
        ("p", "The *Boundaries* section lists the face names together with the number of faces and the total area of "
              "each; the *Name by selecting faces* command names faces clicked in the three-dimensional view. *Send to "
              "mesh* (or *Save to triSurface*) writes the model to *constant/triSurface* as a multi-region STL file: "
              "every face name becomes a separate region of the STL file, and *snappyHexMesh* creates these regions as "
              "separate patches."),
        ("h2", "Measuring, zone bodies, parameters and 2D cases"),
        ("p", "Four additional CFD-oriented tools connect the CAD panel directly to meshing and simulation setup:"),
        ("bullets", [
            "*Measure tool (M):* measures point-to-point distance (with corner snapping and dx/dy/dz components), edge "
            "length, face area and normal, angle between two flat faces, body dimensions/volume/area, and the "
            "shortest clearance between two bodies (reporting touching or intersecting bodies), drawn in the 3D scene "
            "in the model's unit.",
            "*Zone bodies (refinement, MRF, porous):* in a model without a partition, a top-level body can be given a "
            "*Refinement zone*, *Rotating zone (MRF)* or *Porous zone* role. Zone bodies are displayed translucent "
            "and excluded from the main surface; *Send to mesh* writes each as its own STL and automatically sets up "
            "*refinementRegions* in *snappyHexMeshDict*, *system/topoSetDict.cadZones*, *constant/MRFProperties* and "
            "*fvOptions* (Darcy–Forchheimer coefficients derived from measured Δp, U and L). The *Mesh* and *Run* "
            "panels append *topoSet* and a cell-count check automatically.",
            "*Named model parameters:* values defined in *Parameters* (*D = 0.1*, *L = 10*D*) can be referenced as "
            "mathematical expressions (*D/2*, *2*pi*0.1*, *sqrt(A)*) in every body dimension box and sketch dimension. "
            "Changing a parameter updates all linked dimensions and any body-following flow domain in one undoable "
            "step; parameters can also be swept in *Parametric Study*.",
            "*Two-dimensional (2D) cases:* the *2D (XY)* option in *Flow domain…* or a *2D flow domain* extrusion "
            "produces a single-slice surface in z with *back* and *front* caps. *Send to mesh* records the slice, "
            "the *snappyHexMesh* wizard meshes a cap-free stretched copy (*<name>_2d.stl*), *extrudeMesh* rebuilds "
            "the mesh one cell thick in the slice, and *front* / *back* are set to *empty* in both the mesh and all "
            "fields. Boundary layers, zone bodies and parallel meshing all work in 2D.",
        ]),
        ("h2", "Multi-region models: splitting into regions", "cad-regions"),
        ("p", "A subtraction leaves a single solid: the body used as the tool is removed from the model. In multi-region "
              "problems such as conjugate heat transfer, however, nested or touching bodies must each be kept as a "
              "separate region; the wall of a pipe, for example, is a solid region and the volume inside it a fluid "
              "region. For this purpose the *Split into regions…* command creates a *partition* node from the selected "
              "bodies. In a partition node the bodies are divided into parts that do not overlap: the shared volume is "
              "given to the body lower in the list, and the bodies above it are cut by it. With two nested cylinders, "
              "writing the outer cylinder first and the inner one below it turns the former into the annular wall and "
              "leaves the latter whole as the inner volume ({F:20-cad-regions}). If the subtraction has already been "
              "made, the *Split into regions…* button in the *Properties* section of the operation converts the node "
              "into a partition and brings the subtracted body back as a separate region; in this case the subtracted "
              "body is proposed as the fluid region. If the order is wrong, that is, if the inner body is above the "
              "outer one, no volume is left of it; the program reports this in the model tree and in the region list."),
        ("fig", "20-cad-regions.png", "A two-region model made from two nested cylinders: the solid pipe wall (*boru*) and "
                                   "the fluid volume inside it (*akiskan*). The region list, the patch names and the "
                                   "interface row are shown on the left."),
        ("p", "The name and kind (fluid or solid) of every region are given in the properties of the partition node; the "
              "name becomes the name of the region folder in OpenFOAM. The program shows the volume of every region, "
              "the thickness at its narrowest place and the area it shares with each neighbour. The surface shared by "
              "two regions is marked as an *interface* and appears on a separate row of the *Boundaries* list. "
              "Interfaces are not named; when the mesh is split into regions they become the *<a>_to_<b>* patches. "
              "The outward faces of the regions are named as in any other model; naming the inlet and outlet faces of a "
              "fluid region *inlet* and *outlet* is recommended. Without these names the whole outer surface of an "
              "exported fluid region becomes a single wall patch; the program asks before such an export. A model in "
              "which no region is a fluid is reported as well."),
        ("p", "The thickness in the list is the value at the thinnest place of the region: the thickness of a fin or a "
              "sheet, the gap left between a body and a wall. The mesh resolution is proposed from this value. In two "
              "cases the model is not exported and the reason is shown as an error in the region list. The first is a "
              "region that the bodies below it cut into separate volumes that do not touch; a plate that crosses a "
              "duct from wall to wall, for example, divides the fluid in two. A region point can fill only one of these "
              "volumes, so every volume has to be modelled as a body of its own. The second is a model with more than "
              "one visible partition node: all regions have to be in a single partition. For that reason the bodies "
              "selected for a second *Split into regions…* command are added to the existing partition."),
        ("p", "The *Export as multi-region* command does three things at once. The model is written to the "
              "*constant/triSurface* folder as a single STL file in which every patch is a separate region and every "
              "interface between two regions exists exactly once. The names and kinds of the regions are entered in "
              "the region list of the case. Inside every region a point is computed at the place farthest from the "
              "walls and stored for the *locationsInMesh* entry of the *snappyHexMesh* dictionary. If the case is a "
              "single-region case, the command converts it to a multi-region case after a confirmation: the solver "
              "becomes *chtMultiRegionSimpleFoam* or *chtMultiRegionFoam*, the region dictionaries are written and the "
              "single-region field files are removed. A snapshot of the case is taken before the conversion."),
        ("p", "The wizard of the *Mesh* panel recognises a multi-region model. The background box is built from the "
              "bounding box of the model, and the same refinement level is applied to all surfaces and sharp edges. The "
              "level is proposed so that about four cells lie across the thinnest region. Below two cells "
              "*snappyHexMesh* can let regions run into each other without reporting an error, so the wizard marks "
              "this case separately. After meshing, the *Generate mesh* command runs *splitMeshRegions*, creates the "
              "region fields and performs a region check ({F:21-region-mesh}). The check reports regions without "
              "cells, interfaces left as walls in the mesh, patches that ended up in another region, patches of the "
              "model that are missing in the mesh, patches left over from the background box and interfaces that were "
              "not formed, and fails the job in these cases. If the existing background box is kept, it must contain "
              "the whole model. Once the dictionary exists, the *snappyHexMesh* tab shows the state of the regions and "
              "the number of cells across the thinnest region; the resolution is adjusted by returning to the wizard "
              "with the button given there. When the model is exported again, a mesh and a dictionary that belong to "
              "the previous model are reported. Materials, heat sources and boundary conditions are then defined "
              "region by region as described in Section {S:cht-regions}."),
        ("fig", "21-region-mesh.png", "The mesh split into regions and the *Multi-Region (CHT)* panel: two regions, the "
                                   "cell zones and the *akiskan_to_boru* / *boru_to_akiskan* interface patches."),
        ("h2", "Limitations"),
        ("p", "Sketch constraints do not constrain a spline as a curve, only its control points; in very large "
              "sketches (more than 600 variables) the analysis of what is fully defined is skipped. 3D fillets and "
              "chamfers on solids are approximated by planar segments; corners where an outer and an inner edge meet, "
              "and corners where more than three edges meet, are closed approximately. In the shell operation, wall "
              "thickness must be smaller than half of the body's thinnest section. Curved surfaces are approximated by "
              "planar faces, and the time taken by Boolean operations grows with the number of polygons. B-rep CAD "
              "formats such as STEP and IGES cannot be imported directly; such geometry can be converted to STL, OBJ "
              "or VTK in another program and uploaded directly from the CAD panel or the *Geometry* panel."),

        ("h1", "Worked example: flow around the Ahmed body", "ahmed"),
        ("h2", "Problem definition"),
        ("p", "The Ahmed body is a simplified vehicle model widely used in vehicle aerodynamics to study the structure "
              "of the wake and the effect of the rear slant on the drag force (Ahmed et al., 1984). This chapter "
              "considers a body 1.044 m long, 0.389 m wide and 0.288 m high, with its front edges rounded with a "
              "radius of 0.1 m and its rear upper surface slanted at 25° over a length of 0.222 m. The body stands "
              "0.05 m above the ground; the stilts of the original wind-tunnel model are not included."),
        ("p", "The free-stream velocity is 40 m/s, as in the experiments of Lienhart and Becker (2003). With a kinematic "
              "viscosity of air of 1.5 × 10⁻⁵ m²/s, the Reynolds number based on the body length is about 2.8 × 10⁶. "
              "The flow is treated as incompressible and steady, and turbulence is modelled with the k-ω SST model "
              "(Menter, 1994) and wall functions. The computation uses OpenFOAM's *simpleFoam* solver."),
        ("h2", "Creating the case"),
        ("p", "A new case is created with the *New case* command of the *Case* panel. The case is named *ahmed*, "
              "*simpleFoam* is chosen as the solver and *kOmegaSST* as the turbulence model. The program creates the "
              "*system*, *constant* and *0* folders that match these choices from its templates."),
        ("h2", "Preparing the geometry"),
        ("p", "The body was built from two sketches with the tools described in Chapter {S:cad}. The first sketch "
              "(*taslak1*) is the side profile of the body in the XZ plane: the lower edge lies at z = 0.05 m and the "
              "upper edge at z = 0.338 m; the lower and upper front corners are rounded with arcs of radius 0.1 m, and "
              "the 25° slanted edge runs from x = 0.822 m to x = 1.044 m at the upper rear corner ({F:17-cad-sketch}). "
              "This profile was extruded symmetrically over 0.389 m (*cekme1*). The second sketch (*taslak2*) is the "
              "plan view of the body in the XY plane at a height of z = 0.05 m; its front corners are again rounded "
              "with a radius of 0.1 m, and the profile was extruded vertically over 0.288 m (*cekme2*). The "
              "intersection of the two solids gives a body whose front edges are rounded in both the side and the plan "
              "view ({F:18-cad-solid}). With this method the shape of the front corners, where the two roundings meet, "
              "differs slightly from that of the experimental model."),
        ("p", "A tunnel box 7.3 m long, 2.4 m wide and 1.15 m high was placed around the body and the body was "
              "subtracted from it (*akis_alani*). The inlet face lies 2.1 m ahead of the nose of the body and the outlet "
              "face about 4.2 m behind its base; the floor of the tunnel is the ground plane (z = 0). The frontal area "
              "of the body is about 4% of the cross-section of the tunnel. The names given to the faces are listed in "
              "{T:ahmed-faces}, and the final model is shown in {F:01-cad}. The *Save to triSurface* command wrote the "
              "model as the five-region file *constant/triSurface/akis_alani.stl*, consisting of 168 triangles."),
        ("table", "Surface names of the flow volume", [
            ["Surface name", "Faces", "Area [m²]", "Description"],
            ["inlet", "1", "2.76", "Inlet (x = −2.1 m)"],
            ["outlet", "1", "2.76", "Outlet (x = 5.2 m)"],
            ["sides", "3", "34.3", "Side and top faces of the tunnel"],
            ["ground", "1", "17.5", "Ground (z = 0)"],
            ["ahmed", "11", "1.52", "Surfaces of the body"],
        ], [3.0, 2.6, 2.6, 7.8], "ahmed-faces"),
        ("fig", "01-cad.png", "The flow volume (*akis_alani*) in the CAD panel: the tunnel box with the body subtracted "
                              "from it, and the list of surface names."),
        ("h2", "Generating the mesh"),
        ("p", "The mesh was generated with *snappyHexMesh*. (The *Mesh* panel also provides *blockMesh* and, under the "
              "*Tools* tab, *cfMesh* — *cartesianMesh*, *tetMesh*, *pMesh* and *cartesian2DMesh* — including in the "
              "Windows package.) The wizard of the *Mesh* panel recognises a closed STL file "
              "with inlet and outlet faces as an internal flow volume, writes the background box (*blockMeshDict*) and "
              "places a *locationInMesh* point inside the fluid region. The settings used are given in {T:snappy}. "
              "The body and the ground have the same refinement level; no volume refinement was defined for the wake. "
              "The thickness of the first boundary layer was computed from a correlation with a target of y+ ≈ 30 on "
              "the ground. Before meshing, the wizard estimated the number of cells at about 625 000 (in a range of "
              "390 000 to 1 million) ({F:02-snappy-wizard})."),
        ("table", "snappyHexMesh settings", [
            ["Setting", "Value"],
            ["Background mesh", "21 × 7 × 3 cells (cell size about 0.37 m)"],
            ["Surface refinement of body and ground", "Level 4–5 (cell size 23.3–11.6 mm)"],
            ["Refinement of sharp edges", "Level 6 (5.8 mm)"],
            ["Inlet, outlet and side faces", "No refinement"],
            ["Cells between levels", "3"],
            ["Boundary layers (body and ground)", "12 layers; first thickness 0.72 mm; expansion ratio 1.2"],
        ], [7.0, 9.0], "snappy"),
        ("fig", "02-snappy-wizard.png", "The snappyHexMesh wizard: estimated number of cells, y+ estimate for the walls "
                                        "and the post-mesh check."),
        ("p", "The mesh was generated on one processor in 896 seconds, of which 386 seconds were spent on surface "
              "refinement, 174 seconds on snapping and 324 seconds on adding boundary layers. The number of cells "
              "rose from 263 294 before the layers to 842 340 with them. The post-mesh check reported low layer "
              "coverage on the body: layers were added to 95% of all wall faces and 88% of the requested layer cells "
              "were created, but the average number of layers on the body was 6 of 12 and the layer thickness 48% of "
              "the target. All *checkMesh* tests were passed; the properties of the mesh are given in {T:mesh}, and "
              "the surface mesh on the body is shown in {F:03-mesh-yplus}."),
        ("table", "Properties of the mesh", [
            ["Property", "Value"],
            ["Number of cells", "842 340"],
            ["Hexahedra / prisms / polyhedra", "778 649 / 1654 / 62 019"],
            ["Maximum / average non-orthogonality", "64.7° / 7.2°"],
            ["Maximum skewness", "2.39"],
            ["Maximum aspect ratio", "64.7"],
            ["Average first-cell thickness, ground / body", "0.71 mm / 3.44 mm"],
            ["Estimated average y+, ground / body", "28.9 / 181"],
        ], [9.5, 6.5], "mesh"),
        ("fig", "03-mesh-yplus.png", "Quality report of the mesh, list of patches and the surface mesh on the body."),
        ("p", "The y+ estimate is made before the solution with flat-plate (body) and channel (ground) correlations. "
              "The average value on the ground (28.9) lies at the lower limit for wall functions. On the body the "
              "average first-cell thickness is about five times the target, which shows that the layers did not form "
              "on part of the body; accordingly, the estimated y+ values spread over a wide range (9–1491). The y+ "
              "values measured after the solution are given in Section {S:post-ahmed}."),
        ("h2", "Physical model and boundary conditions"),
        ("p", "Boundary conditions are defined by assigning a role to each patch. A role generates consistent boundary "
              "conditions for all fields on that patch (U, p, k, ω, νt). The *Auto-assign roles* command of the "
              "*Boundary Conditions* panel proposed the assignment in {T:roles} from the names and types of the "
              "patches. The panel is shown in {F:04-boundary}."),
        ("table", "Roles assigned to the patches", [
            ["Patch", "Role", "Velocity condition"],
            ["inlet", "Velocity inlet", "Fixed velocity, 40 m/s"],
            ["outlet", "Pressure outlet", "inletOutlet"],
            ["sides", "Slip wall", "slip"],
            ["ground, ahmed", "Wall", "noSlip"],
        ], [4.0, 5.0, 7.0], "roles"),
        ("fig", "04-boundary.png", "The boundary conditions panel: list of patches, role assignment and the conditions "
                                   "of the fields."),
        ("p", "At the inlet the turbulence intensity is 1% (k = 0.24 m²/s²), and the length scale is 0.07 times the "
              "hydraulic diameter of the inlet section (1.55 m), i.e. 0.109 m (ω = 8.22 1/s). The initial values of "
              "the internal field are the same as the inlet conditions. The numerical settings are taken from the "
              "program's template: the SIMPLEC algorithm (*consistent yes*), *bounded Gauss linearUpwind* for "
              "velocity, *bounded Gauss limitedLinear 1* for k and ω, *cellLimited Gauss linear 1* for gradients, and "
              "a relaxation factor of 0.9 for the equations. The drag and lift coefficients are computed at every "
              "iteration by the *forceCoeffs* function object, with the frontal area of the body (0.112 m²) and its "
              "length as references. The *Pre-flight check* gave only notes at the information level (Chapter "
              "{S:diag})."),
        ("h2", "Running the solution", "ahmed-run"),
        ("p", "The solution was started in parallel on eight processes with only the *simpleFoam* step selected in "
              "the *Run* panel; no initial field was computed with *potentialFoam*. The program decomposes the mesh "
              "with *decomposePar* (scotch method), runs the solver and reconstructs the results with "
              "*reconstructPar*. In the first attempt the *decomposePar* step stopped because the internal field in "
              "*0/p* contained 844 822 values while the mesh has 842 340 cells. The files *0/U* and *0/p* contained "
              "cell values written for another mesh generated earlier in the case and had not been updated when the "
              "mesh was regenerated. The diagnosis and the correction of this error are described in Chapter "
              "{S:diag}; the solution was restarted after the internal fields had been converted to uniform values."),
        ("p", "During the solution the residuals, the force coefficients and the minimum and maximum values of the "
              "fields are monitored as they are produced ({F:05-run}). The *Monitored quantities* line compares the "
              "average of each coefficient over the last window with that of the previous window and shows settled "
              "and changing quantities in different colours. The remaining time is estimated from the execution time "
              "reported by the solver. The *Write and stop* command ends the solution safely and writes the current "
              "fields to disk."),
        ("fig", "05-run.png", "Monitoring of the residuals, the force coefficients and the field bounds during the "
                              "solution."),
        ("p", "The solution was run for 400 iterations and took 8424 s (about 2 hours 20 minutes; 21 s per iteration on "
              "average) with eight processes on a laptop computer with four physical cores. The velocity and pressure "
              "residuals fell by 3.9–4.5 orders of magnitude from their initial values (final values 3.3 × 10⁻⁵ for Ux "
              "and 6.3 × 10⁻⁵ for p), those of k and ω by about 3 orders; the local continuity error of the last "
              "iteration is 7.0 × 10⁻⁵. After iteration 150 the drag coefficient stayed between 0.3666 and 0.3693, and "
              "in the last 100 iterations within 0.3672–0.3678; in the last 100 iterations the lift coefficient varied "
              "between 0.2711 and 0.2743. During the run the ω field was intermittently bounded in a few cells; the "
              "smallest value in these cells was −4 1/s, whereas the mean of the field is 4.7 × 10³ 1/s. After the "
              "solver had finished, the program reconstructed the results with *reconstructPar* in 5 s."),
        ("h2", "Examining the results"),
        ("p", "The *Results* panel opens with an empty three-dimensional view; the *Mesh* option shows the surfaces and "
              "the *Result (field)* option shows surfaces and slices coloured by the selected field. {F:06-results} "
              "shows the velocity magnitude on the symmetry plane (y = 0); the body is hidden in the view, so that the "
              "empty region in the slice gives its shape. Around the front edges the velocity reaches about 1.5 times "
              "the free-stream velocity (59 m/s), and a low-velocity wake forms behind the slant and the vertical base."),
        ("fig", "06-results.png", "Velocity magnitude on the symmetry plane; the body is hidden, and the empty region in the slice is its section."),
        ("p", "The structure of the flow over the slant was examined with the wall shear stress computed by the "
              "post-processing functions (Section {S:post-ahmed}). The component of the wall shear stress along the "
              "slant in the direction of the flow has the opposite sign on 29% of the slant area, that is, the flow is "
              "reversed there. The reversed flow is concentrated in the middle part of the body (|y| < 0.1 m), where it "
              "covers 35–70% of the slant area, while near the side edges the flow remains attached. The computed flow "
              "also contains small separation bubbles just behind the front edges, between x = 0.09 and 0.43 m, "
              "covering 16% of the roof and 8% of the side faces."),
        ("p", "Streamlines are computed with OpenFOAM's *streamLine* function object. The streamlines of "
              "{F:07-streamlines} start from 70 points on a seed line 0.25 m in front of the body, between the points "
              "(−0.25, −0.26, 0.06) and (−0.25, 0.26, 0.40). Streamlines passing over and along the sides of the body "
              "leave the side edges of the slant and wind around each other in the wake."),
        ("fig", "07-streamlines.png", "Streamlines started from a seed line in front of the body (coloured by velocity magnitude)."),
        ("p", "The *Engineering summary* is computed from the written fields without running the solver again "
              "({F:08-engineering}). It contains the flow rates through the patches and the balance between inlet and "
              "outlet, the pressure drop, the y+ values of each wall and the force coefficients. In this example the "
              "inlet and outlet flow rates are 110.4 m³/s, and their difference is 1.1 × 10⁻⁵ m³/s. The drag "
              "coefficient computed from the pressure force alone is 0.3408. The *Calculate forces with OpenFOAM* "
              "command runs the *forces* and *forceCoeffs* function objects on the stored result and also gives the "
              "viscous contribution: Cd = 0.3677 (pressure 0.3408, viscous 0.0269) and Cl = 0.2742. Of the drag force, "
              "93% is due to pressure. These values are the same as the coefficients recorded during the run."),
        ("fig", "08-engineering.png", "Engineering summary: flow balance, patch values, pressure drop and the force coefficients computed with OpenFOAM; on the right, the kinematic pressure on the body."),
        ("h2", "Comparison with experimental results"),
        ("p", "Ahmed et al. (1984) reported a drag coefficient of about 0.29 for the body with a 25° slant. The "
              "computed value (0.368) is about 27% higher; even the drag due to pressure alone (0.341) exceeds the "
              "experimental total. The example was prepared to demonstrate the method, on a single mesh and with a "
              "steady RANS solution, and the difference should be judged in that context. The main factors that may "
              "contribute to it are: the computation of a partially separated flow over the slant, which contains "
              "unsteady structures, with the steady k-ω SST model; a layer thickness on the body of only 48% of the "
              "target, and y+ values above 300 on 11% of the body surface; the separation bubbles computed behind the "
              "front edges; the uncorrected blockage of the cross-section (4%); and the boundary layer on the floor and "
              "the supporting stilts of the experiment, which were not modelled. Mesh independence was not examined in "
              "this example. In a study aimed at quantitative validation, mesh independence should be examined with the "
              "method described in Chapter {S:study}, the layer coverage around the body increased and the wake region "
              "refined separately."),

        ("h1", "Post-processing functions", "post"),
        ("p", "Most post-processing computations in OpenFOAM are performed with function objects (*functionObject*). "
              "They are run either during the solution from the *controlDict* file or after it with the "
              "*postProcess* utility, and each needs its own dictionary entry. The *Post-processing Functions* panel "
              "generates these entries from a form, runs them and shows their output in the program."),
        ("h2", "Catalogue of functions"),
        ("p", "The panel offers 41 functions in seven groups ({T:post-cat}). For each function a parameter form is "
              "shown with units and explanations; patches, fields and cell zones are chosen from the lists of the "
              "case. The form states which fields the function needs and what it produces, and the dictionary entry to "
              "be generated can be previewed before it is run. The same function can be defined several times in a "
              "case with different parameters. The list of functions is stored in the case folder in "
              "*.myfoam/post.json*."),
        ("table", "Groups of post-processing functions", [
            ["Group", "Functions", "Run by"],
            ["Derived fields", "Magnitude, components, gradient, divergence, vorticity, Q and λ2 criteria, enstrophy, "
             "flow type, stream function, Courant, Peclet and Mach numbers, static and total pressure with Cp, sum "
             "and difference of fields, field from an expression, cell centres and volumes, turbulence fields, "
             "Reynolds stress tensor", "postProcess; Peclet, Mach, turbulence fields and Reynolds stress: solver"],
            ["Wall and heat quantities", "y+, wall shear stress, wall heat flux, heat transfer coefficient", "Solver"],
            ["Forces", "Force and moment; Cd, Cl, Cm coefficients", "Solver"],
            ["Integrals and statistics", "Patch and volume values (flow rate, average, integral, minimum and "
             "maximum), pressure drop between two patches, minimum and maximum with location, field statistics, "
             "histogram, time average", "postProcess"],
            ["Sampling", "Probe points, sampling along lines, surfaces (cutting plane, iso-surface, patch)",
             "postProcess"],
            ["Visualisation", "Streamlines, iso-surface, cutting plane", "postProcess"],
            ["Free function", "Any configured function of the installed OpenFOAM (*postProcess -func*)",
             "postProcess"],
        ], [3.6, 8.4, 4.0], "post-cat"),
        ("h2", "Running and output"),
        ("p", "The enabled functions are run as one job. Functions that need the turbulence or thermophysical model "
              "(such as y+, wall shear stress and forces) are run in the *-postProcess* mode of the solver, the others "
              "with the *postProcess* utility. The program writes the dictionaries to *system/myFoamPostSolver* and "
              "*system/myFoamPost* and runs the solver step first, so that the fields produced in that step can be "
              "used by the other functions. The times are selected as the latest time, the time selected in the "
              "*Results* panel, a single time, all times, a range of times or a list of times; whether the 0 folder is "
              "included is chosen separately. In a decomposed case the functions are run in parallel if the selected "
              "times exist only in the *processor* folders, and the new fields can optionally be reconstructed with "
              "*reconstructPar*. The functions can also be added to the *controlDict* file, in which case they run "
              "during later solutions."),
        ("p", "When the job has finished, the program collects and lists its output: new volume fields written to the "
              "time folders (which can be displayed in the *Results* panel), tables in the *postProcessing* folder "
              "(with their last and average values; selected columns are plotted in the panel), probe and line "
              "samples, surfaces and streamlines in VTK format (opened in the three-dimensional view) and histograms. "
              "Failed steps are shown with their log lines and can be passed to the *Diagnostics* panel."),
        ("h2", "The Ahmed body example", "post-ahmed"),
        ("p", "For the Ahmed body solution seven functions were defined in the panel: y+; the wall shear stress on the "
              "body and the floor; the pressure coefficient Cp (ρ∞ = 1.2 kg/m³, U∞ = 40 m/s, p∞ = 0); the flow rates "
              "through the inlet and outlet patches; sampling of U and p along two vertical lines 0.2 m and 0.5 m "
              "behind the body (x = 1.244 m and x = 1.544 m); a cutting plane on the symmetry plane; and streamlines. "
              "The functions were run in one job for the last time step (t = 400). y+ and the wall shear stress were "
              "computed with *simpleFoam -postProcess* in 8 s, the other five functions with *postProcess* in 28 s; as "
              "the results had been reconstructed, the job ran in serial. {F:19-post} shows the output section of the "
              "panel and the streamlines produced by the *streamLine* function."),
        ("fig", "19-post.png", "Output section of the Post-processing Functions panel: wall shear stress, flow rate, and U and p along the vertical line 0.2 m behind the body; streamlines in the three-dimensional view."),
        ("p", "The measured y+ values agree with the estimate made after meshing. On the floor y+ lies between 11 and "
              "48, its area-weighted mean is 33 (estimate 28.9), and it is between 30 and 100 on 84% of the floor area. "
              "On the body y+ spreads from 10 to 1000; the face average shown by the panel is 114, the area-weighted "
              "mean 132. y+ is in the range 11–30 on 23% of the body surface, 30–100 on 29%, 100–300 on 37% and above "
              "300 on 11%. More than half of the area above 300 lies on the last 0.22 m of the body (the slant, the "
              "rear ends of the side faces and the vertical base)."),
        ("p", "The flow rates through the inlet and outlet patches are −110.40 and 110.40 m³/s; the sign gives the "
              "direction of the flow relative to the face normal. The Cp field is written to the time directory as "
              "*static(p)_coeff* and can be viewed in the *Results* panel. On the body Cp lies between −2.92 and 1.03; "
              "the value at the stagnation point slightly exceeds 1 because the outlet pressure (p∞ = 0) was taken as "
              "the reference, and the static pressure at the inlet is 30 m²/s² higher. On the line 0.2 m behind the "
              "body the flow is reversed between 0.066 and 0.106 m above the floor (smallest Ux = −4.2 m/s), and the "
              "velocity is below 20 m/s between 0.04 and 0.20 m. At 0.5 m behind the body there is no reversed flow; "
              "near the floor the velocity drops to 22 m/s, and above 0.12 m it exceeds 30 m/s."),
        ("h2", "Limitations"),
        ("p", "The program does not use two features that do not work reliably in the Windows build of OpenFOAM: "
              "patch and field names are written out one by one instead of dictionary keys with regular expressions, "
              "and compiled (coded) function objects are not generated. A function that is not in the catalogue can "
              "be run by name and arguments from the configured functions of OpenFOAM with the *Free function* "
              "option; the correctness of its parameters is then the user's responsibility."),

        ("h1", "Examining errors", "diag"),
        ("p", "When a job fails, myFoam reads the corresponding log file and explains the cause of the problem in the "
              "*Diagnostics* panel. The explanation gives the file, the dictionary path, the line numbers in the file "
              "and in the log, and the patch or field name where applicable; where the cause is known a correction is "
              "proposed and can be applied with one command. The *Pre-flight check* catches part of the same kinds of "
              "problem before the solver is run."),
        ("fig", "09-diagnostics.png", "The diagnostics panel: explanation of the *decomposePar* error in the Ahmed body "
                                      "example, the proposed corrections and the notes of the pre-flight check."),
        ("p", "{F:09-diagnostics} was taken after the *decomposePar* step of the Ahmed body example (Section "
              "{S:ahmed-run}) had failed. In the log file OpenFOAM only reported that the size of a list differed "
              "from the expected size. The diagnostics panel turned this message into an explanation stating that the "
              "field contains 844 822 values whereas the mesh consists of 842 340 cells, together with the name of the "
              "field (p), the file (*0/p*), the dictionary path (*internalField*), the line in the file (21) and the "
              "line in the log (151). The explanation gives the probable cause (the field was written for another "
              "mesh) and two remedies: to recreate the internal field with a uniform value, or to map the old solution "
              "onto the new mesh with *mapFields*."),
        ("p", "The correction *Convert internal field to a uniform value* writes the uniform value of one of the "
              "fixed-value boundaries of the field, or zero if there is none, into the internal field and keeps a "
              "backup of the previous file. The same operation is available in the *Initial Conditions* panel through "
              "the *Make uniform* button shown next to every field whose cell values are written as a list. In the "
              "example the inlet value (40, 0, 0) m/s was used for U and the outlet value 0 for p, and the job was "
              "restarted. The pre-flight section of the same panel listed, at the information level, entries in "
              "auxiliary fields written by *snappyHexMesh* (*nSurfaceLayers*, *thickness*, *thicknessFraction*) for a "
              "patch that does not exist in the mesh; these entries do not affect the solution."),
        ("p", "The main situations covered by the log analysis are missing dictionary entries and discretisation "
              "schemes, undefined or invalid boundary conditions, constraint-type mismatches, unknown model names "
              "(together with the list of valid options), the pressure reference, missing files, field files that "
              "belong to another mesh, syntax and dimension errors, parallel runs, mesh generation, function objects "
              "and thermophysical models. For diverging solutions the location of the region where the residuals "
              "grow quickly or the Courant number rises is marked in the three-dimensional view."),

        ("h1", "6. Conjugate heat transfer"),
        ("p", "In conjugate heat transfer (CHT) problems, convection in the fluid regions and conduction in the solid "
              "regions are solved together; examples include electronics cooling, heat exchangers and the thermal loading "
              "of walls. OpenFOAM provides the *chtMultiRegionSimpleFoam* solver for steady problems and "
              "*chtMultiRegionFoam* for transient ones. With these solvers every region has its own mesh, fields "
              "(*0/<region>*), physical properties (*constant/<region>*) and numerical settings (*system/<region>*); the "
              "kinds of the regions are listed in *constant/regionProperties*. On the surfaces where regions meet, the "
              "continuity of temperature and heat flux is ensured by the *turbulentTemperatureRadCoupledMixed* boundary "
              "condition."),
        ("h2", "6.1 Defining the regions", "cht-regions"),
        ("p", "A new CHT case is created by choosing one of these two solvers in the *New case* wizard. The wizard asks "
              "for the name, kind (fluid or solid) and material of every region and, for solid regions, the volumetric "
              "heat generation. The program creates the property and settings files of the regions and opens the case in "
              "the *Multi-Region (CHT)* panel. The mesh is first generated as one piece; every region must correspond to a "
              "cell zone (*cellZone*) of this mesh. Cell zones can be obtained in three ways:"),
        ("steps", [
            "On a *blockMesh* mesh, with box, cylinder and similar selections (*topoSet*). The wizard's *Channel mesh + "
            "solid blocks* option writes this ready-made for a rectangular channel with box-shaped solid regions.",
            "With *snappyHexMesh*, by giving one point inside every region (*locationsInMesh*). The surfaces of the solid "
            "parts and of the flow volume separate the regions.",
            "With an imported mesh that already defines cell zones (for example Fluent or STAR-CCM+ meshes).",
        ]),
        ("p", "When the geometry of the regions is prepared in the *CAD* panel, all steps of the second way are carried "
              "out by the *Export as multi-region* command (Section {S:cad-regions}): the surface, the region list and "
              "the region points are produced from the model, and a single-region case can be converted to a "
              "multi-region case at the same time."),
        ("p", "Cells that belong to no cell zone are added to a chosen fluid region. The *Split into regions* command runs "
              "*splitMeshRegions*, writes the mesh of every region separately, creates the region fields and couples the "
              "patches between regions (*<a>_to_<b>*) thermally. The *Region* selector in the top bar determines which "
              "region's files the *Physics*, *Boundary Conditions*, *Initial Conditions*, *Schemes* and *Solution "
              "settings* panels show. The outer surfaces of solid regions can be insulated, held at a fixed temperature, "
              "given a heat flux or an external convection condition; a contact resistance can be added to interfaces."),
        ("h2", "Example: a heated aluminium block in a channel", "cht-example"),
        ("p", "In the example case, an aluminium block of 0.03 × 0.01 × 0.02 m lies on the floor of an air channel that "
              "is 0.2 m long, 0.04 m high and 0.02 m wide. The block generates 1 W of heat, and the air enters the channel "
              "at 1 m/s and 300 K. As the Reynolds number based on the hydraulic diameter is about 1700, the flow is "
              "treated as laminar. The channel walls and the outer surfaces of the block are insulated, so heat can only "
              "pass into the air through the block–air interface. The case was created with the wizard's channel and "
              "solid block option; its parameters are listed in {T:cht}."),
        ("table", "Parameters of the heated block example", [
            ["Parameter", "Value"],
            ["Solver", "chtMultiRegionSimpleFoam (laminar)"],
            ["Regions", "hava (fluid), blok (solid, aluminium)"],
            ["Number of cells (total / block)", "20,000 / 750"],
            ["Inlet velocity and temperature", "1 m/s, 300 K"],
            ["Heat generation", "1 W"],
            ["Thermal conductivity of aluminium", "205 W/(m·K)"],
            ["Iterations / run time", "2000 / about 5 minutes"],
        ], [7.5, 8.5], "cht"),
        ("fig", "11-cht.png", "Heated block example: temperature in the solid and fluid regions on a common colour "
                              "scale (slice at z = 0.01 m) and the region temperature summary."),
        ("p", "At the end of the run the block temperature lies between 375.3 and 375.4 K; owing to the high thermal "
              "conductivity of aluminium, the temperature difference within the block stays below 0.1 K. Over the last "
              "1000 iterations the block temperature changes by 0.2 K. The 1 W of heat raises the mean temperature of the "
              "air, whose mass flow rate is about 9.3 × 10⁻⁴ kg/s, by about 1.1 K; the hot wake behind the block is "
              "clearly visible in {F:11-cht}. The temperature difference of 75 K between the block and the air, over an "
              "interface area of about 10⁻³ m², corresponds to a mean heat transfer coefficient of the order of "
              "13 W/(m²·K). The example uses a coarse mesh to demonstrate the workflow; an engineering study should "
              "examine mesh independence."),
        ("p", "OpenFOAM's own CHT tutorials (*Case → Tutorial*, for example *multiRegionHeater*) can be used as well. "
              "Their setup script (*Allrun.pre*) is offered as the first step in the *Run* panel."),
        ("h2", "6.3 Evaluating the results: energy balance, heat transfer coefficient and hot spot"),
        ("p", "For multi-region cases the *Results* panel contains the section *Heat balance and region temperatures*. "
              "The *Calculate* command produces three kinds of information from the fields stored at the selected time, "
              "without running the solver again ({F:16-cht-balance}). The first is the energy balance of the whole case: the "
              "heat sources in the solids, the enthalpy flow through inlets and outlets, the heat through external "
              "walls and, in transient runs, the heat stored in the regions are added up. If the difference between "
              "incoming and outgoing heat exceeds 2%, the program states that the solution may not have converged. The "
              "second is, for every wall and interface, the heat passing through it, the mean and maximum heat flux, "
              "the mean and maximum wall temperature, and the heat transfer coefficient h and Nusselt number Nu on the "
              "fluid side:"),
        ("p", "h = q_conv / (T_w − T_ref),     Nu = h·L / k(T_ref)"),
        ("p", "Here q_conv is the mean heat flux transferred by convection alone, T_w the mean wall temperature, T_ref "
              "the reference temperature, L the characteristic length and k the thermal conductivity of the fluid. By "
              "default T_ref is the mass-flow-weighted temperature of the fluid at the inlet and L the hydraulic "
              "diameter of the inlet cross-section; both can be changed. The heat through an interface is computed "
              "separately from both regions, and the difference is shown as a measure of the convergence of the "
              "coupling. The third is the region temperatures: the minimum, maximum and volume-weighted mean "
              "temperature of every region are listed, and the *Hot spot* button marks the hottest cell in the "
              "three-dimensional view. The *Color by heat flux* command writes the wall heat flux as a field and colours "
              "the surfaces by it."),
        ("fig", "16-cht-balance.png", "Energy balance, interface and wall heat fluxes, heat transfer coefficient and "
                                      "region temperatures of the heated block example; heat flux on the interface and "
                                      "the hot spot in the three-dimensional view."),
        ("p", "For the example of Section {S:cht-example}, after 2000 iterations the heat through the interface is 1.000 W on the "
              "solid side and 1.001 W on the fluid side, a difference of 0.08%. The mean heat flux on the interface is "
              "1001 W/m²; the maximum (1883 W/m²) occurs on the upstream face, where the cold air impinges. With a mean "
              "interface temperature of 375.39 K and T_ref = 300 K, the heat transfer coefficient is 13.28 W/(m²·K), "
              "and with L = 0.02667 m and k = 0.02609 W/(m·K) the Nusselt number is 13.57, in agreement with the rough "
              "estimate of Section {S:cht-example}. The hot spot, at 375.41 K (102.3 °C), lies on the insulated bottom face of the "
              "block, in a cell near its downstream edge."),
        ("p", "The energy balance, however, shows a difference of −3.7%, and the program warned that the solution may "
              "not have converged. The enthalpy flow leaving through the outlet (mass flow rate 9.29 × 10⁻⁴ kg/s, mean "
              "outlet temperature 301.09 K) is 1.038 W, which is larger than the 1 W generated in the block. Since the "
              "difference at the interface is small, the imbalance arises in the energy equation of the fluid region. "
              "When the run was continued to 4000 iterations, the block temperature stayed at 375.4 K and the heat "
              "transfer coefficient at 13.28 W/(m²·K), but the difference in the energy balance grew to −8.5%. "
              "Together with residuals that level off at about 10⁻³ (h) and 2 × 10⁻² (p_rgh), this behaviour points to "
              "time-dependent structures in the thermal wake behind the block that the steady solver cannot suppress. "
              "In such a case quantities of the solid, such as the block temperature, can be used; for quantities of "
              "the fluid, such as the outlet temperature, the problem should be solved as a transient with "
              "*chtMultiRegionFoam* and the results averaged over time."),
        ("h2", "6.4 Thermal radiation"),
        ("p", "Where natural convection is weak or surface temperatures are high, a large part of the heat may be "
              "transferred by radiation. In the *Thermal radiation* section of the *Multi-Region (CHT)* panel, the "
              "radiation model (*fvDOM* or *P1*), the absorption coefficient, the number of directions for fvDOM and "
              "the number of iterations between radiation solutions are chosen for every fluid region. fvDOM solves "
              "the radiation intensity in 4·nPhi·nTheta directions in three dimensions and is recommended for "
              "transparent media such as air; P1 solves a single field and is reliable only in absorbing (optically "
              "thick) media. Radiation is solved in the fluid regions only; solids are treated as opaque and enter "
              "through the emissivity of their surfaces. The emissivity ε is entered for every wall and interface; on "
              "interfaces the default is taken from the material of the solid, and values can be picked from a list of "
              "surfaces (for example polished aluminium 0.05, anodised aluminium 0.8, matt black paint 0.95). Inlet and "
              "outlet openings are treated as black bodies. The *Apply* command writes the *radiationProperties* and "
              "*boundaryRadiationProperties* dictionaries, the *G*, *IDefault* and *qr* fields and the radiation entries "
              "of the interface conditions."),
        ("p", "The example was solved again with the fvDOM model (nPhi = nTheta = 2, i.e. 16 directions, solved every "
              "iteration), taking the block surface as anodised aluminium (ε = 0.8) and the channel walls as ε = 0.9. "
              "{T:rad} compares the results with the solution without radiation. Of the 1 W crossing the interface, "
              "0.30 W was transferred by radiation and 0.70 W by convection, and the maximum block temperature fell "
              "from 375.4 K to 353.3 K, i.e. by 22 K. Since the channel walls are insulated (*zeroGradient*), the "
              "radiant energy falling on them leaves the model; the program reports this as a warning in the radiation "
              "section and shows it in the energy balance as heat leaving through the walls (0.29 W net). With "
              "radiation, the difference in the energy balance was 1.8%, below the 2% limit. In a real application the "
              "temperature of the channel walls, or their heat exchange with the surroundings, should be specified."),
        ("table", "Effect of radiation on the heated block example (2000 iterations)", [
            ["Quantity", "No radiation", "fvDOM, ε = 0.8"],
            ["Maximum block temperature [K]", "375.41", "353.29"],
            ["Heat through the interface, convection / radiation [W]", "1.00 / 0", "0.70 / 0.30"],
            ["Enthalpy flow through the outlet [W]", "1.038", "0.685"],
            ["Net radiation leaving through the walls [W]", "0", "0.29"],
            ["Heat transfer coefficient h [W/(m²·K)]", "13.28", "13.20"],
            ["Nusselt number", "13.57", "13.49"],
            ["Difference in the energy balance", "−3.7%", "1.8%"],
        ], [8.4, 3.6, 4.0], "rad"),

        ("h1", "7. Starter cases and advanced physical models"),
        ("p", "Models such as moving meshes, Lagrangian particles, combustion, cavitation and phase change require "
              "several OpenFOAM dictionaries to be set up consistently with each other. myFoam offers two routes for "
              "these models: complete starter cases whose parameters can be changed, and a separate settings section "
              "for each model in the *Physics & Models* panel."),
        ("h2", "7.1 Starter cases"),
        ("p", "The *Starter cases* tab of the *New case* window lists the eight cases of {T:starters} as cards grouped by "
              "category ({F:12-starters}). When a card is selected, the parameters of the case are shown in a form with their "
              "units and explanations; for the stirrer, for example, the rotational speed, the number of blades, the "
              "number of tank baffles, the kinematic viscosity and the number of revolutions to be simulated are "
              "entered. The parameters set not only initial values but also the geometry and the physical model. The "
              "*Create* command writes the mesh, the fields and the dictionaries and shows notes on the case and the "
              "list of steps to be run; *Run* starts these steps as a single job."),
        ("table", "Starter cases", [
            ["Case", "Solver", "Phenomenon"],
            ["Stirred tank (sliding mesh)", "pimpleFoam", "Bladed rotor turning at an AMI interface"],
            ["Oscillating cylinder", "pimpleFoam", "Mesh deformation (displacementLaplacian)"],
            ["Overset cylinder", "overPimpleDyMFoam", "Separate mesh moving over a background mesh"],
            ["Spring-mounted cylinder", "pimpleFoam", "Vortex-induced vibration, 6-DoF rigid body"],
            ["Channel flow with particles", "MPPICFoam", "Lagrangian particles, two-way coupling"],
            ["Methane–air counterflow flame", "reactingFoam", "Laminar diffusion flame, one-step chemistry"],
            ["Cavitating venturi", "interPhaseChangeFoam", "Evaporation in the throat (Schnerr–Sauer, Kunz, Merkle)"],
            ["Condensation on a cold wall", "interCondensating​EvaporatingFoam", "Liquid film on a wall below the "
             "saturation temperature"],
        ], [4.8, 4.9, 6.3], "starters"),
        ("fig", "12-starters.png", "Starter cases in the *New case* window and the parameters of the selected stirrer "
                                   "case."),
        ("h2", "7.2 Moving meshes"),
        ("p", "The *Moving mesh* section of the *Physics & Models* panel selects the kind of motion: static, solid-body "
              "motion, overset, deforming or six-degree-of-freedom mesh. Solid-body motion can be applied to a cell zone "
              "or to the whole mesh; rotation, angular oscillation, linear oscillation and translation are defined by "
              "a centre, an axis, a rotational speed, an amplitude and a frequency. The sliding interfaces between "
              "rotating and stationary zones (AMI pairs) are listed, and a warning is given if a rotating zone has no "
              "AMI interface. The *Show in 3D* command shows the moving zone and its axis in the three-dimensional "
              "view. In the *Results* panel the moved position of the mesh is read at every time step."),
        ("p", "In the stirrer starter case a four-bladed rotor turns at 60 rpm (ω = 6.283 rad/s), and the rotor zone "
              "is separated from the tank by a pair of *cyclicAMI* patches. On the two-dimensional mesh of 3070 cells, "
              "with a kinematic viscosity of 10⁻⁵ m²/s, the blade tip speed is 0.314 m/s and the Reynolds number based "
              "on the rotor diameter is about 3.1 × 10³. The run of two revolutions with *pimpleFoam* took about "
              "48 seconds."),
        ("h2", "7.3 Particles, combustion, cavitation and phase change"),
        ("p", "When a Lagrangian particle, combustion, cavitation or phase-change solver is selected, the *Physics & "
              "Models* panel shows sections specific to these models instead of the general turbulence and "
              "thermophysical sections: the particle cloud (injection, size distribution, wall interaction) and the "
              "continuous phase; the combustion model and reaction coefficients; the cavitation model and the vapour "
              "pressure; the saturation temperature or pressure and the model for phase change. A backup of the files "
              "concerned is taken before every write."),
        ("p", "In the particle-laden channel starter case, air enters the channel at 2 m/s, and solid particles with a "
              "mean diameter of 100 µm (standard deviation 10% of the diameter) and a density of 2500 kg/m³ are "
              "injected at the inlet at a mass flow rate of 0.5 g/s. The particles are represented by 5000 parcels per "
              "second. On a mesh of 500 cells, the run of 0.2 s with *MPPICFoam* took about 20 seconds. At the last "
              "time step the channel contains 578 parcels with diameters between 72 and 125 µm and a mean of 99.9 µm. "
              "The particle velocities have a mean of 1.69 m/s and a maximum of 2.06 m/s. Owing to gravity, the "
              "particles settle towards the floor of the channel as they move downstream ({F:13-particles}). In the "
              "*Particles* section of the *Results* panel the cloud is selected, the particles are coloured by "
              "diameter, velocity or any cloud field, and the point size is set; the number of parcels and the "
              "diameter and velocity statistics are given in the same section."),
        ("fig", "13-particles.png", "Channel flow with particles: parcels coloured by diameter (t = 0.2 s) and the "
                                    "statistics in the *Particles* section."),

        ("h1", "Parametric studies and mesh independence", "study"),
        ("h2", "8.1 Parametric studies and case comparison"),
        ("p", "The *Parametric Study* panel creates copies of a case with changed parameters (variants), runs them and "
              "collects their results in a table. The parameters that can be varied are boundary-condition values, "
              "the viscosity, the heat power in CHT cases, a cell-count factor of blockMesh, any dictionary entry, and "
              "named parameters of a CAD model sent to the case. When a CAD parameter is varied, the browser rebuilds "
              "the geometry (including 2D slices and zone bodies) for each combination; for every variant the server "
              "refits the background box and *snappyHexMesh* box regions at the same cell size, re-computes "
              "*locationInMesh* and re-meshes before running the solver. The values are combined either as a full "
              "factorial design (all combinations) or one at a time. The variants are created as separate cases in a "
              "*<case>_study* folder next to the case; the base case is never written. Variants run one after another "
              "or a given number at a time, optionally in parallel with MPI. For every variant the residuals and the "
              "convergence verdict, the engineering summary, the final values of function objects, the minimum and "
              "maximum of the fields, the values at chosen points, the number of cells and the run time are collected. "
              "The results are shown in a sortable table, can be saved as CSV and plotted against a parameter."),
        ("p", "The *Compare* panel places two to four cases (for example the variants of a study) side by side: the "
              "residual histories are drawn in one plot, the engineering summaries are listed with percentage "
              "differences relative to the first case, field values along a line are compared, and for cases on the "
              "same mesh the statistics of the difference field are computed."),
        ("h2", "8.2 Grid convergence index"),
        ("p", "In a *Mesh independence* study the uncertainty of the solution due to the mesh is estimated with the "
              "grid convergence index (GCI) proposed by Roache (1994), following the procedure of Celik et al. (2008). "
              "The program generates 3–5 meshes from the mesh of the base case with a constant refinement ratio "
              "(r ≥ 1.3); for blockMesh meshes the number of cells in each direction is scaled and the grading is kept, "
              "for snappyHexMesh meshes the background mesh is scaled. For a monitored quantity φ, the following values "
              "are computed from the results on the three finest meshes (1 denotes the finest mesh):"),
        ("steps", [
            "Representative cell size h = (V/N)^(1/3), or h = (A/N)^(1/2) for two-dimensional meshes; refinement ratios "
            "r₂₁ = h₂/h₁ and r₃₂ = h₃/h₂.",
            "Differences ε₂₁ = φ₂ − φ₁ and ε₃₂ = φ₃ − φ₂; if the ratio R = ε₂₁/ε₃₂ lies between 0 and 1 the "
            "convergence is monotonic, if it is negative it is oscillatory.",
            "Apparent order p = |ln|ε₃₂/ε₂₁| + q(p)| / ln r₂₁ with q(p) = ln[(r₂₁ᵖ − s)/(r₃₂ᵖ − s)] and "
            "s = sign(ε₃₂/ε₂₁), solved by fixed-point iteration.",
            "Richardson extrapolation φ_ext = (r₂₁ᵖ·φ₁ − φ₂)/(r₂₁ᵖ − 1), approximate relative error "
            "e_a = |(φ₁ − φ₂)/φ₁| and extrapolated relative error e_ext = |(φ_ext − φ₁)/φ_ext|.",
            "Fine-grid convergence index GCI_fine = 1.25·e_a/(r₂₁ᵖ − 1). If the ratio GCI₃₂/(r₂₁ᵖ·GCI₂₁) is close "
            "to 1, the solutions are in the asymptotic range.",
        ]),
        ("p", "The result is also summarised in plain language: the GCI is expressed as the numerical uncertainty of "
              "the quantity (for example ±0.0015); if the convergence is oscillatory or divergent, or the solutions are "
              "not in the asymptotic range, this is stated and finer meshes are recommended. An interrupted study can "
              "be resumed with the *Continue* command."),
        ("h2", "8.3 Example: lid-driven cavity"),
        ("p", "The method was applied to the lid-driven cavity flow at Re = 100 (*icoFoam*, base mesh of 64 × 64 cells, "
              "second-order discretisation). With a refinement ratio of 1.5, meshes of 96 × 96 (9216 cells), 64 × 64 "
              "(4096 cells) and 43 × 43 (1849 cells) were generated and the three variants were solved at the same "
              "time; the run times were 226, 103 and 61 s respectively. The monitored quantities are the horizontal "
              "velocity U_x at y = 0.4531 on the vertical centreline and the vertical velocity U_y at x = 0.2344 on the "
              "horizontal centreline. Point values are read from a second-order function fitted by least squares to "
              "the nearest cell centres, so that the values at exactly the same point are compared on all meshes. The "
              "results are given in {T:gci} and {F:14-gci}."),
        ("table", "Mesh independence results for the cavity flow (Re = 100)", [
            ["Quantity", "U_x (x = 0.5; y = 0.4531)", "U_y (x = 0.2344; y = 0.5)"],
            ["φ₁ / φ₂ / φ₃", "−0.21300 / −0.21172 / −0.20914", "0.17886 / 0.17789 / 0.17552"],
            ["Type of convergence (R)", "Monotonic (0.496)", "Monotonic (0.408)"],
            ["Apparent order p", "1.795", "2.286"],
            ["φ_ext", "−0.21420", "0.17949"],
            ["e_a (meshes 1–2)", "0.60%", "0.54%"],
            ["e_ext (meshes 1–2)", "0.56%", "0.35%"],
            ["GCI_fine", "0.70% (±0.0015)", "0.44% (±0.0008)"],
            ["Asymptotic ratio", "1.006", "1.005"],
        ], [4.6, 5.7, 5.7], "gci"),
        ("fig", "14-gci.png", "Mesh independence in the *Parametric Study* panel: results on the three meshes, GCI "
                              "calculation, verdict and the φ(h) plot."),
        ("p", "For both quantities the convergence is monotonic, and the apparent order lies between 1.8 and 2.3, "
              "consistent with the second-order schemes used. The fine-grid GCI is 0.70% for U_x and 0.44% for U_y. "
              "The asymptotic ratios close to 1 (1.006 and 1.005) show that the solutions are in the asymptotic range. "
              "From these results the program concluded that the fine mesh is sufficient."),

        ("h1", "Validation cases", "validation"),
        ("p", "The *Validation Cases* panel contains seven benchmark cases for checking against published data that "
              "the solution chain (mesh, boundary conditions, solver and post-processing) works correctly. The panel is "
              "used without opening a case: the *Create and run new case* command sets up the case, solves it and "
              "compares the results with the values given in the source. For every criterion the myFoam value, the "
              "reference value, the error and the tolerance are listed, an overall verdict (pass, warning or fail) is "
              "given, and the reference data are drawn as dashed lines in the same plot as the myFoam results "
              "({F:15-validation}). The *Re-evaluate* command repeats the comparison without solving again; the evaluation is "
              "written to *.myfoam/validation.json* in the case folder."),
        ("p", "The cases and their sources are: the lid-driven cavity at Re = 100 and Re = 1000 (Ghia et al., 1982); "
              "fully developed laminar flow between two parallel plates (plane Poiseuille flow, analytical solution); "
              "the flat-plate boundary layer (Blasius similarity solution; Schlichting and Gersten, 2017); periodic "
              "vortex shedding from a cylinder at Re = 100 (Strouhal number from Williamson, 1996; drag coefficient from "
              "Park et al., 1998); the turbulent backward-facing step (Driver and Seegmiller, 1985); and "
              "one-dimensional heat conduction through a two-layer composite wall (CHT, analytical solution with "
              "thermal resistances in series). {T:validation} gives the results of the runs made for this manual. The cases "
              "were solved at the same time on one computer, each on a single process; the run times range from 4 s "
              "(Poiseuille) to 1244 s (cylinder)."),
        ("table", "Results of the validation cases", [
            ["Case", "Cells", "Criterion", "Deviation", "Tolerance"],
            ["Cavity, Re = 100", "4096", "u(y), v(x): max. |Δ|/U", "0.0034; 0.0087", "0.02"],
            ["Cavity, Re = 1000", "16,384", "u(y), v(x): max. |Δ|/U", "0.0055; 0.0105", "0.03"],
            ["Plane Poiseuille", "3000", "dp/dx; u_max/U_mean", "0.22%; 0.11%", "1%"],
            ["Blasius plate", "7200", "Cf, x/L = 0.1–0.9 (mean)", "0.46%", "3%"],
            ["Cylinder, Re = 100", "14,432", "St; mean C_D", "0.25%; 2.3%", "3%; 5%"],
            ["Backward-facing step", "16,320", "x_r/h", "2.6%", "5%"],
            ["Composite wall (CHT)", "70", "T_interface; q", "< 10⁻⁹", "0.2%; 0.5%"],
        ], [4.2, 1.9, 4.8, 2.8, 2.3], "validation"),
        ("fig", "15-validation.png", "The *Validation Cases* panel: result of the cavity case at Re = 100, the "
                                     "criteria and the centreline velocity profiles compared with the data of Ghia "
                                     "et al. (1982)."),
        ("p", "All seven cases passed. In the cavity flows the largest deviation of the centreline velocities from the "
              "values of Ghia et al. (1982) is at most 1.05% of the lid velocity. For Poiseuille flow the pressure "
              "gradient is −1.1973 (analytical −1.2) and the ratio of maximum to mean velocity 1.4983 (analytical 1.5). "
              "On the Blasius plate Cf·√Re_x = 0.6615 at x/L = 0.5 (0.664 in the similarity solution). For the "
              "cylinder, nine periods in the interval t = 90–150 give a Strouhal number of 0.1654 (reference 0.165), "
              "a mean drag coefficient of 1.360 (reference 1.33) and a lift coefficient amplitude of 0.342. For the "
              "backward-facing step, the k-ω SST model with wall functions gives a reattachment length "
              "x_r/h = 6.10; the experimental value is 6.26 ± 0.10. For the composite wall the interface temperature "
              "(356.164 K) and the heat flux in both layers (89,863 W/m²) agree with the analytical solution to "
              "machine precision."),

        ("h1", "10. Report, animation, surface distribution and signal spectrum"),
        ("h2", "10.1 Case report"),
        ("p", "The *Report* panel collects the setup, mesh, convergence and results of a case in a single document. The "
              "report consists of eight sections: case information, mesh, boundary conditions, physical properties, "
              "numerical settings, convergence, results and images. Sections without data are switched off, and every "
              "section can be switched on or off separately. A title, an author and notes to be placed at the "
              "beginning of the report can be entered. The report is written as HTML, Word (DOCX) or both to the "
              "*<case>/report* folder; the HTML file contains its images. The report text is produced in Turkish in "
              "the Turkish interface and in English in the other languages, and charts are drawn on a white background "
              "even when the interface uses the dark theme. Images are added from the three-dimensional view prepared "
              "in the *Results* panel (*Add view to report*) or from the surface-distribution and spectrum plots (*Add "
              "to report*), and a caption can be written for each."),
        ("h2", "10.2 Animation"),
        ("p", "The *Export animation (GIF / WebM)* section of the *Results* panel records the three-dimensional view "
              "frame by frame over a chosen time interval. The start and end times, the step between the time steps "
              "used, the frame rate and the image width are chosen. GIF files are produced by the program's own "
              "encoder, WebM files by the video encoder of the browser. In moving-mesh cases the motion of the mesh is "
              "included in the animation."),
        ("h2", "10.3 Surface distribution"),
        ("p", "The *Surface distribution (Cp, Cf — wall slice)* section cuts a wall patch with a plane and plots, along "
              "the cut, the pressure coefficient Cp = (p − p∞)/(½ρU∞²), the skin-friction coefficient "
              "Cf = |τ_w|/(½ρU∞²), the pressure, the wall shear stress, the wall heat flux, y+ and the temperature "
              "against the arc length or an axis. The reference pressure, velocity and density can be edited; for "
              "incompressible solvers the pressure is kinematic, so ρ = 1 is used. The results can be saved as CSV or "
              "added to the report. As an example, the cylinder case of Chapter {S:validation} (D = 1 m, U∞ = 1 m/s) was cut at its "
              "mid-plane at t = 150. At the front stagnation point Cp = 1.12, the minimum Cp = −1.25 occurs about 84° "
              "from the stagnation point, and at the rear point Cp = −0.68. Since the pressure at the outlet (0) was "
              "used as p∞, the stagnation value is slightly above 1; the difference disappears when the static "
              "pressure of the free stream is entered."),
        ("h2", "10.4 Signal spectrum"),
        ("p", "The *Signal spectrum (FFT: probes, force coefficients)* section computes the amplitude spectrum of time "
              "series in the *postProcessing* folder, such as probes, forces and force coefficients; the same window "
              "opens from the *Spectrum (FFT)* button of the *Plots* panel. The signal in the chosen time interval is "
              "resampled at equal intervals, its linear trend is removed and it is multiplied by a Hann window; the "
              "dominant frequency is located between neighbouring frequency bins by Gaussian interpolation. When a "
              "characteristic length L and velocity U are entered, the Strouhal number St = f·L/U is computed; a "
              "warning is given if the window is shorter than five periods. For the cylinder case, the spectrum of the "
              "lift coefficient over t = 90–150 (about 9.9 periods) has its dominant frequency at 0.1653 Hz with an "
              "amplitude of 0.342; with D = 1 m and U = 1 m/s, St = 0.165. This agrees with the value of 0.1654 that "
              "the validation panel computes from zero crossings. As expected, the drag coefficient oscillates at twice "
              "this frequency (0.331 Hz)."),

        ("h1", "11. Remote runs"),
        ("p", "The *Remote Run* panel sends a case over SSH to a Linux workstation or a compute cluster. A connection "
              "profile consists of the user and host name, the port, the key file, the remote working folder, the "
              "OpenFOAM environment file (*bashrc*), commands to be run beforehand, the job scheduler (none, SLURM or "
              "PBS), the number of processes and the MPI command, and is stored in "
              "*%USERPROFILE%\\.myfoam\\remote.json*. Only key-based login is supported; no password is asked for or "
              "stored. The *Test connection* command shows the operating system, the number of cores, the OpenFOAM "
              "version of the remote system, whether the solver and the *mpirun*, *sbatch* and *qsub* commands are "
              "available, and the free disk space."),
        ("p", "The *Submit* command uploads the case (optionally with its mesh) to the remote folder and starts the run "
              "script, which can be previewed before it is sent. If the number of processes is greater than one, "
              "*decomposeParDict* is updated accordingly; when a scheduler is selected, the job is queued. The "
              "*Remote jobs* list shows the status of each job, a live plot of the residuals and the last lines of the "
              "log file, and a job can be cancelled. The *Download results* command downloads the latest or all time "
              "steps, the *postProcessing* folder and the logs. The *processor* folders are not downloaded, and files "
              "are only extracted inside the case folder. The *Run remotely…* button of the *Run* panel also opens "
              "this panel."),

        ("h1", "12. History, updates and privacy"),
        ("h2", "12.1 Case history"),
        ("p", "The *History* panel keeps snapshots of the setup of a case. A snapshot contains the files in the "
              "*system*, *constant* (without the mesh), *0*, *0.orig* and *.myfoam* folders. Snapshots are taken by hand "
              "with the *Take snapshot* command, or automatically before risky operations such as refreshing a "
              "template, changing the solver or model, or changing the list of CHT regions. Unchanged files are stored "
              "as links to the previous snapshot and take no extra disk space. The differences between two snapshots, "
              "or between a snapshot and the current setup, are shown file by file and line by line. All files or "
              "selected files can be restored; a snapshot of the current state is taken before restoring. Important "
              "snapshots can be pinned to protect them from automatic clean-up."),
        ("h2", "12.2 Updates"),
        ("p", "The *Check for updates* command in the *Settings* window queries the latest release on GitHub only when "
              "the user presses it; the program does not connect to the network by itself. If a new release exists "
              "for the Windows package, the *Download and install* command downloads the new *myFoam.exe*, compares its "
              "size and SHA-256 digest with the values published in the release record and restarts the program; if "
              "no digest is published, nothing is installed. Small fixes to the runtime travel inside *myFoam.exe*, so "
              "the whole package need not be downloaded again for an update. Every release also publishes the plain "
              "*myFoam.exe* and the checksum list *SHA256SUMS.txt*."),
        ("h2", "12.3 Security and privacy"),
        ("p", "The server only accepts connections from the local computer (127.0.0.1). On a computer shared by several "
              "users, connections from operating-system accounts other than the one that started the server are "
              "refused. The server's responses forbid framing by other pages and MIME-type sniffing, and set, zone and "
              "file names and paths are validated on the server. In exported case archives (zip) and in reports, the "
              "path of the user's home folder is replaced with *~* and the computer name with *<host>*, so that shared "
              "files contain neither the user name nor the computer name."),

        ("h1", "13. User code: the compiler panel"),
        ("p", "The *Compiler* panel makes it possible to start a new boundary condition, function object or solver "
              "project from the OpenFOAM templates, or to copy and modify an existing solver. The source code is edited "
              "in the panel's editor, and the *Build* command runs *wmake*. Compiler errors are listed with explanations "
              "and mapped to the corresponding line of the user's code. Compiled libraries appear in the "
              "boundary-condition lists automatically. These functions also work on Windows. {F:10-compiler} shows a new "
              "boundary-condition project."),
        ("fig", "10-compiler.png", "The compiler panel: a new boundary-condition project and the C++ editor."),

        ("h1", "14. Licence and attribution"),
        ("p", "The source code of myFoam itself is released into the public domain (The Unlicense). The author sets no "
              "licence conditions for this software; it may be downloaded, used, modified and distributed freely. The "
              "software is provided as is, without any warranty, and computational results should be verified before "
              "they are used in engineering decisions."),
        ("p", "The OpenFOAM (GPL v3), Python, numpy, Microsoft MPI and MSYS2/GCC components of the Windows package are "
              "subject to their own licences; the licence texts are in the *lisanslar* folder of the package. This "
              "offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the OpenFOAM "
              "software via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks."),
        ("p", f"Contact: {AUTHOR}, {CONTACT}"),

        ("h1u", "References"),
        ("refs", [
            "Ahmed, S. R., Ramm, G. and Faltin, G. (1984). Some salient features of the time-averaged ground vehicle "
            "wake. *SAE Technical Paper 840300*.",
            "Celik, I. B., Ghia, U., Roache, P. J., Freitas, C. J., Coleman, H. and Raad, P. E. (2008). Procedure for "
            "estimation and reporting of uncertainty due to discretization in CFD applications. *Journal of Fluids "
            "Engineering*, 130(7), 078001.",
            "Driver, D. M. and Seegmiller, H. L. (1985). Features of a reattaching turbulent shear layer in divergent "
            "channel flow. *AIAA Journal*, 23(2), 163–171.",
            "Ghia, U., Ghia, K. N. and Shin, C. T. (1982). High-Re solutions for incompressible flow using the "
            "Navier-Stokes equations and a multigrid method. *Journal of Computational Physics*, 48(3), 387–411.",
            "Lienhart, H. and Becker, S. (2003). Flow and turbulence structure in the wake of a simplified car model. "
            "*SAE Technical Paper 2003-01-0656*.",
            "Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering applications. "
            "*AIAA Journal*, 32(8), 1598–1605.",
            "OpenCFD Ltd. (2026). *OpenFOAM User Guide, v2606*. https://www.openfoam.com",
            "Park, J., Kwon, K. and Choi, H. (1998). Numerical solutions of flow past a circular cylinder at Reynolds "
            "numbers up to 160. *KSME International Journal*, 12(6), 1200–1205.",
            "Roache, P. J. (1994). Perspective: a method for uniform reporting of grid refinement studies. *Journal "
            "of Fluids Engineering*, 116(3), 405–413.",
            "Schlichting, H. and Gersten, K. (2017). *Boundary-Layer Theory* (9th ed.). Springer, Berlin.",
            "Thibault, W. C. and Naylor, B. F. (1987). Set operations on polyhedra using binary space partitioning "
            "trees. *Computer Graphics (SIGGRAPH '87)*, 21(4), 153–162.",
            "Weller, H. G., Tabor, G., Jasak, H. and Fureby, C. (1998). A tensorial approach to computational continuum "
            "mechanics using object-oriented techniques. *Computers in Physics*, 12(6), 620–631.",
            "Williamson, C. H. K. (1996). Vortex dynamics in the cylinder wake. *Annual Review of Fluid Mechanics*, "
            "28, 477–539.",
        ]),
    ],
}

CONTENT = {"tr": TR, "en": EN}
