# Rakstu vietu meistars

Programma svētrunas ierakstam izveido latvisku transkriptu, atrod Bībeles rakstuvietas un ieliek tās VEGAS 2026 projektā (titri un marķieri).

Šajā repozitorijā ir tikai programmas mape `app`. Pilnajai programmai vajag arī modeļus, Python un Bībeles tekstus (ap 10 GB), kas šeit netiek publicēti.

## Atjaunināšana
Programmā: **Iestatījumi → Atjaunināšana → Pārbaudīt internetā**. Tiek lejupielādēts tikai `app.zip` no jaunākā laidiena (Releases); vecā versija paliek kā `app_vecais_<datums>`.

## Jaunas versijas izlaišana
```
python riki/izlaist.py "Kas mainīts"
```
Vajag `git` un `gh` (pieslēgtu ar `gh auth login`).

Vairāk: `LASI_MANI.txt` un palīdzība programmā (F1).
