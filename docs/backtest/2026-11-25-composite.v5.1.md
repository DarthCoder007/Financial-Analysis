# Backtest — composite.v5.1

Veri sonu: 2026-11-25 · Üretim: `uv run python -m app.scripts.backtest`

Her bar, yalnızca o ana kadarki veriyle üretim `technical_score` fonksiyonundan
geçirilir. Haber geçmişi saklanmadığı için birleşik skor = teknik skordur; haber
bileşeni ve temel değerleme terimi bu testte **ölçülmemiştir**; göreceli güç, hacim ve
piyasa rejimi katmanları ile haftalık/günlük uyum üretimdeki gibi uygulanır. Grafik
yapıları skora girmez, yalnızca ölçülür. Sınıf eşiği: log getiri ±0,5 ·
oynaklık · √bar.
Pencereler örtüştüğü ve varlıklar birlikte hareket ettiği için n bağımsız gözlem sayısı
değildir. Örneklem bugün hâlâ işlem gören büyük şirketlerdir (hayatta kalma yanlılığı).
Geçmiş performans geleceğin göstergesi değildir; bu rapor yatırım tavsiyesi içermez.

Varlıklar (16): BIST:THYAO, BIST:GARAN, BIST:ASELS, BIST:EREGL, BIST:TUPRS, BIST:KCHOL, BIST:BIMAS, BIST:SISE, NASDAQ:AAPL, NASDAQ:MSFT, NASDAQ:NVDA, NASDAQ:INTC, NYSE:KO, NYSE:JPM, NYSE:XOM, NYSE:BA

## Kısa vade (`short`, günlük bar)

Eğitim: 52,352 satır (< 2022-01-01, 15 gün boşluk) · Test: 39,028 satır (≥ 2022-01-01).
Eğitimde bulunan katsayılar: gain 0.185, base 0.476, U -0.261. Yayımlanan: gain 0.200, base 0.380, U +0.070.
Yukarı eğilim ayrı parametre olarak tahmin edilirse: gain 0.045, eğilim +0.188 (skorun eğilimden arındırılmış yön bilgisi).

| Model (test dönemi) | Log-loss ↓ | Brier ↓ | Ort. tahmin: yükseliş / dengeli / düşüş |
| --- | --- | --- | --- |
| composite.v1 | 1.3347 | 0.7529 | 0.367 / 0.431 / 0.202 |
| Eşit olasılık (1/3) | 1.0986 | 0.6667 | 0.333 / 0.333 / 0.333 |
| Eğitim sıklıkları (yukarı eğilim dahil) | 1.0819 | 0.6559 | 0.342 / 0.426 / 0.232 |
| Eğitimde bulunan en iyi katsayılar | 1.0892 | 0.6604 | 0.295 / 0.427 / 0.278 |
| composite.v2 (katmansız) | 1.0887 | 0.6600 | 0.297 / 0.426 / 0.277 |
| composite.v4 | 1.0890 | 0.6602 | 0.297 / 0.426 / 0.277 |
| **composite.v5.1** (yayımlanan) | 1.0890 | 0.6601 | 0.296 / 0.426 / 0.277 |

Test döneminde gerçekleşen: 0.349 / 0.401 / 0.250.

Koruyucu katsayı (v4 → v5.1):

| Dönem ve alt küme | n | Yükseliş / dengeli / düşüş | Ort. yükseliş tahmini v4 / v5.1 | Log-loss v4 ↓ | Log-loss v5.1 ↓ | Yön isabeti v4 / v5.1 |
| --- | --- | --- | --- | --- | --- | --- |
| Eğitim: tüm satırlar | 52,352 | 0.342 / 0.426 / 0.232 | 0.295 / 0.295 | 1.07819 | 1.07831 | 0.531 / 0.531 |
| Eğitim: tepki yükselişi, v4 skoru > 0 | 2,554 | 0.321 / 0.458 / 0.221 | 0.304 / 0.295 | 1.06157 | 1.06397 | 0.575 / 0.615 |
| Test: tüm satırlar | 39,028 | 0.349 / 0.401 / 0.250 | 0.297 / 0.296 | 1.08900 | 1.08898 | 0.523 / 0.523 |
| Test: tepki yükselişi, v4 skoru > 0 | 1,482 | 0.314 / 0.428 / 0.257 | 0.303 / 0.295 | 1.07943 | 1.07898 | 0.516 / 0.548 |

