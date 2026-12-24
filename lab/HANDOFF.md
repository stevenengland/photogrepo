# Handoff

Jede Session liest diese Datei zuerst und schreibt sie am Ende fort. Neueste Einträge oben.

## Stand 24.12.2026: Entwurf festgelegt, Umsetzungsplan

- **Der Besitzer hat den Entwurf vorläufig festgelegt:** eigene Namen je App, Live-Erneuerung. Maßgeblich ist jetzt `docs/architecture.md`, die Umsetzung steht
  in `docs/implementation-plan.md`. Wo ältere Texte abweichen (Docker-Volume, `redirect_dir=nofollow`, Umbenennung wird im Master nachgezogen), gilt `docs/architecture.md`.
- **Betrieb getestet** (`lab/results/2026-12-24-deploy/RESULTS.md`): photogrepo läuft als Container neben den Apps, auf einem Docker-Host und in einem
  unprivilegierten LXC-Container mit rclone vom Host. Die Eigentümer der Dateien auf der NAS spielen mit der Namensschicht keine Rolle mehr.
- **Mindest-Kernel:** 6.16 für unprivilegierte Container (laut Quellen; gelaufen ist nur 7.0). `redirect_dir=nofollow` lehnen neue Kernel mit der Namensschicht ab.
- **Bekannte Fehler im Prototyp `names.py`**, bewusst nicht behoben, weil er neu geschrieben wird (`lab/results/2026-12-24-names/RESULTS.md`): einer davon
  überschreibt eine Datei im Papierkorb. Die Prüfung auf offene Dateien klappt im Container nur als Besitzer der Datei.
- **Nächster Schritt:** Plan vom Besitzer bestätigen lassen (Abschnitt 5: acht Entscheidungen mit Vorschlag), dann Schritt 1 und 2. Schritt 2 (`photogrepo check`)
  prüft, ob eine Maschine den Entwurf trägt.
- Weitere Labor-Sessions sind keine Voraussetzung für den Bau. Die VM bleibt als Testumgebung für den neuen Code.
- Offen für den Besitzer: `uname -r` eines Proxmox-Knotens, VM oder LXC, der Konflikt um `2023/07/IMG_0140.jpg`.

## Stand 23.12.2026 (erste VM-Session: Umgebung, Blöcke A bis D, Live-Betrieb, rclone, Entscheidungsvorlage)

Branch: `lab/vm-lab-2026-12-23` (von `lab/cloud-lab-2026-12-23` abgezweigt), Pull Request #31 gegen `lab/cloud-lab-2026-12-23`.
Kurzfassungen stehen als Kommentare in #28, #25, #27 und #29.

**Erledigt**

- Umgebung steht und ist geskriptet: `lab/setup/` (Pakete, Swap, Loop-Platten ext4/xfs/btrfs, NAS-Simulation
  mit NFS v3/v4.2 und SMB nur auf Loopback, Firewall, Incus-Container, Testdaten, Apps, Status, Reset).
- Block A (overlayfs auf NFS, SMB, ext4, xfs, btrfs): `lab/results/2026-12-23-block-a/RESULTS.md`.
- Block B (wer hängt das Overlay ein): `lab/results/2026-12-23-block-b/RESULTS.md`.
- Block C (Immich): `lab/results/2026-12-23-block-c/RESULTS.md`.
- Block D (PhotoPrism, gemeinsamer Zyklus beider Apps): `lab/results/2026-12-23-block-d/RESULTS.md`.
- Alternativen angetestet (fuse-overlayfs, btrfs/ZFS-Klone, eigenes FUSE nur als Kostenmessung,
  read-only ohne Overlay): `lab/results/2026-12-23-alternatives/RESULTS.md`.
- Entscheidungsvorlage mit Vergleichstabelle: `docs/decision-app-integration.md`.
- Abgleich-Prototyp: `lab/reconciler/`. Ein voller Zyklus für beide Apps lief ohne Änderung an einem
  Original und ohne dass die Apps Alben, Personen oder Bearbeitungen verloren.

**Zweite Runde, gleicher Tag** (nach Rückfragen des Besitzers, abgeschlossen)

