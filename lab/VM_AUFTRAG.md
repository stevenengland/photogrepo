# Auftrag: photogrepo-Testlabor auf dieser VM

Du arbeitest auf einer eigens dafür eingerichteten Test-VM. Sie ist vom Produktivsystem getrennt, du hast passwordless sudo und darfst auf diesem Host alles tun, was der Aufgabe dient: Pakete installieren, Kernel-Module laden, Platten und Loop-Devices anlegen, Docker und LXC betreiben, NFS- und SMB-Server starten.

## Worum es geht

photogrepo wird neu aufgebaut: ein Dienst, der ein Master-Repo für Fotos und Videos als einzige Quelle der Wahrheit führt. Foto-Apps wie Immich und PhotoPrism sollen mit vollem Funktionsumfang darauf arbeiten, ohne die Originale beschädigen zu können. Der Dienst läuft später in einem Docker- oder LXC-Container, das Repo liegt meist auf einem NAS-Mount, der für den Dienst ein gewöhnlicher Mount ist. Funktionen, die ZFS oder btrfs bieten würden (Prüfsummen, Reparatur, Papierkorb, unveränderliche Sicht), bringt die Software selbst mit. Solche Dateisysteme dürfen beschleunigen, aber nie Voraussetzung sein.

Der bisherige Favorit ist eine Overlay-Sicht je App: untere Schicht ist das read-only Master-Repo, obere Schicht eine Schreibschicht je App. Ein Abgleich-Dienst liest die Schreibschichten und leitet daraus Löschanforderungen, Ingest und Arbeitskopien ab. Ein Cloud-Labor hat die Dateiebene und einen Core-Prototyp bereits getestet, aber ohne die Apps, ohne Netzwerk-Mount und ohne echte Container.

## Dein Ziel

Finde die beste Lösung, nicht die Bestätigung des Favoriten. Wenn eine andere Technik die Kriterien besser erfüllt, belege das und empfiehl sie. Kriterien in dieser Reihenfolge:

1. Kein Weg, auf dem eine App ein Original verändert oder endgültig löscht.
2. Voller Funktionsumfang der Apps: Löschen, Upload, Metadaten bearbeiten.
3. Keine App-API im kritischen Pfad, wenig app-spezifischer Code.
4. Unabhängig vom Dateisystem, lauffähig in Docker und LXC, auch unprivilegiert.
5. Einfacher, robuster Betrieb: klare Fehlerbilder, kein stiller Datenverlust.
6. Neue Fotos erscheinen zügig in den Apps.

Zu prüfende Alternativen mindestens: overlayfs mit Kernel-Standardoptionen, overlayfs mit `userxattr` im unprivilegierten Container, Docker-Volume vom Typ overlay, fuse-overlayfs, ein eigenes FUSE-Dateisystem für eine Live-Sicht, btrfs- oder ZFS-Clones als optionale Beschleuniger, und als Rückfall der read-only Mount mit API-Adaptern.

## Wo du anfängst

Repo: https://github.com/stevenengland/photogrepo

Fehlt der Ordner `lab/` im Repo, hat dir der Besitzer `photogrepo-lab.zip` gegeben. Entpacke es im Wurzelverzeichnis des Repos und committe es als ersten Schritt auf einen eigenen Branch.

1. Lies im Ordner `lab/` zuerst `HANDOFF.md`, falls vorhanden, dann die Dateien unter `lab/cloud-lab-2026-12-23/issues/`. `0-epic.md` enthält Anforderungen und Architektur, `4-vm-test-plan.md` die Testblöcke A bis I, `3-reconciler.md` die Abgleich-Regeln, `5-open-decisions.md` die offenen Entscheidungen. Existieren dieselben Texte schon als GitHub-Issues, arbeite mit den Issues. Wenn nicht und du Schreibzugriff hast, lege sie an.
2. `lab/cloud-lab-2026-12-23/overlay/run_tests.sh` und `core/test_core.py` sind die Testskripte aus dem Cloud-Labor. `RESULTS.md` daneben zeigt, was dort herauskam. Wiederhole diese Ergebnisse nicht ungeprüft, sondern lass die Skripte auf den echten Dateisystemen dieser VM laufen.
3. Der Core-Prototyp `core/photogrepo.py` ist Wegwerf-Code zum Lernen. Der alte Django-Pilot im Repo ist abgelöst. Für den Neuanfang bist du an keines von beiden gebunden.

