# Handoff

Jede Session liest diese Datei zuerst und schreibt sie am Ende fort. Neueste Einträge oben.

## Stand 23.12.2026 (erste VM-Session: Umgebung, Blöcke A bis D, Entscheidungsvorlage)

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

**Nachtrag, gleicher Tag** (zweite Runde nach Rückfragen des Besitzers, läuft noch)

- **Korrektur:** Der Abgleich-Prototyp aus Block C und D (b546818) konnte in zwei Fällen, die in den Läufen
  nicht vorkamen, eine Datei endgültig verlieren. Behoben und getestet in aa2f49a:
  `lab/results/2026-12-23-reconciler/RESULTS.md`.
- Konflikte: Schalter `ON_CONFLICT=manual|keep|delete`, Standard `manual` (Entscheidung des Besitzers).
  `cycle.sh conflicts` listet, `cycle.sh decide` hält eine Entscheidung fest.
- `redirect_dir` bleibt aus: `lab/results/2026-12-23-redirect-dir/RESULTS.md`. Nach dem
  Zurückschalten fielen 124 Fotos aus PhotoPrisms Index; sie kamen mit neuen uids wieder, Album, Favorit und
  Bearbeitungen waren weg (Stand danach aus der Sicherung wiederhergestellt).
- Laufend: rclone (SFTP) als Master-Mount und Änderungen live in beide Richtungen.

**Die wichtigsten Befunde**

1. Empfehlung (vorläufig): Kernel-overlayfs als Docker-Volume vom Typ `overlay`, feste Optionen
   `xino=off,index=off,metacopy=off,redirect_dir=nofollow`, Master read-only und root_squash exportiert,
   `lowerdir` ein Unterverzeichnis des NAS-Mounts, Schreibschicht lokal.
2. NFS v4: Der read-only-Mount sieht Änderungen, die derselbe Client über seinen rw-Mount gemacht hat,
   **dauerhaft nicht** (gelöschte Datei sichtbar, alter Inhalt). `actimeo=0` und `noac` helfen nicht.
   Es helfen `drop_caches=2`, ein Remount, `lookupcache=none` oder NFS v3. Der Zyklus muss das tun und
   die Sicht danach prüfen. Ursache vermutlich NFS-v4-Delegationen (Schluss aus drei Beobachtungen).
3. SMB als Lower: Nur ein vollständiges Aushängen der Freigabe machte die Sicht frisch. Der Prototyp kann
   das noch nicht.
4. Unprivilegierter LXC-Container: geht mit `userxattr`, aber nur wenn die Dateien auf der NAS einer uid
   im uid-Bereich des Containers gehören. NFS lässt sich nicht per idmap umbiegen.
5. PhotoPrism: Umbenennen eines Master-Verzeichnisses per WebDAV scheitert (HTTP 403, EXDEV). Alles andere geht.
6. Umbenennen in einer App ist in der anderen App ein neues Asset (Album, Favorit, Gesichter dort weg).
   Löschen in einer App erscheint in der anderen als „offline, im Papierkorb".
7. Leeres Verzeichnis als `lowerdir` (NAS nicht eingehängt, Pfad existiert trotzdem): Immich startet,
   verschiebt nach dem Scan alle Assets in den Papierkorb. Nach Wiederherstellen und Rescan war der Stand
   wieder identisch.
8. Read-only ohne Overlay: Immich nimmt eine Metadaten-Änderung an und macht sie 2 s später stillschweigend
   rückgängig; gelöschte Fotos kommen beim nächsten Scan zurück.
9. Der Test „lower layer CHANGED" aus dem Cloud-Kit schlägt auf NFS v4 und SMB an, ist aber ein
   Cache-Artefakt des Tests (mtime des Verzeichnisses), keine Änderung am Master.

**Laufende Dienste** (alle nur auf Loopback, Compose mit `restart: always`)

- Immich v4.0.1: `http://127.0.0.1:2283`, Projekt `pg-immich` (`lab/apps/immich/`). Admin-Zugang und
  API-Schlüssel liegen außerhalb des Repos in `/srv/pglab/apps/immich/lab-admin.json`.
- PhotoPrism: `http://127.0.0.1:2342`, Projekt `pg-photoprism` (`lab/apps/photoprism/`). Passwort in der
  nicht eingecheckten `lab/apps/photoprism/.env`.