### 5 işlem günü sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v5.1 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 1,949 | 0.571 | 0.388 | 0.351 | 0.261 | 0.024 / 0.652 | 0.247 / 0.326 |
| (-0.6, -0.4] | 3,486 | 0.563 | 0.353 | 0.411 | 0.236 | 0.052 / 0.532 | 0.259 / 0.314 |
| (-0.4, -0.2] | 5,069 | 0.536 | 0.325 | 0.427 | 0.248 | 0.100 / 0.412 | 0.269 / 0.303 |
| (-0.2, 0.0] | 5,559 | 0.542 | 0.336 | 0.406 | 0.258 | 0.179 / 0.288 | 0.281 / 0.292 |
| (0.0, 0.2] | 6,865 | 0.534 | 0.326 | 0.414 | 0.260 | 0.292 / 0.180 | 0.292 / 0.281 |
| (0.2, 0.4] | 7,850 | 0.559 | 0.327 | 0.432 | 0.240 | 0.426 / 0.101 | 0.304 / 0.269 |
| (0.4, 0.6] | 8,193 | 0.559 | 0.324 | 0.442 | 0.233 | 0.558 / 0.052 | 0.316 / 0.259 |
| (0.6, 1.0] | 6,927 | 0.571 | 0.352 | 0.417 | 0.230 | 0.684 / 0.024 | 0.328 / 0.248 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 2,896 | +0.059 | 0.543 | 0.534 |
| BIST:GARAN | 2,896 | -0.020 | 0.542 | 0.517 |
| BIST:ASELS | 2,896 | +0.048 | 0.565 | 0.525 |
| BIST:EREGL | 2,897 | +0.019 | 0.544 | 0.529 |
| BIST:TUPRS | 2,896 | +0.043 | 0.541 | 0.536 |
| BIST:KCHOL | 2,896 | +0.015 | 0.544 | 0.526 |
| BIST:BIMAS | 2,897 | -0.069 | 0.558 | 0.495 |
| BIST:SISE | 2,896 | +0.016 | 0.531 | 0.516 |
| NASDAQ:AAPL | 2,841 | +0.006 | 0.582 | 0.561 |
| NASDAQ:MSFT | 2,841 | -0.067 | 0.586 | 0.537 |
| NASDAQ:NVDA | 2,841 | -0.003 | 0.596 | 0.565 |
| NASDAQ:INTC | 2,841 | -0.046 | 0.529 | 0.489 |
| NYSE:KO | 2,841 | -0.083 | 0.554 | 0.500 |
| NYSE:JPM | 2,841 | -0.038 | 0.571 | 0.536 |
| NYSE:XOM | 2,841 | -0.014 | 0.545 | 0.501 |
| NYSE:BA | 2,841 | +0.000 | 0.524 | 0.518 |
| **Toplam** | 45,898 | +0.006 | 0.553 | 0.525 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0072 | 0.525 | 1.0812 |
| composite.v4 | +0.0059 | 0.525 | 1.0815 |
| composite.v5.1 | +0.0061 | 0.525 | 1.0815 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 22,146 | 0.556 | 0.338 / 0.420 / 0.242 | +0.047 | 0.555 |
| Rejim: Yatay | 17,560 | 0.545 | 0.322 / 0.430 / 0.247 | -0.013 | 0.505 |
| Rejim: Ayı / yüksek volatilite | 6,192 | 0.568 | 0.365 / 0.392 / 0.243 | -0.023 | 0.466 |
| Göreceli güç > +0,1 (düşen endekste önde) | 8,042 | 0.552 | 0.352 / 0.392 / 0.256 | -0.022 | 0.523 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 13,037 | 0.550 | 0.327 / 0.439 / 0.234 | +0.042 | 0.524 |
| Skor yönünde ≥ 1,5 kat hacim | 3,231 | 0.571 | 0.385 / 0.370 / 0.245 | +0.003 | 0.517 |
| Skora ters ≥ 1,5 kat hacim | 1,574 | 0.537 | 0.353 / 0.367 / 0.280 | +0.068 | 0.547 |
| Normal hacim | 29,676 | 0.553 | 0.337 / 0.417 / 0.246 | -0.004 | 0.522 |
| Düşük hacim (< 0,75 kat) | 11,040 | 0.553 | 0.314 / 0.452 / 0.234 | +0.023 | 0.533 |
| Hacim verisi yok | 377 | 0.531 | 0.337 / 0.416 / 0.247 | +0.075 | 0.540 |
| Uyum: haftalık + günlük yukarı | 17,078 | 0.569 | 0.339 / 0.429 / 0.231 | +0.028 | 0.569 |
| Uyum: haftalık + günlük aşağı | 5,074 | 0.553 | 0.349 / 0.406 / 0.245 | -0.068 | 0.437 |
| Uyum: düşüş içinde tepki yükselişi | 2,361 | 0.542 | 0.303 / 0.457 / 0.240 | +0.014 | 0.575 |
| Uyum: yükseliş içinde geri çekilme | 5,352 | 0.557 | 0.352 / 0.400 / 0.248 | -0.039 | 0.428 |
| Uyum: uyum yok | 16,033 | 0.538 | 0.327 / 0.416 / 0.257 | -0.000 | 0.515 |
| Yapı: bullish_divergence | 3,016 | 0.532 | 0.318 / 0.429 / 0.253 | -0.003 | 0.486 |
| Yapı: bearish_divergence | 4,772 | 0.558 | 0.333 / 0.427 / 0.241 | +0.023 | 0.554 |
| Yapı: bollinger_squeeze | 7,589 | 0.543 | 0.326 / 0.417 / 0.257 | -0.008 | 0.527 |
| Yapı: squeeze_breakout_up | 798 | 0.602 | 0.377 / 0.398 / 0.224 | +0.012 | 0.621 |
| Yapı: squeeze_breakout_down | 495 | 0.586 | 0.410 / 0.354 / 0.236 | -0.048 | 0.426 |
| Yapı: support_retest | 4,994 | 0.546 | 0.345 / 0.402 / 0.253 | +0.005 | 0.515 |
| Yapı: support_breakdown | 4,801 | 0.557 | 0.365 / 0.373 / 0.262 | -0.041 | 0.430 |
| Yapı: resistance_breakout | 7,907 | 0.564 | 0.331 / 0.438 / 0.231 | +0.042 | 0.569 |
| Yapı: resistance_rejection | 6,299 | 0.556 | 0.346 / 0.408 / 0.245 | +0.014 | 0.540 |

