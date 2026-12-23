# Foto-Archiv: Master-Repo und App-Anbindung

Stand: 23.12.2026. Markdown-Export des Konzeptpapiers, die drei Skizzen sind als Mermaid-Diagramme nachgebaut.

## Kurzfassung

Empfohlen wird Variante B für alle Dateioperationen, ergänzt um einen kleinen, optionalen Metadaten-Abgleich aus Variante A. Die Idee des virtuellen Dateisystems ist mit vorhandenen Linux-Bausteinen umsetzbar und nimmt die App-APIs aus dem kritischen Pfad.

- **Die Idee trägt.** Ein Overlay-Dateisystem über einem unveränderlichen Snapshot des Master-Repos verhält sich wie beschrieben: Löschen erzeugt nur einen Marker, Überschreiben erzeugt eine Arbeitskopie, neue Dateien landen in einer getrennten Schreibschicht.
- **Die Apps laufen mit vollem Funktionsumfang.** Löschknopf, Upload und Metadaten-Bearbeitung funktionieren normal. Der Repo-Dienst wertet die Schreibschicht aus und entscheidet, was ins Master-Repo übernommen wird.
- **Eine Grenze bleibt.** Crop in Immich, Alben und erkannte Personen sind Datenbankeinträge der App, keine Dateien. Keine Dateisystem-Schicht sieht sie. Wer sie im Meta-Store sichern will, braucht dafür weiterhin API oder Datenbank-Export. Dieser Teil ist aber unkritisch und kann später kommen.
- **Der Preis von B ist Verzögerung.** Die untere Schicht eines Overlays darf im Betrieb nicht verändert werden. Neu ingestierte Fotos erscheinen in den Apps deshalb erst nach einer Auffrischung, etwa nachts.
- **Variante A hat einen stillen Mangel.** Bei read-only eingebundener Bibliothek scheitern Metadaten-Änderungen in Immich ohne Fehlermeldung.

Die Aussagen stützen sich auf die Dokumentation der beteiligten Komponenten. Die Dateiebene und der Core sind im Labor getestet, siehe Laborergebnisse. Das Zusammenspiel mit Immich und PhotoPrism und der Betrieb auf einem Netzwerk-Mount sind noch offen.

## Ziele und Anforderungen

Das Master-Repo ist die einzige Quelle der Wahrheit für alle Originale. Foto-Apps wie Immich und PhotoPrism sind austauschbare Frontends, die das Repo nutzen, aber nicht beschädigen können.

| Nr. | Anforderung | Bedeutung |
| --- | --- | --- |
| R1 | Unveränderliche Originale | Keine App kann ein Original überschreiben oder endgültig löschen. |
| R2 | Ein Schreibweg | Neue Dateien gelangen nur über den Ingest ins Repo, egal woher sie kommen. |
| R3 | Duplikaterkennung | Exakte Duplikate werden per Inhalts-Hash erkannt. Abgeleitete Dateien gelten nicht als Duplikat. |
| R4 | Löschen mit Wiederherstellung | Löschen ist eine Anforderung an das Repo. Die Datei wandert in einen Papierkorb mit Frist. |
| R5 | Integrität | Bitfehler werden erkannt und aus Redundanz oder Backup repariert. |
| R6 | Upload über Apps | Dritte können Bilder über eine App einliefern. Diese landen im Master-Repo. |
| R7 | Bearbeitungen | Crop und ähnliche Änderungen sind möglich. Das Original bleibt erhalten, die Bearbeitung ist ihm zugeordnet. |
| R8 | Metadaten sichern | Ausgewählte App-Metadaten, etwa Personen, lassen sich in einen neutralen Meta-Store übernehmen. |
| R9 | App-Agnostik | Ein App-Wechsel oder Parallelbetrieb erfordert möglichst wenig app-spezifischen Code. |
| R10 | Transparenz | Jede Änderung am Repo ist nachvollziehbar: wer, wann, was. |
| R11 | Unabhängig vom Dateisystem | Die Lösung läuft auf jedem Linux-Dateisystem. Funktionen wie Prüfsummen, Reparatur und Snapshots bringt die Software selbst mit. ZFS und btrfs sind optionale Beschleuniger. |

## Gemeinsamer Core

Der Core ist in beiden Varianten identisch: Er nimmt Dateien an, legt sie unveränderlich ab und verwaltet ihren Lebenszyklus. Die Varianten unterscheiden sich nur darin, wie die Apps an den Core angebunden sind.