- **Live-Betrieb** mit beiden echten Apps, beide Richtungen, NFS und rclone: `lab/results/2026-12-23-live/RESULTS.md`.
  Änderungen sind meist nach 1 bis 5 s auf der anderen Seite, ohne Neustart. Testcode: `lab/tests/live/live.py`.
- **rclone (SFTP) als Master-Mount** geht, aber nur mit eigenen Optionen: `lab/results/2026-12-23-rclone/RESULTS.md`.
  Schreib-Mount mit `--dir-cache-time 100ms`; das früher empfohlene `0s` hängt.
- **Abgleich-Prototyp:** b546818 (Block C und D) konnte in zwei Fällen eine Datei endgültig verlieren, behoben in aa2f49a. Danach
  vier weitere Fehler aus den Live-Tests behoben (offener Konflikt verschwand, Sidecar ging beim Umbenennen im Master
  verloren, alte Sidecar-Kopie überschrieben, `index --cleanup`): `lab/results/2026-12-23-reconciler/RESULTS.md`.
- **Konflikte:** Schalter `ON_CONFLICT=manual|keep|delete`, Standard `manual` (Entscheidung des Besitzers).
- **`redirect_dir`** bleibt aus: `lab/results/2026-12-23-redirect-dir/RESULTS.md`.

**Dritte Runde, 24.12.2026: eigene Namen je App** (`lab/results/2026-12-24-names/RESULTS.md`, Prototyp `lab/names/names.py`)

- Eine Umbenennung in einer App bleibt in dieser App, der Master ändert sich nicht. Umbenennungen im Master kosten Immich nichts mehr.
- Schaubild des neuen Aufbaus: `docs/repo-design.svg`, bearbeitbar als `docs/repo-design.drawio`.
- Noch nicht für echte Fotos: Abbruch mitten im Lauf ungetestet, nicht mit `reconcile.py` und `live.py` verbunden, bei 100.000 Dateien 8 bis 11 s je Lauf.

**Die wichtigsten Befunde**

1. Empfehlung (vorläufig): Kernel-overlayfs als Docker-Volume vom Typ `overlay`, feste Optionen
   `xino=off,index=off,metacopy=off,redirect_dir=nofollow`, Master read-only und root_squash exportiert,
   `lowerdir` ein Unterverzeichnis des NAS-Mounts, Schreibschicht lokal.
2. NFS v4: Der read-only-Mount sieht Änderungen, die derselbe Client über seinen rw-Mount gemacht hat,
   **dauerhaft nicht** (gelöschte Datei sichtbar, alter Inhalt). `actimeo=0` und `noac` helfen nicht.
   Es helfen `drop_caches=2`, ein Remount, `lookupcache=none` oder NFS v3. Der Zyklus muss das tun und
   die Sicht danach prüfen. Ursache vermutlich NFS-v4-Delegationen (Schluss aus drei Beobachtungen).
3. Live-Auffrischung: frischer Master-Mount und neues Overlay unter das alte schieben (Kernel ab 6.5). 48 von 48 Fällen richtig auf
   NFS, 46 bis 48 auf SMB. Apps dabei kurz einfrieren und nie auffrischen, solange eine Datei zum Schreiben offen ist.
4. Unprivilegierter LXC-Container: geht mit `userxattr`, aber nur wenn die Dateien auf der NAS einer uid
   im uid-Bereich des Containers gehören. NFS lässt sich nicht per idmap umbiegen. Bei rclone
   entscheiden `--uid/--gid`, der Besitzer auf der NAS ist egal.
5. PhotoPrism: Umbenennen eines Master-Verzeichnisses per WebDAV scheitert (HTTP 403, EXDEV). Alles andere geht.
6. Umbenennen ist für Immich ein neues Asset: Album und Favorit weg, Beschreibung, Bewertung und Personen kommen zurück. PhotoPrism behält alles.
   Löschen in einer App erscheint in der anderen als „offline, im Papierkorb".
7. Leeres Verzeichnis als `lowerdir` (NAS nicht eingehängt, Pfad existiert trotzdem): Immich startet,
   verschiebt nach dem Scan alle Assets in den Papierkorb. Nach Wiederherstellen und Rescan war der Stand
   wieder identisch.
