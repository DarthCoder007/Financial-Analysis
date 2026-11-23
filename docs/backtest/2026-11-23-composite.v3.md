# Backtest — composite.v3

Veri sonu: 2026-11-23 · Üretim: `uv run python -m app.scripts.backtest`

Her bar, yalnızca o ana kadarki veriyle üretim `technical_score` fonksiyonundan
geçirilir. Haber geçmişi saklanmadığı için birleşik skor = teknik skordur; haber
bileşeni ve temel değerleme terimi bu testte **ölçülmemiştir**; göreceli güç, hacim ve
piyasa rejimi katmanları üretimdeki gibi uygulanır. Sınıf eşiği: log getiri ±0,5 ·
oynaklık · √bar.
Pencereler örtüştüğü ve varlıklar birlikte hareket ettiği için n bağımsız gözlem sayısı
değildir. Örneklem bugün hâlâ işlem gören büyük şirketlerdir (hayatta kalma yanlılığı).
Geçmiş performans geleceğin göstergesi değildir; bu rapor yatırım tavsiyesi içermez.

Varlıklar (16): BIST:THYAO, BIST:GARAN, BIST:ASELS, BIST:EREGL, BIST:TUPRS, BIST:KCHOL, BIST:BIMAS, BIST:SISE, NASDAQ:AAPL, NASDAQ:MSFT, NASDAQ:NVDA, NASDAQ:INTC, NYSE:KO, NYSE:JPM, NYSE:XOM, NYSE:BA

## Kısa vade (`short`, günlük bar)

Eğitim: 52,352 satır (< 2022-01-01, 15 gün boşluk) · Test: 38,980 satır (≥ 2022-01-01).
Eğitimde bulunan katsayılar: gain 0.189, base 0.476, U -0.260. Yayımlanan: gain 0.200, base 0.380, U +0.070.
Yukarı eğilim ayrı parametre olarak tahmin edilirse: gain 0.045, eğilim +0.188 (skorun eğilimden arındırılmış yön bilgisi).

| Model (test dönemi) | Log-loss ↓ | Brier ↓ | Ort. tahmin: yükseliş / dengeli / düşüş |
| --- | --- | --- | --- |
| composite.v1 | 1.3383 | 0.7541 | 0.370 / 0.430 / 0.200 |
| Eşit olasılık (1/3) | 1.0986 | 0.6667 | 0.333 / 0.333 / 0.333 |
| Eğitim sıklıkları (yukarı eğilim dahil) | 1.0817 | 0.6558 | 0.342 / 0.426 / 0.232 |
| Eğitimde bulunan en iyi katsayılar | 1.0892 | 0.6604 | 0.296 / 0.427 / 0.278 |
| composite.v2 (katmansız) | 1.0887 | 0.6600 | 0.297 / 0.426 / 0.277 |
| **composite.v3** (yayımlanan) | 1.0890 | 0.6602 | 0.297 / 0.426 / 0.277 |

Test döneminde gerçekleşen: 0.349 / 0.401 / 0.250.