### 10 işlem günü sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v5.1 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 1,938 | 0.580 | 0.372 | 0.382 | 0.247 | 0.024 / 0.652 | 0.247 / 0.326 |
| (-0.6, -0.4] | 3,478 | 0.594 | 0.372 | 0.407 | 0.221 | 0.052 / 0.532 | 0.259 / 0.314 |
| (-0.4, -0.2] | 5,061 | 0.563 | 0.352 | 0.418 | 0.229 | 0.100 / 0.412 | 0.269 / 0.303 |
| (-0.2, 0.0] | 5,544 | 0.549 | 0.345 | 0.403 | 0.251 | 0.179 / 0.288 | 0.281 / 0.292 |
| (0.0, 0.2] | 6,849 | 0.552 | 0.346 | 0.405 | 0.249 | 0.293 / 0.180 | 0.292 / 0.281 |
| (0.2, 0.4] | 7,846 | 0.568 | 0.350 | 0.406 | 0.244 | 0.426 / 0.101 | 0.304 / 0.269 |
| (0.4, 0.6] | 8,185 | 0.575 | 0.352 | 0.422 | 0.226 | 0.558 / 0.052 | 0.316 / 0.259 |
| (0.6, 1.0] | 6,917 | 0.598 | 0.377 | 0.407 | 0.216 | 0.684 / 0.024 | 0.328 / 0.248 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 2,891 | +0.056 | 0.550 | 0.530 |
| BIST:GARAN | 2,891 | +0.002 | 0.566 | 0.526 |
| BIST:ASELS | 2,891 | +0.066 | 0.567 | 0.539 |
| BIST:EREGL | 2,892 | +0.032 | 0.560 | 0.535 |
| BIST:TUPRS | 2,891 | +0.055 | 0.572 | 0.549 |
| BIST:KCHOL | 2,891 | +0.027 | 0.554 | 0.527 |
| BIST:BIMAS | 2,892 | -0.052 | 0.581 | 0.521 |
| BIST:SISE | 2,891 | +0.027 | 0.562 | 0.542 |
| NASDAQ:AAPL | 2,836 | -0.008 | 0.609 | 0.562 |
| NASDAQ:MSFT | 2,836 | -0.071 | 0.616 | 0.557 |
| NASDAQ:NVDA | 2,836 | -0.003 | 0.614 | 0.571 |
| NASDAQ:INTC | 2,836 | -0.078 | 0.536 | 0.469 |
| NYSE:KO | 2,836 | -0.109 | 0.580 | 0.493 |
| NYSE:JPM | 2,836 | -0.075 | 0.579 | 0.511 |
| NYSE:XOM | 2,836 | -0.017 | 0.555 | 0.497 |
| NYSE:BA | 2,836 | -0.002 | 0.536 | 0.527 |
| **Toplam** | 45,818 | +0.011 | 0.571 | 0.530 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0116 | 0.531 | 1.0846 |
| composite.v4 | +0.0102 | 0.530 | 1.0848 |
| composite.v5.1 | +0.0106 | 0.530 | 1.0849 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 22,146 | 0.567 | 0.357 / 0.404 / 0.239 | +0.060 | 0.564 |
| Rejim: Yatay | 17,520 | 0.572 | 0.349 / 0.420 / 0.231 | -0.018 | 0.505 |
| Rejim: Ayı / yüksek volatilite | 6,152 | 0.583 | 0.375 / 0.394 / 0.232 | -0.028 | 0.468 |
| Göreceli güç > +0,1 (düşen endekste önde) | 8,021 | 0.568 | 0.366 / 0.391 / 0.242 | -0.016 | 0.534 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 13,018 | 0.572 | 0.349 / 0.423 / 0.228 | +0.066 | 0.530 |
| Skor yönünde ≥ 1,5 kat hacim | 3,223 | 0.573 | 0.372 / 0.381 / 0.247 | -0.007 | 0.517 |
| Skora ters ≥ 1,5 kat hacim | 1,572 | 0.560 | 0.361 / 0.393 / 0.246 | +0.095 | 0.565 |
| Normal hacim | 29,627 | 0.573 | 0.362 / 0.404 / 0.235 | +0.003 | 0.527 |
| Düşük hacim (< 0,75 kat) | 11,019 | 0.570 | 0.339 / 0.433 / 0.228 | +0.022 | 0.536 |
| Hacim verisi yok | 377 | 0.467 | 0.289 / 0.408 / 0.302 | +0.081 | 0.517 |
| Uyum: haftalık + günlük yukarı | 17,061 | 0.585 | 0.364 / 0.410 / 0.226 | +0.043 | 0.585 |
| Uyum: haftalık + günlük aşağı | 5,054 | 0.575 | 0.365 / 0.402 / 0.233 | -0.043 | 0.418 |
| Uyum: düşüş içinde tepki yükselişi | 2,359 | 0.558 | 0.325 / 0.448 / 0.227 | -0.010 | 0.575 |
| Uyum: yükseliş içinde geri çekilme | 5,343 | 0.587 | 0.374 / 0.397 / 0.229 | -0.022 | 0.401 |
| Uyum: uyum yok | 16,001 | 0.552 | 0.344 / 0.407 / 0.248 | +0.007 | 0.521 |
| Yapı: bullish_divergence | 3,010 | 0.552 | 0.342 / 0.423 / 0.235 | -0.032 | 0.461 |
| Yapı: bearish_divergence | 4,762 | 0.564 | 0.356 / 0.398 / 0.246 | +0.004 | 0.550 |
| Yapı: bollinger_squeeze | 7,584 | 0.553 | 0.349 / 0.400 / 0.251 | +0.024 | 0.539 |
| Yapı: squeeze_breakout_up | 798 | 0.585 | 0.376 / 0.373 / 0.251 | +0.018 | 0.603 |
| Yapı: squeeze_breakout_down | 495 | 0.620 | 0.426 / 0.380 / 0.194 | -0.001 | 0.393 |
| Yapı: support_retest | 4,987 | 0.557 | 0.354 / 0.401 / 0.244 | +0.009 | 0.510 |
| Yapı: support_breakdown | 4,793 | 0.575 | 0.376 / 0.381 / 0.243 | -0.025 | 0.411 |
| Yapı: resistance_breakout | 7,897 | 0.581 | 0.365 / 0.403 / 0.232 | +0.048 | 0.588 |
| Yapı: resistance_rejection | 6,288 | 0.578 | 0.375 / 0.397 / 0.228 | +0.029 | 0.550 |

