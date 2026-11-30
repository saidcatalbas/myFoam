# Text of the user manuals (tools/manual/build_manual.py).
# Inline markup: *italic* for interface labels, file names and terms. Block kinds: h1, h2, p, steps, fig, table, refs.
VERSION = "1.7.0"
AUTHOR = "Salih Said ÇATALBAŞ"
CONTACT = "saidcatalbas@gmail.com"

TR = {
    "file": "myFoam-Kilavuz-TR.docx",
    "shots": "",
    "title": "myFoam Kullanım Kılavuzu",
    "subtitle": "OpenFOAM v2606 için Web Tabanlı Kullanıcı Arayüzü",
    "doc_kind": "Kullanım Kılavuzu",
    "version_line": "Sürüm {v}",
    "date": "Kasım 2026",
    "toc": "İçindekiler",
    "toc_empty": "İçindekiler listesini görmek için bu alana sağ tıklayıp Alanı Güncelleştir komutunu seçiniz.",
    "figure": "Şekil",
    "table": "Tablo",
    "body": [
        ("h1", "1. Giriş"),
        ("h2", "1.1 Amaç ve kapsam"),
        ("p", "myFoam, açık kaynaklı hesaplamalı akışkanlar dinamiği yazılımı OpenFOAM v2606 için geliştirilmiş, web "
              "tarayıcısında çalışan bir kullanıcı arayüzüdür. Program, bir analizin geometri hazırlığından sonuçların "
              "değerlendirilmesine kadar uzanan aşamalarını tek bir pencerede toplar: geometri oluşturma, hesaplama ağı "
              "üretimi, fiziksel modelin ve sınır koşullarının tanımlanması, çözücünün yürütülmesi, sonuçların "
              "görselleştirilmesi ve hataların incelenmesi. Arayüzün yaptığı her değişiklik OpenFOAM'ın kendi sözlük "
              "dosyalarına yazılır; dolayısıyla myFoam ile hazırlanan bir vaka, komut satırından da aynı biçimde "
              "çalıştırılabilir."),
        ("p", "Bu kılavuz, programın kurulumunu ve temel kullanımını, araç gövdesi etrafındaki üç boyutlu dış akışı "
              "konu alan bir örnek üzerinden anlatmaktadır. Okuyucunun sonlu hacimler yönteminin ve OpenFOAM vaka "
              "yapısının temel kavramlarına aşina olduğu varsayılmıştır. OpenFOAM'ın kendisine ilişkin ayrıntılar için "
              "kaynakçada verilen kullanıcı kılavuzuna başvurulmalıdır (OpenCFD, 2026)."),
        ("h2", "1.2 Sistem gereksinimleri"),
        ("p", "Windows paketi, OpenFOAM'ın resmî Windows derlemesini, gömülü bir Python yorumlayıcısını, paralel "
              "hesaplama için Microsoft MPI kütüphanesini ve kullanıcı kodunun derlenmesi için MSYS2/GCC araçlarını "
              "içerir. Bu nedenle ayrıca bir kurulum, yönetici izni ya da internet bağlantısı gerekmez. Önerilen donanım "
              "Tablo 1'de verilmiştir. Kaynak koddan çalıştırıldığında program, OpenFOAM v2606 kurulu bir Linux "
              "sisteminde ya da WSL ortamında da kullanılabilir."),
        ("table", "Önerilen sistem özellikleri", [
            ["Bileşen", "En az", "Önerilen"],
            ["İşletim sistemi", "Windows 10, 64 bit", "Windows 11, 64 bit"],
            ["Bellek", "8 GB", "16 GB ve üzeri"],
            ["İşlemci", "4 çekirdek", "8 çekirdek ve üzeri"],
            ["Disk alanı", "2 GB", "SSD üzerinde ek vaka alanı"],
            ["Tarayıcı", "WebGL2 destekli Edge veya Chrome", "Güncel Edge veya Chrome"],
        ], [4.0, 5.5, 6.5]),
        ("p", "Bellek gereksinimi büyük ölçüde hücre sayısına bağlıdır. Bir milyon hücrelik bir hesaplama ağı için "
              "yaklaşık 1–2 GB bellek ayrılması gerektiği kabul edilebilir."),
        ("h2", "1.3 Yazım kuralları"),
        ("p", "Metinde arayüzdeki düğme, panel ve alan adları ile dosya adları eğik yazı ile gösterilmiştir (örneğin "
              "*Mesh oluştur* düğmesi, *system/controlDict* dosyası). Ekran görüntüleri arayüzün Türkçe sürümünden "
              "alınmıştır."),

        ("h1", "2. Kurulum ve ilk çalıştırma"),
        ("p", "Program, *myFoam-1.7.0-windows.zip* adlı tek bir arşiv olarak dağıtılır. Kurulum aşağıdaki adımlardan "
              "oluşur:"),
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
              "paneline geçer. Çubuğun sağındaki *EN* düğmesi arayüzü İngilizceye çevirir; düğme bu durumda *TR* "
              "olarak görünür ve yeniden Türkçeye dönmek için kullanılır. Dil seçimi sonraki açılışlar için saklanır."),
        ("p", "Formlardaki girdiler, OpenFOAM sözlüklerinde yalnızca ilgili satırı değiştirir. Dosyadaki açıklamalar, "
              "*#include* yönergeleri ve makro tanımları korunur ve her değişiklikten önce dosyanın bir yedeği alınır. "
              "Önceki sürümlere *Dosyalar* panelindeki *Geçmiş* bölümünden ulaşılabilir."),

        ("h1", "4. Örnek uygulama: Ahmed gövdesi etrafında akış"),
        ("h2", "4.1 Problemin tanımı"),
        ("p", "Ahmed gövdesi, taşıt aerodinamiğinde iz bölgesi yapısını ve arka yüz eğiminin sürükleme kuvvetine "
              "etkisini incelemek için yaygın olarak kullanılan basitleştirilmiş bir araç modelidir (Ahmed vd., 1984). "
              "Bu bölümde boyu 1,044 m, genişliği 0,389 m ve yüksekliği 0,288 m olan, ön köşeleri 0,1 m yarıçapla "
              "yuvarlatılmış ve arka üst yüzü 25° eğimli bir gövde ele alınmıştır. Gövde zeminden 0,05 m yukarıdadır; "
              "orijinal deney modelindeki taşıyıcı ayaklar sadelik için modele eklenmemiştir."),
        ("p", "Serbest akış hızı, Lienhart ve Becker (2003) deneylerinde olduğu gibi 40 m/s alınmıştır. Havanın "
              "kinematik viskozitesi 1,5 × 10⁻⁵ m²/s kabul edildiğinde, gövde boyuna dayalı Reynolds sayısı yaklaşık "
              "2,8 × 10⁶ olur. Akış sıkıştırılamaz ve zamandan bağımsız kabul edilmiş, türbülans k-ω SST modeliyle "
              "(Menter, 1994) ve duvar fonksiyonları kullanılarak modellenmiştir. Hesaplamada OpenFOAM'ın *simpleFoam* "
              "çözücüsü kullanılmıştır."),
        ("h2", "4.2 Vakanın oluşturulması"),
        ("p", "Yeni bir vaka *Vaka* panelindeki *Yeni vaka* komutuyla oluşturulur. Vakaya *ahmed* adı verilir, çözücü "
              "olarak *simpleFoam*, türbülans modeli olarak *kOmegaSST* seçilir. Program bu seçimlere uygun *system*, "
              "*constant* ve *0* klasörlerini hazır şablonlardan oluşturur."),
        ("h2", "4.3 Geometrinin hazırlanması"),
        ("p", "Gövde, *CAD* panelinde parametrik olarak çizilmiştir. Yan profil, köşe noktaları x–y düzleminde verilerek "
              "*Profil çek* komutuyla tanımlanmış ve gövde genişliği kadar çekilmiştir. Ardından gövdenin çevresine "
              "uzunluğu 7,3 m, genişliği 2,4 m ve yüksekliği 1,15 m olan bir rüzgâr tüneli kutusu yerleştirilmiş ve "
              "gövde bu kutudan çıkarılmıştır. Bu işlem, hesaplama ağının üretileceği akış hacmini doğrudan verir. "
              "Gövde ön alanının tünel kesitine oranı yaklaşık %4'tür."),
        ("fig", "01-cad.png", "CAD panelinde tünel içindeki gövde ve yüzlere verilen yama adları."),
        ("p", "Yüzlerin adları, *Sınırlar* bölümündeki *Yüz seçerek adlandır* komutuyla üç boyutlu görünümde yüzlere "
              "tıklanarak verilir. Aynı adı taşıyan yüzler, hesaplama ağında tek bir yama oluşturur. Bu örnekte giriş "
              "yüzü *inlet*, çıkış yüzü *outlet*, zemin *ground*, tünelin yan ve üst yüzleri *sides*, gövde yüzeyleri "
              "ise *ahmed* olarak adlandırılmıştır. *triSurface'e kaydet* komutu modeli kapalı ve çok bölgeli bir STL "
              "dosyası olarak *constant/triSurface* klasörüne yazar."),
        ("h2", "4.4 Hesaplama ağının oluşturulması"),
        ("p", "Hesaplama ağı *snappyHexMesh* ile üretilmiştir. *Mesh* panelindeki sihirbaz, giriş ve çıkış yüzleri "
              "bulunan kapalı bir STL dosyasını iç akış hacmi olarak tanır, arka plan kutusunu (*blockMeshDict*) yazar ve "
              "akışkan bölgesinin içinde bir *locationInMesh* noktası belirler. Gövde yüzeyleri için inceltme seviyeleri "
              "4 ve 5, keskin kenarlar için 6 seçilmiştir. Duvar fonksiyonu kullanıldığından ilk hücre kalınlığı, hedef "
              "y+ değeri 30 olacak biçimde korelasyondan hesaplanmış ve gövde ile zemin üzerine üç sınır tabakası "
              "eklenmiştir. Sihirbaz, işlem başlamadan önce hücre sayısını tahmin eder; bu örnek için tahmin yaklaşık "
              "600 bin hücredir."),
        ("fig", "02-snappy-wizard.png", "snappyHexMesh sihirbazı: tahmini hücre sayısı, duvarlara ait y+ tahmini ve "
                                        "hesaplama ağı sonrası denetim."),
        ("p", "Hesaplama ağı sekiz işlemcide paralel olarak yaklaşık dört dakikada üretilmiştir. Ortaya çıkan ağın "
              "özellikleri Tablo 2'de, gövde üzerindeki yüzey ağı ise Şekil 3'te gösterilmiştir. *checkMesh* tüm "
              "denetimlerden geçmiştir."),
        ("table", "Hesaplama ağının özellikleri", [
            ["Özellik", "Değer"],
            ["Hücre sayısı", "844 822"],
            ["Altı yüzlü / prizma / çok yüzlü hücre", "780 262 / 1 474 / 63 070"],
            ["En büyük ortogonal olmama açısı", "64,7°"],
            ["Ortalama ortogonal olmama açısı", "7,4°"],
            ["En büyük çarpıklık", "2,39"],
            ["Gövde üzerindeki ortalama ilk hücre kalınlığı", "3,2 mm"],
        ], [9.5, 6.5]),
        ("fig", "03-mesh-yplus.png", "Hesaplama ağının kalite raporu ve gövde üzerindeki yüzey ağı."),
        ("h2", "4.5 Fiziksel model ve sınır koşulları"),
        ("p", "Sınır koşulları, her yamaya bir rol atanarak tanımlanır. Rol, o yamadaki bütün alanların (U, p, k, ω, "
              "νt) sınır koşullarını birbiriyle tutarlı biçimde üretir. *Sınır Koşulları* panelindeki *Rolleri otomatik "
              "ata* komutu yama adlarından ve tiplerinden yararlanarak Tablo 3'teki atamayı önermiştir."),
        ("table", "Yamalara atanan roller", [
            ["Yama", "Rol", "Hız koşulu"],
            ["inlet", "Hız girişi", "Sabit hız, 40 m/s"],
            ["outlet", "Basınç çıkışı", "inletOutlet"],
            ["sides", "Kaymalı duvar", "slip"],
            ["ground, ahmed", "Duvar", "noSlip"],
        ], [4.0, 5.0, 7.0]),
        ("fig", "04-boundary.png", "Sınır koşulları paneli: yama listesi, rol ataması ve alanlara ait koşullar."),
        ("p", "Girişte türbülans yoğunluğu %1 alınmış, uzunluk ölçeği giriş kesitinin hidrolik çapının 0,07 katı olarak "
              "hesaplanmıştır. İç alan başlangıç değerleri giriş koşullarıyla aynı seçilmiştir. Bu ayarların ardından "
              "*Ön kontrol* komutu ile kurulum denetlenmiş ve bir sonraki bölümde ele alınan eksik şema uyarısı "
              "dışında bir sorun bulunmamıştır."),
        ("h2", "4.6 Çözümün yürütülmesi"),
        ("p", "*Çalıştır* paneli, vakanın durumuna göre uygun adımları önerir. Bu örnekte başlangıç alanını oluşturmak "
              "için *potentialFoam*, ardından *simpleFoam* seçilmiş ve çözüm sekiz işlemcide paralel olarak "
              "yürütülmüştür. Program hesaplama ağını *decomposePar* ile ayrıştırır ve çözüm sonunda sonuçları "
              "*reconstructPar* ile birleştirir. Çözüm boyunca artıklar, Courant sayısı ve sürükleme katsayısı gibi "
              "izlenen büyüklükler eş zamanlı olarak çizilir (Şekil 5)."),
        ("fig", "05-run.png", "Çözüm sırasında artıkların ve kuvvet katsayılarının eş zamanlı izlenmesi."),
        ("p", "Çözüm 400 iterasyon sürdürülmüştür. Hız ve türbülans büyüklüklerinin artıkları başlangıç değerlerine "
              "göre bir ila iki buçuk mertebe azalmıştır; basınç artığı ise *potentialFoam* ile oluşturulan başlangıç "
              "alanı sayesinde zaten düşük bir değerden başlamıştır. Sürükleme katsayısı son 50 iterasyonda 0,55'ten "
              "0,53'e inerek değişmeye devam etmiş, kaldırma katsayısı ise periyodik olarak salınmıştır; bu durum iz bölgesindeki "
              "zamana bağlı yapıların kararlı çözümle tam olarak bastırılamadığını göstermektedir. Bu nedenle çözüm tam olarak yakınsamış sayılmamalı, nicel "
              "karşılaştırmalar için daha uzun bir çözüm yürütülmelidir. *Yaz ve durdur* komutu, çözümü güvenli "
              "biçimde sonlandırarak o anki alanları diske yazar."),
        ("h2", "4.7 Sonuçların incelenmesi"),
        ("p", "*Sonuçlar* paneli üç boyutlu görünüm boş olarak açılır. Görüntülenecek içerik paneldeki *Görünüm* "
              "seçimiyle belirlenir: *Mesh* seçeneği yüzeyleri hücre kenarlarıyla, *Sonuç (alan)* seçeneği ise seçili "
              "alanla renklendirilmiş yüzeyleri gösterir. Şekil 6'da simetri düzlemindeki hız büyüklüğü verilmiştir. "
              "Eğik arka yüzde akışın ayrıldığı ve gövdenin arkasında düşük hızlı bir iz bölgesi oluştuğu "
              "görülmektedir."),
        ("fig", "06-results.png", "Simetri düzleminde hız büyüklüğü; eğik arka yüzde akış ayrılması ve iz bölgesi."),
        ("p", "Akım çizgileri ve eş değer yüzeyleri OpenFOAM'ın kendi fonksiyon nesneleriyle hesaplanır. Şekil 7'deki akım "
              "çizgileri, gövdenin önüne yerleştirilen bir tohum çizgisinden başlatılmıştır; arka köşelerden ayrılan "
              "ve iz bölgesinde birbirine sarılan iki girdap açıkça izlenebilmektedir."),
        ("fig", "07-streamlines.png", "Gövde etrafındaki akım çizgileri (hız büyüklüğüne göre renklendirilmiş)."),
        ("p", "Mühendislik özeti, yazılmış alanlardan çözücüyü yeniden çalıştırmadan hesaplanır. Özet; yamalardan geçen "
              "debiyi ve giriş–çıkış dengesini, basınç düşümünü, duvar başına y+ değerlerini ve kuvvet katsayılarını "
              "içerir. Bu örnekte süreklilik hatası %0,006 olarak bulunmuştur. Sürükleme katsayısı yalnızca basınç "
              "kuvvetinden 0,50, OpenFOAM'ın *forceCoeffs* fonksiyon nesnesiyle viskoz kuvvet de dahil edilerek 0,53 "
              "olarak hesaplanmıştır."),
        ("fig", "08-engineering.png", "Mühendislik özeti ve gövde üzerindeki basınç dağılımı."),
        ("p", "Hesaplanan sürükleme katsayısı, 25° eğimli gövde için deneylerde bildirilen yaklaşık 0,29 değerinin "
              "(Ahmed vd., 1984) belirgin biçimde üzerindedir. Bu fark beklenmedik değildir; örnek, yöntemin "
              "gösterilmesi amacıyla görece kaba bir ağ ve kısa bir çözüm süresiyle hazırlanmıştır. Farkın başlıca "
              "nedenleri; duvar fonksiyonlarının ayrılmış akıştaki sınırlı doğruluğu, zeminin hareketsiz ve kaymaz "
              "kabul edilmesi, taşıyıcı ayakların modellenmemesi ve iz bölgesinde ağın yeterince inceltilmemesidir. "
              "Doğrulama amaçlı bir çalışmada ağ bağımsızlığı incelenmeli, iz bölgesi ayrıca inceltilmeli ve deney "
              "koşullarına uygun zemin koşulu kullanılmalıdır."),

        ("h1", "5. Hataların incelenmesi"),
        ("p", "Bir iş başarısız olduğunda myFoam ilgili log dosyasını okur ve *Teşhis* panelinde sorunun nedenini "
              "açıklar. Açıklamada sorunun bulunduğu dosya, sözlük yolu, satır numarası ve varsa yama adı yer alır; "
              "çözümü bilinen durumlarda düzeltme tek bir komutla uygulanabilir. *Ön kontrol*, aynı türden sorunları "
              "çözücü çalıştırılmadan önce de yakalar."),
        ("fig", "09-diagnostics.png", "Teşhis paneli: eksik ayrıklaştırma şeması, dosya ve satır bilgisi ile önerilen "
                                      "düzeltme."),
        ("p", "Örnek uygulamada *potentialFoam*, basınç alanını hesaplarken *system/fvSchemes* dosyasında "
              "*div(div(phi,U))* terimi için bir şema bulamadığından durmuştur. Teşhis paneli eksik girdiyi ve "
              "önerilen değeri (*Gauss linear*) göstermiş, düzeltme uygulandıktan sonra çözüm sorunsuz biçimde "
              "yeniden başlatılmıştır. Iraksayan çözümlerde, artıkların hızla büyüdüğü ya da Courant sayısının "
              "yükseldiği bölgenin konumu üç boyutlu görünümde işaretlenir."),

        ("h1", "6. Katı–akışkan eşlenik ısı transferi"),
        ("p", "Eşlenik ısı transferi (CHT) problemlerinde akışkan bölgelerdeki taşınımla katı bölgelerdeki iletim aynı "
              "anda çözülür; örnekler arasında elektronik soğutma, ısı değiştiricileri ve cidar ısıl yüklemeleri sayılabilir. "
              "OpenFOAM bu problemler için kararlı durumda *chtMultiRegionSimpleFoam*, zamana bağlı durumda "
              "*chtMultiRegionFoam* çözücülerini sağlar. Bu çözücülerde her bölgenin kendi hesaplama ağı, alanları "
              "(*0/<bölge>*), fiziksel özellikleri (*constant/<bölge>*) ve sayısal ayarları (*system/<bölge>*) bulunur; "
              "bölgelerin türleri *constant/regionProperties* dosyasında listelenir. Bölgelerin temas ettiği yüzeylerde "
              "sıcaklık ve ısı akısının sürekliliği *turbulentTemperatureRadCoupledMixed* sınır koşuluyla sağlanır."),
        ("h2", "6.1 Bölgelerin tanımlanması"),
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
        ("p", "Hiçbir hücre bölgesine girmeyen hücreler, seçilen bir akışkan bölgeye katılır. *Bölgelere ayır* komutu "
              "*splitMeshRegions* aracını çalıştırır, her bölgenin ağını ayrı olarak yazar, bölge alanlarını oluşturur ve "
              "bölgeler arasındaki yamaları (*<a>_to_<b>*) ısıl olarak bağlar. Üst çubuktaki *Bölge* seçimi, *Fizik*, "
              "*Sınır Koşulları*, *Başlangıç*, *Şemalar* ve *Çözüm Ayarları* panellerinin hangi bölgenin dosyalarını "
              "gösterdiğini belirler. Katı bölgelerde dış yüzeyler yalıtılmış, sabit sıcaklıklı, ısı akısı verilmiş ya da "
              "dış taşınımlı olarak tanımlanabilir; arayüzlere temas direnci eklenebilir."),
        ("h2", "6.2 Örnek: kanal içinde ısıtılan alüminyum blok"),
        ("p", "Örnek vakada 0,2 m uzunluğunda, 0,04 m yüksekliğinde ve 0,02 m genişliğinde bir hava kanalının tabanında "
              "0,03 × 0,01 × 0,02 m boyutlarında bir alüminyum blok bulunmaktadır. Blokta 1 W ısı üretilmekte, hava kanala "
              "1 m/s hız ve 300 K sıcaklıkla girmektedir. Hidrolik çapa dayalı Reynolds sayısı yaklaşık 1700 olduğundan "
              "akış laminer kabul edilmiştir. Kanalın duvarları ve bloğun dış yüzeyleri yalıtılmıştır; ısı yalnızca "
              "blok–hava arayüzünden havaya geçebilir. Vaka, sihirbazın kanal ve katı blok seçeneğiyle oluşturulmuştur."),
        ("table", "Isıtılan blok örneğinin parametreleri", [
            ["Parametre", "Değer"],
            ["Çözücü", "chtMultiRegionSimpleFoam (laminer)"],
            ["Bölgeler", "hava (akışkan), blok (katı, alüminyum)"],
            ["Hücre sayısı (toplam / blok)", "20 000 / 750"],
            ["Giriş hızı ve sıcaklığı", "1 m/s, 300 K"],
            ["Isı üretimi", "1 W"],
            ["Alüminyumun ısıl iletkenliği", "205 W/(m·K)"],
            ["İterasyon sayısı / çözüm süresi", "2000 / yaklaşık 5 dakika"],
        ], [7.5, 8.5]),
        ("fig", "11-cht.png", "Isıtılan blok örneği: katı ve akışkan bölgelerinde ortak renk ölçeğiyle sıcaklık "
                              "dağılımı (z = 0,01 m kesiti) ve bölge sıcaklık özeti."),
        ("p", "Çözüm sonunda blok sıcaklığı 375,3–375,4 K aralığındadır; alüminyumun yüksek ısıl iletkenliği nedeniyle "
              "blok içindeki sıcaklık farkı 0,1 K'nin altında kalmıştır. Son 1000 iterasyonda blok sıcaklığındaki değişim "
              "0,2 K'dir. 1 W'lık ısı, kütle debisi yaklaşık 9,3 × 10⁻⁴ kg/s olan havanın ortalama sıcaklığını yaklaşık "
              "1,1 K yükseltir; Şekil 10'da bloğun arkasındaki sıcak iz bölgesi açıkça görülmektedir. Blok ile hava "
              "arasındaki 75 K'lik sıcaklık farkı, yaklaşık 10⁻³ m²'lik arayüz alanı üzerinden 13 W/(m²·K) mertebesinde "
              "bir ortalama ısı taşınım katsayısına karşılık gelir. Bu örnek, iş akışını göstermek amacıyla kaba bir ağla "
              "hazırlanmıştır; mühendislik amaçlı bir çalışmada ağ bağımsızlığı incelenmelidir."),
        ("p", "OpenFOAM'ın kendi CHT örnekleri (*Vaka → Tutorial*, örneğin *multiRegionHeater*) de kullanılabilir. Bu "
              "örneklerin hazırlık betiği (*Allrun.pre*) *Çalıştır* panelinde ilk adım olarak önerilir."),

        ("h1", "7. Kullanıcı kodu: derleyici paneli"),
        ("p", "*Derleyici* paneli, OpenFOAM şablonlarından yeni bir sınır koşulu, fonksiyon nesnesi ya da çözücü "
              "projesi başlatmayı veya var olan bir çözücüyü kopyalayarak değiştirmeyi sağlar. Kaynak kod panelin "
              "düzenleyicisinde değiştirilir ve *Derle* komutuyla *wmake* çalıştırılır. Derleyici hataları açıklamalı "
              "olarak listelenir ve kullanıcının kodundaki ilgili satıra eşlenir. Derlenen kütüphaneler sınır koşulu "
              "listelerinde kendiliğinden görünür. Bu işlevler Windows üzerinde de çalışır."),
        ("fig", "10-compiler.png", "Derleyici paneli: yeni bir sınır koşulu projesi ve C++ düzenleyicisi."),

        ("h1", "8. Lisans ve atıf"),
        ("p", "myFoam'un kendi kaynak kodu kamu malı olarak yayımlanmıştır (The Unlicense). Yazar bu yazılım için bir "
              "lisans koşulu öne sürmez; yazılım dilendiği gibi indirilebilir, kullanılabilir, değiştirilebilir ve "
              "dağıtılabilir. Yazılım olduğu gibi, hiçbir garanti verilmeksizin sunulmaktadır ve hesaplama sonuçları "
              "mühendislik kararlarında kullanılmadan önce doğrulanmalıdır."),
        ("p", "Windows paketinde yer alan OpenFOAM (GPL v3), Python, numpy, Microsoft MPI ve MSYS2/GCC bileşenleri "
              "kendi lisanslarına tabidir; lisans metinleri paketteki *lisanslar* klasöründedir. Bu yazılım OpenCFD "
              "Limited tarafından onaylanmamış veya desteklenmemiştir. OPENFOAM® ve OpenCFD®, OpenFOAM yazılımının "
              "üreticisi ve dağıtıcısı olan OpenCFD Limited'in ticari markalarıdır."),
        ("p", f"İletişim: {AUTHOR}, {CONTACT}"),

        ("h1", "Kaynakça"),
        ("refs", [
            "Ahmed, S. R., Ramm, G. ve Faltin, G. (1984). Some salient features of the time-averaged ground vehicle "
            "wake. *SAE Technical Paper 840300*.",
            "Lienhart, H. ve Becker, S. (2003). Flow and turbulence structure in the wake of a simplified car model. "
            "*SAE Technical Paper 2003-01-0656*.",
            "Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering applications. "
            "*AIAA Journal*, 32(8), 1598–1605.",
            "OpenCFD Ltd. (2026). *OpenFOAM User Guide, v2606*. https://www.openfoam.com",
            "Weller, H. G., Tabor, G., Jasak, H. ve Fureby, C. (1998). A tensorial approach to computational "
            "continuum mechanics using object-oriented techniques. *Computers in Physics*, 12(6), 620–631.",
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
    "date": "November 2026",
    "toc": "Contents",
    "toc_empty": "To display the table of contents, right-click here and choose Update Field.",
    "figure": "Figure",
    "table": "Table",
    "body": [
        ("h1", "1. Introduction"),
        ("h2", "1.1 Purpose and scope"),
        ("p", "myFoam is a browser-based user interface for OpenFOAM v2606, the open-source computational fluid dynamics "
              "software. It brings the stages of an analysis together in a single window, from the preparation of the "
              "geometry to the evaluation of the results: geometry modelling, mesh generation, the definition of the "
              "physical model and the boundary conditions, running the solver, visualising the results and examining "
              "errors. Every change made in the interface is written to OpenFOAM's own dictionary files, so a case "
              "prepared with myFoam can equally be run from the command line."),
        ("p", "This manual describes the installation and basic use of the program by means of an example, the "
              "three-dimensional external flow around a vehicle body. The reader is assumed to be familiar with the "
              "basic concepts of the finite-volume method and with the structure of an OpenFOAM case. For details of "
              "OpenFOAM itself, the user guide listed in the references should be consulted (OpenCFD, 2026)."),
        ("h2", "1.2 System requirements"),
        ("p", "The Windows package contains the official Windows build of OpenFOAM, an embedded Python interpreter, the "
              "Microsoft MPI library for parallel computation and the MSYS2/GCC tools for compiling user code. No "
              "separate installation, administrator rights or internet connection are therefore required. The "
              "recommended hardware is given in Table 1. When run from the source code, the program can also be used "
              "on a Linux system or under WSL with OpenFOAM v2606 installed."),
        ("table", "Recommended system configuration", [
            ["Component", "Minimum", "Recommended"],
            ["Operating system", "Windows 10, 64-bit", "Windows 11, 64-bit"],
            ["Memory", "8 GB", "16 GB or more"],
            ["Processor", "4 cores", "8 cores or more"],
            ["Disk space", "2 GB", "Additional space for cases on an SSD"],
            ["Browser", "Edge or Chrome with WebGL2", "Current Edge or Chrome"],
        ], [4.0, 5.5, 6.5]),
        ("p", "The memory requirement depends mainly on the number of cells. Roughly 1–2 GB of memory should be allowed "
              "for a mesh of one million cells."),
        ("h2", "1.3 Conventions"),
        ("p", "Names of buttons, panels and fields in the interface, as well as file names, are set in italics (for "
              "example the *Generate mesh* button or the *system/controlDict* file). The screenshots were taken from the "
              "English version of the interface."),

        ("h1", "2. Installation and first start"),
        ("p", "The program is distributed as a single archive named *myFoam-1.7.0-windows.zip*. Installation consists "
              "of the following steps:"),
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
              "button opens the solution panel. The *EN* button on the right of the bar switches the interface to "
              "English; the button then reads *TR* and switches back to Turkish. The choice of language is kept for "
              "later sessions."),
        ("p", "Entries made in the forms change only the corresponding line of an OpenFOAM dictionary. Comments, "
              "*#include* directives and macro definitions in the file are preserved, and a backup of the file is taken "
              "before every change. Earlier versions are available under *History* in the *Files* panel."),

        ("h1", "4. Worked example: flow around the Ahmed body"),
        ("h2", "4.1 Problem definition"),
        ("p", "The Ahmed body is a simplified vehicle model widely used in vehicle aerodynamics to study the structure "
              "of the wake and the effect of the rear slant on the drag force (Ahmed et al., 1984). This chapter "
              "considers a body 1.044 m long, 0.389 m wide and 0.288 m high, with the front edges rounded with a radius "
              "of 0.1 m and the upper rear surface inclined at 25°. The body stands 0.05 m above the ground; the "
              "supporting stilts of the original experimental model were omitted for simplicity."),
        ("p", "As in the experiments of Lienhart and Becker (2003), the free-stream velocity is 40 m/s. With a kinematic "
              "viscosity of air of 1.5 × 10⁻⁵ m²/s, the Reynolds number based on the body length is about 2.8 × 10⁶. The "
              "flow is treated as incompressible and steady, and turbulence is modelled with the k-ω SST model (Menter, "
              "1994) using wall functions. The computation uses OpenFOAM's *simpleFoam* solver."),
        ("h2", "4.2 Creating the case"),
        ("p", "A new case is created with the *New case* command in the *Case* panel. The case is named *ahmed*, "
              "*simpleFoam* is chosen as the solver and *kOmegaSST* as the turbulence model. The program then creates the "
              "*system*, *constant* and *0* folders from templates that match these choices."),
        ("h2", "4.3 Preparing the geometry"),
        ("p", "The body was drawn parametrically in the *CAD* panel. The side profile was defined with the *Extrude "
              "profile* command by entering its corner points in the x–y plane, and extruded by the width of the body. A "
              "wind-tunnel box 7.3 m long, 2.4 m wide and 1.15 m high was then placed around the body, and the body was "
              "subtracted from the box. This operation directly yields the fluid volume in which the mesh is generated. "
              "The ratio of the frontal area of the body to the tunnel cross-section is about 4%."),
        ("fig", "01-cad.png", "The body inside the tunnel in the CAD panel, with the patch names given to the faces."),
        ("p", "Faces are named with the *Name faces by picking* command in the *Boundaries* section, by clicking the "
              "faces in the three-dimensional view. Faces with the same name form one patch of the mesh. In this example "
              "the inlet face is named *inlet*, the outlet face *outlet*, the floor *ground*, the side and top walls of "
              "the tunnel *sides*, and the surfaces of the body *ahmed*. The *Save to triSurface* command writes the "
              "model as a closed, multi-region STL file to the *constant/triSurface* folder."),
        ("h2", "4.4 Generating the mesh"),
        ("p", "The mesh was generated with *snappyHexMesh*. The wizard in the *Mesh* panel recognises a closed STL file "
              "with inlet and outlet faces as an internal flow volume, writes the background box (*blockMeshDict*) and "
              "places a *locationInMesh* point inside the fluid region. Refinement levels 4 and 5 were chosen for the "
              "surfaces of the body and level 6 for sharp edges. Since wall functions are used, the first cell "
              "thickness was calculated from a correlation for a target y+ of 30, and three boundary layers were added "
              "on the body and the ground. Before it starts, the wizard estimates the number of cells, which for this "
              "example is about 600 thousand."),
        ("fig", "02-snappy-wizard.png", "The snappyHexMesh wizard: estimated cell count, estimated y+ of the walls and "
                                        "the post-mesh audit."),
        ("p", "The mesh was generated in parallel on eight processes in about four minutes. Its properties are listed "
              "in Table 2, and the surface mesh on the body is shown in Figure 3. *checkMesh* passed all checks."),
        ("table", "Properties of the mesh", [
            ["Property", "Value"],
            ["Number of cells", "844,822"],
            ["Hexahedra / prisms / polyhedra", "780,262 / 1,474 / 63,070"],
            ["Maximum non-orthogonality", "64.7°"],
            ["Average non-orthogonality", "7.4°"],
            ["Maximum skewness", "2.39"],
            ["Average first-cell thickness on the body", "3.2 mm"],
        ], [9.5, 6.5]),
        ("fig", "03-mesh-yplus.png", "Quality report of the mesh and the surface mesh on the body."),
        ("h2", "4.5 Physical model and boundary conditions"),
        ("p", "Boundary conditions are defined by assigning a role to each patch. A role generates mutually consistent "
              "boundary conditions for all fields on that patch (U, p, k, ω, νt). The *Assign roles automatically* "
              "command in the *Boundary Conditions* panel proposed the assignment in Table 3 from the names and types of "
              "the patches."),
        ("table", "Roles assigned to the patches", [
            ["Patch", "Role", "Velocity condition"],
            ["inlet", "Velocity inlet", "Fixed velocity, 40 m/s"],
            ["outlet", "Pressure outlet", "inletOutlet"],
            ["sides", "Slip wall", "slip"],
            ["ground, ahmed", "Wall", "noSlip"],
        ], [4.0, 5.0, 7.0]),
        ("fig", "04-boundary.png", "The boundary conditions panel: list of patches, role assignment and the conditions "
                                   "of the fields."),
        ("p", "At the inlet a turbulence intensity of 1% was used, and the length scale was calculated as 0.07 times the "
              "hydraulic diameter of the inlet cross-section. The initial values of the internal field were set equal "
              "to the inlet conditions. The setup was then checked with the *Pre-flight check* command, which found no "
              "problem apart from the missing scheme discussed in the following chapter."),
        ("h2", "4.6 Running the solution"),
        ("p", "The *Run* panel suggests the steps that suit the state of the case. In this example *potentialFoam* was "
              "selected to create the initial field, followed by *simpleFoam*, and the solution was run in parallel on "
              "eight processes. The program decomposes the mesh with *decomposePar* and reconstructs the results with "
              "*reconstructPar* at the end. During the run, the residuals, the Courant number and monitored quantities "
              "such as the drag coefficient are plotted as they are computed. After the run, the same histories can be examined "
              "in the *Plots* panel; Figure 5 shows the history of the force coefficients."),
        ("fig", "05-run.png", "History of the force coefficients of the run in the Plots panel."),
        ("p", "The solution was continued for 400 iterations. The residuals of the velocity and turbulence quantities "
              "fell by one to two and a half orders of magnitude relative to their initial values; the pressure "
              "residual started from an already low value thanks to the initial field produced by *potentialFoam*. Over "
              "the last 50 iterations the drag coefficient was still changing, decreasing from 0.55 to 0.53, and the lift "
              "coefficient oscillated periodically, which shows that the unsteady structures of the wake cannot be fully "
              "suppressed by a steady solution. The solution should therefore not be regarded as fully converged, and a longer run is needed for "
              "quantitative comparisons. The *Write and stop* command ends the solution safely and writes the current "
              "fields to disk."),
        ("h2", "4.7 Examining the results"),
        ("p", "The *Results* panel opens with an empty three-dimensional view. What is displayed is chosen with the "
              "*View* switch in the panel: *Mesh* shows the surfaces with their cell edges, *Result (field)* shows the "
              "surfaces coloured by the selected field. Figure 6 shows the velocity magnitude on the symmetry plane. The "
              "flow separates on the slanted rear surface, and a low-velocity wake forms behind the body."),
        ("fig", "06-results.png", "Velocity magnitude on the symmetry plane; flow separation on the slanted rear "
                                  "surface and the wake."),
        ("p", "Streamlines and iso-surfaces are computed with OpenFOAM's own function objects. The streamlines in "
              "Figure 7 were started from a seed line placed in front of the body; the two vortices that separate from "
              "the rear corners and wind around each other in the wake can be followed clearly."),
        ("fig", "07-streamlines.png", "Streamlines around the body, coloured by velocity magnitude."),
        ("p", "The engineering summary is computed from the stored fields without running the solver again. It "
              "contains the flow rate through each patch and the inflow–outflow balance, the pressure drop, the y+ "
              "values of each wall and the force coefficients. In this example the continuity error is 0.006%. The drag "
              "coefficient is 0.50 from the pressure force alone and 0.53 when the viscous force is included through "
              "OpenFOAM's *forceCoeffs* function object."),
        ("fig", "08-engineering.png", "The engineering summary and the pressure distribution on the body."),
        ("p", "The computed drag coefficient is clearly above the value of about 0.29 reported in experiments for the "
              "25° body (Ahmed et al., 1984). The difference is not unexpected: the example was prepared with a "
              "relatively coarse mesh and a short run in order to demonstrate the method. The main reasons for the "
              "difference are the limited accuracy of wall functions in separated flow, the stationary no-slip ground, "
              "the omission of the stilts and the lack of additional refinement in the wake. A validation study should "
              "examine mesh independence, refine the wake region separately and use a ground condition that matches the "
              "experiment."),

        ("h1", "5. Examining errors"),
        ("p", "When a job fails, myFoam reads the corresponding log file and explains the cause of the problem in the "
              "*Diagnostics* panel. The explanation names the file, the dictionary path, the line number and, where "
              "applicable, the patch concerned; when the remedy is known, it can be applied with a single command. The "
              "*Pre-flight check* catches the same kinds of problems before the solver is run."),
        ("fig", "09-diagnostics.png", "The diagnostics panel: missing discretisation scheme, file and line information "
                                      "and the suggested fix."),
        ("p", "In the worked example *potentialFoam* stopped while computing the pressure field because no scheme was "
              "given for the term *div(div(phi,U))* in *system/fvSchemes*. The diagnostics panel showed the missing entry "
              "and the suggested value (*Gauss linear*); after the fix was applied, the solution was restarted without "
              "further problems. For diverging solutions, the location of the region where the residuals grow rapidly "
              "or the Courant number rises is marked in the three-dimensional view."),

        ("h1", "6. Conjugate heat transfer"),
        ("p", "In conjugate heat transfer (CHT) problems, convection in the fluid regions and conduction in the solid "
              "regions are solved together; examples include electronics cooling, heat exchangers and the thermal loading "
              "of walls. OpenFOAM provides the *chtMultiRegionSimpleFoam* solver for steady problems and "
              "*chtMultiRegionFoam* for transient ones. With these solvers every region has its own mesh, fields "
              "(*0/<region>*), physical properties (*constant/<region>*) and numerical settings (*system/<region>*); the "
              "kinds of the regions are listed in *constant/regionProperties*. On the surfaces where regions meet, the "
              "continuity of temperature and heat flux is ensured by the *turbulentTemperatureRadCoupledMixed* boundary "
              "condition."),
        ("h2", "6.1 Defining the regions"),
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
        ("p", "Cells that belong to no cell zone are added to a chosen fluid region. The *Split into regions* command runs "
              "*splitMeshRegions*, writes the mesh of every region separately, creates the region fields and couples the "
              "patches between regions (*<a>_to_<b>*) thermally. The *Region* selector in the top bar determines which "
              "region's files the *Physics*, *Boundary Conditions*, *Initial Conditions*, *Schemes* and *Solution "
              "settings* panels show. The outer surfaces of solid regions can be insulated, held at a fixed temperature, "
              "given a heat flux or an external convection condition; a contact resistance can be added to interfaces."),
        ("h2", "6.2 Example: a heated aluminium block in a channel"),
        ("p", "In the example case, an aluminium block of 0.03 × 0.01 × 0.02 m lies on the floor of an air channel that "
              "is 0.2 m long, 0.04 m high and 0.02 m wide. The block generates 1 W of heat, and the air enters the channel "
              "at 1 m/s and 300 K. As the Reynolds number based on the hydraulic diameter is about 1700, the flow is "
              "treated as laminar. The channel walls and the outer surfaces of the block are insulated, so heat can only "
              "pass into the air through the block–air interface. The case was created with the wizard's channel and "
              "solid block option."),
        ("table", "Parameters of the heated block example", [
            ["Parameter", "Value"],
            ["Solver", "chtMultiRegionSimpleFoam (laminar)"],
            ["Regions", "hava (fluid), blok (solid, aluminium)"],
            ["Number of cells (total / block)", "20,000 / 750"],
            ["Inlet velocity and temperature", "1 m/s, 300 K"],
            ["Heat generation", "1 W"],
            ["Thermal conductivity of aluminium", "205 W/(m·K)"],
            ["Iterations / run time", "2000 / about 5 minutes"],
        ], [7.5, 8.5]),
        ("fig", "11-cht.png", "Heated block example: temperature in the solid and fluid regions on a common colour "
                              "scale (slice at z = 0.01 m) and the region temperature summary."),
        ("p", "At the end of the run the block temperature lies between 375.3 and 375.4 K; owing to the high thermal "
              "conductivity of aluminium, the temperature difference within the block stays below 0.1 K. Over the last "
              "1000 iterations the block temperature changes by 0.2 K. The 1 W of heat raises the mean temperature of the "
              "air, whose mass flow rate is about 9.3 × 10⁻⁴ kg/s, by about 1.1 K; the hot wake behind the block is "
              "clearly visible in Figure 10. The temperature difference of 75 K between the block and the air, over an "
              "interface area of about 10⁻³ m², corresponds to a mean heat transfer coefficient of the order of "
              "13 W/(m²·K). The example uses a coarse mesh to demonstrate the workflow; an engineering study should "
              "examine mesh independence."),
        ("p", "OpenFOAM's own CHT tutorials (*Case → Tutorial*, for example *multiRegionHeater*) can be used as well. "
              "Their setup script (*Allrun.pre*) is offered as the first step in the *Run* panel."),

        ("h1", "7. User code: the compiler panel"),
        ("p", "The *Compiler* panel makes it possible to start a new boundary condition, function object or solver "
              "project from the OpenFOAM templates, or to copy and modify an existing solver. The source code is edited "
              "in the panel's editor, and the *Build* command runs *wmake*. Compiler errors are listed with explanations "
              "and mapped to the corresponding line of the user's code. Compiled libraries appear in the "
              "boundary-condition lists automatically. These functions also work on Windows."),
        ("fig", "10-compiler.png", "The compiler panel: a new boundary-condition project and the C++ editor."),

        ("h1", "8. Licence and attribution"),
        ("p", "The source code of myFoam itself is released into the public domain (The Unlicense). The author sets no "
              "licence conditions for this software; it may be downloaded, used, modified and distributed freely. The "
              "software is provided as is, without any warranty, and computational results should be verified before "
              "they are used in engineering decisions."),
        ("p", "The OpenFOAM (GPL v3), Python, numpy, Microsoft MPI and MSYS2/GCC components of the Windows package are "
              "subject to their own licences; the licence texts are in the *lisanslar* folder of the package. This "
              "offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the OpenFOAM "
              "software via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks."),
        ("p", f"Contact: {AUTHOR}, {CONTACT}"),

        ("h1", "References"),
        ("refs", [
            "Ahmed, S. R., Ramm, G. and Faltin, G. (1984). Some salient features of the time-averaged ground vehicle "
            "wake. *SAE Technical Paper 840300*.",
            "Lienhart, H. and Becker, S. (2003). Flow and turbulence structure in the wake of a simplified car model. "
            "*SAE Technical Paper 2003-01-0656*.",
            "Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering applications. "
            "*AIAA Journal*, 32(8), 1598–1605.",
            "OpenCFD Ltd. (2026). *OpenFOAM User Guide, v2606*. https://www.openfoam.com",
            "Weller, H. G., Tabor, G., Jasak, H. and Fureby, C. (1998). A tensorial approach to computational continuum "
            "mechanics using object-oriented techniques. *Computers in Physics*, 12(6), 620–631.",
        ]),
    ],
}

CONTENT = {"tr": TR, "en": EN}