### 5 işlem günü sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v3 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 1,944 | 0.572 | 0.388 | 0.351 | 0.261 | 0.024 / 0.652 | 0.247 / 0.326 |
| (-0.6, -0.4] | 3,483 | 0.563 | 0.353 | 0.411 | 0.236 | 0.052 / 0.532 | 0.259 / 0.314 |
| (-0.4, -0.2] | 5,069 | 0.536 | 0.325 | 0.427 | 0.248 | 0.100 / 0.412 | 0.269 / 0.303 |
| (-0.2, 0.0] | 5,554 | 0.543 | 0.336 | 0.406 | 0.257 | 0.179 / 0.288 | 0.281 / 0.292 |
| (0.0, 0.2] | 6,100 | 0.537 | 0.328 | 0.412 | 0.260 | 0.293 / 0.179 | 0.292 / 0.281 |
| (0.2, 0.4] | 8,053 | 0.553 | 0.327 | 0.430 | 0.243 | 0.427 / 0.100 | 0.304 / 0.269 |
| (0.4, 0.6] | 8,628 | 0.561 | 0.323 | 0.443 | 0.234 | 0.558 / 0.052 | 0.315 / 0.259 |
| (0.6, 1.0] | 7,043 | 0.571 | 0.351 | 0.418 | 0.230 | 0.684 / 0.024 | 0.328 / 0.248 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 2,895 | +0.060 | 0.543 | 0.533 |
| BIST:GARAN | 2,895 | -0.022 | 0.542 | 0.515 |
| BIST:ASELS | 2,895 | +0.040 | 0.565 | 0.522 |
| BIST:EREGL | 2,896 | +0.024 | 0.544 | 0.534 |
| BIST:TUPRS | 2,895 | +0.040 | 0.541 | 0.533 |
| BIST:KCHOL | 2,895 | +0.021 | 0.544 | 0.530 |
| BIST:BIMAS | 2,896 | -0.071 | 0.558 | 0.494 |
| BIST:SISE | 2,895 | +0.014 | 0.531 | 0.517 |
| NASDAQ:AAPL | 2,839 | +0.012 | 0.582 | 0.563 |
| NASDAQ:MSFT | 2,839 | -0.067 | 0.586 | 0.538 |
| NASDAQ:NVDA | 2,839 | -0.004 | 0.596 | 0.566 |
| NASDAQ:INTC | 2,839 | -0.052 | 0.529 | 0.484 |
| NYSE:KO | 2,839 | -0.083 | 0.555 | 0.499 |
| NYSE:JPM | 2,839 | -0.039 | 0.572 | 0.533 |
| NYSE:XOM | 2,839 | -0.011 | 0.546 | 0.508 |
| NYSE:BA | 2,839 | +0.002 | 0.524 | 0.517 |
| **Toplam** | 45,874 | +0.006 | 0.554 | 0.525 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0071 | 0.525 | 1.0812 |
| composite.v3 | +0.0058 | 0.525 | 1.0814 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC (v3 skoru) | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 22,146 | 0.556 | 0.338 / 0.420 / 0.242 | +0.045 | 0.553 |
| Rejim: Yatay | 17,552 | 0.546 | 0.322 / 0.430 / 0.247 | -0.012 | 0.507 |
| Rejim: Ayı / yüksek volatilite | 6,176 | 0.569 | 0.366 / 0.392 / 0.243 | -0.021 | 0.467 |
| Göreceli güç > +0,1 (düşen endekste önde) | 8,034 | 0.553 | 0.352 / 0.392 / 0.256 | -0.021 | 0.524 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 13,034 | 0.550 | 0.327 / 0.439 / 0.234 | +0.041 | 0.524 |
| Skor yönünde ≥ 1,5 kat hacim | 3,229 | 0.571 | 0.385 / 0.370 / 0.245 | +0.001 | 0.519 |
| Skora ters ≥ 1,5 kat hacim | 1,574 | 0.537 | 0.353 / 0.367 / 0.280 | +0.069 | 0.546 |
| Normal hacim | 29,659 | 0.553 | 0.337 / 0.417 / 0.246 | -0.004 | 0.522 |
| Düşük hacim (< 0,75 kat) | 11,035 | 0.554 | 0.314 / 0.452 / 0.234 | +0.023 | 0.532 |
| Hacim verisi yok | 377 | 0.531 | 0.337 / 0.416 / 0.247 | +0.073 | 0.538 |