## Orta vade (`medium`, haftalık bar)

Eğitim: 18,786 satır (< 2020-01-01, 100 gün boşluk) · Test: 11,248 satır (≥ 2020-01-01).
Eğitimde bulunan katsayılar: gain 0.316, base 0.470, U -0.686. Yayımlanan: gain 0.320, base 0.280, U +0.000.
Yukarı eğilim ayrı parametre olarak tahmin edilirse: gain -0.021, eğilim +0.310 (skorun eğilimden arındırılmış yön bilgisi).

| Model (test dönemi) | Log-loss ↓ | Brier ↓ | Ort. tahmin: yükseliş / dengeli / düşüş |
| --- | --- | --- | --- |
| composite.v1 | 1.2939 | 0.7279 | 0.465 / 0.397 / 0.138 |
| Eşit olasılık (1/3) | 1.0986 | 0.6667 | 0.333 / 0.333 / 0.333 |
| Eğitim sıklıkları (yukarı eğilim dahil) | 1.0540 | 0.6394 | 0.396 / 0.389 / 0.215 |
| Eğitimde bulunan en iyi katsayılar | 1.0757 | 0.6524 | 0.336 / 0.391 / 0.273 |
| composite.v2 (katmansız) | 1.0753 | 0.6521 | 0.336 / 0.395 / 0.269 |
| composite.v4 | 1.0760 | 0.6525 | 0.335 / 0.395 / 0.271 |
| **composite.v5.1** (yayımlanan) | 1.0760 | 0.6525 | 0.334 / 0.395 / 0.271 |