## Arbeitspakete

Arbeite den Testplan in dieser Reihenfolge ab, weil die ersten vier Blöcke die Architektur entscheiden:

- **Umgebung:** NAS in der VM simulieren (Zusatzplatten oder Loop-Devices mit ext4, xfs, btrfs, per NFS und SMB exportiert und wieder eingehängt). Alles per Skript unter `lab/setup/`, damit die VM neu aufgebaut werden kann.
- **A und B:** Overlay-Skript auf allen Kombinationen, und die Frage, wer das Overlay einhängt (Dienst-Container, Docker-Volume, LXC).
- **C und D:** Immich und PhotoPrism auf der Sicht, mit vollem Schreibzugriff. Wichtig ist, was nach jeder Aktion wirklich in der Schreibschicht liegt, ob Scans und Thumbnails ungewollte Kopien auslösen und ob die Apps nach einer Auffrischung Alben, Personen und Bearbeitungen behalten.
- **Entscheidung:** Vergleich der Alternativen mit Belegen in `docs/decision-app-integration.md`.
- **E bis H:** Auffrischung von Ende zu Ende mit einem Abgleich-Prototyp, Kosten über das Netz, Core auf NFS und SMB, Fehlerfälle. Lass den nächtlichen Zyklus über mehrere Tage laufen.
- **I** braucht eine read-only Test-Freigabe der echten NAS und damit den Besitzer.

## Regeln

- **Diese VM ist die Grenze.** Kein Zugriff auf andere Hosts im Netz, keine Netzwerk-Scans, kein Zugriff auf die echte NAS oder Proxmox, solange der Besitzer keine Test-Freigabe nennt. Testdienste nur lokal binden.
- **Nur Testdaten.** Synthetische Dateien oder frei lizenzierte Beispielbilder, keine privaten Fotos.
- **Das Repo ist öffentlich.** Keine Zugangsdaten, Tokens, IP-Adressen, Hostnamen oder privaten Angaben in Commits, Issues und Logs.
- **Berichte nur, was du ausgeführt und gesehen hast.** Jede Aussage braucht einen Beleg: Befehl, Rohausgabe, Urteil. Was nicht lief, nennst du mit Grund. Ein unerwartetes Ergebnis ist wertvoller als ein bestandener Test.
- **Git:** eigener Branch, kleine Commits, Pull Request statt direktem Push auf `master`. Zusammenführen entscheidet der Besitzer.
- **Dauerbetrieb:** Dienste über Compose mit Neustart-Richtlinie, damit sie zwischen den Sessions weiterlaufen.
- **Zurücksetzen:** Proxmox-Snapshots kann nur der Besitzer anlegen. Baue deshalb ein eigenes Reset-Skript für den Testzustand und bitte vor riskanten Blöcken um einen Snapshot.

## Entscheidungen

Triff für offene Punkte eine begründete, vorläufige Entscheidung und arbeite weiter. Kennzeichne sie als vorläufig und sammle sie für den Besitzer. Halte nur an, wenn etwas außerhalb dieser VM wirken würde, Kosten oder Konten braucht oder die echte NAS betrifft.

## Übergabe zwischen Sessions

Mehrere Sessions arbeiten nacheinander. Beginne jede mit `lab/HANDOFF.md` und beende sie damit: Stand, laufende Dienste, nächste Schritte, offene Fragen, vorläufige Entscheidungen. Rohergebnisse nach `lab/results/<Datum>-<Thema>/`, Kurzfassung als Kommentar im passenden Issue, dann committen und pushen.

## Fertig ist die erste Phase, wenn

- die Blöcke A bis D mit Belegen abgeschlossen sind,
- `docs/decision-app-integration.md` eine Empfehlung mit Vergleichstabelle enthält,
- Immich und PhotoPrism per Compose auf der empfohlenen Sicht laufen,
- ein Abgleich-Prototyp einen vollständigen Zyklus für beide Apps schafft, ohne Datenverlust im Master und ohne dass die Apps ihren eigenen Zustand verlieren,
- die offenen Risiken und vorläufigen Entscheidungen aufgelistet sind.