8. Read-only ohne Overlay: Immich nimmt eine Metadaten-Änderung an und macht sie 2 s später stillschweigend
   rückgängig; gelöschte Fotos kommen beim nächsten Scan zurück.
9. Toter Master-Mount: Ein Scan markiert die ganze Bibliothek als fehlend. Beide Apps erholen sich, PhotoPrism nach
   `index --cleanup` aber ohne Favoriten, Alben und Bildtexte. Vor jedem Scan die Sicht prüfen, nie automatisch `--cleanup`.
10. Immichs Papierkorb löscht nach 30 Tagen nach Pfad: Liegt dort inzwischen ein anderes Bild, trifft es dieses. Es landet
    in photogrepos `trash/`, der deshalb länger halten muss.
11. Der Test „lower layer CHANGED" aus dem Cloud-Kit schlägt auf NFS v4 und SMB an, ist aber ein
   Cache-Artefakt des Tests (mtime des Verzeichnisses), keine Änderung am Master.

**Laufende Dienste** (alle nur auf Loopback, Compose mit `restart: always`)

- Immich v4.0.1: `http://127.0.0.1:2283`, Projekt `pg-immich` (`lab/apps/immich/`). Admin-Zugang und
  API-Schlüssel liegen außerhalb des Repos in `/srv/pglab/apps/immich/lab-admin.json`.
- PhotoPrism: `http://127.0.0.1:2342`, Projekt `pg-photoprism` (`lab/apps/photoprism/`). Passwort in der
  nicht eingecheckten `lab/apps/photoprism/.env`.
- NAS-Simulation: nfsd und smbd auf Loopback, Mounts unter `/srv/pglab/nas/` (systemd-Unit `pglab-mounts`).
- SFTP-Testserver auf `127.0.0.1:2022` (Unit `pglab-sftp`) und rclone-Mounts `/mnt/pglab/rclone-{ro,rw}` (Unit `pglab-rclone`).
  Sie laufen mit rclones Standardoptionen und taugen nicht als Unterlage einer Sicht.
- Incus-Container `pgb-lxc` (unprivilegiert, mit Docker darin).
- Master-Repo der Tests: `/srv/pglab/nasdisk/ext4/master/` (273 Originale, 17 Dateien im Papierkorb).
- Status: `lab/setup/90-status.sh`. Zurücksetzen: `lab/setup/reset.sh scratch|apps|nas|all`.

Offener Zustand in den Apps, absichtlich stehen gelassen: ein ungelöster Konflikt um `2023/07/IMG_0140.jpg`
(Immich hat gelöscht, in PhotoPrisms Sicht liegt eine geänderte Kopie). Jeder weitere Zyklus meldet ihn.

Beide Apps laufen auf den normalen Sichten des Labors (NFS, Zyklus), nicht im Live-Betrieb.

**Nächste Schritte**

1. Besitzer: offene Fragen unten beantworten.
2. Einen Dienst bauen, der `names.py`, `reconcile.py` und `live.py` vereint: ein gemeinsames Gedächtnis, abbruchsicher, Einfrieren nur für den letzten Schritt, Prüfung
   und Erneuerung einer toten Sicht, rclone-Modus, Erkennen fremder Änderungen auf der NAS.
3. Kernel auf dem Proxmox-Host prüfen (`names::master` lief hier auf 7.0) und in einem echten unprivilegierten LXC-Container testen.
4. Block F: Copy-up-Kosten großer Dateien (Video). Block G: Core-Prototyp auf NFS und SMB.
5. Block H: volle Schreibschicht, Stromausfall, NFS/SMB weg während eines Scans.
   **Vorher den Besitzer um einen Proxmox-Snapshot bitten.**
6. Block I braucht den Besitzer (echte NAS, Proxmox).

**Offene Fragen an den Besitzer**

1. Erledigt: eigene Namen je App, vorläufig festgelegt am 24.12.2026 (Immich `stable`, PhotoPrism `follow`).
2. Der Konflikt um `2023/07/IMG_0140.jpg`: behalten oder löschen?

Mit eigenen Namen je App entfällt die frühere Frage, ob photogrepo Favorit und Alben in Immich per API nachziehen soll.