Test döneminde gerçekleşen: 0.416 / 0.387 / 0.198.

Koruyucu katsayı (v4 → v5.1):

| Dönem ve alt küme | n | Yükseliş / dengeli / düşüş | Ort. yükseliş tahmini v4 / v5.1 | Log-loss v4 ↓ | Log-loss v5.1 ↓ | Yön isabeti v4 / v5.1 |
| --- | --- | --- | --- | --- | --- | --- |
| Eğitim: tüm satırlar | 18,786 | 0.396 / 0.389 / 0.215 | 0.327 / 0.327 | 1.08486 | 1.08487 | 0.557 / 0.557 |
| Eğitim: tepki yükselişi, v4 skoru > 0 | 212 | 0.358 / 0.373 / 0.269 | 0.310 / 0.305 | 1.09495 | 1.09565 | 0.611 / 0.500 |
| Test: tüm satırlar | 11,248 | 0.416 / 0.387 / 0.198 | 0.335 / 0.334 | 1.07597 | 1.07598 | 0.598 / 0.598 |

### 4 hafta sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v5.1 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 423 | 0.579 | 0.407 | 0.345 | 0.248 | 0.023 / 0.635 | 0.237 / 0.371 |
| (-0.6, -0.4] | 922 | 0.597 | 0.405 | 0.385 | 0.210 | 0.050 / 0.518 | 0.255 / 0.349 |
| (-0.4, -0.2] | 1,159 | 0.572 | 0.368 | 0.399 | 0.233 | 0.098 / 0.399 | 0.273 / 0.330 |
| (-0.2, 0.0] | 1,414 | 0.541 | 0.331 | 0.417 | 0.252 | 0.174 / 0.280 | 0.291 / 0.311 |
| (0.0, 0.2] | 1,205 | 0.574 | 0.377 | 0.368 | 0.255 | 0.285 / 0.179 | 0.310 / 0.292 |
| (0.2, 0.4] | 2,324 | 0.622 | 0.384 | 0.411 | 0.205 | 0.435 / 0.095 | 0.332 / 0.271 |
| (0.4, 0.6] | 3,885 | 0.590 | 0.374 | 0.405 | 0.222 | 0.557 / 0.052 | 0.350 / 0.255 |
| (0.6, 1.0] | 3,989 | 0.587 | 0.361 | 0.413 | 0.226 | 0.687 / 0.024 | 0.371 / 0.237 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 984 | +0.131 | 0.558 | 0.541 |
| BIST:GARAN | 984 | -0.021 | 0.563 | 0.553 |
| BIST:ASELS | 984 | +0.123 | 0.618 | 0.619 |
| BIST:EREGL | 908 | -0.080 | 0.588 | 0.559 |
| BIST:TUPRS | 930 | +0.013 | 0.608 | 0.550 |
| BIST:KCHOL | 910 | -0.062 | 0.596 | 0.562 |
| BIST:BIMAS | 851 | -0.079 | 0.608 | 0.582 |
| BIST:SISE | 906 | -0.040 | 0.571 | 0.552 |
| NASDAQ:AAPL | 983 | -0.036 | 0.620 | 0.608 |
| NASDAQ:MSFT | 983 | -0.018 | 0.614 | 0.609 |
| NASDAQ:NVDA | 983 | +0.053 | 0.602 | 0.591 |
| NASDAQ:INTC | 983 | -0.069 | 0.562 | 0.494 |
| NYSE:KO | 983 | -0.141 | 0.598 | 0.550 |
| NYSE:JPM | 983 | -0.087 | 0.595 | 0.536 |
| NYSE:XOM | 983 | -0.053 | 0.544 | 0.497 |
| NYSE:BA | 983 | +0.010 | 0.553 | 0.545 |
| **Toplam** | 15,321 | +0.003 | 0.587 | 0.560 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0078 | 0.562 | 1.0820 |
| composite.v4 | +0.0027 | 0.560 | 1.0825 |
| composite.v5.1 | +0.0029 | 0.560 | 1.0825 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 7,097 | 0.585 | 0.351 / 0.430 / 0.219 | +0.032 | 0.583 |
| Rejim: Yatay | 5,877 | 0.596 | 0.383 / 0.394 / 0.223 | -0.000 | 0.557 |
| Rejim: Ayı / yüksek volatilite | 2,347 | 0.571 | 0.400 / 0.341 / 0.259 | -0.054 | 0.488 |
| Göreceli güç > +0,1 (düşen endekste önde) | 2,670 | 0.572 | 0.388 / 0.354 / 0.258 | -0.018 | 0.552 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 4,205 | 0.590 | 0.365 / 0.420 / 0.215 | +0.020 | 0.550 |
| Skor yönünde ≥ 1,5 kat hacim | 814 | 0.592 | 0.377 / 0.405 / 0.217 | -0.041 | 0.544 |
| Skora ters ≥ 1,5 kat hacim | 644 | 0.571 | 0.371 / 0.407 / 0.222 | -0.038 | 0.547 |
| Normal hacim | 9,623 | 0.585 | 0.366 / 0.404 / 0.230 | +0.003 | 0.556 |
| Düşük hacim (< 0,75 kat) | 4,081 | 0.595 | 0.378 / 0.403 / 0.219 | +0.037 | 0.581 |
| Hacim verisi yok | 159 | 0.566 | 0.428 / 0.314 / 0.258 | -0.204 | 0.470 |
| Uyum: haftalık + günlük yukarı | 5,579 | 0.597 | 0.371 / 0.408 / 0.221 | -0.013 | 0.596 |
| Uyum: haftalık + günlük aşağı | 1,857 | 0.582 | 0.390 / 0.367 / 0.243 | -0.071 | 0.407 |
| Uyum: düşüş içinde tepki yükselişi | 806 | 0.547 | 0.351 / 0.409 / 0.239 | -0.043 | 0.444 |
| Uyum: yükseliş içinde geri çekilme | 1,714 | 0.602 | 0.359 / 0.430 / 0.211 | -0.035 | 0.599 |
| Uyum: uyum yok | 5,365 | 0.580 | 0.369 / 0.401 / 0.230 | +0.009 | 0.557 |
| Yapı: bullish_divergence | 973 | 0.567 | 0.371 / 0.378 / 0.251 | +0.075 | 0.565 |
| Yapı: bearish_divergence | 1,608 | 0.563 | 0.325 / 0.434 / 0.241 | +0.023 | 0.555 |
| Yapı: bollinger_squeeze | 2,565 | 0.587 | 0.349 / 0.430 / 0.220 | +0.015 | 0.562 |
| Yapı: squeeze_breakout_up | 237 | 0.612 | 0.397 / 0.376 / 0.228 | -0.029 | 0.627 |
| Yapı: squeeze_breakout_down | 160 | 0.594 | 0.375 / 0.450 / 0.175 | +0.013 | 0.557 |
| Yapı: support_retest | 1,731 | 0.593 | 0.389 / 0.377 / 0.235 | +0.004 | 0.576 |
| Yapı: support_breakdown | 1,626 | 0.580 | 0.376 / 0.395 / 0.229 | -0.015 | 0.533 |
| Yapı: resistance_breakout | 2,483 | 0.609 | 0.372 / 0.420 / 0.208 | +0.024 | 0.607 |
| Yapı: resistance_rejection | 1,987 | 0.572 | 0.361 / 0.400 / 0.239 | +0.020 | 0.551 |

