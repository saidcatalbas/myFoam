# Text of the user manuals (tools/manual/build_manual.py).
# Inline markup: *italic* for interface labels, file names and terms. Block kinds: h1, h2, p, steps, fig, table, refs.
VERSION = "1.8.0"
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
        ("p", "Sonraki bölümlerde eşlenik ısı transferi, hazır başlangıç vakaları ve gelişmiş fizik modelleri, parametrik "
              "çalışmalar ve mesh bağımsızlığı, doğrulama vakaları, raporlama araçları, uzak çalıştırma ve vaka geçmişi "
              "ele alınmıştır. Bu bölümlerde verilen sayısal sonuçlar, kılavuzun hazırlanması sırasında myFoam 1.8.0 ile "
              "Windows üzerinde yürütülen çözümlerden alınmıştır."),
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
        ("p", "Program, *myFoam-1.8.0-windows.zip* adlı tek bir arşiv olarak dağıtılır. Kurulum aşağıdaki adımlardan "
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
              "paneline geçer. *Rehber* düğmesi; ilk vaka, CAD, CHT ve sonuçlar gibi konularda panelleri adım adım "
              "tanıtan rehberli turları açar ve her adımda ilgili arayüz öğesini vurgular. Çubuğun sağındaki dil düğmesi "
              "etkin dilin kısaltmasını (örneğin *TR*) gösterir ve arayüz dilinin seçildiği bir menü açar: *Türkçe*, "
              "*English*, *Deutsch*, *Español* ve *中文*. Dil değişikliği menüleri, panelleri, iletileri ve grafik "
              "etiketlerini kapsar; seçim sonraki açılışlar için saklanır."),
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
              "Gövde ön alanının tünel kesitine oranı yaklaşık %4'tür. Modelin CAD panelindeki "
              "görünümü Şekil 1'de verilmiştir."),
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
              "600 bin hücredir (Şekil 2)."),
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
              "ata* komutu yama adlarından ve tiplerinden yararlanarak Tablo 3'teki atamayı önermiştir. Panelin "
              "görünümü Şekil 4'te verilmiştir."),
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
              "olarak hesaplanmıştır (Şekil 8)."),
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
              "açıklar (Şekil 9). Açıklamada sorunun bulunduğu dosya, sözlük yolu, satır numarası ve varsa yama adı yer alır; "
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
              "blok–hava arayüzünden havaya geçebilir. Vaka, sihirbazın kanal ve katı blok seçeneğiyle oluşturulmuştur; parametreleri Tablo 4'te "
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
        ("h2", "6.3 Sonuçların değerlendirilmesi: enerji dengesi, ısı taşınım katsayısı ve sıcak nokta"),
        ("p", "Çok bölgeli vakalarda *Sonuçlar* panelinde *Isı dengesi ve bölge sıcaklıkları* bölümü bulunur. *Hesapla* "
              "komutu, seçili zaman adımında yazılmış alanlardan ve çözücüyü yeniden çalıştırmadan üç tür bilgi üretir "
              "(Şekil 11). Birincisi bütün vakanın enerji dengesidir: katılardaki ısı kaynakları, giriş ve çıkışlardan "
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
        ("p", "Bölüm 6.2'deki örnek için 2000 iterasyon sonunda arayüzden geçen ısı, katı tarafında 1,000 W, akışkan "
              "tarafında 1,001 W olarak hesaplanmıştır; fark %0,08'dir. Ortalama arayüz ısı akısı 1001 W/m²'dir; en "
              "büyük değer (1883 W/m²) soğuk havanın çarptığı akış yukarı yüzdedir. Ortalama arayüz sıcaklığı 375,39 K "
              "ve T_ref = 300 K ile ısı taşınım katsayısı 13,28 W/(m²·K), L = 0,02667 m ve k = 0,02609 W/(m·K) ile "
              "Nusselt sayısı 13,57 bulunmuştur; Bölüm 6.2'deki kaba tahminle uyumludur. En sıcak nokta 375,41 K "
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
              "(nPhi = nTheta = 2, yani 16 yön; her iterasyonda çözüm) yeniden çözülmüştür. Sonuçlar Tablo 5'te "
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
        ], [8.4, 3.6, 4.0]),

        ("h1", "7. Hazır başlangıç vakaları ve gelişmiş fizik modelleri"),
        ("p", "Hareketli mesh, Lagrange parçacıkları, yanma, kavitasyon ve faz değişimi gibi modeller, OpenFOAM'da "
              "birden fazla sözlüğün birbiriyle tutarlı biçimde düzenlenmesini gerektirir. myFoam bu modeller için iki "
              "yol sunar: kurulumu tamamlanmış ve parametreleri değiştirilebilen başlangıç vakaları ile *Fizik & Model* "
              "panelinde her model için ayrı ayar bölümleri."),
        ("h2", "7.1 Hazır başlangıç vakaları"),
        ("p", "*Yeni vaka* penceresinin *Hazır başlangıç vakaları* sekmesi, Tablo 6'daki sekiz vakayı kategorilere "
              "ayrılmış kartlar hâlinde listeler (Şekil 12). Bir kart seçildiğinde vakanın parametreleri, birimleri ve "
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
        ], [4.8, 4.9, 6.3]),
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
              "kanal tabanına doğru çökmektedir (Şekil 13). *Sonuçlar* panelindeki *Parçacıklar* bölümünde bulut "
              "seçilir, parçacıklar çapa, hıza ya da herhangi bir bulut alanına göre renklendirilir ve nokta boyutu "
              "değiştirilir; parsel sayısı ile çap ve hız istatistikleri aynı bölümde verilir."),
        ("fig", "13-particles.png", "Parçacıklı kanal akışı: çapa göre renklendirilmiş parseller (t = 0,2 s) ve "
                                    "*Parçacıklar* bölümündeki istatistikler."),

        ("h1", "8. Parametrik çalışma ve mesh bağımsızlığı"),
        ("h2", "8.1 Parametrik çalışma ve vaka karşılaştırma"),
        ("p", "*Parametrik Çalışma* paneli, bir vakanın parametreleri değiştirilmiş kopyalarını (varyantlarını) "
              "oluşturur, çalıştırır ve sonuçlarını bir tabloda toplar. Değiştirilebilecek parametreler; sınır koşulu "
              "değerleri, viskozite, CHT vakalarında ısı gücü, blockMesh hücre sayısı çarpanı ve herhangi bir sözlük "
              "girdisidir. Değerler tam faktöriyel (bütün kombinasyonlar) ya da tek tek (her seferinde bir parametre) "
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
              "Tablo 7'de ve Şekil 14'te verilmiştir."),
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
        ], [4.6, 5.7, 5.7]),
        ("fig", "14-gci.png", "*Parametrik Çalışma* panelinde mesh bağımsızlığı: üç ağın sonuçları, GCI hesabı, karar "
                              "metni ve φ(h) grafiği."),
        ("p", "Her iki büyüklükte yakınsama monotondur ve görünür mertebe, kullanılan ikinci mertebeden şemalarla "
              "uyumlu olarak 1,8–2,3 aralığındadır. İnce ağın GCI değeri U_x için %0,70, U_y için %0,44'tür. Asimptotik "
              "oranların 1'e yakın olması (1,006 ve 1,005), çözümlerin asimptotik bölgede olduğunu gösterir. Program bu "
              "sonuçlardan ince ağın yeterli olduğu kararını vermiştir."),

        ("h1", "9. Doğrulama vakaları"),
        ("p", "*Doğrulama Vakaları* paneli, çözüm zincirinin (hesaplama ağı, sınır koşulları, çözücü ve son işlem) "
              "doğru çalıştığını yayımlanmış verilerle denetlemek için yedi kıyaslama vakası içerir. Panel bir vaka "
              "açmadan kullanılır: *Yeni vaka oluştur ve çalıştır* komutu vakayı kurar, çözer ve sonuçları kaynakta "
              "verilen değerlerle karşılaştırır. Her ölçüt için myFoam değeri, referans değeri, hata ve tolerans "
              "listelenir, genel karar (geçti, uyarı ya da kaldı) verilir ve referans veriler kesikli çizgiyle myFoam "
              "sonuçlarıyla aynı grafikte çizilir (Şekil 15). *Yeniden değerlendir* komutu çözümü tekrarlamadan "
              "karşılaştırmayı yeniler; değerlendirme vaka klasöründeki *.myfoam/validation.json* dosyasına yazılır."),
        ("p", "Vakalar ve kaynakları şunlardır: kapak sürüklemeli kavite, Re = 100 ve Re = 1000 (Ghia vd., 1982); iki "
              "paralel levha arasında tam gelişmiş laminer akış (düzlem Poiseuille akışı, analitik çözüm); düz levha "
              "sınır tabakası (Blasius benzerlik çözümü; Schlichting ve Gersten, 2017); Re = 100'de silindir "
              "etrafında periyodik girdap kopması (Strouhal sayısı için Williamson, 1996; sürükleme katsayısı için "
              "Park vd., 1998); türbülanslı geriye dönük basamak akışı (Driver ve Seegmiller, 1985) ve iki katmanlı "
              "kompozit duvarda bir boyutlu ısı iletimi (CHT, seri ısıl dirençlerle analitik çözüm). Tablo 8'de bu "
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
        ], [4.2, 1.9, 4.8, 2.8, 2.3]),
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
              "Bölüm 9'daki silindir vakası (D = 1 m, U∞ = 1 m/s) t = 150 anında orta düzlemde kesilmiştir. Ön durma "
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
              "listelerinde kendiliğinden görünür. Bu işlevler Windows üzerinde de çalışır. Şekil 16'da yeni bir "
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

        ("h1", "Kaynakça"),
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
        ("p", "The later chapters cover conjugate heat transfer, starter cases and advanced physical models, parametric "
              "studies and mesh independence, validation cases, the reporting tools, remote runs and the case history. "
              "The numerical results given in these chapters were obtained from runs made with myFoam 1.8.0 on Windows "
              "while this manual was being prepared."),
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
        ("p", "The program is distributed as a single archive named *myFoam-1.8.0-windows.zip*. Installation consists "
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
              "button opens the solution panel. The *Guide* button opens guided tours that introduce the panels step "
              "by step on topics such as the first case, CAD, CHT and results, highlighting the relevant element of the "
              "interface at every step. The language button on the right of the bar shows the code of the active "
              "language (for example *EN*) and opens a menu in which the interface language is chosen: *Türkçe*, "
              "*English*, *Deutsch*, *Español* and *中文*. A change of language covers the menus, panels, messages and "
              "plot labels, and the choice is kept for later sessions."),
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
              "The ratio of the frontal area of the body to the tunnel cross-section is about 4%. Figure 1 shows the model "
              "in the CAD panel."),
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
              "example is about 600 thousand (Figure 2)."),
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
              "the patches. The panel is shown in Figure 4."),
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
              "OpenFOAM's *forceCoeffs* function object (Figure 8)."),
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
              "*Diagnostics* panel (Figure 9). The explanation names the file, the dictionary path, the line number and, where "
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
              "solid block option; its parameters are listed in Table 4."),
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
        ("h2", "6.3 Evaluating the results: energy balance, heat transfer coefficient and hot spot"),
        ("p", "For multi-region cases the *Results* panel contains the section *Heat balance and region temperatures*. "
              "The *Calculate* command produces three kinds of information from the fields stored at the selected time, "
              "without running the solver again (Figure 11). The first is the energy balance of the whole case: the "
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
        ("p", "For the example of Section 6.2, after 2000 iterations the heat through the interface is 1.000 W on the "
              "solid side and 1.001 W on the fluid side, a difference of 0.08%. The mean heat flux on the interface is "
              "1001 W/m²; the maximum (1883 W/m²) occurs on the upstream face, where the cold air impinges. With a mean "
              "interface temperature of 375.39 K and T_ref = 300 K, the heat transfer coefficient is 13.28 W/(m²·K), "
              "and with L = 0.02667 m and k = 0.02609 W/(m·K) the Nusselt number is 13.57, in agreement with the rough "
              "estimate of Section 6.2. The hot spot, at 375.41 K (102.3 °C), lies on the insulated bottom face of the "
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
              "Table 5 compares the results with the solution without radiation. Of the 1 W crossing the interface, "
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
        ], [8.4, 3.6, 4.0]),

        ("h1", "7. Starter cases and advanced physical models"),
        ("p", "Models such as moving meshes, Lagrangian particles, combustion, cavitation and phase change require "
              "several OpenFOAM dictionaries to be set up consistently with each other. myFoam offers two routes for "
              "these models: complete starter cases whose parameters can be changed, and a separate settings section "
              "for each model in the *Physics & Models* panel."),
        ("h2", "7.1 Starter cases"),
        ("p", "The *Starter cases* tab of the *New case* window lists the eight cases of Table 6 as cards grouped by "
              "category (Figure 12). When a card is selected, the parameters of the case are shown in a form with their "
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
        ], [4.8, 4.9, 6.3]),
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
              "particles settle towards the floor of the channel as they move downstream (Figure 13). In the "
              "*Particles* section of the *Results* panel the cloud is selected, the particles are coloured by "
              "diameter, velocity or any cloud field, and the point size is set; the number of parcels and the "
              "diameter and velocity statistics are given in the same section."),
        ("fig", "13-particles.png", "Channel flow with particles: parcels coloured by diameter (t = 0.2 s) and the "
                                    "statistics in the *Particles* section."),

        ("h1", "8. Parametric studies and mesh independence"),
        ("h2", "8.1 Parametric studies and case comparison"),
        ("p", "The *Parametric Study* panel creates copies of a case with changed parameters (variants), runs them and "
              "collects their results in a table. The parameters that can be varied are boundary-condition values, "
              "the viscosity, the heat power in CHT cases, a cell-count factor of blockMesh and any dictionary entry. "
              "The values are combined either as a full factorial design (all combinations) or one at a time. The "
              "variants are created as separate cases in a *<case>_study* folder next to the case; the base case is "
              "never written. Variants run one after another or a given number at a time, optionally in parallel with "
              "MPI. For every variant the residuals and the convergence verdict, the engineering summary, the final "
              "values of function objects, the minimum and maximum of the fields, the values at chosen points, the "
              "number of cells and the run time are collected. The results are shown in a sortable table, can be saved "
              "as CSV and plotted against a parameter."),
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
              "results are given in Table 7 and Figure 14."),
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
        ], [4.6, 5.7, 5.7]),
        ("fig", "14-gci.png", "Mesh independence in the *Parametric Study* panel: results on the three meshes, GCI "
                              "calculation, verdict and the φ(h) plot."),
        ("p", "For both quantities the convergence is monotonic, and the apparent order lies between 1.8 and 2.3, "
              "consistent with the second-order schemes used. The fine-grid GCI is 0.70% for U_x and 0.44% for U_y. "
              "The asymptotic ratios close to 1 (1.006 and 1.005) show that the solutions are in the asymptotic range. "
              "From these results the program concluded that the fine mesh is sufficient."),

        ("h1", "9. Validation cases"),
        ("p", "The *Validation Cases* panel contains seven benchmark cases for checking against published data that "
              "the solution chain (mesh, boundary conditions, solver and post-processing) works correctly. The panel is "
              "used without opening a case: the *Create and run new case* command sets up the case, solves it and "
              "compares the results with the values given in the source. For every criterion the myFoam value, the "
              "reference value, the error and the tolerance are listed, an overall verdict (pass, warning or fail) is "
              "given, and the reference data are drawn as dashed lines in the same plot as the myFoam results "
              "(Figure 15). The *Re-evaluate* command repeats the comparison without solving again; the evaluation is "
              "written to *.myfoam/validation.json* in the case folder."),
        ("p", "The cases and their sources are: the lid-driven cavity at Re = 100 and Re = 1000 (Ghia et al., 1982); "
              "fully developed laminar flow between two parallel plates (plane Poiseuille flow, analytical solution); "
              "the flat-plate boundary layer (Blasius similarity solution; Schlichting and Gersten, 2017); periodic "
              "vortex shedding from a cylinder at Re = 100 (Strouhal number from Williamson, 1996; drag coefficient from "
              "Park et al., 1998); the turbulent backward-facing step (Driver and Seegmiller, 1985); and "
              "one-dimensional heat conduction through a two-layer composite wall (CHT, analytical solution with "
              "thermal resistances in series). Table 8 gives the results of the runs made for this manual. The cases "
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
        ], [4.2, 1.9, 4.8, 2.8, 2.3]),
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
              "added to the report. As an example, the cylinder case of Chapter 9 (D = 1 m, U∞ = 1 m/s) was cut at its "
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
              "boundary-condition lists automatically. These functions also work on Windows. Figure 16 shows a new "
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

        ("h1", "References"),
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
            "Weller, H. G., Tabor, G., Jasak, H. and Fureby, C. (1998). A tensorial approach to computational continuum "
            "mechanics using object-oriented techniques. *Computers in Physics*, 12(6), 620–631.",
            "Williamson, C. H. K. (1996). Vortex dynamics in the cylinder wake. *Annual Review of Fluid Mechanics*, "
            "28, 477–539.",
        ]),
    ],
}

CONTENT = {"tr": TR, "en": EN}