- NAS-Simulation: nfsd und smbd auf Loopback, Mounts unter `/srv/pglab/nas/` (systemd-Unit `pglab-mounts`).
- Incus-Container `pgb-lxc` (unprivilegiert, mit Docker darin).
- Master-Repo der Tests: `/srv/pglab/nasdisk/ext4/master/` (273 Originale, 17 Dateien im Papierkorb).
- Status: `lab/setup/90-status.sh`. Zurücksetzen: `lab/setup/reset.sh scratch|apps|nas|all`.

Offener Zustand in den Apps, absichtlich stehen gelassen: ein ungelöster Konflikt um `2023/07/IMG_0140.jpg`
(Immich hat gelöscht, in PhotoPrisms Sicht liegt eine geänderte Kopie). Jeder weitere Zyklus meldet ihn.

**Nächste Schritte**

1. Besitzer: Entscheidungsvorlage lesen, vorläufige Entscheidungen bestätigen oder ändern.
2. Block E: Zyklus per Timer über mehrere Tage, täglich Aktionen in beiden Apps, Stand vergleichen.
3. Block F: Copy-up-Kosten großer Dateien (Video) über NFS.
4. Block G: Core-Prototyp aus dem Cloud-Labor auf NFS und SMB.
5. Block H: Fehler einspielen (NAS weg im Betrieb, Abbruch mitten im Abgleich, volle Schreibschicht).
   **Vorher den Besitzer um einen Proxmox-Snapshot bitten.**
6. Prototyp: SMB-Remount im Zyklus, Inhaltsprüfung statt nur Listing, Werkzeug zum Auflösen von
   Konflikten, Tests.
7. Block I braucht den Besitzer (echte NAS, Proxmox).

**Offene Fragen an den Besitzer**

1. Reicht „neue Fotos nach der nächsten Auffrischung" (17 bis 37 s Stillstand je Zyklus im Labor), oder
   sollen Neuzugänge live erscheinen? Zugänge unter einer eingehängten Sicht wurden im Test sichtbar, die
   Kernel-Dokumentation garantiert das aber nicht.
2. NFS v3 oder v4 für den Lower? v3 hatte das Cache-Problem nicht.
3. Darf `redirect_dir` an, damit Verzeichnisse umbenannt werden können? Das macht die Schreibschicht
   komplizierter.
4. Wem gehören die Dateien auf der NAS (uid)? Davon hängt ab, ob ein unprivilegierter LXC-Container geht.
5. Wie soll ein Konflikt aufgelöst werden, und wer entscheidet?
6. Sollen Umbenennungen einer App überhaupt in den Master übernommen werden, wenn die andere App das Foto
   dadurch als neu ansieht?

**Vorläufige Entscheidungen**

Die Tabelle steht in `docs/decision-app-integration.md` (13 Punkte: Repo-Layout, Mount-Optionen,
Upload-Pfade, Immich-Eingang, Sidecars, geänderte Medien, Umbenennungen, Löschen, Schwelle 50,
Konflikte, Cache-Schritt, Rescan-Auslöser, `redirect_dir` aus). Dazu:

- Eigener Branch `lab/vm-lab-2026-12-23` mit Pull Request gegen `lab/cloud-lab-2026-12-23`, damit der
  Besitzer nur die VM-Arbeit im Diff sieht.
- Testbibliothek: 240 synthetische Bilder, Videos und Sidecars plus 4 gemeinfreie NASA-Porträts
  (Wikimedia Commons) für die Gesichtserkennung. Die Porträts liegen nur auf der VM, nicht im Repo.

**Nicht gelaufen, mit Grund**

- Blöcke E bis I: noch nicht begonnen.
- `40-apps.sh` lief nur auf dem bestehenden Stand (idempotenter Pfad), nicht auf einer leeren VM.
- Wo Immich das Ergebnis eines Bildzuschnitts ablegt: Die Prüfung dafür war fehlerhaft.
- NAS verschwindet im laufenden Betrieb: gehört zu Block H.
- Regel „geänderte Medien nach `derived/`": umgesetzt, aber im Lauf nicht ausgelöst (die eine geänderte
  Datei war Teil des Konflikts).
- Podman, rootless Docker, Proxmox-LXC selbst.

**Änderungen an der VM außerhalb des Repos**

Pakete laut `lab/setup/00-packages.sh`; `/etc/fstab` (Zeilen mit `# pglab`), `/etc/exports.d/pglab.exports`,
`/etc/nfs.conf.d/pglab.conf`, `/etc/samba/smb.conf` (Original als `smb.conf.pglab-orig`), nftables-Tabelle
`inet pglab`, systemd-Units `pglab-firewall`, `pglab-mounts`, `pglab-incus-forward`, Swap-Datei
`/swapfile-pglab`, Systembenutzer `pglab`, Incus initialisiert.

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