### 13 hafta sonrası

| Teknik skor T | n | Getiri > 0 | Yükseliş | Dengeli | Düşüş | v1 tahmin yükseliş / düşüş | v5.1 tahmin yükseliş / düşüş |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (-1.0, -0.6] | 420 | 0.629 | 0.436 | 0.336 | 0.229 | 0.023 / 0.635 | 0.237 / 0.371 |
| (-0.6, -0.4] | 915 | 0.655 | 0.455 | 0.372 | 0.174 | 0.050 / 0.518 | 0.255 / 0.349 |
| (-0.4, -0.2] | 1,156 | 0.631 | 0.440 | 0.357 | 0.202 | 0.098 / 0.399 | 0.273 / 0.330 |
| (-0.2, 0.0] | 1,398 | 0.610 | 0.421 | 0.347 | 0.232 | 0.174 / 0.280 | 0.291 / 0.311 |
| (0.0, 0.2] | 1,195 | 0.659 | 0.474 | 0.323 | 0.203 | 0.285 / 0.179 | 0.310 / 0.292 |
| (0.2, 0.4] | 2,306 | 0.647 | 0.437 | 0.382 | 0.181 | 0.435 / 0.095 | 0.332 / 0.271 |
| (0.4, 0.6] | 3,840 | 0.642 | 0.428 | 0.384 | 0.188 | 0.557 / 0.052 | 0.350 / 0.255 |
| (0.6, 1.0] | 3,947 | 0.646 | 0.442 | 0.384 | 0.174 | 0.687 / 0.024 | 0.371 / 0.237 |

