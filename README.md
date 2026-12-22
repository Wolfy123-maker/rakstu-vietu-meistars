# Rakstu vietu meistars

Programma svētrunas ierakstam izveido latvisku transkriptu, atrod Bībeles rakstuvietas un ieliek tās VEGAS 2026 projektā (titri un marķieri).

Šajā repozitorijā ir tikai programmas mape `app`. Pilnajai programmai vajag arī modeļus, Python un Bībeles tekstus (ap 10 GB), kas šeit netiek publicēti.

## Slavēšanas meistars
Mapē `slavesana` ir atsevišķa programma: automātiska vairāku kameru slavēšanas un koncertu montāža bez VEGAS (sinhronizācija pēc skaņas, dziesmu atrašana, montāža mūzikas ritmā, gatavs MP4). Skat. `slavesana/LASI_MANI.txt`.

## Instalētājs
```
python riki/buvet_instalatoru.py ["D:\Rakstu_vietu_meistars v2"]
```
Vajag [Inno Setup 7](https://jrsoftware.org/isinfo.php). Programmu ņem no šī repozitorija, bet Python, modeļus un Bībeles tekstus no pārnēsājamās mapes. Rezultāts `dist/instalators/`: `.exe` un vairāki `.bin` faili (kopā ~8 GB), kas jādod kopā. Instalē lietotāja mapē bez administratora tiesībām; skripts: `riki/instalators/instalators.iss`.

## Atjaunināšana
Programmā: **Iestatījumi → Atjaunināšana → Pārbaudīt internetā**. Tiek lejupielādēts tikai `app.zip` no jaunākā laidiena (Releases); vecā versija paliek kā `app_vecais_<datums>`.

## Jaunas versijas izlaišana
```
python riki/izlaist.py "Kas mainīts"
```
Vajag `git` un `gh` (pieslēgtu ar `gh auth login`).

Vairāk: `LASI_MANI.txt` un palīdzība programmā (F1).