### 10 işlem günü sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v3 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 1,934 | 0.581 | 0.372 | 0.382 | 0.246 | 0.024 / 0.652 | 0.247 / 0.326 |
| (-0.6, -0.4] | 3,474 | 0.594 | 0.372 | 0.407 | 0.221 | 0.052 / 0.532 | 0.259 / 0.314 |
| (-0.4, -0.2] | 5,059 | 0.563 | 0.353 | 0.418 | 0.229 | 0.100 / 0.412 | 0.269 / 0.303 |
| (-0.2, 0.0] | 5,541 | 0.549 | 0.346 | 0.404 | 0.251 | 0.179 / 0.288 | 0.281 / 0.292 |
| (0.0, 0.2] | 6,086 | 0.555 | 0.348 | 0.401 | 0.251 | 0.293 / 0.179 | 0.292 / 0.281 |
| (0.2, 0.4] | 8,049 | 0.563 | 0.350 | 0.408 | 0.243 | 0.427 / 0.100 | 0.304 / 0.269 |
| (0.4, 0.6] | 8,618 | 0.577 | 0.352 | 0.421 | 0.226 | 0.558 / 0.052 | 0.315 / 0.259 |
| (0.6, 1.0] | 7,033 | 0.597 | 0.376 | 0.408 | 0.216 | 0.684 / 0.024 | 0.328 / 0.248 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 2,890 | +0.057 | 0.550 | 0.532 |
| BIST:GARAN | 2,890 | +0.000 | 0.566 | 0.525 |
| BIST:ASELS | 2,890 | +0.056 | 0.567 | 0.532 |
| BIST:EREGL | 2,891 | +0.036 | 0.560 | 0.539 |
| BIST:TUPRS | 2,890 | +0.055 | 0.572 | 0.546 |
| BIST:KCHOL | 2,890 | +0.035 | 0.555 | 0.531 |
| BIST:BIMAS | 2,891 | -0.053 | 0.581 | 0.520 |
| BIST:SISE | 2,890 | +0.028 | 0.563 | 0.544 |
| NASDAQ:AAPL | 2,834 | +0.001 | 0.609 | 0.568 |
| NASDAQ:MSFT | 2,834 | -0.075 | 0.617 | 0.555 |
| NASDAQ:NVDA | 2,834 | -0.008 | 0.615 | 0.573 |
| NASDAQ:INTC | 2,834 | -0.091 | 0.536 | 0.465 |
| NYSE:KO | 2,834 | -0.109 | 0.580 | 0.492 |
| NYSE:JPM | 2,834 | -0.078 | 0.579 | 0.508 |
| NYSE:XOM | 2,834 | -0.015 | 0.556 | 0.504 |
| NYSE:BA | 2,834 | -0.002 | 0.536 | 0.524 |
| **Toplam** | 45,794 | +0.010 | 0.571 | 0.530 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0113 | 0.531 | 1.0846 |
| composite.v3 | +0.0099 | 0.530 | 1.0848 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC (v3 skoru) | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 22,146 | 0.567 | 0.357 / 0.404 / 0.239 | +0.058 | 0.562 |
| Rejim: Yatay | 17,520 | 0.572 | 0.349 / 0.420 / 0.231 | -0.017 | 0.507 |
| Rejim: Ayı / yüksek volatilite | 6,128 | 0.585 | 0.376 / 0.393 / 0.231 | -0.027 | 0.469 |
| Göreceli güç > +0,1 (düşen endekste önde) | 8,010 | 0.568 | 0.367 / 0.391 / 0.242 | -0.016 | 0.535 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 13,015 | 0.572 | 0.349 / 0.423 / 0.228 | +0.066 | 0.531 |
| Skor yönünde ≥ 1,5 kat hacim | 3,220 | 0.573 | 0.372 / 0.380 / 0.247 | -0.011 | 0.516 |
| Skora ters ≥ 1,5 kat hacim | 1,571 | 0.560 | 0.361 / 0.393 / 0.246 | +0.095 | 0.564 |
| Normal hacim | 29,612 | 0.574 | 0.362 / 0.404 / 0.235 | +0.003 | 0.528 |
| Düşük hacim (< 0,75 kat) | 11,014 | 0.570 | 0.339 / 0.433 / 0.228 | +0.021 | 0.535 |
| Hacim verisi yok | 377 | 0.467 | 0.289 / 0.408 / 0.302 | +0.086 | 0.515 |

## Orta vade (`medium`, haftalık bar)

Eğitim: 18,786 satır (< 2020-01-01, 100 gün boşluk) · Test: 11,232 satır (≥ 2020-01-01).
Eğitimde bulunan katsayılar: gain 0.317, base 0.470, U -0.686. Yayımlanan: gain 0.320, base 0.280, U +0.000.
Yukarı eğilim ayrı parametre olarak tahmin edilirse: gain -0.022, eğilim +0.311 (skorun eğilimden arındırılmış yön bilgisi).

| Model (test dönemi) | Log-loss ↓ | Brier ↓ | Ort. tahmin: yükseliş / dengeli / düşüş |
| --- | --- | --- | --- |
| composite.v1 | 1.2926 | 0.7273 | 0.465 / 0.397 / 0.138 |
| Eşit olasılık (1/3) | 1.0986 | 0.6667 | 0.333 / 0.333 / 0.333 |
| Eğitim sıklıkları (yukarı eğilim dahil) | 1.0538 | 0.6392 | 0.396 / 0.389 / 0.215 |
| Eğitimde bulunan en iyi katsayılar | 1.0755 | 0.6523 | 0.336 / 0.391 / 0.273 |
| composite.v2 (katmansız) | 1.0751 | 0.6520 | 0.336 / 0.395 / 0.269 |
| **composite.v3** (yayımlanan) | 1.0758 | 0.6524 | 0.335 / 0.395 / 0.271 |