| Varlık | n | Rank IC | Getiri > 0 | Yön isabeti (mutlak T > 0.2) |
| --- | --- | --- | --- | --- |
| BIST:THYAO | 975 | +0.213 | 0.570 | 0.559 |
| BIST:GARAN | 975 | -0.031 | 0.606 | 0.534 |
| BIST:ASELS | 975 | +0.199 | 0.715 | 0.683 |
| BIST:EREGL | 899 | -0.157 | 0.646 | 0.569 |
| BIST:TUPRS | 921 | +0.054 | 0.685 | 0.599 |
| BIST:KCHOL | 901 | -0.125 | 0.676 | 0.601 |
| BIST:BIMAS | 842 | -0.103 | 0.698 | 0.644 |
| BIST:SISE | 897 | -0.008 | 0.633 | 0.593 |
| NASDAQ:AAPL | 974 | -0.145 | 0.701 | 0.655 |
| NASDAQ:MSFT | 974 | -0.055 | 0.663 | 0.626 |
| NASDAQ:NVDA | 974 | +0.120 | 0.680 | 0.626 |
| NASDAQ:INTC | 974 | -0.035 | 0.564 | 0.517 |
| NYSE:KO | 974 | -0.201 | 0.653 | 0.570 |
| NYSE:JPM | 974 | -0.158 | 0.669 | 0.576 |
| NYSE:XOM | 974 | -0.062 | 0.546 | 0.489 |
| NYSE:BA | 974 | +0.024 | 0.570 | 0.549 |
| **Toplam** | 15,177 | +0.012 | 0.641 | 0.588 |

