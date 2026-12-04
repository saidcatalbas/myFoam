# myFoam UI glossary (Turkish → English)

US English, short UI wording (sentence case for buttons and labels, like the Turkish source).

## Navigation and panels
| Turkish | English |
|---|---|
| Hazırlık / Kurulum / Sayısal / Çözüm / Son işlem / Araçlar (menu groups) | Preparation / Setup / Numerics / Solve / Post-processing / Tools |
| Vaka | Case |
| CAD | CAD |
| Geometri | Geometry |
| Mesh | Mesh |
| Bölgeler & İşlemler | Zones & Operations |
| Fizik & Model | Physics & Models |
| Sınır Koşulları | Boundary Conditions |
| Başlangıç | Initial Conditions |
| Şemalar | Schemes |
| Çözüm Ayarları | Solution Settings |
| Kontrol & FO | Control & FOs |
| Paralel | Parallel |
| Çalıştır | Run |
| Sonuçlar | Results |
| Grafikler | Plots |
| Dosyalar | Files |
| Derleyici | Compiler |
| Teşhis | Diagnostics |
| Konsol | Console |
| Sahne | Scene |
| Parametrik Çalışma | Parametric Study |
| Uzak Çalıştırma | Remote Run |
| Karşılaştır | Compare |
| Rapor | Report |
| Geçmiş | History |
| Doğrulama Vakaları | Validation Cases |
| Çok Bölgeli (CHT) | Multi-Region (CHT) |
| Hazır başlangıç vakaları | Starter cases |

## Common actions
Kaydet = Save · Vazgeç = Cancel · Kapat = Close · Uygula = Apply · Sil = Delete · Yenile = Refresh ·
Oluştur = Create (Generate for meshes/files) · Hesapla = Calculate · Çalıştır = Run · Durdur = Stop ·
Yaz ve durdur = Write and stop · Öldür = Kill · Ön kontrol = Pre-flight check · Göster = Show · Gizle = Hide ·
Seç = Select · Ekle = Add · Kopyala = Copy · Dışa aktar = Export · İçe aktar = Import · Geri al = Undo ·
Yinele = Redo · Derle = Build · Temiz derle = Clean build · Aç = Open · Yeni = New · Tamam = OK · Evet/Hayır = Yes/No

## CFD terms
| Turkish | English |
|---|---|
| yama | patch |
| hücre / yüz / nokta | cell / face / point |
| çözücü | solver |
| sınır tabakası, katman | boundary layer, layer |
| inceltme (seviye) | refinement (level) |
| arka plan kutusu | background box |
| akış alanı, tünel | flow domain, tunnel |
| gövde | body |
| dış akış / iç akış | external flow / internal flow |
| yakınsama / ıraksama | convergence / divergence |
| kesit / kırpma | slice / clip |
| vektör okları | vector arrows |
| akım çizgisi, tohum çizgisi | streamline, seed line |
| eş-yüzey (eş-değer yüzeyi) | iso-surface |
| prob | probe |
| debi | flow rate |
| basınç düşümü | pressure drop |
| sürükleme / kaldırma | drag / lift |
| hız girişi / basınç çıkışı | velocity inlet / pressure outlet |
| duvar / kaymalı duvar / simetri | wall / slip wall / symmetry |
| türbülans yoğunluğu, uzunluk ölçeği | turbulence intensity, length scale |
| rol | role |
| sözlük | dictionary |
| şema | scheme |
| fonksiyon nesnesi (FO) | function object (FO) |
| ayrıştırma (decompose) / birleştirme (reconstruct) | decomposition / reconstruction |
| mühendislik özeti | engineering summary |
| tahmini / ölçülen | estimated / measured |
| uyarı / hata | warning / error |
| kodlu nesne / kodlu girdi | coded object / coded entry |
| kütüphane / proje | library / project |
| Görünüm: Boş / Mesh / Sonuç (alan) | View: Empty / Mesh / Result (field) |
| ağ bağımsızlığı | mesh independence |
| varyant | variant |
| hareketli mesh, kayan arayüz | moving mesh, sliding interface |
| parçacık, bulut, parsel | particle, cloud, parcel |
| yanma, kimya, alev | combustion, chemistry, flame |
| kavitasyon, faz değişimi, yoğuşma, buharlaşma | cavitation, phase change, condensation, evaporation |
| ısı dengesi, ısı taşınım katsayısı | heat balance, heat transfer coefficient |
| ışınım | radiation |
| anlık görüntü (geçmiş) | snapshot |
| profil (bağlantı), iş kuyruğu | profile (connection), job queue |
| referans, tolerans, karar (doğrulama) | reference, tolerance, verdict |

## Never translate
OpenFOAM names and keywords (snappyHexMesh, blockMesh, controlDict, fvSchemes, locationInMesh, patch/BC types such
as fixedValue or inletOutlet, field names U p k omega nut, solver names), file paths, units, numbers, placeholders
`{0}` `{1}` …, code, and anything inside backticks or quotes that is a keyword.