Test döneminde gerçekleşen: 0.416 / 0.387 / 0.197.

### 4 hafta sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v3 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 422 | 0.581 | 0.408 | 0.341 | 0.251 | 0.023 / 0.635 | 0.237 / 0.371 |
| (-0.6, -0.4] | 921 | 0.596 | 0.404 | 0.385 | 0.211 | 0.050 / 0.518 | 0.255 / 0.349 |
| (-0.4, -0.2] | 1,159 | 0.572 | 0.368 | 0.399 | 0.233 | 0.098 / 0.399 | 0.273 / 0.330 |
| (-0.2, 0.0] | 1,411 | 0.541 | 0.330 | 0.417 | 0.253 | 0.174 / 0.280 | 0.291 / 0.311 |
| (0.0, 0.2] | 1,189 | 0.577 | 0.378 | 0.370 | 0.251 | 0.287 / 0.178 | 0.311 / 0.291 |
| (0.2, 0.4] | 2,337 | 0.621 | 0.384 | 0.410 | 0.206 | 0.435 / 0.095 | 0.332 / 0.271 |
| (0.4, 0.6] | 3,885 | 0.590 | 0.374 | 0.405 | 0.221 | 0.557 / 0.052 | 0.350 / 0.255 |
| (0.6, 1.0] | 3,989 | 0.587 | 0.361 | 0.413 | 0.226 | 0.687 / 0.024 | 0.371 / 0.237 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 983 | +0.134 | 0.557 | 0.542 |
| BIST:GARAN | 983 | -0.020 | 0.563 | 0.553 |
| BIST:ASELS | 983 | +0.122 | 0.619 | 0.620 |
| BIST:EREGL | 907 | -0.081 | 0.589 | 0.559 |
| BIST:TUPRS | 929 | +0.014 | 0.608 | 0.551 |
| BIST:KCHOL | 909 | -0.063 | 0.596 | 0.562 |
| BIST:BIMAS | 850 | -0.078 | 0.607 | 0.581 |
| BIST:SISE | 905 | -0.041 | 0.571 | 0.551 |
| NASDAQ:AAPL | 983 | -0.037 | 0.619 | 0.608 |
| NASDAQ:MSFT | 983 | -0.019 | 0.614 | 0.609 |
| NASDAQ:NVDA | 983 | +0.053 | 0.602 | 0.592 |
| NASDAQ:INTC | 983 | -0.070 | 0.562 | 0.493 |
| NYSE:KO | 983 | -0.140 | 0.598 | 0.550 |
| NYSE:JPM | 983 | -0.088 | 0.595 | 0.535 |
| NYSE:XOM | 983 | -0.053 | 0.544 | 0.497 |
| NYSE:BA | 983 | +0.010 | 0.553 | 0.545 |
| **Toplam** | 15,313 | +0.003 | 0.587 | 0.560 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0079 | 0.562 | 1.0820 |
| composite.v3 | +0.0029 | 0.560 | 1.0825 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC (v3 skoru) | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 7,097 | 0.585 | 0.351 / 0.430 / 0.219 | +0.032 | 0.583 |
| Rejim: Yatay | 5,877 | 0.596 | 0.383 / 0.394 / 0.223 | -0.000 | 0.557 |
| Rejim: Ayı / yüksek volatilite | 2,339 | 0.572 | 0.400 / 0.341 / 0.259 | -0.053 | 0.488 |
| Göreceli güç > +0,1 (düşen endekste önde) | 2,666 | 0.573 | 0.388 / 0.355 / 0.257 | -0.018 | 0.552 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 4,205 | 0.590 | 0.365 / 0.419 / 0.216 | +0.020 | 0.550 |
| Skor yönünde ≥ 1,5 kat hacim | 812 | 0.592 | 0.377 / 0.404 / 0.219 | -0.043 | 0.544 |
| Skora ters ≥ 1,5 kat hacim | 644 | 0.571 | 0.371 / 0.407 / 0.222 | -0.038 | 0.547 |
| Normal hacim | 9,617 | 0.585 | 0.366 / 0.404 / 0.230 | +0.003 | 0.555 |
| Düşük hacim (< 0,75 kat) | 4,081 | 0.595 | 0.378 / 0.403 / 0.219 | +0.037 | 0.581 |
| Hacim verisi yok | 159 | 0.566 | 0.428 / 0.314 / 0.258 | -0.204 | 0.470 |