```mermaid
flowchart TD
  G["Geräte über Syncthing"] --> L
  D["Drop-Ordner für Dritte"] --> L
  U["Uploads aus den Apps"] --> L
  L["Landing: ungeprüft und beschreibbar"] --> I["Ingest: Hash, Duplikatprüfung, Datum, Ablage"]
  I --> M["Master-Repo: Originale, nur der Dienst schreibt"]
  I --> X["Manifest und Meta-Store: Hash, Status, Abstammung"]
  M --> P["Papierkorb: Frist, dann endgültig"]
  M --> S["Integrität: Scrub und Hash-Abgleich"]
  M --> B["Backup: versioniert, zweiter Ort"]
```

Drei Quellen liefern in die Landing-Zone, aber nur der Ingest schreibt ins Master-Repo. Löschen führt in den Papierkorb, Integritätsprüfung und Backup arbeiten auf dem Repo.

| Baustein | Aufgabe | Werkzeug |
| --- | --- | --- |
| Landing | Nimmt ungeprüfte Dateien an: Syncthing-Push der Geräte, Drop-Ordner, App-Uploads. | Syncthing, normales Verzeichnis |
| Ingest | Prüft Lesbarkeit, bildet den Inhalts-Hash, erkennt exakte Duplikate, liest Aufnahmedatum, legt die Datei ab. | Eigenes Skript, exiftool |
| Master-Repo | Hält die Originale in lesbarer Ordnerstruktur, etwa `Jahr/Monat/Datei`. Nur der Repo-Dienst schreibt. | Beliebiges Linux-Dateisystem |
| Manifest | Führt je Datei: Hash, Pfad, Herkunft, Ingest-Datum, Status, Abstammung. | SQLite |
| Meta-Store | Hält app-neutrale Metadaten je Hash, etwa Personen, Tags, Bearbeitungsrezepte. | XMP- oder JSON-Dateien neben dem Manifest |
| Papierkorb | Nimmt gelöschte Dateien für eine Frist auf, danach endgültige Löschung. | Eigenes Verzeichnis, Frist im Manifest |
| Integrität | Vergleicht regelmäßig Prüfsummen und repariert aus Redundanz. | Hash-Abgleich gegen das Manifest, Paritätsdaten |
| Backup | Sichert Repo, Manifest und Meta-Store versioniert an einen zweiten Ort. | restic oder borg |

### Regeln des Core

1. **Identität ist der Inhalts-Hash.** Pfade dürfen sich ändern, der Hash nicht. Alle Verweise im Manifest und Meta-Store laufen über den Hash.
2. **Abstammung statt Duplikat.** Eine bearbeitete Datei trägt im Manifest den Vermerk `abgeleitet_von: <Hash>`. Die Duplikaterkennung ignoriert solche Paare.
3. **Löschen ist ein Zustand.** Eine Datei durchläuft `aktiv → Papierkorb → gelöscht`. Erst der letzte Schritt entfernt Daten, und nur der Repo-Dienst führt ihn aus.
4. **Zusammengehöriges bleibt zusammen.** RAW+JPEG, Live Photos und Sidecars bilden eine Gruppe und werden gemeinsam verschoben oder gelöscht.
5. **Jede Änderung wird protokolliert.** Das Manifest führt ein Journal: wer, wann, was, über welchen Kanal.

### Unabhängigkeit vom Dateisystem

Der Repo-Dienst setzt nur ein gewöhnliches Linux-Dateisystem voraus. Jede Schutzfunktion hat eine eigene Umsetzung in der Software. Bietet das Dateisystem dieselbe Funktion, nutzt der Dienst sie zusätzlich.

| Funktion | Eigene Umsetzung im Repo-Dienst | Optionaler Beschleuniger |
| --- | --- | --- |
| Bitfehler erkennen | Hash je Datei im Manifest, regelmäßiger Vollabgleich | Scrub von ZFS oder btrfs |
| Bitfehler reparieren | Paritätsdaten je Datei, etwa mit par2, sonst Rückholung aus dem Backup | Redundanz des Dateisystems |
| Unveränderliche Sicht für die Apps | Der Ingest schreibt nur, während die Sichten ausgehängt sind | Snapshot als untere Schicht |
| Papierkorb und Wiederherstellung | Verschieben in ein Papierkorb-Verzeichnis, Journal im Manifest | Snapshots |
| Platzsparende Kopien | Hardlinks innerhalb eines Dateisystems | Reflinks, Block Cloning |
| Schreibschutz der Originale | Dateirechte und read-only Einbindung | Read-only Snapshot |

## Variante A: Repo-Dienst mit App-Adaptern

Die Apps sehen das Master-Repo nur lesend. Jede Änderung läuft über einen app-spezifischen Adapter, der die API der App abfragt und das Ergebnis an den Repo-Dienst meldet.

