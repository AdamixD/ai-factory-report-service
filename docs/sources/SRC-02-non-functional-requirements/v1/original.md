# Wymagania niefunkcjonalne – serwis raportów

Autor: Kasia Wójcik (PO platformy) · wersja 1 · 2026-11-22

Serwis zastępuje DocGen 1.x. Konsumenci: kreator receptur (karta receptury, później deklaracja składu) i konfigurator maszynek (zestawienie materiałowe).

## 1. Wydajność
- 1.1 p95 czasu generacji < 3 s dla raportu do 5 stron.
- 1.2 Do 20 żądań/s na konsumenta; powyżej – 429 z nagłówkiem `Retry-After`.
- 1.3 Maksymalny rozmiar żądania: 1 MB.

## 2. Dostępność
- 2.1 99,5 % w dni robocze, 7:00–19:00 CET. Poza tymi godzinami best effort.

## 3. Bezpieczeństwo
- 3.1 Każdy konsument ma własny klucz API przesyłany w nagłówku `X-API-Key`. Bez OAuth, bez SSO.
- 3.2 Rotacja kluczy co 90 dni, dwa klucze aktywne równolegle w okresie przejściowym.
- 3.3 Skład receptury to tajemnica przedsiębiorstwa: **nie logujemy treści żądań** ani danych z raportów.

## 4. Przechowywanie
- 4.1 Wygenerowane raporty przechowujemy 30 dni, potem usuwamy automatycznie.
- 4.2 Pobranie raportu po terminie → 410 Gone.

## 5. Obserwowalność
- 5.1 Logi w JSON, każde żądanie z `trace_id` (propagowany z nagłówka `traceparent`).
- 5.2 Metryki: liczba raportów per typ i konsument, czas generacji, błędy.

## 6. Kompatybilność i migracja
- 6.1 DocGen 1.x wyłączamy 31.03.2027. Do tego czasu konsumenci migrują na nowe API.
- 6.2 Szablony karty receptury i zestawienia materiałowego mają dawać wynik zgodny z wzorami (`Karta receptury – wzór.pdf`, `BOM – wzór.csv`).

## 7. Formaty
- 7.1 PDF i CSV. XLSX „kiedyś”, jeśli ktoś poprosi.