### 13 hafta sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v3 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 420 | 0.629 | 0.436 | 0.336 | 0.229 | 0.023 / 0.635 | 0.237 / 0.371 |
| (-0.6, -0.4] | 915 | 0.655 | 0.455 | 0.372 | 0.174 | 0.050 / 0.518 | 0.255 / 0.349 |
| (-0.4, -0.2] | 1,156 | 0.631 | 0.440 | 0.357 | 0.202 | 0.098 / 0.399 | 0.273 / 0.330 |
| (-0.2, 0.0] | 1,397 | 0.611 | 0.421 | 0.347 | 0.232 | 0.174 / 0.280 | 0.291 / 0.311 |
| (0.0, 0.2] | 1,179 | 0.659 | 0.478 | 0.321 | 0.202 | 0.287 / 0.177 | 0.311 / 0.291 |
| (0.2, 0.4] | 2,318 | 0.647 | 0.437 | 0.382 | 0.181 | 0.435 / 0.095 | 0.332 / 0.271 |
| (0.4, 0.6] | 3,839 | 0.642 | 0.428 | 0.384 | 0.188 | 0.557 / 0.052 | 0.350 / 0.255 |
| (0.6, 1.0] | 3,945 | 0.646 | 0.442 | 0.384 | 0.173 | 0.687 / 0.024 | 0.371 / 0.237 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 974 | +0.213 | 0.570 | 0.559 |
| BIST:GARAN | 974 | -0.031 | 0.606 | 0.534 |
| BIST:ASELS | 974 | +0.199 | 0.716 | 0.684 |
| BIST:EREGL | 898 | -0.158 | 0.647 | 0.570 |
| BIST:TUPRS | 920 | +0.057 | 0.686 | 0.600 |
| BIST:KCHOL | 900 | -0.125 | 0.677 | 0.602 |
| BIST:BIMAS | 841 | -0.103 | 0.699 | 0.644 |
| BIST:SISE | 896 | -0.010 | 0.634 | 0.593 |
| NASDAQ:AAPL | 974 | -0.144 | 0.701 | 0.656 |
| NASDAQ:MSFT | 974 | -0.055 | 0.662 | 0.625 |
| NASDAQ:NVDA | 974 | +0.120 | 0.680 | 0.627 |
| NASDAQ:INTC | 974 | -0.035 | 0.564 | 0.517 |
| NYSE:KO | 974 | -0.201 | 0.653 | 0.570 |
| NYSE:JPM | 974 | -0.159 | 0.669 | 0.576 |
| NYSE:XOM | 974 | -0.062 | 0.547 | 0.491 |
| NYSE:BA | 974 | +0.023 | 0.570 | 0.549 |
| **Toplam** | 15,169 | +0.013 | 0.642 | 0.588 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0150 | 0.590 | 1.0799 |
| composite.v3 | +0.0125 | 0.588 | 1.0805 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC (v3 skoru) | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 7,049 | 0.638 | 0.430 / 0.386 / 0.184 | +0.043 | 0.623 |
| Rejim: Yatay | 5,813 | 0.636 | 0.439 / 0.365 / 0.196 | +0.052 | 0.585 |
| Rejim: Ayı / yüksek volatilite | 2,307 | 0.668 | 0.466 / 0.345 / 0.189 | -0.077 | 0.469 |
| Göreceli güç > +0,1 (düşen endekste önde) | 2,602 | 0.661 | 0.460 / 0.355 / 0.185 | -0.019 | 0.599 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 4,182 | 0.627 | 0.429 / 0.373 / 0.198 | +0.038 | 0.569 |
| Skor yönünde ≥ 1,5 kat hacim | 807 | 0.662 | 0.468 / 0.359 / 0.172 | +0.026 | 0.595 |
| Skora ters ≥ 1,5 kat hacim | 640 | 0.652 | 0.448 / 0.361 / 0.191 | -0.064 | 0.542 |
| Normal hacim | 9,520 | 0.635 | 0.430 / 0.376 / 0.194 | +0.016 | 0.588 |
| Düşük hacim (< 0,75 kat) | 4,043 | 0.650 | 0.452 / 0.365 / 0.183 | +0.027 | 0.597 |
| Hacim verisi yok | 159 | 0.679 | 0.453 / 0.384 / 0.164 | -0.207 | 0.537 |
