# USAMV · Partajează ecranul: prototip de design

Prototip interactiv al aplicației Windows prin care profesorii își partajează tot ecranul laptopului pe unul sau mai multe dintre cele 14 televizoare USAMV. Folosește același design system ca panoul de ecrane (NXS Liquid Glass, cu accent portocaliu). Interfața e în română.

## Conținut

```
project/
  Share.dc.html           aplicația: desktop Windows simulat + panoul plutitor (toate stările, interactiv)
  ShareStates.dc.html     cele 8 stări una lângă alta (importă Share.dc.html cu câte un „scenario”)
  share.css               stilurile panoului și ale desktopului simulat, din tokenii NXS
  nxs-tokens.css          tokenii NXS ca variabile CSS (accent portocaliu) + fonturile
  ds/nxs/
    tokens.json           tokenii NXS Liquid Glass
    components/bundle.js  componentele NXS (window.NXS: Button, Alert, Toast, Icon…)
    components/bundle.css stilurile componentelor
    fonts/                Plus Jakarta Sans 300–700
```

## Fluxul

Deschizi panoul → alegi televizoarele → „Începe partajarea”. Oprești cu un singur clic pe X-ul roșu.

Stări (proprietatea `scenario` din Share.dc.html):
`collapsed` restrâns · `expanded` panou deschis · `one` un televizor ales · `multi` mai multe televizoare ·
`connecting` se conectează la server · `sharing` partajare activă · `serverDown` server indisponibil ·
`tvDown` televizor indisponibil · `live` prototipul complet (pornește restrâns).
`simulateServerDown: true` arată eroarea de server în modul `live`.

Lista celor 14 televizoare (`TVS` în Share.dc.html) are aceleași nume ca în panoul de ecrane; în aplicația reală vine de la serverul central.

## Pentru dezvoltare

Fișierele `.dc.html` sunt componente de canvas Claude Design și au nevoie de runtime-ul lui (`support.js`, care nu e inclus), așa că nu pornesc direct în browser. Folosește-le ca specificație (aspect, texte, stări, comportament) când construiești aplicația în Claude Code. `share.css`, `nxs-tokens.css` și fișierele din `ds/nxs` pot fi refolosite așa cum sunt.

Panoul nu trebuie să apară în imaginea trimisă la televizoare (în Windows: fereastra exclusă de la captură).