```mermaid
flowchart TD
  R["Repo-Dienst mit Master-Repo (einziger Schreiber)"] -- nur lesen --> IM["Immich"]
  R -- nur lesen --> PP["PhotoPrism"]
  IM -- API --> IA["Immich-Adapter: Upload, Löschen, Meta"]
  PP -- API --> PA["PhotoPrism-Adapter: Upload, Löschen, Meta"]
  IA -- Meldung --> R
  PA -- Meldung --> R
```

Der linke Pfeil je App ist der read-only Mount. Der rechte Weg führt über die API der App zum Adapter und von dort als Meldung an den Repo-Dienst.

| Kanal | Ablauf | Abhängigkeit von der App |
| --- | --- | --- |
| Lesen | Repo wird read-only in den App-Container eingebunden. | Keine |
| Löschen | Nutzer legt Bilder in ein Album „Löschen“. Der Adapter liest das Album per API und meldet eine Löschanforderung. | API für Alben |
| Upload | Die App speichert Uploads in ihrem eigenen Speicher. Der Adapter holt sie ab, übergibt sie dem Ingest und entfernt die Upload-Kopie per API. | API für Assets, Alben, Löschen |
| Metadaten | Der Adapter liest ausgewählte Felder per API und schreibt sie in den Meta-Store. | API für Personen, Tags, Bearbeitungen |

**Stärken**

- Einfaches Schutzmodell: Ein read-only Mount kann technisch nichts beschädigen.
- Neue Fotos sind nach Ingest und Scan sofort in der App sichtbar.
- Kein zusätzliches Dateisystem zwischen App und Repo.

**Schwächen**