Katmanların etkisi (tüm dönem):

| Sürüm | Rank IC | Yön isabeti | Log-loss ↓ |
| --- | --- | --- | --- |
| composite.v2 | +0.0148 | 0.590 | 1.0800 |
| composite.v4 | +0.0123 | 0.588 | 1.0806 |
| composite.v5.1 | +0.0125 | 0.588 | 1.0806 |

| Alt küme | n | Getiri > 0 | Yükseliş / dengeli / düşüş | Rank IC | Yön isabeti |
| --- | --- | --- | --- | --- | --- |
| Rejim: Boğa | 7,057 | 0.638 | 0.430 / 0.386 / 0.185 | +0.043 | 0.623 |
| Rejim: Yatay | 5,813 | 0.636 | 0.439 / 0.365 / 0.196 | +0.053 | 0.585 |
| Rejim: Ayı / yüksek volatilite | 2,307 | 0.668 | 0.466 / 0.345 / 0.189 | -0.076 | 0.468 |
| Göreceli güç > +0,1 (düşen endekste önde) | 2,602 | 0.661 | 0.460 / 0.355 / 0.185 | -0.019 | 0.599 |
| Göreceli güç < -0,1 (yükselen endekste geride) | 4,188 | 0.627 | 0.428 / 0.373 / 0.199 | +0.037 | 0.569 |
| Skor yönünde ≥ 1,5 kat hacim | 807 | 0.662 | 0.468 / 0.359 / 0.172 | +0.026 | 0.593 |
| Skora ters ≥ 1,5 kat hacim | 640 | 0.652 | 0.448 / 0.361 / 0.191 | -0.064 | 0.542 |
| Normal hacim | 9,527 | 0.635 | 0.430 / 0.376 / 0.195 | +0.016 | 0.587 |
| Düşük hacim (< 0,75 kat) | 4,044 | 0.650 | 0.452 / 0.365 / 0.183 | +0.028 | 0.598 |
| Hacim verisi yok | 159 | 0.679 | 0.453 / 0.384 / 0.164 | -0.207 | 0.537 |
| Uyum: haftalık + günlük yukarı | 5,539 | 0.649 | 0.439 / 0.381 / 0.180 | +0.030 | 0.646 |
| Uyum: haftalık + günlük aşağı | 1,829 | 0.645 | 0.449 / 0.348 / 0.203 | -0.060 | 0.352 |
| Uyum: düşüş içinde tepki yükselişi | 806 | 0.587 | 0.376 / 0.386 / 0.238 | -0.079 | 0.393 |
| Uyum: yükseliş içinde geri çekilme | 1,685 | 0.659 | 0.452 / 0.380 / 0.167 | -0.025 | 0.658 |
| Uyum: uyum yok | 5,318 | 0.635 | 0.441 / 0.364 / 0.195 | -0.004 | 0.577 |
| Yapı: bullish_divergence | 962 | 0.640 | 0.433 / 0.370 / 0.196 | +0.047 | 0.524 |
| Yapı: bearish_divergence | 1,587 | 0.617 | 0.420 / 0.367 / 0.213 | +0.042 | 0.606 |
| Yapı: bollinger_squeeze | 2,526 | 0.636 | 0.430 / 0.375 / 0.195 | +0.018 | 0.604 |
| Yapı: squeeze_breakout_up | 236 | 0.682 | 0.458 / 0.377 / 0.165 | +0.000 | 0.673 |
| Yapı: squeeze_breakout_down | 156 | 0.641 | 0.481 / 0.340 / 0.179 | -0.004 | 0.562 |
| Yapı: support_retest | 1,711 | 0.643 | 0.457 / 0.347 / 0.196 | +0.016 | 0.595 |
| Yapı: support_breakdown | 1,602 | 0.651 | 0.462 / 0.355 / 0.184 | -0.036 | 0.534 |
| Yapı: resistance_breakout | 2,473 | 0.644 | 0.432 / 0.392 / 0.176 | +0.044 | 0.635 |
| Yapı: resistance_rejection | 1,963 | 0.643 | 0.430 / 0.373 / 0.197 | +0.028 | 0.597 |