Beantwortet: so schnell wie möglich statt nur bei der nächsten Auffrischung; Mount-Typ offen, im Heimlabor rclone; Konflikte per Schalter,
Standard von Hand.

**Vorläufige Entscheidungen**

Die Tabelle steht in `docs/decision-app-integration.md` (13 Punkte: Repo-Layout, Mount-Optionen,
Upload-Pfade, Immich-Eingang, Sidecars, geänderte Medien, Umbenennungen, Löschen, Schwelle 50,
Konflikte, Cache-Schritt, Rescan-Auslöser, `redirect_dir` aus). Dazu:

- Eigener Branch `lab/vm-lab-2026-12-23` mit Pull Request gegen `lab/cloud-lab-2026-12-23`, damit der
  Besitzer nur die VM-Arbeit im Diff sieht.
- Testbibliothek: 240 synthetische Bilder, Videos und Sidecars plus 4 gemeinfreie NASA-Porträts
  (Wikimedia Commons) für die Gesichtserkennung. Die Porträts liegen nur auf der VM, nicht im Repo.

**Nicht gelaufen, mit Grund**

- Block E nur als verdichtete Dauerläufe statt über echte Tage. F, G, I nicht begonnen, H nur abgeschossene Prozesse und rclone.
- `40-apps.sh` lief nur auf dem bestehenden Stand (idempotenter Pfad), nicht auf einer leeren VM.
- Wo Immich das Ergebnis eines Bildzuschnitts ablegt: Die Prüfung dafür war fehlerhaft.
- NFS oder SMB verschwindet während eines Scans: gehört zu Block H.
- Bild mit PhotoPrisms eigenen Funktionen bearbeiten; mitwandernde Sidecars nach der Korrektur mit Immich selbst.
- Podman, rootless Docker, Proxmox-LXC selbst.

**Änderungen an der VM außerhalb des Repos**

Pakete laut `lab/setup/00-packages.sh`; `/etc/fstab` (Zeilen mit `# pglab`), `/etc/exports.d/pglab.exports`,
`/etc/nfs.conf.d/pglab.conf`, `/etc/samba/smb.conf` (Original als `smb.conf.pglab-orig`), nftables-Tabelle
`inet pglab`, systemd-Units `pglab-firewall`, `pglab-mounts`, `pglab-incus-forward`, Swap-Datei
`/swapfile-pglab`, Systembenutzer `pglab`, Incus initialisiert. Für rclone: `/usr/local/bin/rclone`,
`/sbin/mount.rclone`, `/etc/pglab/rclone.conf`, `/etc/pglab/sftp/`, zwei Zeilen in `/etc/fstab`, Units `pglab-sftp` und `pglab-rclone`,
`/srv/pglab/nasdisk/ext4/rclone-lab`, Docker-Image `python:3-alpine`.

## Stand 23.12.2026 (Cloud-Labor, vor der ersten VM-Session)

**Erledigt**

- Konzept steht: `lab/KONZEPT.md`. Epic: #30.
- Cloud-Labor gelaufen: Overlay-Verhalten (#25) und Core-Prototyp (#26). Kit unter `lab/cloud-lab-2026-12-23/`.
- Abgleich-Regeln (#27), VM-Testplan (#28) und offene Entscheidungen (#29) als Issues angelegt.

**Laufende Dienste**

- Keine. Die VM ist noch nicht eingerichtet.

**Nächste Schritte**

1. Umgebung nach #28 aufbauen, alles per Skript unter `lab/setup/`.
2. Block A: `lab/cloud-lab-2026-12-23/overlay/run_tests.sh` auf NFS, SMB, btrfs und xfs.
3. Block B: Wer hängt das Overlay ein (Dienst-Container, Docker-Volume, LXC mit `userxattr`).
4. Blöcke C und D: Immich und PhotoPrism auf der Sicht.

**Offene Fragen an den Besitzer**

- Keine neuen. Die bekannten stehen in #29.

**Vorläufige Entscheidungen**

- Keine.

**Nicht getestet im Cloud-Labor**

- Immich und PhotoPrism selbst, NFS und SMB, xfs und btrfs, echtes Docker und LXC.