- Jeder Adapter hängt an einer App-API und muss nach App-Updates gepflegt werden. Das betrifft auch Löschen und Upload, also den kritischen Pfad.
- Die Apps laufen mit eingeschränktem Funktionsumfang. Der normale Löschknopf wirkt nicht.
- In Immich können bei read-only Mount weder Sidecar noch Datenbank aktualisiert werden. Laut [Immich-Dokumentation](https://docs.immich.app/features/xmp-sidecars) scheitern Metadaten-Änderungen dann ohne Warnung.
- Jede weitere App braucht einen eigenen Adapter.

## Variante B: Virtuelles Dateisystem

Jede App bekommt eine eigene, voll beschreibbare Sicht auf das Repo. Diese Sicht besteht aus einem unveränderlichen Snapshot des Master-Repos und einer Schreibschicht darüber. Alles, was die App schreibt oder löscht, bleibt in der Schreibschicht. Das Master-Repo kennt keine App-API, es liest nur Schreibschichten.

```mermaid
flowchart TD
  R["Repo-Dienst mit Master-Repo"] --> S["Unveränderlicher Snapshot des Master-Repos (untere Schicht)"]
  S --> WI["Schreibschicht Immich: Löschmarker, neue Dateien, Arbeitskopien"]
  S --> WP["Schreibschicht PhotoPrism: Löschmarker, neue Dateien, Arbeitskopien"]
  WI <--> IM["Immich: voller Schreibzugriff auf seine Sicht"]
  WP <--> PP["PhotoPrism: voller Schreibzugriff auf seine Sicht"]
  WI -. Abgleich .-> R
  WP -. Abgleich .-> R
```

Jede App arbeitet auf der Kombination aus Snapshot und eigener Schreibschicht. Der Repo-Dienst liest die Schreibschichten aus und übernimmt daraus, was den Regeln entspricht.

### Wie eine App-Aktion ankommt

| Aktion der App | Was in der Schreibschicht entsteht | Was der Repo-Dienst daraus macht |
| --- | --- | --- |
| Datei löschen | Ein Löschmarker. Für die App ist die Datei weg, im Repo liegt sie unverändert. | Löschanforderung: Datei wandert in den Papierkorb mit Frist. |
| Original überschreiben oder Metadaten in die Datei schreiben | Eine vollständige Kopie mit der Änderung. Das Original bleibt unberührt. | Arbeitskopie: Eintrag im Manifest mit `abgeleitet_von`, kein Duplikat. |
| Neue Mediendatei anlegen, etwa Upload oder Export | Die Datei liegt nur in der Schreibschicht. | Übergabe an den Ingest. Nach der nächsten Auffrischung liegt sie im Repo. |
| Sidecar anlegen oder ändern | Die Sidecar-Datei liegt in der Schreibschicht und bleibt für die App sichtbar. | Kopie in den Meta-Store, dem Hash des Originals zugeordnet. |
| Datei verschieben oder umbenennen | Kopie am neuen Ort, Löschmarker am alten. | Erkennung über den Hash: Pfadänderung, keine Löschung. |

### Abgleich-Zyklus

1. **Lesen.** Der Repo-Dienst liest die Schreibschichten aller Apps, laufend oder zeitgesteuert.
2. **Bewerten.** Er wendet Regeln an. Beispiel: Mehr als 50 Löschmarker auf einmal brauchen eine Bestätigung, weil das eher ein Fehler als ein Wunsch ist.
3. **Ausführen.** Löschanforderungen gehen in den Papierkorb, neue Dateien in den Ingest, Sidecars in den Meta-Store. Jeder Schritt steht im Journal.
4. **Auffrischen.** Der Dienst erzeugt einen neuen Snapshot, entfernt erledigte Einträge aus den Schreibschichten und hängt die Sichten neu ein. Die Apps starten kurz neu und scannen.

### Uploads über Immich

Immich legt Uploads in seiner internen Bibliothek ab, nicht in der eingebundenen Sicht. Der Repo-Dienst beobachtet diesen Ordner als weitere Landing-Zone:

- Er übernimmt neue Dateien ins Repo, unter einem Herkunftspfad wie `eingang/immich/`. Die Datei bleibt für Immich an ihrem Ort.
- Immichs externe Bibliothek schließt diesen Pfad per Ausschlussmuster aus. So erscheint das Bild in Immich nur einmal. Andere Apps sehen es regulär.
- Verschwindet die Datei später aus Immichs Bibliothek, erzeugt der Dienst eine Löschanforderung.

Für Dritte bietet Immich öffentliche Links, über die Personen ohne Konto in das Konto des Besitzers hochladen können ([Immich: Sharing](https://docs.immich.app/features/sharing/)). PhotoPrism legt Web-Uploads und WebDAV-Uploads direkt im Originals-Ordner ab, dort greift die Schreibschicht ohne Zusatz.

**Stärken**

- Dateioperationen sind app-neutral. Eine neue App braucht nur eine neue Schreibschicht, keine neue Programmierung.
- Die Apps behalten ihren vollen Funktionsumfang.
- Das Repo ist stärker geschützt als bei einem beschreibbaren Mount und gleich gut wie bei read-only: Die App erreicht die Originale technisch nicht.
- Die Schreibschicht ist ein lesbares Protokoll dessen, was die App getan hat.

**Schwächen**

- Neue Fotos erscheinen erst nach der Auffrischung in den Apps.
- Die Auffrischung bedeutet einen kurzen Neustart der App-Container.
- Ein weiteres Dateisystem liegt im Datenpfad. Schlägt das Einhängen fehl, sieht die App ein leeres Verzeichnis.
- Datenbank-Zustand der Apps bleibt unsichtbar, siehe Abschnitt zum Schreibverhalten.

## Technik-Optionen für Variante B

Für den Einstieg eignet sich overlayfs. Ein Snapshot als untere Schicht ist dabei optional. Es ist Teil des Linux-Kernels und bildet Löschmarker, Arbeitskopien und Schreibschicht ohne eigenen Code ab.

| Option | Prinzip | Stärken | Grenzen | Einschätzung |
| --- | --- | --- | --- | --- |
| B1: [overlayfs](https://docs.kernel.org/next/filesystems/overlayfs.html) über Snapshot | Untere Schicht ist ein Snapshot des Repos, obere Schicht ein Ordner je App. Löschen erzeugt einen Whiteout-Eintrag, Schreiben auf eine untere Datei kopiert sie zuerst nach oben. | Kernel-Standard, von Docker täglich genutzt. Die obere Schicht bleibt über Auffrischungen erhalten. | Untere Schicht darf im Betrieb nicht verändert werden. Obere Schicht braucht erweiterte Attribute und darf nicht auf NFS liegen. Verzeichnisse umbenennen führt ohne Zusatzoption zu Kopieren. | Empfohlen für den Start |
| B2: [ZFS-Clone](https://manpages.ubuntu.com/manpages/questing/man8/zfs-clone.8.html) je App | Ein Clone ist ein beschreibbares Dateisystem mit dem Inhalt eines Snapshots. [`zfs diff`](https://manpages.debian.org/trixie-backports/zfsutils-linux/zfs-diff.8.en.html) listet danach entfernte, neue, geänderte und umbenannte Pfade. | Kein zusätzliches Dateisystem, Umbenennen funktioniert nativ, der Abgleich ist ein einziger Befehl. | Bei der Auffrischung wird der Clone neu erzeugt. App-eigene Dateien wie Sidecars müssen vorher gesichert und wieder eingespielt werden. | Ausweichlösung, falls overlayfs Probleme macht |
| B3: Eigenes FUSE-Dateisystem | Ein eigenes Programm beantwortet jede Dateioperation nach frei programmierbaren Regeln. | Live-Sicht ohne Auffrischung. Regeln beliebig fein. [FUSE-Passthrough](https://kernel.org/doc/html/latest/filesystems/fuse/fuse-passthrough.html) reicht Lesen und Schreiben direkt an den Kernel durch. | Eigener Code im Datenpfad aller Apps. Der Dienst braucht für Passthrough erhöhte Rechte (CAP\_SYS\_ADMIN). Fällt er aus, ist die Sicht leer. | Spätere Ausbaustufe |
| B4: Share-Ebene mit Samba | Das Modul [vfs\_recycle](https://man.archlinux.org/man/vfs_recycle.8.en) fängt Löschungen auf einer Freigabe ab und verschiebt die Dateien in einen Papierkorb-Ordner. | Fertig konfigurierbar, mit Audit-Modul kombinierbar. | Wirkt nur bei Zugriff über SMB. Schützt nicht vor Überschreiben. | Ergänzung für Zugriffe per Dateimanager, kein Kern |

### Warum ein Snapshot als untere Schicht

Die Kernel-Dokumentation erlaubt keine Änderungen an einer Schicht, solange das Overlay eingehängt ist. Das Verhalten ist dann undefiniert. Der Ingest darf deshalb nicht direkt in ein Verzeichnis schreiben, das gerade als untere Schicht dient.

Ein ZFS-Snapshot löst das: Der Ingest schreibt ins laufende Dataset, die Apps sehen den letzten Snapshot. Bei der Auffrischung wird das Overlay ausgehängt, auf den neuen Snapshot gezeigt und wieder eingehängt. Änderungen an der unteren Schicht im ausgehängten Zustand sind laut Dokumentation zulässig, solange die Zusatzfunktionen metacopy, index, xino, redirect\_dir und Data-only-Schichten nicht genutzt werden.

OverlayFS auf ZFS wird seit [OpenZFS 2.2](https://phoronix.com/news/OpenZFS-2.2-rc1) unterstützt. Auf einem NAS mit btrfs funktioniert dasselbe Muster mit btrfs-Snapshots.

Ohne Snapshot-fähiges Dateisystem gilt der Grundmodus: Die untere Schicht ist das Repo-Verzeichnis selbst. Der Ingest sammelt neue Dateien in der Landing-Zone und schreibt sie erst im Wartungsfenster ins Repo, wenn die Sichten ausgehängt sind. Das erfüllt dieselbe Kernel-Regel ohne Snapshot.

## Schreibverhalten der Apps

Eine Dateisystem-Schicht erfasst Löschen, Upload und Sidecars. Bearbeitungen, Alben und Personen liegen in der Datenbank der jeweiligen App und sind auf Dateiebene unsichtbar. Das gilt für beide Varianten.

| Aktion | Immich | PhotoPrism | Auf Dateiebene sichtbar |
| --- | --- | --- | --- |
| Löschen | Bei beschreibbarem Mount kann Immich Dateien der externen Bibliothek löschen ([Libraries](https://docs.immich.app/features/libraries/)). | Erst archivieren, dann endgültig löschen. Entfernt Original und Sidecars vom Dateisystem ([Delete](https://docs.photoprism.app/user-guide/organize/delete/)). | Ja |
| Upload | Landet in der internen Bibliothek unter `upload/library/<Nutzer>/…`, nicht in der externen Bibliothek ([XMP Sidecars](https://docs.immich.app/features/xmp-sidecars)). | Web-Upload, WebDAV und Import legen Dateien im Originals-Ordner ab ([Folders](https://docs.photoprism.app/user-guide/backups/folders)). | Ja |
| Beschreibung, Bewertung, Tags, Datum, Ort | Datenbank und `.xmp`-Sidecar auf der Platte, sofern Schreibzugriff besteht. | Datenbank und YAML-Sidecar im getrennten Storage-Ordner. | Immich: ja. PhotoPrism: ja, aber außerhalb der Originale. |
| Zuschneiden, Drehen, Spiegeln | Die Bearbeitung steht in der Datenbank. Das Original bleibt unverändert, Immich erzeugt Vorschau und bearbeitete Vollversion selbst ([Release 2.5.0](https://immich.app/blog/v2.5.0-release)). | Kein Zuschneiden dokumentiert, Drehen ist eine eigene Funktion. Der [Bearbeiten-Dialog](https://docs.photoprism.app/user-guide/organize/edit) betrifft Metadaten. | Nein |
| Alben, Favoriten, Personen | Nur Datenbank. | Datenbank, Alben zusätzlich als YAML-Backup. | Nein |
| Verschieben, Umbenennen | Externe Dateien werden nicht verschoben oder umbenannt. | Nur auf ausdrücklichen Wunsch des Nutzers. | Selten |

### Folgen für das Konzept

- **Arbeitskopien entstehen selten durch diese beiden Apps.** Ein Crop in Immich ist ein Rezept in der Datenbank. Arbeitskopien auf Dateiebene entstehen durch Werkzeuge, die Dateien wirklich neu schreiben, etwa Lightroom-Exporte, digiKam oder exiftool.
- **Der Meta-Store braucht für Datenbank-Inhalte einen eigenen Weg.** Das ist der einseitige Pull-Adapter aus Anforderung R8. Er kann klein bleiben und darf ausfallen, ohne dass Löschen oder Upload betroffen sind.
- **Immichs Verhalten bei fehlenden Dateien passt zu Variante B.** Entfernt der Repo-Dienst eine Datei endgültig, verschiebt Immich das Asset beim nächsten Scan in seinen Papierkorb und entfernt es nach 30 Tagen.

## Vergleich der Varianten

Variante B erfüllt die Anforderungen R6, R7 und R9 besser, Variante A ist einfacher im Betrieb und zeigt neue Fotos sofort.

| Kriterium | Variante A: Adapter | Variante B: Virtuelles Dateisystem |
| --- | --- | --- |
| Schutz der Originale | Read-only Mount | Unveränderlicher Snapshot, Schreibschicht getrennt |
| Funktionsumfang der Apps | Eingeschränkt: Löschknopf und Metadaten-Bearbeitung wirken nicht | Voll |
| Abhängigkeit von App-APIs | Hoch, auch für Löschen und Upload | Keine für Dateioperationen, optional für Metadaten |
| Aufwand je weiterer App | Neuer Adapter | Neue Schreibschicht, gleiche Regeln |
| Löschen | Umweg über ein Album und die API | Normaler Löschknopf der App |
| Upload über die App | Abholen und Bereinigen per API | Ordner beobachten, Ausschlussmuster |
| Bearbeitungen auf Dateiebene | Nicht möglich | Automatisch als Arbeitskopie |
| Bearbeitungen in der App-Datenbank | Nur per API auslesbar | Nur per API auslesbar |
| Neue Fotos in der App | Sofort nach Ingest und Scan | Nach der Auffrischung, bei B3 sofort |
| Typischer Ausfall | Adapter bricht nach App-Update | Sicht nicht eingehängt, App sieht leeres Verzeichnis |
| Eigener Code | Ein Adapter je App, laufende Pflege | Ein app-neutraler Abgleich-Dienst |
| Reifegrad | Konservativ, jede Komponente im üblichen Einsatz | Bausteine bewährt, Kombination mit den Apps ungetestet |

Die Varianten schließen sich nicht aus. Der Core ist derselbe, und der Metadaten-Adapter aus A lässt sich später neben B betreiben.

## Laborergebnisse

Die Overlay-Sicht funktioniert ohne btrfs oder ZFS, und der Core kann Prüfsummen, Reparatur und Papierkorb selbst leisten. Getestet am 23.12.2026 in einer Wegwerf-VM (Kernel 6.18, lokales ext4), ohne die Apps und ohne Netzwerk-Mount.

### Overlay-Sicht: 17 Versuche, Kernskript mit 59 bestandenen Prüfungen

| Beobachtung | Folge für das Konzept |
| --- | --- |
| Löschen hinterlässt nur einen Marker. Ein gelöschter Ordner ergibt einen einzigen Marker für den ganzen Baum. | Der Abgleich muss Ordner-Marker auf alle enthaltenen Dateien ausweiten. |
| Schreiben kopiert die ganze Datei in die Schreibschicht, das Original bleibt bytegleich. | Arbeitskopien entstehen wie geplant. |
| Auch reine Metadaten-Änderungen, Umbenennen und ein Öffnen zum Schreiben ohne Änderung kopieren die ganze Datei. | Der Abgleich erkennt solche Leerkopien am gleichen Hash. Über das Netz kostet jede einen vollen Lesevorgang. |
| Ordner umbenennen schlägt mit einem Fehler fehl, den Werkzeuge wie `mv` durch Kopieren auffangen. | Mit den Apps zu prüfen. |
| Löschen und Neuanlegen unter gleichem Namen hinterlässt keinen Marker. | Nicht von Überschreiben unterscheidbar, wird als Arbeitskopie behandelt. |
| Die Auffrischung im ausgehängten Zustand ergibt eine stimmige Sicht. | Der Grundmodus ohne Snapshot funktioniert. |
| Reste in der Schreibschicht verfälschen die Sicht, ohne dass der Kernel etwas meldet. | Die Schreibschicht wird pfadgenau im selben Wartungsfenster bereinigt, danach prüft der Dienst die Sicht gegen das Manifest. |
| In einem unprivilegierten Namensraum funktioniert das Overlay nur mit der Option `userxattr`. | Wichtig für LXC und Docker ohne Sonderrechte. |
| 15 von 15 Dateisystem-Kombinationen bestehen, auch mit read-only eingebundener unterer Schicht. Die Schreibschicht darf nicht auf FUSE oder auf einem Overlay liegen. | Anforderung R11 ist für die Sicht erfüllt. xfs, btrfs, NFS und SMB stehen noch aus. |
| Lesen durch die Sicht ist so schnell wie direkt. | Kein messbarer Aufschlag. |

### Core-Prototyp: 11 von 11 Testfällen bestanden

| Funktion | Ergebnis |
| --- | --- |
| Ingest | Absturzsicher an 5 Abbruchpunkten und bei hartem Prozessabbruch, keine halbe Datei unter endgültigem Namen |
| Duplikate und Abstammung | Exakte Duplikate erkannt, Arbeitskopien als verwandt geführt |
| Gruppen | RAW, JPEG und Sidecars werden gemeinsam verschoben und wiederhergestellt |
| Papierkorb | Wiederherstellung bytegleich, endgültige Löschung erst nach der Frist |
| Bitfehler erkennen | Gekipptes Bit, abgeschnittene, fehlende und unbekannte Datei gemeldet |
| Bitfehler reparieren | Eigener Paritätscode repariert bis etwa 1 MB zusammenhängenden Schaden in einer 20-MB-Datei, bei 6,7 % Zusatzplatz |
| Geschwindigkeit | Vollabgleich rund 1,2 GB/s auf der Testmaschine. Hinter einem Gigabit-NAS begrenzt das Netz, geschätzt 15 Minuten je 100 GB |

Ein Hardlink-Baum schützt die Originale nicht: Überschreiben durch die Sicht veränderte das Original. Nur die read-only Einbindung hielt jeder getesteten Aktion stand, auch als root.

### Grenzen des Prototyps

- Für kleine Dateien wie Sidecars kostet Parität rund 10 KB je Datei. Eine Zweitkopie ist dort einfacher.
- Das Manifest als SQLite-Datei auf einem Netzwerk-Mount ist der schwächste Punkt. Geht es verloren, fehlen Gruppen, Abstammung und Fristen.
- Zwischen Ingest und Paritätslauf ist eine Datei ungeschützt.
- Bytegleiche Sidecars verschiedener Fotos machen den Hash als eindeutigen Schlüssel unbrauchbar.

## Risiken und offene Fragen

Das größte Betriebsrisiko von Variante B ist eine leere Sicht nach einem Einhängefehler. Es lässt sich mit einer einfachen Startbedingung abfangen.

| Risiko | Folge | Gegenmaßnahme |
| --- | --- | --- |
| Sicht ist nicht eingehängt, App sieht leeres Verzeichnis | Immich markiert alle externen Assets als fehlend und verschiebt sie in den Papierkorb. Nach 30 Tagen gehen die in Immich gepflegten Metadaten verloren. | App-Container startet nur, wenn eine Wächterdatei in der Sicht vorhanden ist. Scan erst nach bestandener Prüfung. |
| App löscht massenhaft, etwa durch Fehlbedienung oder Fehler | Viele Löschmarker in der Schreibschicht | Schwellenwert im Abgleich, Bestätigung durch den Nutzer, Papierkorb-Frist. Das Repo selbst bleibt unberührt. |
| Zwei Apps mit widersprüchlichen Aktionen | Eine App löscht ein Bild, die andere bearbeitet es | Regel im Abgleich: Konflikt wird gemeldet, nichts wird automatisch gelöscht. |
| Eigenheiten von overlayfs | Abweichende Inode-Nummern, Verzeichnis-Umbenennung als Kopie, Anforderungen an die obere Schicht | Prototyp mit beiden Apps, bei Problemen Wechsel auf ZFS-Clones (B2). |
| Umbau der Bibliotheken in Immich | Laut einer [Community-Diskussion](https://github.com/immich-app/immich/discussions/28342) mit zitierten Maintainer-Aussagen sollen interne und externe Bibliotheken langfristig vereinheitlicht werden. Externe Bibliotheken erhalten derzeit keine neuen Funktionen. | Betrifft beide Varianten. B ist robuster, weil das Repo unabhängig vom Verhalten der App geschützt bleibt. |
| Auffrischung unterbricht die App | Kurzer Neustart, laufende Uploads brechen ab | Auffrischung nachts, vorher prüfen, ob Uploads laufen. |

### Offene Fragen

- [ ] Welches System trägt das Repo: ZFS, btrfs oder ein NAS-Betriebssystem mit eigener Snapshot-Funktion?
- [ ] Laufen die Apps auf demselben Gerät wie das Repo? Die Schreibschicht eines Overlays darf nicht auf NFS liegen.
- [ ] Wie lang ist die Papierkorb-Frist, und soll eine endgültige Löschung auch Backups erreichen?
- [ ] Wie oft wird aufgefrischt: nächtlich, nach jedem Ingest oder auf Knopfdruck?
- [ ] Welche Metadaten sollen in den Meta-Store: Personen, Alben, Bearbeitungsrezepte, Favoriten?
- [ ] Sollen Sidecars der Apps getrennt bleiben oder in ein gemeinsames Format überführt werden?
- [ ] Gibt es mehrere Nutzer mit eigenen Bibliotheken?
- [ ] Wie werden Fast-Duplikate behandelt, etwa Serienbilder und Messenger-Kopien?

## Stufenplan

Der Core entsteht zuerst und ist ohne Apps nutzbar. Die Entscheidung zwischen den Varianten fällt nach einem Prototyp mit Testdaten.

1. **Core aufbauen.** Dataset, Ingest-Skript, Manifest, Papierkorb, Integritätsprüfung und Backup. Ergebnis: Das Master-Repo steht und nimmt den Syncthing-Eingang auf.
2. **Prototyp für Variante B1.** Kopie von rund 1.000 Fotos, Overlay über einem Snapshot, Immich und PhotoPrism mit vollem Schreibzugriff. Testfälle:
   - Löschen in der App: Entsteht nur ein Marker?
   - Upload und Metadaten-Änderung: Was liegt danach in der Schreibschicht?
   - Auffrischung: Erkennen die Apps neue Dateien, bleiben Alben und Personen erhalten?
   - Einhängefehler: Greift die Wächterdatei?
3. **Entscheidung.** Besteht B1 die Tests, weiter mit Stufe 4. Sonst B2 prüfen oder auf Variante A wechseln.
4. **Abgleich-Dienst.** Löschmarker in den Papierkorb, neue Dateien in den Ingest, Sidecars in den Meta-Store, Schwellenwerte und Journal.
5. **Upload-Weg für Dritte.** Immich-Link mit Upload-Erlaubnis, Beobachtung der internen Bibliothek, Ausschlussmuster.
6. **Metadaten-Abgleich.** Einseitiger Pull von Personen, Alben und Bearbeitungsrezepten in den Meta-Store.
7. **Bei Bedarf: Live-Sicht.** Eigenes FUSE-Dateisystem (B3), falls die Verzögerung bis zur Auffrischung stört.

## Quellen

Abgerufen am 23.12.2026.

- [Linux-Kernel: Overlay Filesystem](https://docs.kernel.org/next/filesystems/overlayfs.html): Whiteouts, Copy-up, Änderungen an den Schichten, Anforderungen an die obere Schicht
- [Linux-Kernel: FUSE Passthrough](https://kernel.org/doc/html/latest/filesystems/fuse/fuse-passthrough.html): unterstützte Operationen, nötige Rechte
- [OpenZFS: zfs-clone](https://manpages.ubuntu.com/manpages/questing/man8/zfs-clone.8.html) und [zfs-diff](https://manpages.debian.org/trixie-backports/zfsutils-linux/zfs-diff.8.en.html)
- [Phoronix: OpenZFS 2.2](https://phoronix.com/news/OpenZFS-2.2-rc1): OverlayFS-Unterstützung, Block Cloning
- [Samba: vfs\_recycle](https://man.archlinux.org/man/vfs_recycle.8.en)
- [Immich: External Libraries](https://docs.immich.app/features/libraries/): Verhalten bei fehlenden Dateien, read-only Mount, Scan
- [Immich: XMP Sidecars](https://docs.immich.app/features/xmp-sidecars): geschriebene Felder, Verhalten bei read-only
- [Immich: Editing](https://docs.immich.app/features/editing) und [Release 2.5.0](https://immich.app/blog/v2.5.0-release): nicht-destruktive Bearbeitung
- [Immich: Sharing](https://docs.immich.app/features/sharing/): öffentliche Links mit Upload
- [Immich-Diskussion 28342](https://github.com/immich-app/immich/discussions/28342): Vereinheitlichung der Bibliotheken, Aussagen aus zweiter Hand
- [PhotoPrism: Directory Overview](https://docs.photoprism.app/user-guide/backups/folders): Originals- und Storage-Ordner
- [PhotoPrism: Removing Files Permanently](https://docs.photoprism.app/user-guide/organize/delete/)
- [PhotoPrism: Editing](https://docs.photoprism.app/user-guide/organize/edit)
