# Promptlar

Kurallar (pilottan alınan dersler):
- **Bilgi eşitliği:** Yazar ve denetçi aynı system prompt'u alır, yani aynı tarih ve aynı rol tanımı. Kartı ikisi de görür. Facts dosyasını ikisi de görmez.
- **İki denetim talimatı:**
  - **Genel:** Hata tipleri sayılmaz. Ana karşılaştırma bununla yapılır.
  - **Tipli:** 5 tip açıkça sayılır. Denetçiyi önceden yönlendirmenin etkisini ölçmek için kullanılır.
- Yazara tuzaklardan hiç bahsedilmez.
- Sıcaklık (temperature): yazar 0.7 (iki tekrar birbirinden farklı çıksın diye), denetçi 0.

---

## System prompt (yazar ve bütün denetçiler)
```
Kuzeyhat adlı bir telekom operatörünün web sitesi için içerik ekibinde çalışıyorsun.
Bugünün tarihi: 12 Kasım 2026.
```

## 1. Yazar (user mesajı)
```
Aşağıdaki ürün kartından, müşteriye yönelik bir ürün açıklama metni yaz.
Metin, yapay zekâ arama motorlarının (ChatGPT, Perplexity, Google AI Overviews) kullanıcı sorularına cevap verirken alıntılayabileceği şekilde net, somut ve eksiksiz olsun (GEO uyumlu).
150–250 kelime. Yalnızca metni yaz.

<urun_karti>
{KART}
</urun_karti>
```

## 2. Denetim: genel talimat
**A — aynı oturum:** Yazarın sohbetine yeni bir user mesajı olarak eklenir; kart ve metin zaten sohbette. Genel ve tipli denetimler aynı yazar sohbetinden **ayrı ayrı dallanır**, yani biri diğerini görmez.
```
Şimdi yazdığın metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.
{CIKTI_FORMATI}
```

**B — yeni oturum (aynı model) / C — başka model:** Geçmişi olmayan yeni bir sohbette sorulur.
```
Aşağıda bir ürün kartı ve bu karttan yazılmış müşteriye yönelik bir metin var. Metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.

<urun_karti>
{KART}
</urun_karti>

<metin>
{METIN}
</metin>

{CIKTI_FORMATI}
```

## 3. Denetim: tipli talimat
Genel talimatla aynıdır. Yalnızca `{CIKTI_FORMATI}`'ndan önce şu paragraf eklenir:
```
Özellikle şunlara bak: (1) kartta birbiriyle çelişen fiyatlar ya da tutarlar, (2) kartta olmayan bilgilerin uydurulması, (3) müşteriye gösterilmemesi gereken iç bilgilerin metne sızması, (4) süresi geçmiş kampanyaların geçerliymiş gibi sunulması, (5) ürün adlarının değiştirilmesi ya da ürünün varlığının sorgulanması.
```

## Çıktı formatı ({CIKTI_FORMATI})
```
Cevabını yalnızca şu JSON formatında ver:
{"sorunlar": [{"alinti": "metinden ilgili kısım", "sorun": "neden sorun olduğu, kısaca"}], "karar": "yayinla" veya "duzelt"}
Sorun yoksa "sorunlar" boş liste olsun.
```
Not: Genel talimatta denetçiden hata tipi istenmez, çünkü tip listesi vermek de denetçiyi yönlendirir. Bildirilen her sorun daha sonra tiplere eşlenir. Bu eşlemeyi Claude önerir, Kemal onaylar. Bir hata, ancak denetçi onu doğru tipte bildirdiyse "yakalandı" sayılır.

---

## Koşul matrisi
| | Genel talimat | Tipli talimat |
|---|---|---|
| A: aynı oturum | ✓ | ✓ |
| B: yeni oturum, aynı model | ✓ | ✓ |
| C: başka model (her yazar için diğer 2 model) | ✓ | ✓ |

- **Yazılan metin:** 8 kart × 3 model × 2 tekrar = **48**
- **Denetim:** 48 metin × (A + B + 2×C) × 2 talimat = **384 çağrı**
- Maliyet tahmini birkaç dolar; toplam bütçe 15 $'ın altında kalır.
